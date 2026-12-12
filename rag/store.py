"""Постоянный гибридный индекс: SQLite FTS5 + sparse/dense cosine + RRF."""
import hashlib
import json
import re
import shutil
import sqlite3
import uuid
from pathlib import Path

import numpy as np
from scipy import sparse
from sklearn.feature_extraction.text import HashingVectorizer
from filelock import FileLock

from rag.config import SOURCES
from rag.loaders import chunks


def tokens(text):
    return re.findall(r'[\w]{3,}', text.lower())


class Store:
    SPARSE_BATCH_SIZE = 5000
    def __init__(self, settings):
        self.settings = settings
        self.root = settings.data_dir
        self.root.mkdir(parents=True, exist_ok=True)
        self.vectorizer = HashingVectorizer(analyzer='char_wb', ngram_range=(3, 5),
                                            n_features=2**17, alternate_sign=False, norm='l2', dtype=np.float32)
        self._encoder = None
        self._matrices = {}

    def encoder(self):
        if self._encoder is None:
            from sentence_transformers import SentenceTransformer
            self._encoder = SentenceTransformer(self.settings.embedding_model)
        return self._encoder

    def current(self, source):
        if source not in SOURCES:
            raise ValueError('Неизвестная коллекция')
        marker = self.root / source / 'CURRENT'
        return marker.parent / marker.read_text().strip() if marker.exists() else None

    def count(self):
        result = {}
        for source in SOURCES:
            path = self.current(source)
            if path:
                with sqlite3.connect(path / 'docs.sqlite') as db:
                    result[source] = dict(zip(('articles', 'chunks'), db.execute(
                        'SELECT count(DISTINCT article_id), count(*) FROM chunks').fetchone()))
            else:
                result[source] = {'articles': 0, 'chunks': 0}
        return result

    def index(self, documents, source, limit=10000, progress=None, replace=False):
        # Два параллельных импорта не теряют изменения друг друга.
        with FileLock(str(self.root / 'index.lock'), timeout=5):
            return self._index(documents, source, limit, progress, replace)

    def _index(self, documents, source, limit=10000, progress=None, replace=False):
        """Атомарная публикация снимка; повторный импорт удаляет дубликаты по хешу."""
        if source not in SOURCES or not 1 <= limit <= 100000:
            raise ValueError('Некорректный источник или лимит статей')
        parent = self.root / source
        parent.mkdir(parents=True, exist_ok=True)
        folder = parent / uuid.uuid4().hex
        folder.mkdir()
        old = None if replace else self.current(source)
        inserted = processed = 0
        try:
            with sqlite3.connect(folder / 'docs.sqlite') as db:
                db.execute('CREATE TABLE chunks(id INTEGER PRIMARY KEY, fingerprint TEXT UNIQUE, '
                           'article_id TEXT, title TEXT, url TEXT, text TEXT)')
                if old:
                    with sqlite3.connect(old / 'docs.sqlite') as previous:
                        db.executemany('INSERT INTO chunks VALUES(?,?,?,?,?,?)',
                                       previous.execute('SELECT * FROM chunks'))
                for number, doc in enumerate(documents):
                    processed += 1
                    article_id = hashlib.sha256((doc.title + '\n' + doc.text).encode()).hexdigest()
                    for part in chunks(doc, self.settings.chunk_size, self.settings.chunk_overlap,
                                       self.settings.chunk_strategy):
                        fingerprint = hashlib.sha256((article_id + part).encode()).hexdigest()
                        cur = db.execute('INSERT OR IGNORE INTO chunks(fingerprint,article_id,title,url,text) '
                                         'VALUES(?,?,?,?,?)', (fingerprint, article_id, doc.title, doc.url, part))
                        inserted += cur.rowcount
                    if progress and number % 100 == 0:
                        progress(number + 1)
                    if processed >= limit:
                        break
                if processed == 0:
                    raise ValueError('Новых текстов не прочитано. Проверьте формат и текстовые поля.')
                total = db.execute('SELECT count(*) FROM chunks').fetchone()[0]
                articles = db.execute('SELECT count(DISTINCT article_id) FROM chunks').fetchone()[0]
                if not total:
                    raise ValueError('Текстов не найдено. Проверьте формат и названия текстовых полей.')
                db.execute('CREATE VIRTUAL TABLE fts USING fts5(title,text,tokenize="unicode61")')
                db.execute('INSERT INTO fts(rowid,title,text) SELECT id,title,text FROM chunks')
                texts = [r[0] for r in db.execute('SELECT text FROM chunks ORDER BY id')] if self.settings.index_mode == 'semantic' else None
                ids = [r[0] for r in db.execute('SELECT id FROM chunks ORDER BY id')]
                shards = []
                if self.settings.index_mode == 'semantic':
                    vectors = self.encoder().encode(texts, batch_size=32, normalize_embeddings=True,
                                                     show_progress_bar=True)
                    np.save(folder / 'vectors.npy', vectors)
                else:
                    cursor = db.execute('SELECT text FROM chunks ORDER BY id')
                    offset = 0
                    while True:
                        batch = cursor.fetchmany(self.SPARSE_BATCH_SIZE)
                        if not batch:
                            break
                        name = f'vectors_{len(shards):05d}.npz'
                        vectors = self.vectorizer.transform(row[0] for row in batch).tocsr()
                        sparse.save_npz(folder / name, vectors)
                        shards.append({'file':name,'offset':offset,'count':len(batch)})
                        offset += len(batch)
                        del vectors

                (folder / 'meta.json').write_text(json.dumps({
                    'mode': self.settings.index_mode, 'model': self.settings.embedding_model,
                    'ids': ids, 'total': total, 'shards': shards, 'chunk_strategy': self.settings.chunk_strategy,
                    'chunk_size': self.settings.chunk_size, 'overlap': self.settings.chunk_overlap}, ensure_ascii=False), encoding='utf-8')
            # Незавершённая индексация никогда не становится активной.
            temp_marker = parent / f'CURRENT.{uuid.uuid4().hex}'
            temp_marker.write_text(folder.name)
            temp_marker.replace(parent / 'CURRENT')
        except Exception:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        return {'processed_articles': processed, 'unique_articles': articles, 'new_chunks': inserted, 'total_chunks': total}

    def search(self, query, sources, k=6):
        if not query.strip() or k < 1:
            return []
        hits = []
        for source in sources:
            folder = self.current(source)
            if not folder:
                continue
            meta = json.loads((folder / 'meta.json').read_text(encoding='utf-8'))
            # Не допускаем незаметной смены embedding-модели при поиске.
            if meta['mode'] == 'semantic' and meta['model'] != self.settings.embedding_model:
                raise ValueError('Embedding-модель индекса отличается от настройки. Верните модель или переиндексируйте.')
            if meta['mode'] == 'semantic':
                matrix = np.load(folder / 'vectors.npy', mmap_mode='r')
                q = self.encoder().encode([query], normalize_embeddings=True)[0]
                scores = matrix @ q
            else:
                q = self.vectorizer.transform([query])
                if meta.get('shards'):
                    # Один блок в памяти, а не вся матрица большого корпуса.
                    scores = np.zeros(len(meta['ids']), dtype=np.float32)
                    for shard in meta['shards']:
                        matrix = sparse.load_npz(folder / shard['file'])
                        start = shard['offset']
                        scores[start:start+shard['count']] = (matrix @ q.T).toarray().ravel()
                        del matrix
                else:
                    # Чтение снимков предыдущей версии формата индекса.
                    key = str(folder)
                    if key not in self._matrices:
                        active = {str(self.current(x)) for x in SOURCES}
                        self._matrices = {k:v for k,v in self._matrices.items() if k in active}
                        self._matrices[key] = sparse.load_npz(folder / 'vectors.npz')
                    scores = (self._matrices[key] @ q.T).toarray().ravel()
            top = np.argsort(scores)[::-1][:max(k * 4, 20)]
            vector_rank = {meta['ids'][i]: n + 1 for n, i in enumerate(top) if scores[i] > 0}
            score_by_id = {meta['ids'][i]: float(scores[i]) for i in top}
            with sqlite3.connect(folder / 'docs.sqlite') as db:
                fts_query = ' OR '.join('"' + t.replace('"', '') + '"*' for t in dict.fromkeys(tokens(query)))
                lexical = db.execute('SELECT rowid FROM fts WHERE fts MATCH ? ORDER BY bm25(fts) LIMIT ?',
                                     (fts_query, max(k * 4, 20))).fetchall() if fts_query else []
                lexical_rank = {row[0]: n + 1 for n, row in enumerate(lexical)}
                candidates = set(vector_rank) | set(lexical_rank)
                for idx in candidates:
                    row = db.execute('SELECT title,url,text,article_id FROM chunks WHERE id=?', (idx,)).fetchone()
                    rrf = sum(1 / (60 + rank[idx]) for rank in (vector_rank, lexical_rank) if idx in rank)
                    hits.append({'id': f'{source}:{idx}', 'source': source, 'title': row[0], 'url': row[1],
                                 'text': row[2], 'article_id': row[3], 'score': score_by_id.get(idx, 0),
                                 'rrf': rrf, 'lexical': idx in lexical_rank})
        hits.sort(key=lambda d: d['rrf'], reverse=True)
        # Ограничиваем фрагменты одной статьи, чтобы контекст не заполнялся дублями.
        counts, selected = {}, []
        for hit in hits:
            aid = (hit['source'], hit['article_id'])
            if counts.get(aid, 0) < 2:
                selected.append(hit)
                counts[aid] = counts.get(aid, 0) + 1
            if len(selected) == k:
                break
        return selected
