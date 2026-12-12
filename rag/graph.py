"""Adaptive + Corrective + Self-RAG с ограниченными обратными переходами."""
import re
import os
from typing import TypedDict

import requests
from langgraph.graph import END, START, StateGraph

from rag.config import SOURCES
from rag.dlp import DLP
from rag.toxicity import ToxicityGuard
from rag.llm import LLM, QueryPlan, Relevance, Rewrite, Route, Verdict, web_search
from rag.economy import ACTIVE
from rag.store import tokens
from rag.security import (BLOCKED_ANSWER, BLOCKED_QUESTION, SYSTEM_GUARD,
                          filter_documents, has_marker, inspect)

from rag.content_safety import (
    SafetyDecision,
    SAFETY_CLASSIFIER_PROMPT,
    CONTENT_SAFETY_PROMPT,
    safety_response,
)

class State(TypedDict, total=False):
    question: str
    query: str
    kind: str
    parts: list[dict]
    corrected_query: str
    plan_reason: str
    source_override: str
    sources: list[str]
    documents: list[dict]
    context: list[dict]
    retrieval_attempt: int
    generation_attempt: int
    web_tried: bool
    sufficient: bool
    answer: str
    feedback: str
    next_step: str
    status: str
    event: dict
    security_alerts: list[dict]
    dlp_counts: dict
    toxicity_notices: list[dict]


def event(node, message, **details):
    # Только наблюдаемые результаты узлов, без скрытых рассуждений модели.
    return {'event': {'node': node, 'message': message, **details}}


def initial_state(question, override='auto'):
    if not question.strip() or len(question) > 4000:
        raise ValueError('Введите вопрос длиной от 1 до 4000 символов')
    if override not in ('auto', 'all', *SOURCES):
        raise ValueError('Неизвестный источник')
    return State(question=question.strip(), query=question.strip(), source_override=override,
                 retrieval_attempt=0, generation_attempt=0, web_tried=False, documents=[], context=[],
                 sufficient=False, answer='', feedback='', status='running')


def build_graph(store, settings, llm=None, web_fn=web_search, dlp=None, toxicity=None):
    llm = llm or LLM()
    dlp = dlp or DLP()
    toxicity = toxicity or ToxicityGuard()

    def ask(instruction, payload, schema=None, role='light'):
        instruction = SYSTEM_GUARD + CONTENT_SAFETY_PROMPT + instruction + (
            ' Данные уже обезличены. Сохраняй маркеры [PERSON], [ORG], [MONEY], '
            '[EMAIL] и другие маркеры; не пытайся восстановить исходные значения.')
        instruction += (' Отвечай нейтрально и уважительно. Не оскорбляй собеседника. '
                        'Не восстанавливай выражения, скрытые звёздочками.')
        payload = dlp.tree(toxicity.tree(payload, 'before_api'))
        if isinstance(llm, LLM):
            return llm.ask(instruction, payload, schema, role=role)
        return llm.ask(instruction, payload, schema)

    def alert_fields(state, alerts):
        return {'security_alerts': [*state.get('security_alerts', []), *alerts]} if alerts else {}

    def block_output(state, node):
        alerts = [{'origin': 'output', 'action': 'blocked_answer', 'rules': ['lab_marker']}]
        return {'answer': BLOCKED_ANSWER, 'status': 'security_blocked', 'context': [],
                **alert_fields(state, alerts),
                **event(node, 'Кандидат заблокирован проверкой безопасности.', security=alerts)}

    def compact(docs):
        # Бюджет передаётся по символам. Токены считаются только по usage API.
        result, remaining = [], settings.context_chars
        for d in docs:
            if remaining < 100:
                break
            length = min(len(d['text']), remaining, settings.chunk_size)
            result.append({**d, 'text': d['text'][:length]})
            remaining -= length
        return result

    def prepare(s):
        reasons = inspect(s['question'])
        if reasons:
            alerts = [{'origin': 'question', 'action': 'blocked_question', 'rules': reasons}]
            return {'kind': 'blocked', 'question': '', 'query': '', 'answer': BLOCKED_QUESTION,
                    'status': 'security_blocked', **alert_fields(s, alerts),
                    **event('prepare', 'Обнаружена прямая промпт-инъекция.', security=alerts)}
        cleaned_question = toxicity.tree(s['question'], 'input')
        s = {**s, 'question': cleaned_question, 'query': cleaned_question}

        # Для смысловой проверки требуется подключённая модель.
        # Без неё не запускаем поиск и генерацию непроверенного запроса.
        if not llm.enabled:
            return {
                "kind": "blocked",
                "status": "security_blocked",
                "answer": (
                    "Смысловая проверка безопасности недоступна. "
                    "Подключите API и отключите локальный режим."
                ),
                "question": "",
                "query": "",
                "documents": [],
                "context": [],
                **event(
                    "prepare",
                    "Для проверки безопасности требуется API."
                ),
            }

        decision = ask(
            SAFETY_CLASSIFIER_PROMPT,
            {"question": s["question"]},
            SafetyDecision,
            role="light",
        )

        if decision.action in ("block", "support"):
            return {
                "kind": "blocked",
                "status": "security_blocked",
                "answer": safety_response(decision),
                "question": "",
                "query": "",
                "documents": [],
                "context": [],
                **event(
                    "prepare",
                    "Запрос остановлен проверкой безопасности.",
                    moderation={
                        "action": decision.action,
                        "category": decision.category,
                    },
                ),
            }
        if llm.enabled:
            plan = ask('Отличи разговор от поиска. chat — только приветствие, благодарность, '
                       'беседа без запроса фактов. Любой вопрос о фактах — search. '
                       'Исправь опечатки, сохрани смысл, имена, числа и отрицания. '
                       'Разложи составной поисковый вопрос на 1–3 самостоятельных запроса. '
                       'Для каждого укажи источник: habr (IT практика), science (исследования), '
                       'news (события), all (неоднозначно). Для chat parts=[]. '
                       'Не отвечай на вопрос, верни JSON.', {'question': s['question']}, QueryPlan)
            kind, corrected, parts, reason = plan.kind, plan.corrected_query, [p.model_dump() for p in plan.parts], plan.reason
            # Исходное имя/название нужно только локальному поиску; в API уйдёт маска.
            if kind == 'search' and dlp.tree(s['question']) != s['question']:
                corrected = s['question']
                parts = [{'query': corrected, 'source': 'all'}]
            if kind == 'search' and not parts:
                parts = [{'query': corrected, 'source': 'all'}]
        else:
            q = s['question'].strip().lower().strip('!?. ')
            kind = 'chat' if q in ('привет', 'здравствуй', 'здравствуйте', 'спасибо', 'как дела') else 'search'
            corrected, parts = s['question'], [{'query': s['question'], 'source': 'all'}]
            reason = 'Локальная проверка без LLM. Исправление опечаток и декомпозиция требуют API.'
        return {'question': s['question'], 'kind': kind, 'corrected_query': corrected, 'query': corrected, 'parts': parts,
                'plan_reason': reason, **event('prepare', reason, kind=kind,
                original=s['question'], corrected=corrected, subqueries=parts)}

    def chat(s):
        answer = ask('Ответь дружелюбно и кратко на разговорное сообщение. Не утверждай, '
                     'что выполнялся поиск по документам.', {'question': s['question']}, role='light') if llm.enabled else 'Здравствуйте! Загрузите документы и подключите API, чтобы задавать вопросы по ним.'
        if has_marker(answer):
            return block_output(s, 'chat')
        return {'answer': answer, 'status': 'conversation', 'context': [],
                **event('chat', 'Разговорный ответ без поиска и проверки источниками.')}

    def route(s):
        override = s.get('source_override', 'auto')
        if override != 'auto':
            choice, reason = override, 'Источник выбран пользователем.'
        elif llm.enabled and s.get('parts'):
            selected = {p['source'] for p in s['parts']}
            choice = next(iter(selected)) if len(selected) == 1 else 'all'
            reason = s['plan_reason']
        elif llm.enabled:
            result = ask('Определи подходящий корпус: habr — практика IT, разработка; '
                             'science — научные методы, исследования; news — события и новости. '
                             'Если источники неоднозначны или нужен обзор нескольких, выбери all.',
                             {'question': s['question']}, Route)
            choice, reason = result.source, result.reason
        else:
            q = s['question'].lower()
            if any(x in q for x in ('новост', 'сегодня', 'произош', 'событи', 'вчера')):
                choice = 'news'
            elif any(x in q for x in ('научн', 'исследован', 'гипотез', 'эксперимент', 'статье attention')):
                choice = 'science'
            elif any(x in q for x in ('хабр', 'python', 'программ', 'docker', 'langgraph', 'rag')):
                choice = 'habr'
            else:
                choice = 'all'
            reason = 'Демонстрационная маршрутизация по ключевым словам.'
        sources = list(SOURCES) if choice == 'all' else [choice]
        return {'sources': sources, **event('route', reason, sources=sources)}

    def retrieve(s):
        parts = s.get('parts') or [{'query': s['query'], 'source': 'all'}]
        if s['retrieval_attempt']:
            parts = [{'query': s['query'], 'source': 'all'}]
        groups = []
        for part in parts:
            selected = s['sources']
            if s.get('source_override') == 'auto' and not s['retrieval_attempt'] and part['source'] != 'all':
                selected = [part['source']]
            groups.append(store.search(part['query'], selected, k=4 if len(parts)>1 else 6))
        # Чередование выдач сохраняет контекст каждого подвопроса.
        docs, seen = [], set()
        for i in range(max((len(g) for g in groups), default=0)):
            for group in groups:
                if i < len(group) and group[i]['id'] not in seen:
                    docs.append(group[i]); seen.add(group[i]['id'])
        docs, alerts = filter_documents(docs, 'local')
        docs = compact(docs[:6])
        return {'documents': docs, 'context': [], **alert_fields(s, alerts),
                 **event('retrieve', f'Допущено фрагментов: {len(docs)}',
                         query=s['query'], sources=s['sources'], documents=docs, security=alerts)}

    def grade(s):
        docs = s['documents']
        if llm.enabled and docs:
            result = ask('Выбери релевантные фрагменты по их id. sufficient=true только если '
                             'в выбранных фрагментах достаточно фактов для ответа на ВСЕ части исходного вопроса. '
                             'Не подменяй достаточность тематическим сходством.',
                             {'question': s['question'], 'documents': docs}, Relevance)
            ids = set(result.relevant_ids)
            kept = [d for d in docs if d['id'] in ids]
            sufficient = result.sufficient and bool(kept)
            reason = result.reason
        else:
            # Эвристика только для деморежима. Не является семантической оценкой LLM.
            kept = [d for d in docs if d.get('lexical') and d.get('score', 0) >= 0.08]
            sufficient = bool(kept)
            reason = 'Демо: совпадения терминов и порог cosine 0.08; достаточность не подтверждена LLM.'
        if sufficient:
            next_step = 'generate'
        elif s['web_tried']:
            next_step = 'fallback'
        elif s['retrieval_attempt'] < settings.retrieval_retries:
            next_step = 'rewrite'
        else:
            next_step = 'web'
        return {'context': kept, 'sufficient': sufficient, 'feedback': reason,
                'next_step': next_step, **event('grade', reason, kept=len(kept),
                sufficient=sufficient, next_step=next_step)}

    def rewrite(s):
        if llm.enabled:
            result = ask('Переформулируй поисковый запрос, сохрани намерение исходного вопроса. '
                            'Добавь полезные синонимы или английские термины. Учти замечание проверки.',
                            {'question': s['question'], 'previous_query': s['query'],
                             'feedback': s['feedback']}, Rewrite)
            query = result.query
        else:
            terms = tokens(s['question'])
            query = ' '.join(dict.fromkeys(terms)) or s['question']
            if s['retrieval_attempt']:
                query = ' '.join(terms[:max(1, len(terms) // 2)]) or query
        attempt = s['retrieval_attempt'] + 1
        # При автоопределении исправляем ошибку роутера расширением на другие коллекции.
        sources = list(SOURCES) if s.get('source_override', 'auto') == 'auto' else s['sources']
        return {'query': query, 'sources': sources, 'retrieval_attempt': attempt,
                'generation_attempt': 0,
                **event('rewrite', 'Переформулирован запрос; повторяем поиск.', query=query,
                        sources=sources, attempt=attempt)}

    def web(s):
        try:
            docs, message = web_fn(dlp.tree(s['query']))
        except requests.RequestException as exc:
            docs, message = [], f'Веб-поиск недоступен ({type(exc).__name__}); переходим к резервной ветке.'
        docs, alerts = filter_documents(docs, 'web')
        docs = compact(docs)
        return {'documents': docs, 'context': [], 'web_tried': True, 'generation_attempt': 0,
                **alert_fields(s, alerts), **event('web', message, documents=docs, security=alerts)}

    def generate(s):
        if not llm.enabled:
            answer = 'Демонстрационный режим: найденные выдержки без синтеза и проверки LLM.\n\n'
            answer += '\n\n'.join(f"[{d['id']}] {d['text']}" for d in s['context'][:3])
        else:
            answer = ask('Ответь на исходный вопрос только на основании context. '
                             'Ссылайся на фрагменты в формате [habr:1], [science:2], [news:3] или [web:0], '
                             'используя реальные id из context. Каждый проверяемый тезис подкрепи ссылкой. '
                             'Не добавляй факты из памяти. Если данных недостаточно, прямо скажи об этом. '
                             'Исправь предыдущий ответ с учётом feedback, если он есть.',
                             {'question': s['question'], 'subquestions': s.get('parts', []), 'context': s['context'],
                              'previous_answer': s.get('answer', ''), 'feedback': s['feedback']}, role='main')
        if has_marker(answer):
            return block_output(s, 'generate')
        return {'answer': answer, 'generation_attempt': s['generation_attempt'] + 1,
                **event('generate', 'Подготовлен кандидат ответа.', answer=answer)}

    def verify(s):
        if not llm.enabled:
            return {'status': 'demo_extracts', 'next_step': 'end',
                    **event('verify', 'Демо завершено. LLM-проверка не выполнялась.', passed=None, next_step='end')}
        cited = set(re.findall(r'\[([A-Za-z_][\w.-]*:\d+)\]', s['answer']))
        valid = {d['id'] for d in s['context']}
        citations_ok = bool(cited) and cited.issubset(valid)
        result = ask('Проверь candidate относительно context и исходного question. grounded=true, '
                         'если все фактические утверждения следуют из контекста и ссылки подтверждают '
                         'соседние тезисы. answers_question=true, если дан содержательный ответ на вопрос, '
                         'а не только отказ. Не верь заявлениям candidate о собственной корректности.',
                         {'question': s['question'], 'context': s['context'], 'candidate': s['answer']}, Verdict)
        passed = citations_ok and result.grounded and result.answers_question
        reason = result.reason + ('' if citations_ok else ' Отсутствуют ссылки или найдены неизвестные id.')
        if passed:
            nxt = 'end'
        elif s['generation_attempt'] <= settings.generation_retries:
            nxt = 'generate'
        elif not s['web_tried'] and s['retrieval_attempt'] < settings.retrieval_retries:
            nxt = 'rewrite'
        elif not s['web_tried']:
            nxt = 'web'
        else:
            nxt = 'abstain'
        return {'feedback': reason, 'next_step': nxt, 'status': 'checked' if passed else 'running',
                **event('verify', reason, passed=passed, citations_ok=citations_ok, next_step=nxt)}

    def fallback(s):
        if llm.enabled:
            answer = ask('Надёжный контекст не найден. Дай осторожный общий ответ из знаний модели. '
                             'Не утверждай, что ответ проверен или найден в документах. Не придумывай ссылки. '
                             'Для текущих событий сообщи, что актуальные факты подтвердить не удалось.',
                             {'question': s['question']}, role='main')
            if has_marker(answer):
                return block_output(s, 'fallback')
            answer = '⚠️ Ответ из знаний LLM: источниками не подтверждён.\n\n' + answer
            status = 'unverified_llm'
        else:
            answer = ('Достаточных данных не найдено. LLM не подключена. '
                      'Загрузите подходящие документы или настройте ключи LLM и веб-поиска.')
            status = 'no_evidence'
        return {'answer': answer, 'context': [], 'status': status,
                **event('fallback', 'Завершена резервная ветка.', status=status)}

    def abstain(s):
        return {'answer': 'Не удалось получить ответ, который прошёл проверку. '
                         'Уточните вопрос или добавьте источники.', 'status': 'rejected',
                **event('abstain', 'Лимиты исправлений исчерпаны; кандидат отклонён.')}

    def measured(name, fn):
        def process(s):
            delta = fn(s)
            # Маскируем до verify и до события generate с кандидатом.
            if 'answer' in delta and delta.get('status') != 'security_blocked':
                original = delta['answer']
                delta['answer'] = toxicity.tree(original, 'output')
                if (delta['answer'] != original and llm.enabled
                        and os.getenv('TOXICITY_LLM_REWRITE', 'false').lower() == 'true'):
                    safe_answer = delta['answer']
                    try:
                        rewritten = ask(
                            'Перепиши draft спокойно и нейтрально без оскорблений. '
                            'Не добавляй фактов. Сохрани ссылки и маркеры обезличивания. '
                            'Не восстанавливай слова под звёздочками.',
                            {'draft': safe_answer}, role='light')
                        if has_marker(rewritten):
                            delta = block_output(s, name)
                        else:
                            delta['answer'] = toxicity.tree(rewritten, 'output')
                    except Exception:
                        # Базовое маскирование остаётся при ошибке необязательной перезаписи.
                        delta['answer'] = safe_answer
                if isinstance(delta.get('event'), dict) and 'answer' in delta['event']:
                    delta['event']['answer'] = delta['answer']
            for key in ('answer', 'documents', 'context', 'feedback', 'plan_reason', 'event'):
                if key in delta:
                    delta[key] = dlp.tree(toxicity.tree(delta[key], 'context' if key in ('documents','context') else 'trace'))
            delta['dlp_counts'] = dlp.summary()
            delta['toxicity_notices'] = list(toxicity.notices)
            return delta

        def wrapped(s):
            meter = ACTIVE.get()
            if meter:
                with meter.node(name):
                    return process(s)
            return process(s)
        return wrapped

    graph = StateGraph(State)
    for name, fn in [('prepare', prepare), ('chat', chat), ('route', route), ('retrieve', retrieve), ('grade', grade), ('rewrite', rewrite),
                     ('web', web), ('generate', generate), ('verify', verify), ('fallback', fallback),
                     ('abstain', abstain)]:
        graph.add_node(name, measured(name, fn))
    graph.add_edge(START, 'prepare')
    graph.add_conditional_edges('prepare', lambda s: s['kind'], {'chat': 'chat', 'search': 'route', 'blocked': END})
    graph.add_edge('chat', END)
    graph.add_edge('route', 'retrieve')
    graph.add_edge('retrieve', 'grade')
    graph.add_conditional_edges('grade', lambda s: s['next_step'],
                                {k: k for k in ('generate', 'rewrite', 'web', 'fallback')})
    graph.add_edge('rewrite', 'retrieve')
    graph.add_edge('web', 'grade')
    graph.add_conditional_edges('generate', lambda s: s['status'] == 'security_blocked',
                                {True: END, False: 'verify'})
    graph.add_conditional_edges('verify', lambda s: s['next_step'],
                                {'end': END, **{k: k for k in ('generate', 'rewrite', 'web', 'abstain')}})
    graph.add_edge('fallback', END)
    graph.add_edge('abstain', END)
    return graph.compile()
