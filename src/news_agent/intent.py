from __future__ import annotations


INTENT_DAILY_BRIEFING = "daily_briefing"
INTENT_TOPIC_SEARCH = "topic_search"

TOPIC_MARKERS = ("关于", "主题", "搜索", "查找", "查一下", "查一查", "分析")
DAILY_STRONG_KEYWORDS = ("简报", "日报", "早报")

# 通用停用词：剥离后若仍有实质内容，则视为主题检索（修复 "AI 芯片新闻" 误判为日报的问题）
STOP_WORDS = (
    "新闻",
    "最新",
    "今天",
    "今日",
    "现在",
    "有什么",
    "什么",
    "哪些",
    "一下",
    "看看",
    "看",
    "给我",
    "请",
    "帮我",
    "来",
    "的",
    "和",
    "与",
    "吗",
    "呢",
)


def _has_any(text: str, keywords: tuple[str, ...]) -> bool:
    return any(kw in text for kw in keywords)


def _remaining_terms(text: str) -> str:
    for word in STOP_WORDS:
        text = text.replace(word, "")
    return text.strip()


def detect_intent(query: str) -> str:
    text = (query or "").strip().lower()
    if not text:
        return INTENT_DAILY_BRIEFING

    # 1. 明确主题标记（关于/搜索/查一下/分析…）→ 主题检索
    if _has_any(text, TOPIC_MARKERS):
        return INTENT_TOPIC_SEARCH

    # 2. 明确日报标记（简报/日报/早报）→ 日报
    if _has_any(text, DAILY_STRONG_KEYWORDS):
        return INTENT_DAILY_BRIEFING

    # 3. 剥离停用词后仍有实质内容 → 主题检索（如 "AI 芯片新闻" → "ai 芯片"）
    if _remaining_terms(text):
        return INTENT_TOPIC_SEARCH

    # 4. 空 / 纯停用词（如 "看新闻"、"今天新闻"）→ 日报
    return INTENT_DAILY_BRIEFING


def extract_topic(query: str) -> str:
    text = (query or "").strip()
    for marker in ("关于", "查一下", "查一查", "搜索", "查找", "主题", "分析"):
        if marker in text:
            text = text.split(marker, 1)[-1].strip(" ：:，,。.!！?？") or text
            break

    # 剥离通用停用词，得到更干净的主题词
    for word in STOP_WORDS:
        text = text.replace(word, "")

    return text.strip() or (query or "").strip()
