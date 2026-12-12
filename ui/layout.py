"""Оформление страницы и создание зависимостей приложения."""
from base64 import b64decode, b64encode
from io import BytesIO
import streamlit as st
from rag import config
from rag.config import ROOT
from rag.economy import Ledger
from rag.errors import explain
from rag.llm import LLM
from rag.store import Store
from ui.context import AppContext


def configure_page():
    st.set_page_config(page_title='RAG Studio — пространство знаний',layout='wide',page_icon=BytesIO(b64decode(
        'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=')))
    css=(ROOT/'configs/theme.css').read_text(encoding='utf-8')
    st.markdown('<style>'+css+'</style>',unsafe_allow_html=True)
    background = b64encode(
        (ROOT / "assets" / "background.jpg").read_bytes()
    ).decode("ascii")

    st.markdown(
        f"""<style>
    .stApp {{
        background-image:
            linear-gradient(
                rgba(247, 247, 243, 0.65),
                rgba(247, 247, 243, 0.65)
            ),
            url("data:image/jpeg;base64,{background}");
        background-size: cover;
        background-position: center;
        background-repeat: no-repeat;
        background-attachment: fixed;
    }}
    </style>""",
        unsafe_allow_html=True,
    )


def build_context():
    try:
        settings=config.Settings()
        store=Store(settings)
        llm=LLM()
        return AppContext(settings,store,llm,Ledger(settings.data_dir),llm)
    except Exception as exc:
        st.error(explain(exc))
        st.info('Проверьте .env. Инструкция: docs/TUTORIAL.md. Перезапустите сервер после исправления.')
        st.stop()


def render_heading():
    # Строки без отступов внутри HTML: Markdown не превратит их в блок кода.
    st.markdown(
        '<div class="studio-topbar">'
        '<div class="studio-brand"><span class="studio-logo">r.</span>'
        '<span>RAG Studio</span></div>'
        '<span class="studio-topnote">ВАШЕ ПРОСТРАНСТВО ЗНАНИЙ</span>'
        '</div>', unsafe_allow_html=True,
    )
