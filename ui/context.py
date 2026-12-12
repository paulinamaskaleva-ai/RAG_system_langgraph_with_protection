"""Общий контекст интерфейса и русские подписи."""
from dataclasses import dataclass
from typing import Any

@dataclass
class AppContext:
    settings: Any
    store: Any
    llm: Any
    ledger: Any
    active_llm: Any
    profile: str = 'lab4_light'
    offline: bool = False

LABELS = {'auto':'Автоматически', 'all':'Все источники', 'habr':'Хабр', 'science':'Научные статьи', 'news':'Новости'}
NODES = {'prepare':'Подготовка вопроса', 'chat':'Разговор', 'route':'Выбор источников',
         'retrieve':'Поиск документов', 'grade':'Оценка контекста', 'rewrite':'Уточнение поиска',
         'web':'Поиск в интернете', 'generate':'Подготовка ответа', 'verify':'Проверка ответа',
         'fallback':'Ответ из знаний модели', 'abstain':'Завершение без подтверждённого ответа'}
STATUSES = {'checked':'Ответ прошёл автоматическую проверку. Возможны ошибки.',
            'conversation':'Разговорный ответ. Поиск по источникам не выполнялся.',
            'demo_extracts':'Локальная проверка: выдержки без генерации и оценки LLM.',
            'unverified_llm':'Ответ из знаний модели, без подтверждения источниками.',
            'no_evidence':'Недостаточно данных', 'rejected':'Ответ не прошёл проверку', 'error':'Запрос прерван'}

