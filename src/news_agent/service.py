from __future__ import annotations

from collections import defaultdict
from time import perf_counter

from news_agent.config import PROJECT_ROOT, load_config
from news_agent.graph import graph
from news_agent.intent import extract_topic, detect_intent
from news_agent.nodes.dedup import dedup_node
from news_agent.nodes.fetch_async import fetch_sources_async_node
from news_agent.observability import capture_run_trace
from news_agent.storage import (
    new_task_id,
    save_step,
    save_task_run,
    search_articles,
    upsert_articles,
)
from news_agent.utils.cleaner import clean_articles_node
from news_agent.utils.logger import clear_request_id, set_request_id


def _initial_state(config: dict) -> dict:
    return {
        "config": config,
        "raw_articles": [],
        "deduped_articles": [],
        "cleaned_articles": [],
        "classified_articles": [],
        "category_summary": {},
        "report": "",
        "email_sent": False,
        "email_error": None,
    }


async def run_daily_briefing(
    *,
    sources_path: str = "config/sources.yaml",
    output_path: str | None = None,
    confirm_email: bool = False,
    send_email: bool | None = None,
    task_id: str | None = None,
) -> dict:
    config = load_config(sources_path)
    email_config = config.setdefault("email", {})
    if send_email is False:
        email_config["enabled"] = False
    if send_email is True:
        email_config["enabled"] = True
    if confirm_email:
        email_config["confirm_before_send"] = True

    start = perf_counter()
    final_state = _initial_state(config)
    run_config = {"configurable": {"thread_id": task_id or "news_agent"}}

    # 逐节点流式执行，记录每个节点的执行情况（耗时 + 状态）到 SQLite
    last_ts = perf_counter()
    async for update in graph.astream(
        final_state, run_config, stream_mode="updates"
    ):
        for node_name, node_update in update.items():
            now = perf_counter()
            node_duration_ms = int((now - last_ts) * 1000)
            last_ts = now
            if task_id:
                save_step(
                    task_id=task_id,
                    node=node_name,
                    status="success",
                    duration_ms=node_duration_ms,
                )
            final_state.update(node_update)

    duration_ms = int((perf_counter() - start) * 1000)

    report = final_state.get("report", "")
    if output_path and report:
        output = PROJECT_ROOT / output_path
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(report, encoding="utf-8")

    return {
        "report": report,
        "duration_ms": duration_ms,
        "stats": {
            "raw_articles": len(final_state.get("raw_articles", [])),
            "cleaned_articles": len(final_state.get("cleaned_articles", [])),
            "classified_articles": len(final_state.get("classified_articles", [])),
            "email_sent": final_state.get("email_sent", False),
            "email_error": final_state.get("email_error"),
        },
    }


def _render_topic_report(topic: str, articles: list[dict]) -> str:
    lines = [f"# 主题检索报告：{topic}", ""]
    if not articles:
        lines.append("未找到相关新闻。建议更换关键词或稍后再试。")
        return "\n".join(lines)

    lines.append(f"共找到 {len(articles)} 篇相关新闻。")
    lines.append("")
    grouped = defaultdict(list)
    for article in articles:
        grouped[article.get("category", "未分类")].append(article)

    for category, items in grouped.items():
        lines.append(f"## 【{category}】 ({len(items)} 篇)")
        lines.append("")
        lines.append("| 标题 | 摘要 | 来源 |")
        lines.append("| :--- | :--- | :--- |")
        for article in items:
            title = article.get("title", "无标题").replace("|", " ").replace("\n", " ")
            summary = (
                article.get("summary", "无摘要").replace("|", " ").replace("\n", " ")
            )
            source = article.get("source", "-").replace("|", " ").replace("\n", " ")
            lines.append(f"| {title} | {summary} | {source} |")
        lines.append("")

    return "\n".join(lines)


def _score_article(article: dict, topic: str, terms: list[str]) -> int:
    title = (article.get("title") or "").lower()
    summary = (article.get("summary") or "").lower()
    content = (article.get("content") or "").lower()
    topic_l = topic.lower()

    score = 0
    for term in terms:
        tl = term.lower()
        score += title.count(tl) * 5 + summary.count(tl) * 3 + content.count(tl) * 2

    if topic_l and topic_l in title:
        score += 10
    if topic_l and topic_l in summary:
        score += 3
    if topic_l and topic_l in content:
        score += 4
    return score


async def run_topic_search(
    *,
    query: str,
    sources_path: str = "config/sources.yaml",
    max_articles: int = 10,
) -> dict:
    topic = extract_topic(query)
    config = load_config(sources_path)

    # 1. 实时抓取 + 去重 + 清洗
    state = await fetch_sources_async_node(_initial_state(config))
    state = dedup_node(state)
    state = clean_articles_node(state)

    # 2. 写入本地文章索引（保留历史，供后续检索）
    fresh_articles = state.get("cleaned_articles", [])
    upsert_articles(fresh_articles)

    # 3. 从本地库检索候选（含历史）并评分排序
    terms = [part for part in topic.lower().split() if part] or [topic.lower()]
    candidates = search_articles()
    scored = [(art, _score_article(art, topic, terms)) for art in candidates]
    scored = [(art, s) for art, s in scored if s > 0]
    scored.sort(key=lambda pair: pair[1], reverse=True)
    matched = [art for art, _ in scored[:max_articles]]

    report = _render_topic_report(topic, matched)
    return {
        "report": report,
        "topic": topic,
        "matched_articles": len(matched),
    }


async def route_agent_request(
    *,
    query: str,
    confirm_email: bool = False,
    send_email: bool = False,
    sources_path: str = "config/sources.yaml",
) -> dict:
    task_id = new_task_id()
    intent = detect_intent(query)
    start = perf_counter()
    set_request_id(task_id)

    try:
        if intent == "topic_search":
            result = await run_topic_search(query=query, sources_path=sources_path)
        else:
            result = await run_daily_briefing(
                sources_path=sources_path,
                confirm_email=confirm_email,
                send_email=send_email,
                task_id=task_id,
            )

        duration_ms = int((perf_counter() - start) * 1000)
        model_output = result.get("report", "")
        save_task_run(
            task_id=task_id,
            user_input=query,
            intent=intent,
            model_output=model_output,
            duration_ms=duration_ms,
            status="success",
        )
        capture_run_trace(
            task_id=task_id,
            user_input=query,
            intent=intent,
            model_output=model_output,
            duration_ms=duration_ms,
            status="success",
        )
        return {
            "task_id": task_id,
            "intent": intent,
            "status": "success",
            "duration_ms": duration_ms,
            "report": model_output,
            **result,
        }
    except Exception as exc:
        duration_ms = int((perf_counter() - start) * 1000)
        error_message = str(exc)
        save_task_run(
            task_id=task_id,
            user_input=query,
            intent=intent,
            model_output="",
            duration_ms=duration_ms,
            status="failed",
            error_message=error_message,
        )
        capture_run_trace(
            task_id=task_id,
            user_input=query,
            intent=intent,
            model_output="",
            duration_ms=duration_ms,
            status="failed",
            error_message=error_message,
        )
        raise
    finally:
        clear_request_id()
