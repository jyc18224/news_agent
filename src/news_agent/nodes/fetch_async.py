import asyncio
import aiohttp
import feedparser
from datetime import datetime
from typing import Dict, List

from ..state import AgentState
from ..utils.logger import logger

DEFAULT_MAX_ARTICLES = 5
DEFAULT_TIMEOUT = 10
DEFAULT_USER_AGENT = "NewsDigestAgent/1.0"
DEFAULT_MAX_CONCURRENCY = 5
MAX_RETRIES = 3


def extract_entry_content(entry) -> str:
    """从 RSS entry 提取正文：优先 entry.content[0].value，回退到 summary。"""
    for block in entry.get("content") or []:
        if isinstance(block, dict):
            value = block.get("value", "")
            if value:
                return value
    return entry.get("summary", "")


async def fetch_one_rss(
    session: aiohttp.ClientSession,
    rss_url: str,
    source_name: str = "",
    timeout: int = DEFAULT_TIMEOUT,
    max_articles: int = DEFAULT_MAX_ARTICLES,
    user_agent: str = DEFAULT_USER_AGENT,
) -> List[Dict]:
    headers = {"User-Agent": user_agent}

    for attempt in range(MAX_RETRIES):
        try:
            async with session.get(
                rss_url,
                timeout=aiohttp.ClientTimeout(total=timeout),
                headers=headers,
            ) as resp:
                if resp.status != 200:
                    logger.error(f"抓取失败 (状态码 {resp.status}): {rss_url}")
                    return []
                html = await resp.text()

            feed = feedparser.parse(html)
            articles = []
            for entry in feed.entries[:max_articles]:
                title = entry.get("title", "").strip()
                link = entry.get("link", "").strip()

                if not title or not link:
                    continue

                articles.append(
                    {
                        "title": title,
                        "link": link,
                        "summary": entry.get("summary", "暂无摘要").strip(),
                        "content": extract_entry_content(entry).strip(),
                        "published": entry.get("published", "未知时间").strip(),
                        "source": source_name or rss_url,
                    }
                )

            logger.info(f"成功从 {rss_url} 抓取 {len(articles)} 篇文章")
            return articles

        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            if attempt < MAX_RETRIES - 1:
                logger.warning(
                    f"抓取 {rss_url} 时发生网络错误（第 {attempt + 1}/{MAX_RETRIES} 次）: {e}"
                )
                await asyncio.sleep(2 ** attempt)
            else:
                logger.error(f"抓取 {rss_url} 重试耗尽: {e}")
        except Exception as e:
            logger.error(f"解析 {rss_url} 时发生错误: {e}")
            return []

    return []


async def fetch_sources_async_node(state: AgentState) -> AgentState:
    logger.info("开始并发抓取新闻源...")
    start_time = datetime.now()

    config = state.get("config", {})
    sources = config.get("sources", [])
    settings = config.get("config", {}) or {}

    max_per_source = int(settings.get("max_articles_per_source", DEFAULT_MAX_ARTICLES))
    timeout = int(settings.get("timeout_seconds", DEFAULT_TIMEOUT))
    user_agent = settings.get("user_agent", DEFAULT_USER_AGENT)
    max_concurrency = int(settings.get("max_concurrency", DEFAULT_MAX_CONCURRENCY))

    if not sources:
        logger.warning("未在配置中找到新闻源")
        state["raw_articles"] = []
        return state

    semaphore = asyncio.Semaphore(max_concurrency)
    all_articles: List[Dict] = []

    async with aiohttp.ClientSession() as session:

        async def fetch_with_semaphore(source: Dict) -> List[Dict]:
            async with semaphore:
                return await fetch_one_rss(
                    session,
                    source.get("url", "").strip(),
                    source_name=source.get("name", ""),
                    timeout=timeout,
                    max_articles=max_per_source,
                    user_agent=user_agent,
                )

        tasks = [
            fetch_with_semaphore(source)
            for source in sources
            if source.get("url", "").strip()
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)

    for res in results:
        if isinstance(res, BaseException):
            logger.warning(f"某个新闻源抓取异常: {res}")
            continue
        all_articles.extend(res)

    cost = (datetime.now() - start_time).total_seconds()
    logger.info(f"抓取完成：共获取 {len(all_articles)} 篇原始文章 | 耗时: {cost:.2f}s")

    state["raw_articles"] = all_articles
    return state
