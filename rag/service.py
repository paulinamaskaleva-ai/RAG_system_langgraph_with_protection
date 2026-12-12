"""Одинаковый запуск из интерфейса и контрольного набора. Ошибки тоже попадают в журнал."""
from rag.economy import Ledger, Meter
from rag.dlp import DLP
from rag.toxicity import ToxicityGuard
from rag.errors import explain
from rag.graph import build_graph, initial_state


def run_question(store, settings, llm, question, override='auto', on_event=None, web_fn=None):
    toxicity = ToxicityGuard()
    question = toxicity.tree(question, 'input')
    try:
        dlp = DLP()
        safe_question = dlp.tree(question)
    except Exception:
        return {'run_id': None, 'state': {'status': 'error', 'answer': ''}, 'trace': [],
                'costs': [], 'error': 'DLP недоступен. Установите requirements-lab6.txt. Запрос не отправлен.'}
    meter = Meter(Ledger(settings.data_dir), safe_question)
    state, trace, error = {}, [], None
    with meter.activate():
        try:
            state = initial_state(question, override)
            kwargs = {'web_fn': web_fn} if web_fn else {}
            graph = build_graph(store, settings, llm, dlp=dlp, toxicity=toxicity, **kwargs)
            for update in graph.stream(state, stream_mode='updates', config={'recursion_limit': 80}):
                for node, delta in update.items():
                    state.update(delta)
                    item = delta.get('event', {'node': node})
                    if any(alert['origin'] == 'question' for alert in item.get('security', [])):
                        meter.question = '[Запрос заблокирован проверкой безопасности]'
                    trace.append(item)
                    if on_event:
                        on_event(item)
            meter.finish(state['status'])
        except Exception as exc:
            error = explain(exc)
            state['status'] = 'error'
            state['answer'] = ''
            meter.finish('error')
    public = dlp.tree({'run_id': meter.id, 'state': state, 'trace': trace,
                       'costs': meter.rows, 'error': error})
    public = toxicity.tree(public, 'export')
    public['state']['dlp_counts'] = dlp.summary()
    public['state']['toxicity_notices'] = list(toxicity.notices)
    return public
