"""ЛР6: локальное маскирование перед API и перед выводом."""
from collections import Counter
from functools import lru_cache
import re
from threading import RLock

_LOCK = RLock()
# Регулярные выражения дополняют статистический NER для структурированных данных.
_PATTERNS = {
    'EMAIL': r'(?<![\w.+-])[\w.+-]+@[\w.-]+\.[a-zа-я]{2,}(?![\w-])',
    'PHONE': r'(?<!\w)(?:\+7|8)[\s(-]*\d{3}[\s)-]*\d{3}[\s-]*\d{2}[\s-]*\d{2}(?!\d)',
    'PASSPORT': r'(?i)\bпаспорт\w*\s*(?:№\s*)?\d{2}\s?\d{2}\s*\d{6}\b',
    'SNILS': r'(?<!\d)\d{3}-\d{3}-\d{3}[ -]\d{2}(?!\d)',
    'INN': r'(?i)\bинн\s*[:№]?\s*(?:\d{12}|\d{10})(?!\d)',
    'CARD': r'(?<!\d)(?:\d[ -]?){15}\d(?!\d)',
    'SECRET': r'(?i)\b(?:sk-[a-z0-9_-]{12,}|(?:api[_ -]?key|токен|пароль)\s*[:=]\s*[^\s,;]{4,})',
    'MONEY': (
        r'(?<!\w)(?:[$€₽£]\s*\d[\d \u00a0]*(?:[.,]\d+)?'
        r'|\d+(?:[ \u00a0]\d{3})*(?:[.,]\d+)?\s*'
        r'(?:(?:тыс\.?|млн\.?|млрд\.?|миллион\w*|миллиард\w*|тысяч\w*)\s*)?'
        r'(?:руб(?:\.|лей|ля|ль)?|доллар\w*|евро|usd|eur|[$€₽£]))(?!\w)'
    ),
    'URL': r'https?://[^\s<>]+',
}
_COMPILED = {k: re.compile(v, re.I) for k,v in _PATTERNS.items()}


@lru_cache(maxsize=1)
def _engine():
    try:
        from natasha import Doc, Segmenter, NewsEmbedding, NewsNERTagger
        return Doc, Segmenter(), NewsNERTagger(NewsEmbedding())
    except Exception as exc:
        raise RuntimeError(
            'DLP недоступен. Установите requirements-lab6.txt и перезапустите приложение. '
            'Запрос не отправлен в LLM.'
        ) from exc


@lru_cache(maxsize=128)
def _spans(text):
    Doc, segmenter, tagger = _engine()
    spans = []
    # Ограничиваем рабочий объём NER; перекрытие уменьшает ошибки на границах.
    with _LOCK:
        for start in range(0, len(text), 10000):
            part = text[max(0,start-200):start+10200]
            offset = max(0,start-200)
            doc = Doc(part)
            doc.segment(segmenter)
            doc.tag_ner(tagger)
            spans.extend((offset+s.start, offset+s.stop, 'PERSON' if s.type=='PER' else 'ORG')
                         for s in doc.spans if s.type in ('PER','ORG'))
    for kind, pattern in _COMPILED.items():
        spans.extend((m.start(),m.end(),kind) for m in pattern.finditer(text))
    # Известные названия из демонстрационного задания; не замена NER.
    for m in re.finditer(r'\b(?:Positive Technologies|Nymex)\b', text, re.I):
        spans.append((m.start(),m.end(),'ORG'))
    # Маскирование идемпотентно: NER не переименовывает существующие маркеры.
    protected = [(m.start(),m.end()) for m in re.finditer(
        r'\[(?:PERSON|ORG|MONEY|EMAIL|PHONE|PASSPORT|SNILS|INN|CARD|SECRET|URL)\]', text)]
    spans = [s for s in spans if not any(s[0] < b and s[1] > a for a,b in protected)]
    # Более длинное совпадение при общей начальной позиции имеет приоритет.
    accepted = []
    for span in sorted(set(spans), key=lambda x:(x[0],-(x[1]-x[0]))):
        if accepted and span[0] < accepted[-1][1]:
            # Объединяем перекрытие, чтобы не оставить часть чувствительного значения.
            a,b,k = accepted.pop()
            accepted.append((a,max(b,span[1]),k))
        else:
            accepted.append(span)
    return tuple(accepted)


def redact(text):
    """Возвращает только обезличенный текст и счётчики, без таблицы восстановления."""
    if not text:
        return text, {}
    spans = _spans(text)
    result, end, counts = [], 0, Counter()
    for start, stop, kind in spans:
        result.extend((text[end:start], '['+kind+']'))
        end = stop
        counts[kind] += 1
    result.append(text[end:])
    return ''.join(result), dict(counts)


class DLP:
    def __init__(self):
        _engine()  # Не продолжаем без NER.
        self.counts = Counter()

    def tree(self, value):
        if isinstance(value, str):
            result, counts = redact(value)
            self.counts.update(counts)
            return result
        if isinstance(value, dict):
            return {k:self.tree(v) for k,v in value.items()}
        if isinstance(value, (list, tuple)):
            return [self.tree(v) for v in value]
        return value

    def summary(self):
        return dict(self.counts)
