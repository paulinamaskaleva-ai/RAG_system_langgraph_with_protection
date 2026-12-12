"""Потоковое чтение корпусов. Один объект Document соответствует одной статье."""
import bz2
import csv
import gzip
import io
import ipaddress
import json
import re
import socket
import tarfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

csv.field_size_limit(32 * 1024 * 1024)
TEXT_FIELDS = ('text', 'body', 'content', 'article', 'full_text', 'abstract', 'description', 'text_markdown', 'fulltext', 'article_text', 'text_html', 'text_plain', 'summary', 'post_html', 'post_text', 'текст')
MAX_BYTES = 100 * 1024 * 1024  # лимит отдельного файла внутри ZIP или веб-страницы

@dataclass
class Document:
    text: str
    title: str
    url: str = ''


def clean_html(value):
    soup = BeautifulSoup(str(value), 'html.parser')
    for tag in soup(['script', 'style', 'nav', 'footer']):
        tag.decompose()
    return ' '.join(soup.get_text(' ', strip=True).split())


def from_record(row):
    if not isinstance(row, dict):
        return None
    row = {str(k).lower().strip(): v for k, v in row.items()}
    if isinstance(row.get('meta'), dict):
        row = {**row['meta'], **{k:v for k,v in row.items() if k!='meta'}}
    # Сохраняем несколько текстовых полей: например, abstract + full_text.
    parts = [str(row[k]) for k in TEXT_FIELDS if row.get(k) and isinstance(row[k], (str, int, float))]
    if not parts:
        return None
    text = clean_html('\n'.join(dict.fromkeys(parts)))
    if not text.strip():
        return None
    return Document(text, str(row.get('title') or row.get('post_title') or row.get('name') or text[:90]),
                    str(row.get('url') or row.get('link') or
                        (f"https://habr.com/ru/articles/{row['post_id']}/" if str(row.get('post_id','')).isdigit() else '')))


def _read(handle, name):
    suffix = Path(name).suffix.lower()
    if suffix in ('.csv', '.tsv'):
        wrapper = io.TextIOWrapper(handle, encoding='utf-8-sig', errors='replace', newline='')
        sample = wrapper.read(8192)
        # Выбор разделителя по небольшой пробе.
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=',;\t')
        except csv.Error:
            dialect = csv.excel_tab if suffix == '.tsv' else csv.excel
        # Целые строки нужны для корректных quoted multiline CSV.
        wrapper.seek(0)
        for row in csv.DictReader(wrapper, dialect=dialect):
            doc = from_record(row)
            if doc:
                yield doc
    elif suffix in ('.jsonl', '.ndjson'):
        for line in io.TextIOWrapper(handle, encoding='utf-8-sig'):
            if line.strip():
                doc = from_record(json.loads(line))
                if doc:
                    yield doc
    elif suffix == '.json':
        import ijson
        # Массивы корпусов читаем по одной записи, а не целиком в память.
        array_prefix = None
        for number, (prefix, event, value) in enumerate(ijson.parse(handle)):
            if event == 'start_array' and prefix in ('', 'data', 'articles', 'documents'):
                array_prefix = prefix
                break
            if number > 100:
                break
        handle.seek(0)
        if array_prefix is not None:
            prefix = (array_prefix + '.item') if array_prefix else 'item'
            for row in ijson.items(handle, prefix):
                doc = from_record(row)
                if doc:
                    yield doc
        else:
            # Одиночный документ / словарь документов, ограниченный по памяти.
            raw = handle.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                raise ValueError('Большой JSON-словарь: преобразуйте в JSONL или массив документов')
            data = json.loads(raw.decode('utf-8-sig'))
            if not isinstance(data, dict):
                raise ValueError('JSON должен содержать массив или объект документов')
            single = from_record(data)
            if single:
                yield single
            else:
                for row in data.values():
                    doc = from_record(row)
                    if doc:
                        yield doc
    elif suffix == '.pdf':
        from pypdf import PdfReader
        reader = PdfReader(handle)
        text = '\n'.join(page.extract_text() or '' for page in reader.pages)
        if text.strip():
            yield Document(text, name)
    elif suffix == '.docx':
        from docx import Document as WordDocument
        doc = WordDocument(handle)
        text = '\n'.join([p.text for p in doc.paragraphs] +
                         [' '.join(c.text for c in row.cells) for t in doc.tables for row in t.rows])
        if text.strip():
            yield Document(text, name)
    elif suffix in ('.txt', '.md', '.html', '.htm'):
        raw = handle.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError('Текстовый файл больше 100 MiB')
        text = raw.decode('utf-8-sig', errors='replace')
        if suffix in ('.html', '.htm'):
            text = clean_html(text)
        if text.strip():
            yield Document(text, name)
    else:
        raise ValueError(f'Неизвестный формат {suffix}. Поддержаны CSV, JSON/JSONL, TXT, MD, HTML, PDF, DOCX, ZIP, BZ2, GZ.')


def load_file(path):
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix in ('.tar', '.tgz') or path.name.lower().endswith(('.tar.gz','.tar.bz2')) or _is_compressed_tar(path):
        yield from load_tar(path)
    elif suffix == '.zip':
        # Архив не распаковываем на диск, пути ../ не могут перезаписать файлы.
        with zipfile.ZipFile(path) as archive:
            for entry in archive.infolist():
                if entry.is_dir() or entry.filename.startswith('__MACOSX/'):
                    continue
                if entry.file_size > 1024**3:
                    raise ValueError(f'{entry.filename}: больше 1 GiB, распакуйте и загрузите отдельно')
                ext = Path(entry.filename).suffix.lower()
                if ext not in ('.csv', '.tsv', '.json', '.jsonl', '.ndjson', '.txt', '.md', '.html', '.htm', '.pdf', '.docx'):
                    continue
                with archive.open(entry) as f:
                    # Нужен seek для PDF/DOCX и csv.
                    yield from _read(f, entry.filename)
    else:
        opener = bz2.open if suffix == '.bz2' else gzip.open if suffix == '.gz' else open
        name = path.stem if suffix in ('.bz2', '.gz') else path.name
        with opener(path, 'rb') as handle:
            yield from _read(handle, name)


def validate_public_url(url):
    parsed = urlparse(url)
    if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError('Нужен публичный http(s) URL без логина и пароля')
    if parsed.port not in (None, 80, 443):
        raise ValueError('Разрешены порты 80/443')
    for item in socket.getaddrinfo(parsed.hostname, parsed.port or 443):
        if not ipaddress.ip_address(item[4][0]).is_global:
            raise ValueError('Локальные и служебные адреса запрещены')
    return url


def public_get(url, stream=False):
    # Проверяем каждое перенаправление, а не только исходный адрес.
    for _ in range(6):
        validate_public_url(url)
        response = requests.get(url, timeout=(15, 60), stream=stream, allow_redirects=False)
        if response.is_redirect:
            from urllib.parse import urljoin
            url = urljoin(url, response.headers['Location'])
            response.close()
            continue
        response.raise_for_status()
        return response
    raise ValueError('Слишком много перенаправлений')


def load_url(url):
    with public_get(url, stream=True) as response:
        data = bytearray()
        for block in response.iter_content(65536):
            data.extend(block)
            if len(data) > 5 * 1024 * 1024:
                raise ValueError('Веб-страница больше 5 MiB')
        soup = BeautifulSoup(bytes(data), 'html.parser')
        title = soup.title.get_text() if soup.title else url
        body = soup.select_one('article') or soup.select_one('main') or soup
        return Document(clean_html(str(body)), title, url)


def download_dataset(source, directory, url):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    if 'drive.google.com' == urlparse(url).hostname:
        import gdown
        # gdown распознает Content-Disposition и Google Drive confirmation.
        target = directory / f'{source}.download'
        match = re.search(r'/d/([A-Za-z0-9_-]+)', url)
        if not match:
            raise ValueError('Не удалось определить id файла Google Drive')
        result = gdown.download(id=match.group(1), output=str(target), quiet=False)
        if not result:
            raise RuntimeError('Google Drive не отдал файл. Скачайте вручную и загрузите через интерфейс.')
        with target.open('rb') as f:
            head = f.read(512)
        if b'<html' in head.lower() or b'<!doctype' in head.lower():
            raise ValueError('Вместо датасета получена HTML-страница Google Drive')
        ext = detect_format(target)
        destination = directory / f'{source}{ext}'
        target.replace(destination)
        return destination
    target = directory / f'{source}.download'
    partial = target.with_suffix(target.suffix + '.part')
    try:
        with public_get(url, stream=True) as response, partial.open('wb') as f:
            size = 0
            for block in response.iter_content(1024 * 1024):
                size += len(block)
                if size > 4 * 1024**3:
                    raise ValueError('Загрузка превысила 4 GiB')
                f.write(block)
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)
    destination = directory / f'{source}{detect_format(target)}'
    target.replace(destination)
    return destination


def chunks(document, size=1200, overlap=200, strategy='fixed'):
    if size <= overlap or overlap < 0:
        raise ValueError('Нужно 0 <= overlap < size')
    text = ' '.join(document.text.split())
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if strategy == 'sentence' and end < len(text):
            candidates = list(re.finditer(r'[.!?]\s+|\s+', text[start:end]))
            boundaries = [start+m.end() for m in candidates if m.end() >= size//2]
            if boundaries:
                end = boundaries[-1]
        piece = text[start:end]
        if piece.strip():
            yield piece
        if end == len(text):
            break
        start = max(start+1, end-overlap)


def detect_format(path):
    """Сигнатуры, включая DOCX внутри ZIP и JSONL внутри GZ/BZ2."""
    path = Path(path)
    with path.open('rb') as f:
        head = f.read(512)
    if b'<html' in head.lower() or b'<!doctype' in head.lower():
        raise ValueError('Вместо корпуса загружена HTML-страница. Скачайте исходный файл вручную.')
    if head.startswith(b'PK'):
        with zipfile.ZipFile(path) as z:
            return '.docx' if 'word/document.xml' in z.namelist() else '.zip'
    if head.startswith(b'%PDF'):
        return '.pdf'
    compression = '.gz' if head.startswith(b'\x1f\x8b') else '.bz2' if head.startswith(b'BZh') else ''
    opener = gzip.open if compression == '.gz' else bz2.open if compression else open
    with opener(path, 'rb') as f:
        sample = f.read(65536)
    if _tar_header(sample):
        return '.tar' + compression
    sample = sample.decode('utf-8-sig', errors='replace').lstrip()
    if sample.startswith('['):
        return '.json' + compression
    if sample.startswith('{'):
        first = sample.splitlines()[0]
        try:
            json.loads(first)
            return '.jsonl' + compression
        except json.JSONDecodeError:
            return '.json' + compression
    return '.csv' + compression


def _tar_header(data):
    return len(data)>=262 and data[257:262]==b'ustar'


def _is_compressed_tar(path):
    suffix=Path(path).suffix.lower()
    opener=gzip.open if suffix in ('.gz','.tgz') else bz2.open if suffix=='.bz2' else None
    if opener is None:
        return False
    with opener(path,'rb') as handle:
        return _tar_header(handle.read(512))


def load_tar(path):
    """Потоковый TAR без извлечения путей; arXiv JSON meta + TXT — одна статья."""
    metadata={}
    seen=set()
    allowed={'.csv','.tsv','.json','.jsonl','.ndjson','.txt','.md','.html','.htm','.pdf','.docx'}
    with tarfile.open(path,mode='r|*') as archive:
        for member in archive:
            if not member.isfile() or member.name.startswith('__MACOSX/'):
                continue
            name=Path(member.name)
            if name.suffix.lower() not in allowed:
                continue
            if member.size>100*1024**2:
                raise ValueError('Файл внутри TAR больше 100 MiB: распакуйте и импортируйте отдельно')
            file=archive.extractfile(member)
            if file is None:
                continue
            with file:
                data=file.read()
            if name.suffix.lower()=='.json':
                try:
                    raw=json.loads(data.decode('utf-8-sig'))
                except (ValueError,UnicodeError):
                    raise ValueError('Невалидный JSON внутри TAR: '+name.name) from None
                if isinstance(raw,dict) and isinstance(raw.get('meta'),dict):
                    metadata[name.stem]=raw['meta']
                    continue
            for document in _read(io.BytesIO(data),name.name):
                info=metadata.get(name.stem,{})
                title=str(info.get('title') or info.get('name') or document.title)
                url=str(info.get('url') or info.get('link') or document.url)
                seen.add(name.stem)
                yield Document(document.text,title,url)
    # Метаданные без TXT допускаются только при наличии настоящего текстового поля.
    for stem,row in metadata.items():
        if stem not in seen:
            document=from_record(row)
            if document:
                yield document
