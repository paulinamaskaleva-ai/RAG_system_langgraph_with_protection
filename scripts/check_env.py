"""Диагностика без раскрытия ключей. Для настоящего API-вызова добавьте --api."""
import argparse
import importlib.util
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--api',action='store_true')
    args=parser.parse_args()
    modules=['streamlit','langgraph','openai','dotenv','requests','bs4','pypdf','docx','gdown','sklearn','scipy','numpy','filelock','pandas','ijson']
    missing=[name for name in modules if importlib.util.find_spec(name) is None]
    print('Python:',sys.version.split()[0])
    print('Каталог проекта:',ROOT)
    if missing:
        print('Не установлены:',', '.join(missing))
        print('Выполните: python3 run.py --install')
        return 1
    from rag.config import ENV_PATH, Settings
    from rag.economy import Ledger, Meter
    from rag.errors import explain
    from rag.llm import LLM
    try:
        settings=Settings();llm=LLM()
        print('.env найден:',ENV_PATH.is_file())
        print('Провайдер:',llm.provider)
        print('Основная модель:',llm.model)
        print('Лёгкая модель:',llm.light_model)
        print('Ключ задан:',llm.enabled)
        print('API не проверялся' if not args.api else 'Выполняем короткую проверку API…')
        if args.api:
            meter=Meter(Ledger(settings.data_dir),'[Диагностика API]')
            with meter.activate():
                try:
                    llm.check();meter.finish('connection_ok')
                except Exception:
                    meter.finish('error');raise
            print('API отвечает.')
        print('Локальное окружение готово.')
        return 0
    except Exception as exc:
        print(explain(exc))
        return 1

if __name__=='__main__': raise SystemExit(main())
