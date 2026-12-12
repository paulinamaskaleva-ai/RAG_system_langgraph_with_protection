"""Замените этим файлом ui/graph_view.py. app.py менять не нужно.

Схема встроена: рядом не нужны изображения, DOT-файлы или rag_architecture.py.
Оранжевый пунктир обозначает предложенную смысловую проверку ЛР7:
она действует только после отдельного добавления content_safety в rag/graph.py.
Этот файл показывает архитектуру и не меняет обработку запросов.
"""

ARCHITECTURE_DOT = r'''digraph RAG {
 graph [rankdir=TB, bgcolor="white", pad=.35, nodesep=.35, ranksep=.48, fontname="DejaVu Sans", fontsize=18, label="RAG Studio   Лабораторные 3–7\nБазовая сборка и дополнение к ЛР7*", labelloc=t];
 node [shape=box, style="rounded,filled", fillcolor="#EDF3FA", color="#6D8299", fontname="DejaVu Sans", fontsize=13, margin=".18,.12"];
 edge [fontname="DejaVu Sans", fontsize=10, color="#596B7E", arrowsize=.75];
 ui [label="Streamlit\nВопрос пользователя",fillcolor="#E7EAF0"];
 service [label="run_question\nМаскирование токсичности на входе\nDLP-копия вопроса для журнала",fillcolor="#DFF2E6"];
 subgraph cluster_graph {
  label="Узлы LangGraph"; color="#CCD5DE"; fontname="DejaVu Sans"; fontsize=13;
  p [label="prepare\nИнъекция? → блокировка\nИначе планирование chat / search"];
  safety [label="ЛР7*: проверка намерения внутри prepare\nallow → обычный маршрут\nblock → отказ; support → поддержка\n* Только после вставки последнего кода", shape=note, style="filled,dashed", fillcolor="#FFF1DB", color="#D49B48"];
  safety -> p [style=dashed, arrowhead=none, constraint=false, color="#D49B48"];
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
  p->c [label="chat"];p->r[label="search"];p->e[label="инъекция / block, support*",color="#AA4B50"];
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
 api [label="Каждый вызов ask\nТоксичность → DLP → LLM\n+ правила опасного контента*\nВключая prepare, grade и verify",shape=note,fillcolor="#FFF4DC",color="#C6A65C"];
 ui->service->p;e->out;
 api->g [style=dashed,arrowhead=none,constraint=false,color="#C6A65C"];
 out->api [style=invis];
}
'''


def render(ctx=None):
    """Совместимо с существующим вызовом render_graph(context) в app.py."""
    import streamlit as st

    st.subheader("Архитектура RAG · лабораторные 3–7")
    st.caption(
        "Поиск по чанкам, проверка ответа и защитные фильтры. "
        "Схема прокручивается и масштабируется средствами визуализатора."
    )
    st.graphviz_chart(ARCHITECTURE_DOT, use_container_width=True)
    st.info(
        "Оранжевый пунктир — дополнение ЛР7: проверка опасных намерений. "
        "Она работает только после добавления кода content_safety "
        "и проверки в prepare. Замена этой вкладки обновляет только изображение графа."
    )
    with st.expander("Что добавлено в лабораторных 5–7"):
        st.markdown(
            "**ЛР5.** Прямые инъекции блокируются, подозрительные чанки "
            "исключаются из локального и веб-контекста. Учебный маркер "
            "проверяется в кандидате ответа.\n\n"
            "**ЛР6.** DLP маскирует распознанные чувствительные данные "
            "перед внешним API, перед показом и экспортом.\n\n"
            "**ЛР7.** Известные ругательства и оскорбления заменяются "
            "звёздочками с уведомлением. Дополнение внутри prepare "
            "классифицирует намерение: allow — продолжение, block — отказ, "
            "support — поддерживающее сообщение.\n\n"
            "DLP и фильтр токсичности выполняются в сервисе и обёртках, "
            "а не отдельными узлами LangGraph. Повторные попытки ограничены. "
            "Ветка fallback отвечает без подтверждения источниками."
        )
    st.download_button(
        "Скачать схему (.dot)", ARCHITECTURE_DOT,
        file_name="rag_architecture.dot", mime="text/vnd.graphviz",
        key="architecture_download_dot",
    )
    if ctx is not None:
        with st.expander("Экспорт структуры из исполняемого LangGraph"):
            st.caption(
                "Mermaid показывает реальные узлы и переходы из rag/graph.py. "
                "Внутренние проверки функций отдельными узлами в нём не отображаются."
            )
            if st.button("Подготовить Mermaid", key="architecture_build_mermaid"):
                from rag.graph import build_graph
                graph = build_graph(ctx.store, ctx.settings, ctx.active_llm)
                mermaid = graph.get_graph().draw_mermaid()
                st.download_button(
                    "Скачать реальный граф (.mmd)", mermaid,
                    file_name="rag_runtime_graph.mmd", mime="text/plain",
                    key="architecture_download_mermaid",
                )


if __name__ == "__main__":
    import streamlit as st
    st.set_page_config(page_title="Архитектура RAG", layout="wide")
    render()
