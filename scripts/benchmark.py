"""Техническая проверка объёма на коротких синтетических данных; не оценка качества LLM."""
import json
from pathlib import Path
import sys
import tempfile
import time
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from rag.config import Settings,SOURCES
from rag.store import Store
from rag.loaders import Document

def main():
    report={}
    with tempfile.TemporaryDirectory() as folder:
        store=Store(Settings(data_dir=Path(folder)))
        for source in SOURCES:
            started=time.perf_counter()
            docs=(Document(f'Учебная статья {i}, источник {source}. LangGraph использует состояние State, узлы и условные рёбра. Маркер sample{i}.',f'{source} {i}') for i in range(10000))
            result=store.index(docs,source,limit=10000)
            assert store.count()[source]['articles']==10000
            assert store.search('LangGraph sample123',[source])
            report[source]={**result,'seconds':round(time.perf_counter()-started,3)}
    target=ROOT/'reports/scale_test.json';target.parent.mkdir(exist_ok=True)
    target.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False))
if __name__=='__main__':main()
