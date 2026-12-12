"""Вкладка search."""
import json
import re
import streamlit as st
from rag.config import SOURCES
from rag.economy import summary
from rag.service import run_question
from ui.context import LABELS, NODES, STATUSES

SECURITY_MESSAGES = {
    'question': 'Обнаружена промпт-инъекция в вопросе. Запрос заблокирован до обращения к модели.',
    'local': 'Обнаружена промпт-инъекция в базе знаний. Подозрительные фрагменты исключены.',
    'web': 'Обнаружена промпт-инъекция в веб-выдаче. Подозрительные фрагменты исключены.',
    'output': 'Проверка безопасности заблокировала ответ модели.',
}


def render(ctx):
    settings, store, llm = ctx.settings, ctx.store, ctx.llm
    ledger, active_llm = ctx.ledger, ctx.active_llm
    offline = ctx.offline
    st.subheader('Лабораторная 7 — защита от токсичности')
    with st.form('question_form'):
        question = st.text_area('Ваш вопрос', height=120, max_chars=4000,
            placeholder='Как устроен LangGraph? Чем он отличается от обычной цепочки?')
        override = st.selectbox('Где искать', ['auto','all',*SOURCES], format_func=lambda x: LABELS[x])
        submitted = st.form_submit_button('Найти ответ', type='primary', disabled=not(llm.enabled or offline))
    if not llm.enabled and not offline:
        st.info('Сначала настройте бесплатный API по инструкции во вкладке «Запуск».')
    if submitted:
        st.session_state.pop('last_result', None)
        with st.status('Выполняем поиск и проверку…', expanded=True) as status:
            def show_step(item):
                st.write(f"**{NODES.get(item['node'],item['node'])}** · {item.get('message','')}")
                with st.expander('Подробности шага'):
                    st.json(item)
            result = run_question(store, settings, active_llm, question, override, on_event=show_step)
            status.update(label='Запрос прерван' if result['error'] else 'Выполнение завершено',
                          state='error' if result['error'] else 'complete', expanded=False)
        st.session_state.last_result = result
    if 'last_result' in st.session_state:
        result = st.session_state.last_result
        state = result['state']

        for item in result.get("trace", []):
            moderation = item.get("moderation", {})
            action = moderation.get("action")

            if action == "block":
                st.warning(
                    "Запрос запрещён правилами безопасности: "
                    "обнаружена просьба о помощи в причинении вреда."
                )
            elif action == "support":
                st.info(
                    "Включён поддерживающий ответ. "
                    "Инструкции по самоповреждению не предоставляются."
                )
        notices = state.get('toxicity_notices', [])
        if notices:
            st.warning('Обнаружены токсичные или нецензурные выражения. Они замаскированы звёздочками.')
            with st.expander('Уведомления о модерации'):
                st.json(notices)
        for origin in dict.fromkeys(alert['origin'] for alert in state.get('security_alerts', [])):
            st.warning(SECURITY_MESSAGES[origin])
        if state.get('dlp_counts'):
            st.info('DLP: чувствительные данные замаскированы перед API или показом результата.')
            with st.expander('Типы обнаруженных данных'):
                st.json(state['dlp_counts'])
        if result['error']:
            st.error(result['error'])
        else:
            st.subheader('Ответ')
            if state['status'] == 'security_blocked':
                st.info(state['answer'])
            elif state['status'] in ('unverified_llm','rejected','no_evidence','demo_extracts'):
                st.warning(STATUSES[state['status']])
            else:
                st.caption(STATUSES.get(state['status'], state['status']))
            if state['status'] != 'security_blocked':
                st.markdown(re.sub(r'\*', r'\\*', state['answer']))
            if state.get('corrected_query') and state['corrected_query'] != state.get('question'):
                st.caption('Исправленный запрос: ' + state.get('corrected_query',''))
            if len(state.get('parts',[])) > 1:
                with st.expander('Составные части вопроса'):
                    for i,part in enumerate(state['parts'],1):
                        st.write(f"{i}. {part['query']} — {LABELS[part['source']]}")
            if state.get('context'):
                st.markdown('#### Источники')
                for doc in state['context']:
                    with st.expander(f"[{doc['id']}] {doc['title']}"):
                        if doc.get('url','').startswith(('http://','https://')):
                            st.link_button('Открыть источник',doc['url'])
                        st.text(doc['text'])
        totals = summary(result['costs'])
        a,b,c = st.columns(3)
        a.metric('Входные токены', totals['input_tokens'])
        b.metric('Выходные токены', totals['output_tokens'])
        c.metric('Вызовы API', totals['calls'])
        st.caption('Детализация по этапам и история находятся во вкладке «Затраты».')
        st.download_button('Скачать ответ, трассу и затраты', json.dumps(result,ensure_ascii=False,indent=2),
                           file_name='rag_result.json', mime='application/json')
