"""Настройки рабочего пространства."""
import streamlit as st
from rag.config import DATASET_PROFILES
from rag.economy import Meter
from rag.errors import explain


def render(ctx):
    llm, ledger = ctx.llm, ctx.ledger
    with st.sidebar:
        st.markdown('<div class="sidebar-brand"><span class="studio-logo">r.</span><div><strong>RAG Studio</strong><small>Рабочее пространство</small></div></div>', unsafe_allow_html=True)
        st.caption('КОЛЛЕКЦИИ')
        counts = ctx.store.count()
        for key, label in (('habr', 'Хабр'), ('science', 'Научные статьи'), ('news', 'Новости')):
            total = f"{counts[key]['articles']:,}".replace(',', ' ')
            st.markdown(f'<div class="collection-row"><span>{label}</span><span class="collection-count">{total}</span></div>', unsafe_allow_html=True)
        st.divider()
        st.caption('ПОДКЛЮЧЕНИЕ')
        if llm.enabled:
            st.markdown('<div class="connection-state"><span class="state-dot"></span>Ключ добавлен</div>', unsafe_allow_html=True)
            st.caption('Доступ к API проверяется кнопкой ниже.')
        else:
            st.warning('Укажи API-ключ в .env и перезапусти приложение.')
        if st.button('Проверить подключение', disabled=not llm.enabled, use_container_width=True):
            meter = Meter(ledger, '[Проверка подключения]')
            with meter.activate(), st.spinner('Проверяем подключение…'):
                try:
                    llm.check()
                    meter.finish('connection_ok')
                    st.success('API отвечает.')
                except Exception as exc:
                    meter.finish('error')
                    st.error(explain(exc))
        with st.expander('Настройки пространства', expanded=False):
            keys = list(DATASET_PROFILES)
            ctx.profile = st.selectbox('Набор корпусов', keys, index=keys.index('lab4_light'), format_func=lambda key: DATASET_PROFILES[key]['label'])
            st.caption('Провайдер')
            st.write(llm.provider.upper())
            st.caption('Основная модель')
            st.write(llm.model)
            st.caption('Лёгкая модель')
            st.write(llm.light_model)
            st.caption(f'Тариф в расчётах: {llm.plan}')
            offline = st.toggle('Локальная проверка без API', value=False, help='Проверяет индекс и интерфейс без генерации и оценки ответа моделью.')
        ctx.offline = offline
        if offline:
            class Local:
                enabled = False
            ctx.active_llm = Local()
        else:
            ctx.active_llm = llm
        st.divider()
        st.caption('Документы и вопросы передаются выбранному API. Ключ хранится на твоём компьютере.')
