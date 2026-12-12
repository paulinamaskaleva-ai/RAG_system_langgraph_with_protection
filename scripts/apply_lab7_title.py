"""Меняет только название в существующем UI, сохраняя оформление."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
TITLE = 'Лабораторная 7 — защита от токсичности'

def update(root=ROOT):
    changed=[]
    for relative in ('ui/layout.py','ui/sidebar.py'):
        path=root/relative
        if not path.exists():
            continue
        original=path.read_text(encoding='utf-8')
        text=original
        if relative=='ui/layout.py':
            text=re.sub(r"page_title\s*=\s*(['\"])(.*?)\1",
                        lambda m:'page_title='+repr('RAG Studio · Лабораторная 7'),text,count=1)
            text=re.sub(r"st\.title\(\s*(['\"])(.*?)\1\s*\)",
                        lambda m:'st.title('+repr(TITLE)+')',text,count=1)
            text=text.replace('RAG STUDIO · LABS 3 + 4','RAG STUDIO · LAB 7')
        else:
            text=text.replace('Практикум · LangGraph · Задания 3 и 4',
                              'Практикум · LangGraph · Лабораторная 7')
        compile(text,str(path),'exec')
        if text != original:
            backup=path.with_suffix('.py.before_lab7')
            if not backup.exists():
                backup.write_text(original,encoding='utf-8')
            path.write_text(text,encoding='utf-8')
            changed.append(relative)
    return changed

if __name__=='__main__':
    changed=update()
    print('Название обновлено: '+', '.join(changed) if changed else
          'Название уже обновлено или нестандартный заголовок. В поиске показано название ЛР7.')
