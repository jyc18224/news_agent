import json
import re
from datetime import datetime
from typing import List, Dict

from ..utils.logger import logger
from ..utils.cache import get_category_cache, set_category_cache
from ..utils.llm import chat

CATEGORIES = ["科技", "财经", "娱乐", "体育", "教育", "健康", "其他"]
BATCH_SIZE = 25


def _classify_one_batch(titles: List[str]) -> List[str]:
    """对一批标题做一次 LLM 分类，返回与输入等长（或更短）的分类列表。"""
    lines = [f"{i + 1}. 标题: {t}" for i, t in enumerate(titles)]
    prompt = f"""
请将以下新闻标题归类到这些类别中：{', '.join(CATEGORIES)}。
要求：
1. 仅返回一个 JSON 数组，包含分类名称字符串。
2. 数组长度必须与输入标题数量完全一致。
3. 不要包含任何解释或多余文本。
4. 如果无法确定分类，请归类为“其他”。

新闻标题列表：
{chr(10).join(lines)}

JSON 数组：
"""

    try:
        content, _ = chat(
            prompt,
            model="qwen-turbo",
            max_tokens=max(200, len(titles) * 8),
            temperature=0.1,
        )
        match = re.search(r"\[.*\]", content, re.DOTALL)
        if match:
            results = json.loads(match.group(0))
            if isinstance(results, list):
                return [r if r in CATEGORIES else "其他" for r in results]
    except Exception as e:
        logger.error(f"批量分类失败: {e}")
    return []


def classify_batch(articles: List[Dict]) -> List[Dict]:
    if not articles:
        return []

    need_classify: List[Dict] = []
    for art in articles:
        title = art.get("title", "")
        cached_cat = get_category_cache(title)
        if cached_cat:
            art["category"] = cached_cat
        else:
            need_classify.append(art)

    if not need_classify:
        logger.info("所有文章分类均在缓存中找到。")
        return articles

    for start in range(0, len(need_classify), BATCH_SIZE):
        batch = need_classify[start : start + BATCH_SIZE]
        titles = [a.get("title", "") for a in batch]
        results = _classify_one_batch(titles)

        # 结果不足时补齐为“其他”，避免后半段文章丢失 category 键
        while len(results) < len(batch):
            results.append("其他")

        for art, cat in zip(batch, results):
            art["category"] = cat
            set_category_cache(art.get("title", ""), cat)

    return articles


def classify_node(state: dict) -> dict:
    logger.info("开始文章分类...")
    start_time = datetime.now()

    articles = state.get("cleaned_articles", state.get("deduped_articles", []))
    classified = classify_batch(articles)

    cost = (datetime.now() - start_time).total_seconds()
    logger.info(f"分类完成：共处理 {len(classified)} 篇文章 | 耗时: {cost:.2f}s")

    return {"classified_articles": classified}
