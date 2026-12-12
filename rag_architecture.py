"""Схема архитектуры RAG Studio, лабораторные 3–7.

Вставка в страницу Streamlit (файл должен быть в корне проекта)::

    from rag_architecture import render_architecture
    render_architecture()

Отдельная страница: python -m streamlit run rag_architecture.py
Экспорт исходника:  python rag_architecture.py --export architecture.dot
Экспорт SVG/PNG:    python rag_architecture.py --export architecture.svg
Для SVG/PNG нужен системный Graphviz (macOS: brew install graphviz).
Для показа на сайте достаточно установленного Streamlit с graphviz.

Это документирующая схема поставленной версии, а не исполняемый RAG-граф.
Она не читает ключи, не загружает модели и не запускает индексацию.
После изменения маршрутов в rag/graph.py схему следует обновить.
"""
from __future__ import annotations

from pathlib import Path
import argparse
import shutil
import subprocess

ARCHITECTURE_DOT = r'''digraph RAG {
 graph [rankdir=TB, bgcolor="white", pad=.35, nodesep=.35, ranksep=.48, fontname="DejaVu Sans", fontsize=18, label="RAG Studio   Лабораторные 3–7\nТекущая логика обработки запроса", labelloc=t];
 node [shape=box, style="rounded,filled", fillcolor="#EDF3FA", color="#6D8299", fontname="DejaVu Sans", fontsize=13, margin=".18,.12"];
 edge [fontname="DejaVu Sans", fontsize=10, color="#596B7E", arrowsize=.75];
 ui [label="Streamlit\nВопрос пользователя",fillcolor="#E7EAF0"];
 service [label="run_question\nМаскирование токсичности на входе\nDLP-копия вопроса для журнала",fillcolor="#DFF2E6"];
 subgraph cluster_graph {
  label="Узлы LangGraph"; color="#CCD5DE"; fontname="DejaVu Sans"; fontsize=13;
  p [label="prepare\nИнъекция? → блокировка\nИначе планирование chat / search"];
  c [label="chat\nБеседа и фильтры ответа",fillcolor="#E4F1EA"];
  r [label="route\nВыбор коллекций"];
  d [label="retrieve\nГибридный поиск\nИсключение инъекций\nМаскирование контекста",fillcolor="#E4F1EA"];
  g [label="grade\nДостаточность чистого контекста"];
  q [label="rewrite\nУточнение запроса\nЛимит попыток"];
  w [label="web\nTavily с DLP-запросом\nФильтры веб-фрагментов",fillcolor="#E4F1EA"];
  a [label="generate\nОтвет по источникам\nМаркер ЛР5, звёздочки, DLP\nПереписывание LLM — опция",fillcolor="#E4F1EA"];
  v [label="verify\nФакты, ссылки, полнота"];
  f [label="fallback\nЗнания LLM без подтверждения\nФильтры ответа",fillcolor="#E4F1EA"];
  b [label="abstain\nОтказ после исчерпания попыток"];
  e [label="END",shape=oval,fillcolor="#E7EAF0"];
  p->c [label="chat"];p->r[label="search"];p->e[label="инъекция",color="#AA4B50"];
  r->d;d->g;g->a[label="достаточно"];g->q[label="повтор доступен"];
  q->d [constraint=false];g->w[label="повторы исчерпаны"];w->g [constraint=false];
  g->f[label="веб уже проверен, данных мало"];
  a->e[label="маркер ЛР5",color="#AA4B50"];a->v[label="кандидат допущен"];
  v->e[label="проверка пройдена"];
  v->a[label="исправить ответ",constraint=false];v->q[label="повторить поиск",constraint=false];
  v->w[label="проверить веб",constraint=false];v->b[label="лимиты исчерпаны"];
  c->e;f->e;b->e;
 }
 out [label="run_question → Streamlit\nDLP и токсичность перед экспортом\nОтвет, уведомления, источники и затраты",fillcolor="#DFF2E6"];
 api [label="Каждый вызов ask\nТоксичность → DLP → LLM\nВключая prepare, grade и verify",shape=note,fillcolor="#FFF4DC",color="#C6A65C"];
 ui->service->p;e->out;
 api->g [style=dashed,arrowhead=none,constraint=false,color="#C6A65C"];
 out->api [style=invis];
}
'''


def get_architecture_dot() -> str:
    """Вернуть автономное описание схемы в формате Graphviz DOT."""
    return ARCHITECTURE_DOT


def render_architecture() -> None:
    """Показать схему внутри существующей страницы Streamlit."""
    import streamlit as st

    st.subheader("Архитектура RAG Studio · лабораторные 3–7")
    st.caption(
        "Поиск по чанкам, веб-поиск и проверка ответа. "
        "ЛР5: защита от инъекций; ЛР6: DLP; ЛР7: маскирование токсичности."
    )
    st.graphviz_chart(get_architecture_dot(), use_container_width=True)
    with st.expander("Как читать схему"):
        st.markdown(
            "**Синие блоки** — этапы маршрута; **зелёные** — этапы с фильтрами. "
            "**Красные стрелки** — завершение при обнаружении инъекции или маркера. "
            "Жёлтая заметка показывает защиту перед каждым вызовом модели.\n\n"
            "DLP и обработка токсичности выполняются в сервисе и обёртках "
            "существующих узлов. Это не отдельные узлы LangGraph. "
            "Повторные попытки ограничены настройками проекта."
        )
    st.download_button(
        "Скачать исходник графа (.dot)",
        data=get_architecture_dot(),
        file_name="rag_architecture.dot",
        mime="text/vnd.graphviz",
        key="rag_architecture_dot_download",
    )


def export_architecture(destination: str | Path) -> Path:
    """Сохранить DOT или отрисовать SVG/PNG через системный Graphviz."""
    target = Path(destination).expanduser().resolve()
    suffix = target.suffix.lower()
    if suffix not in {".dot", ".svg", ".png"}:
        raise ValueError("Укажите файл с расширением .dot, .svg или .png")
    if suffix == ".dot":
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(get_architecture_dot(), encoding="utf-8")
    else:
        executable = shutil.which("dot")
        if executable is None:
            raise RuntimeError(
                "Не найден Graphviz. На macOS установите: brew install graphviz. "
                "Либо экспортируйте .dot или покажите схему через Streamlit."
            )
        target.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [executable, "-T" + suffix[1:], "-o", str(target)],
            input=get_architecture_dot(), text=True, encoding="utf-8", check=True,
        )
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", metavar="FILE", help="Экспорт в .dot, .svg или .png")
    args = parser.parse_args()
    if args.export:
        print(export_architecture(args.export))
        return
    try:
        import streamlit as st
    except ImportError as exc:
        raise SystemExit(
            "Установите зависимости в окружении проекта: "
            "python -m pip install streamlit graphviz. Затем выполните: "
            "python -m streamlit run rag_architecture.py"
        ) from exc
    st.set_page_config(page_title="Архитектура RAG Studio", layout="wide")
    render_architecture()


if __name__ == "__main__":
    main()
