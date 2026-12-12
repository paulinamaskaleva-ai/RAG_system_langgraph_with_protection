"""Импорт трёх корпусов из выбранного профиля задания."""
import argparse
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from rag.config import DATASET_PROFILES, SOURCES, Settings, get_datasets
from rag.loaders import download_dataset, load_file
from rag.store import Store
from rag.errors import explain


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile',choices=DATASET_PROFILES,default='lab4_light')
    parser.add_argument('--limit',type=int,default=10000)
    parser.add_argument('--replace',action='store_true')
    parser.add_argument('--local',action='store_true',help='Брать файлы из data/raw/<source>, без скачивания')
    args=parser.parse_args()
    store=Store(Settings());urls=get_datasets(args.profile)
    for source in SOURCES:
        try:
            if args.local:
                paths=[p for p in sorted((ROOT/'data/raw'/source).iterdir()) if p.is_file() and not p.name.startswith('.')]
                if not paths: raise ValueError(f'Добавьте исходные файлы в data/raw/{source}')
            else:
                paths=[download_dataset(source,ROOT/'data/downloads',urls[source])]
            docs=(doc for path in paths for doc in load_file(path))
            result=store.index(docs,source,args.limit,lambda n: print(source,n),replace=args.replace)
            print(source,result)
        except Exception as exc:
            print(source,explain(exc))
            return 1
    counts=store.count()
    ready=all(counts[source]['articles']>=10000 for source in SOURCES)
    print('Требование 10000 уникальных текстов в каждой коллекции:',ready)
    return 0 if ready else 2

if __name__=='__main__': raise SystemExit(main())
