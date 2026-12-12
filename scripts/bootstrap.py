"""Подготовка файлов проекта. Только стандартная библиотека Python."""
from pathlib import Path
import shutil

ROOT=Path(__file__).resolve().parents[1]


def initialize(root=ROOT):
    root=Path(root)
    template=root/'.env.example'
    destination=root/'.env'
    if not destination.exists():
        # Режим x не позволяет случайно перезаписать уже созданный файл.
        try:
            with destination.open('x',encoding='utf-8') as f:
                f.write(template.read_text(encoding='utf-8'))
        except FileExistsError:
            pass
    for relative in ['data/index','data/downloads','data/raw/habr','data/raw/science','data/raw/news','reports/evaluations']:
        (root/relative).mkdir(parents=True,exist_ok=True)
    return destination

if __name__=='__main__':
    print('Настройки готовы:',initialize())
