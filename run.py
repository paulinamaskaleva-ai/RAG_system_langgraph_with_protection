"""Установка: python3 run.py --install. Запуск: python3 run.py."""
import argparse
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import venv
from scripts.bootstrap import ROOT, initialize


def interpreter(root=ROOT):
    candidate=root/'.venv'/('Scripts/python.exe' if sys.platform=='win32' else 'bin/python')
    return str(candidate) if candidate.is_file() else sys.executable


def command(root,python,port=8501,headless=False):
    args=[str(python),'-m','streamlit','run',str(root/'app.py'),f'--server.port={port}']
    if headless:
        args.append('--server.headless=true')
    return args


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--install',action='store_true',help='Создать .venv и установить библиотеки')
    parser.add_argument('--locked',action='store_true',help='Использовать проверенный набор requirements-tested.txt')
    parser.add_argument('--init-only',action='store_true',help='Только создать .env и каталоги данных')
    parser.add_argument('--check',action='store_true',help='Проверить окружение без сетевых вызовов')
    parser.add_argument('--port',type=int,default=8501)
    parser.add_argument('--headless',action='store_true')
    parser.add_argument('--dry-run',action='store_true',help='Вывести команду запуска без сервера')
    args=parser.parse_args()
    if not 1<=args.port<=65535: parser.error('--port: 1–65535')
    if sys.version_info < (3,11): parser.error('Нужен Python 3.11 или новее; проверено на Python 3.12')
    initialize()
    if args.init_only:
        print('Созданы .env и каталоги данных. Существующий .env не изменён.')
        return 0
    if args.install:
        environment=ROOT/'.venv'
        if not (environment/'pyvenv.cfg').exists():
            venv.EnvBuilder(with_pip=True).create(environment)
        dependency_file=ROOT/('requirements-tested.txt' if args.locked else 'requirements.txt')
        result=subprocess.call([interpreter(),'-m','pip','install','-r',str(dependency_file)],cwd=ROOT)
        if result==0:
            print('Готово. Заполните GROQ_API_KEY в .env, затем: python3 run.py')
        return result
    if args.check:
        return subprocess.call([interpreter(),str(ROOT/'scripts/check_env.py')],cwd=ROOT)
    launch=command(ROOT,interpreter(),args.port,args.headless)
    if args.dry_run:
        print(json.dumps({'cwd':str(ROOT),'command':launch},ensure_ascii=False))
        return 0
    return subprocess.call(launch,cwd=ROOT)

if __name__=='__main__':
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        pass
