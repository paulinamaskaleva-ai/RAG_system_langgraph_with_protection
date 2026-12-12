"""Вкладка costs."""
import json
import pandas as pd
import streamlit as st
from rag.economy import summary
from rag.dlp import DLP
from rag.toxicity import ToxicityGuard
from ui.context import NODES


def render(ctx):
    settings, store, llm = ctx.settings, ctx.store, ctx.llm
    ledger, active_llm = ctx.ledger, ctx.active_llm
    st.subheader('Cost Dashboard')
    st.caption('Токены — из usage API. Время — измерено локально. Денежные суммы — расчёт по настроенным тарифам, не банковская выписка.')
    try:
        # Старые записи на диске не меняем, но обезличиваем перед просмотром и экспортом.
        history = ToxicityGuard().tree(DLP().tree(ledger.history()), 'history')
    except Exception:
        st.error('DLP недоступен. История скрыта до установки requirements-lab6.txt.')
        return
    if not history:
        st.info('Задайте вопрос или проверьте подключение — здесь появятся измерения.')
    else:
        total = summary([row for run in history for row in run['rows']])
        a,b,c,d = st.columns(4)
        a.metric('Запусков', len(history))
        b.metric('Токенов', total['input_tokens']+total['output_tokens'])
        c.metric('По выбранным тарифам', f"${total['known_plan_usd']:.6f}")
        d.metric('Оценка без бесплатной квоты', f"${total['known_reference_usd']:.6f}")
        if total['unknown_cost'] or total['unknown_usage']:
            st.warning(f"Неполные данные: {total['unknown_cost']} вызовов без цены, {total['unknown_usage']} без usage. Известные суммы — частичные, неизвестное не считается нулём.")
        st.caption('API_PLAN=free означает вашу заявленную бесплатную квоту, приложение не проверяет тариф аккаунта. В оценке платной стоимости нет скидок за кэш. Reasoning tokens входят в output, повторно не суммируются. Локальные этапы имеют $0 API-расходов, стоимость компьютера не учитывается.')
        selected = st.selectbox('Запрос для детализации', range(len(history)),
            format_func=lambda i: history[i]['created'][:19].replace('T',' ')+' UTC · '+history[i]['question'][:70])
        run = history[selected]
        current = summary(run['rows'])
        a,b,c,d = st.columns(4)
        a.metric('Этот запрос: API-вызовы', current['calls'])
        b.metric('Этот запрос: время', f"{run['duration']:.2f} с")
        c.metric('Этот запрос: USD', 'неполные данные' if current['unknown_cost'] else f"${current['known_plan_usd']:.6f}")
        d.metric('Этот запрос: без квоты', 'неполные данные' if any(r.get('reference_usd') is None for r in run['rows'] if r['kind']=='api') else f"${current['known_reference_usd']:.6f}")
        nodes = [r for r in run['rows'] if r['kind']=='node']
        apis = [r for r in run['rows'] if r['kind']=='api']
        stages=[]
        for stage in dict.fromkeys([r['stage'] for r in run['rows']]):
            ns=[r for r in nodes if r['stage']==stage]
            cs=[r for r in apis if r['stage']==stage]
            sums=summary(cs)
            stages.append({'Этап':NODES.get(stage,stage),'Выполнений':len(ns),
                'Время, с':round(sum(r['seconds'] for r in ns) if ns else sum(r['seconds'] for r in cs),3), 'API-вызовы':len(cs),
                'Вход':sums['input_tokens'],'Выход':sums['output_tokens'],
                'USD по тарифу':None if sums['unknown_cost'] else sums['known_plan_usd'],
                'USD без квоты':None if any(r.get('reference_usd') is None for r in cs) else sums['known_reference_usd']})
        st.dataframe(stages,hide_index=True,use_container_width=True)
        if stages:
            st.bar_chart(pd.DataFrame(stages).set_index('Этап')[['Вход','Выход']])
        with st.expander('Все API-вызовы, включая повторы и ошибки'):
            st.dataframe(apis,hide_index=True,use_container_width=True) if apis else st.write('API-вызовов не было.')
        series=[]
        for item in reversed(history):
            sums=summary(item['rows'])
            series.append({'Время UTC':item['created'][:19], 'Запрос':item['question'], 'Статус':item['status'],
                           'Вход':sums['input_tokens'],'Выход':sums['output_tokens'],
                           'USD':None if sums['unknown_cost'] else sums['known_plan_usd'], 'Секунды':round(item['duration'],2)})
        st.markdown('#### Серия запросов')
        st.dataframe(series,hide_index=True,use_container_width=True)
        st.download_button('Скачать историю CSV',pd.DataFrame(series).to_csv(index=False).encode('utf-8-sig'),
                           'cost_history.csv','text/csv')
        st.download_button('Скачать полные измерения JSON',json.dumps(history,ensure_ascii=False,indent=2),'cost_history.json','application/json')
