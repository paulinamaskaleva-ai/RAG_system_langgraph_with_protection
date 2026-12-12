"""Экспорт реального графа LangGraph без ключа и сетевых вызовов."""
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from rag.config import Settings
from rag.graph import build_graph
from rag.store import Store


def main():
    class Local: enabled=False
    settings=Settings()
    graph=build_graph(Store(settings),settings,Local())
    path=ROOT/'reports/graph.mmd'
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(graph.get_graph().draw_mermaid(),encoding='utf-8')
    print(path)

if __name__=='__main__': main()
