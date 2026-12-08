from datetime import datetime
from typing import List, Dict
from collections import defaultdict

from ..utils.cache import (
    get_summary_cache,
    get_category_summary_cache,
    set_summary_cache,
    set_category_summary_cache,
)
from ..utils.logger import logger
from ..utils.llm import chat

MAX_CONTENT_CHARS = 2000


def generate_summary(article: Dict) -> Dict:
    title = article.get("title", "").strip()
    content = (article.get("content") or article.get("summary") or "").strip()

    cached = get_summary_cache(title)
    if cached:
        article["summary"] = cached
        return article

    if not content or len(content) < 50:
        summary = title
    else:
        prompt = f"""请为以下新闻生成简洁摘要（20-50字）。
标题：{title}
正文：{content[:MAX_CONTENT_CHARS]}
摘要："""
        try:
            summary, _ = chat(
                prompt, model="qwen-turbo", max_tokens=150, temperature=0.3
            )
        except Exception as e:
            logger.error(f"摘要生成失败 '{title}': {e}")
            summary = title

    article["summary"] = summary
    set_summary_cache(title, summary)
    return article


def summarize_single_batch_node(state: dict) -> dict:
    logger.info("开始生成单篇摘要...")
    start_time = datetime.now()

    articles = state.get("classified_articles", [])
    summarized = [generate_summary(art) for art in articles]

    cost = (datetime.now() - start_time).total_seconds()
    logger.info(f"单篇摘要完成：共处理 {len(summarized)} 篇文章 | 耗时: {cost:.2f}s")

    return {"classified_articles": summarized}


def summarize_by_category(articles: List[Dict]) -> Dict:
    grouped = defaultdict(list)
    for art in articles:
        cat = art.get("category", "其他")
        grouped[cat].append(art)

    category_summary = {}
    for cat, arts in grouped.items():
        cached_summary = get_category_summary_cache(cat)
        if cached_summary:
            category_summary[cat] = {"count": len(arts), "summary": cached_summary}
            continue

        titles_text = "\n".join([f"- {a.get('title', '无标题')}" for a in arts])
        prompt = f"""你是专业的新闻编辑。请为以下【{cat}】类的新闻生成一段 80-150 字的整合摘要。
新闻标题列表：
{titles_text}

整合摘要："""

        try:
            summary, _ = chat(
                prompt, model="qwen-turbo", max_tokens=500, temperature=0.1
            )
            category_summary[cat] = {"count": len(arts), "summary": summary}
            set_category_summary_cache(cat, summary)
        except Exception as e:
            logger.error(f"分类汇总摘要失败 '{cat}': {e}")
            category_summary[cat] = {
                "count": len(arts),
                "summary": "生成汇总摘要失败。",
            }

    return category_summary


def summarize_category_node(state: dict) -> dict:
    logger.info("开始生成类别汇总摘要...")
    start_time = datetime.now()

    articles = state.get("classified_articles", [])
    summary_result = summarize_by_category(articles)

    cost = (datetime.now() - start_time).total_seconds()
    logger.info(
        f"类别汇总完成：共处理 {len(summary_result)} 个类别 | 耗时: {cost:.2f}s"
    )

    return {"category_summary": summary_result}


def extra_check_node(state: dict) -> dict:
    start_time = datetime.now()
    articles = state.get("classified_articles", [])
    fixed = 0
    for art in articles:
        if not art.get("category"):
            art["category"] = "其他"
            fixed += 1

    cost = (datetime.now() - start_time).total_seconds()
    logger.info(
        f"额外校验完成：共校验 {len(articles)} 篇，修正 {fixed} 篇 | 耗时: {cost:.2f}s"
    )
    return {"classified_articles": articles}
