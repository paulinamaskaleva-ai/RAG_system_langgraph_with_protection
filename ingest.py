"""CLI-импорт корпусов, файлов и демонстрационных текстов."""
import argparse
from pathlib import Path

from rag.config import DATASET_PROFILES, ROOT, SOURCES, Settings, get_datasets
from rag.loaders import download_dataset, load_file, load_url
from rag.store import Store


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile',choices=DATASET_PROFILES,default='lab4_light')
    parser.add_argument('--source', choices=SOURCES)
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument('--file', type=Path)
    choice.add_argument('--url')
    choice.add_argument('--download', action='store_true')
    choice.add_argument('--demo', action='store_true')
    parser.add_argument('--replace', action='store_true', help='Заменить коллекцию; старый снимок сохранится на диске')
    parser.add_argument('--limit', type=int, default=10000)
    args = parser.parse_args()
    store = Store(Settings())
    if args.demo:
        for source in SOURCES:
            print(source, store.index(load_file(ROOT / 'data/demo' / f'{source}.jsonl'), source, args.limit, replace=args.replace))
        return
    if not args.source:
        parser.error('--source обязателен, кроме --demo')
    if args.url:
        docs = [load_url(args.url)]
    else:
        path = args.file or download_dataset(args.source, ROOT / 'data/downloads', get_datasets(args.profile)[args.source])
        docs = load_file(path)
    print(store.index(docs, args.source, args.limit, lambda n: print('Прочитано статей:', n), replace=args.replace))


if __name__ == '__main__':
    main()
