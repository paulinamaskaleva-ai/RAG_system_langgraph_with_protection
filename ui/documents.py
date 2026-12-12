"""Вкладка documents."""
import tempfile
from pathlib import Path
import streamlit as st
from rag.config import ROOT, SOURCES, DATASET_PROFILES, get_datasets
from rag.economy import Meter
from rag.errors import explain
from rag.loaders import download_dataset, load_file, load_url
from ui.context import LABELS


def render(ctx):
    settings, store, llm = ctx.settings, ctx.store, ctx.llm
    ledger, active_llm = ctx.ledger, ctx.active_llm
    datasets = get_datasets(ctx.profile)
    st.subheader('База знаний')
    st.caption('Профиль источников: '+DATASET_PROFILES[ctx.profile]['label'])
    counts = store.count()
    for col, source_name in zip(st.columns(3), SOURCES):
        with col:
            n = counts[source_name]['articles']
            st.metric(LABELS[source_name], f'{n:,}'.replace(',', ' '))
            st.caption(f"Фрагменты: {counts[source_name]['chunks']}")
            st.progress(min(n/10000, 1.0))
            st.caption(f'До цели задания: {max(10000-n,0):,} текстов'.replace(',', ' '))
    st.caption('Счётчики учитывают уникальные статьи. Требование задания: минимум 10 000 в каждой коллекции.')
    left, right = st.columns([2,1])
    with left:
        source = st.selectbox('Куда добавить документы', SOURCES, format_func=lambda x: LABELS[x])
    with right:
        limit = st.number_input('Лимит статей за импорт', 1, 100000, 10000, 100)
    mode = st.radio('Источник загрузки', ['Файл', 'URL статьи', 'Датасет из задания', 'Тестовые документы'], horizontal=True)
    replace = st.checkbox('Заменить выбранную коллекцию', value=False,
                          help='По умолчанию документы добавляются с удалением дубликатов. Для удаления тестовых текстов выберите замену. Старый снимок остаётся на диске.')
    uploads, url = [], ''
    if mode == 'Файл':
        uploads = st.file_uploader('Перетащите документы или выберите файлы', accept_multiple_files=True,
                                  type=['csv','tsv','json','jsonl','ndjson','txt','md','pdf','docx','html','htm','zip','tar','tgz','bz2','gz'])
        st.caption('PDF должен содержать текст. Для сканов нужен OCR перед загрузкой. CSV/JSON должны иметь поле text, body, content, abstract или full_text.')
    elif mode == 'URL статьи':
        url = st.text_input('Ссылка на публичную статью', placeholder='https://habr.com/ru/articles/.../')
    elif mode == 'Датасет из задания':
        st.link_button('Открыть исходный датасет', datasets[source])
        st.info('Скачаем исходный корпус и прочитаем до указанного лимита статей. При ограничении доступа скачайте вручную и выберите «Файл».')
    else:
        st.info('Небольшие синтетические тексты для проверки запуска. Они не выполняют требование 10 000 статей.')
    ready = bool(uploads) if mode == 'Файл' else bool(url.strip()) if mode == 'URL статьи' else True
    if st.button('Загрузить и построить индекс', type='primary', disabled=not ready):
        meter = Meter(ledger, f'[Импорт {source}]')
        progress = st.empty()
        with meter.activate():
            try:
                with meter.node('index'), st.spinner('Читаем документы и строим индекс…'):
                    def index(docs):
                        return store.index(docs, source, int(limit),
                            lambda n: progress.info(f'Прочитано статей: {n}'), replace=replace)
                    if mode == 'Файл':
                        with tempfile.TemporaryDirectory() as tmp:
                            paths = []
                            for i, upload in enumerate(uploads):
                                path = Path(tmp) / f'{i}_{Path(upload.name).name}'
                                path.write_bytes(upload.getbuffer())
                                paths.append(path)
                            result = index(doc for path in paths for doc in load_file(path))
                    elif mode == 'URL статьи':
                        result = index([load_url(url)])
                    elif mode == 'Датасет из задания':
                        path = download_dataset(source, ROOT/'data/downloads', datasets[source])
                        result = index(load_file(path))
                    else:
                        result = index(load_file(ROOT/'data/demo'/f'{source}.jsonl'))
                meter.finish('imported')
                st.session_state.import_notice = f"Готово: в коллекции {result['unique_articles']} уникальных статей, {result['total_chunks']} фрагментов."
                st.rerun()
            except Exception as exc:
                meter.finish('error')
                progress.empty()
                st.error(explain(exc) + ' Предыдущий индекс сохранён.')
    if 'import_notice' in st.session_state:
        st.success(st.session_state.pop('import_notice'))
    with st.expander('Параметры индекса и чанкинга'):
        st.write(f'Режим: {settings.index_mode}; стратегия: {settings.chunk_strategy}; размер: {settings.chunk_size} символов; перекрытие: {settings.chunk_overlap}.')
        st.caption('Изменяются в .env. Для чистого сравнения стратегий заново импортируйте корпус с заменой коллекции.')
