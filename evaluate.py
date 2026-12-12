"""Последовательный прогон контрольного набора. Требует свой API-ключ, кроме --offline."""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from rag.config import ROOT, Settings
from rag.llm import LLM
from rag.service import run_question
from rag.store import Store


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--limit',type=int,default=5)
    parser.add_argument('--offline',action='store_true')
    args=parser.parse_args()
    settings=Settings();llm=LLM()
    if args.offline:
        class Local: enabled=False
        llm=Local()
    elif not llm.enabled:
        parser.error('Сначала настройте .env. --offline проверяет только технические ветки, не качество LLM.')
    if not 1<=args.limit<=15: parser.error('--limit: от 1 до 15')
    store=Store(settings)
    cases=json.loads((ROOT/'configs/control_questions.json').read_text())[:args.limit]
    results=[]
    for case in cases:
        result=run_question(store,settings,llm,case['question'])
        results.append({'case':case, 'result':result, 'manual_score':None})
        print(case['id'],result['state']['status'],result['error'] or '')
        if result['error']:
            print('Останавливаем серию, чтобы не повторять ошибки API. Исправьте причину и запустите заново.')
            break
    folder=ROOT/'reports/evaluations';folder.mkdir(parents=True,exist_ok=True)
    path=folder/(datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')+'.json')
    path.write_text(json.dumps(results,ensure_ascii=False,indent=2))
    print('Результаты для ручной оценки:',path)

if __name__=='__main__': main()
