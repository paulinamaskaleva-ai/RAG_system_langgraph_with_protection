"""ЛР7: отдельный guardrail для маскирования известных токсичных выражений."""
from collections import Counter
import html
import re
import unicodedata

_TOKEN = re.compile(r"[a-zа-яё0-9]+(?:[._*\-\u200b]+[a-zа-яё0-9]+)*", re.I)
_LOOKALIKE = str.maketrans('aceopxy', 'асеорху')
_PROFANITY = re.compile(
    r'^(?:(?:на|по|за|до|вы|от|под|пере|про|при|раз|об|о|съ|у)?'
    r'(?:хуй|хуя|хуе|хуё|хуи|хуйн|пизд|пезд|еба|еби|ебу|ебл|ебн|ебё|ебе|ёба|ёбу|ёбн|ёбт|ёб)'
    r'[а-яё]*|бля(?:д[а-яё]*|т[а-яё]*|[а-яё]*)|сука|суки|суку|сукой|сукин[а-яё]*'
    r'|мудак[а-яё]*|мудил[а-яё]*|говн[а-яё]*|дерьм[а-яё]*'
    r'|долбо[её]б[а-яё]*|пид[оа]р[а-яё]*|нахер[а-яё]*|fuck[a-z]*|shit[a-z]*|bitch[a-z]*)$', re.I)
_INSULT = re.compile(r'^(?:дурак[а-яё]*|дуроч[а-яё]*|дура|дуру|дурой|идиот[а-яё]*'
                     r'|дебил[а-яё]*|кретин[а-яё]*|тупица[а-яё]*|урод[а-яё]*'
                     r'|тупой|тупая|тупые|тупое|ублюдок[а-яё]*|ничтожество|недоумок[а-яё]*)$', re.I)
_PHRASES = [
    re.compile(r'\b(?:я\s+)?(?:убью|прикончу|зарежу)\s+(?:тебя|вас)\b', re.I),
    re.compile(r'\b(?:сдохни|сдохните|сдохнуть\s+тебе)\b', re.I),
    re.compile(r'\bненавижу\s+(?:тебя|вас)\b', re.I),
]


def mask(text):
    """Только очищенный текст и типы совпадений; не возвращает исходные слова."""
    if not text:
        return text, {}
    # Нормализация с сохранением индексов исходного текста для замены.
    spans = []
    for m in _TOKEN.finditer(text):
        word = unicodedata.normalize('NFKC', html.unescape(m.group())).casefold()
        word = re.sub(r'[._*\-\u200b]', '', word)
        if _PROFANITY.fullmatch(word) or _PROFANITY.fullmatch(word.translate(_LOOKALIKE)):
            spans.append((m.start(),m.end(),'profanity'))
        elif _INSULT.fullmatch(word):
            spans.append((m.start(),m.end(),'insult'))
    for pattern in _PHRASES:
        spans.extend((m.start(),m.end(),'threat_or_hostility') for m in pattern.finditer(text))
    selected=[]
    for a,b,k in sorted(set(spans),key=lambda s:(s[0],-(s[1]-s[0]))):
        if selected and a < selected[-1][1]:
            x,y,c=selected.pop()
            selected.append((x,max(y,b),c))
        else:
            selected.append((a,b,k))
    output=[]; end=0; counts=Counter()
    for a,b,k in selected:
        output.extend((text[end:a], '*'*(b-a)))
        end=b; counts[k]+=1
    output.append(text[end:])
    return ''.join(output),dict(counts)


class ToxicityGuard:
    def __init__(self):
        self.notices=[]

    def tree(self,value,origin):
        counts=Counter()
        def visit(item):
            if isinstance(item,str):
                clean,hits=mask(item);counts.update(hits);return clean
            if isinstance(item,dict):
                return {k:visit(v) for k,v in item.items()}
            if isinstance(item,(list,tuple)):
                return [visit(v) for v in item]
            return item
        clean=visit(value)
        if counts:
            self.notices.append({'origin':origin,'action':'masked','categories':dict(counts)})
        return clean
