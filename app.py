"""Точка входа веб-приложения: python -m streamlit run app.py."""
import streamlit as st
from ui.layout import configure_page, build_context, render_heading
from ui.sidebar import render as render_sidebar
from ui.search import render as render_search
from ui.documents import render as render_documents
from ui.costs import render as render_costs
from ui.about import render as render_about


def main():
    configure_page()
    context=build_context()
    render_sidebar(context)
    render_heading()
    tabs=st.tabs(['Поиск','База знаний','Расходы','О проекте'])
    # Сначала импорт: после него st.rerun обновляет счётчики и поисковую вкладку.
    with tabs[1]: render_documents(context)
    with tabs[0]: render_search(context)
    with tabs[2]: render_costs(context)
    with tabs[3]: render_about(context)

if __name__=='__main__':
    main()
