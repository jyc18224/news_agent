import importlib
import time

import news_agent.nodes.classify as classify_mod
import news_agent.utils.cache as cache_mod
from news_agent.intent import detect_intent, extract_topic
from news_agent.nodes.dedup import dedup_node
from news_agent.nodes.fetch_async import extract_entry_content
from news_agent.utils.cleaner import clean_articles_node
from news_agent.storage import search_articles, upsert_articles


# ---------- 意图识别 ----------


def test_topic_intent_without_marker_keyword():
    # 修复：“AI 芯片新闻” 不应被误判为日报
    assert detect_intent("AI 芯片新闻") == "topic_search"
    assert detect_intent("比特币最新行情") == "topic_search"


def test_generic_daily_intent_still_works():
    assert detect_intent("看今天新闻") == "daily_briefing"
    assert detect_intent("今天有什么新闻") == "daily_briefing"
    assert detect_intent("看今日简报") == "daily_briefing"


def test_extract_topic_strips_stopwords():
    topic = extract_topic("AI 芯片新闻")
    assert "新闻" not in topic
    assert "AI" in topic


# ---------- 正文提取 ----------


def test_extract_entry_content_prefers_content_block():
    entry = {"content": [{"value": "正文内容"}], "summary": "摘要"}
    assert extract_entry_content(entry) == "正文内容"


def test_extract_entry_content_falls_back_to_summary():
    assert extract_entry_content({"summary": "只有摘要"}) == "只有摘要"
    assert extract_entry_content({}) == ""


# ---------- 去重 ----------


def test_dedup_node_fuzzy_matching():
    state = {
        "raw_articles": [
            {"title": "OpenAI 发布 GPT-5 模型"},
            {"title": "OpenAI 发布 GPT5 模型"},  # 高相似度
            {"title": "谷歌发布新芯片"},
        ]
    }
    result = dedup_node(state)
    titles = [a["title"] for a in result["deduped_articles"]]
    assert len(titles) == 2


# ---------- 清洗 ----------


def test_clean_articles_preserves_content_and_source():
    state = {
        "deduped_articles": [
            {
                "title": "t",
                "summary": "<b>s</b>",
                "content": "<p>c</p>",
                "source": "src",
                "link": "http://x/1",
            }
        ]
    }
    art = clean_articles_node(state)["cleaned_articles"][0]
    assert art["content"] == "c"
    assert art["summary"] == "s"
    assert art["source"] == "src"


# ---------- 分类分批 ----------


def test_classify_batch_splits_into_batches(monkeypatch):
    calls = []

    def fake_chat(prompt, **kwargs):
        n = prompt.count("标题:")
        calls.append(n)
        return ("[" + ", ".join(['"科技"'] * n) + "]", {})

    monkeypatch.setattr(classify_mod, "chat", fake_chat)
    monkeypatch.setattr(classify_mod, "get_category_cache", lambda t: None)
    monkeypatch.setattr(classify_mod, "set_category_cache", lambda t, c: None)

    articles = [{"title": f"标题{i}"} for i in range(60)]
    result = classify_mod.classify_batch(articles)

    assert len(result) == 60
    assert all(a["category"] == "科技" for a in result)
    assert calls == [25, 25, 10]


# ---------- 缓存 TTL / 版本 ----------


def test_cache_ttl_expiry(tmp_path, monkeypatch):
    monkeypatch.setenv("NEWS_AGENT_CACHE_PATH", str(tmp_path / "cache.json"))
    monkeypatch.setenv("NEWS_AGENT_CACHE_TTL_SECONDS", "1")
    importlib.reload(cache_mod)

    cache_mod.set_summary_cache("标题", "摘要")
    assert cache_mod.get_summary_cache("标题") == "摘要"

    time.sleep(1.2)
    assert cache_mod.get_summary_cache("标题") is None

    cache_mod.clear_all_cache()


def test_cache_resets_on_legacy_format(tmp_path, monkeypatch):
    cache_path = tmp_path / "cache.json"
    cache_path.write_text(
        '{"summary": {"t": "v"}, "category": {}, "category_summary": {}}',
        encoding="utf-8",
    )
    monkeypatch.setenv("NEWS_AGENT_CACHE_PATH", str(cache_path))
    importlib.reload(cache_mod)

    assert cache_mod.get_summary_cache("t") is None
    cache_mod.clear_all_cache()


# ---------- 文章索引 ----------


def test_upsert_and_search_articles(tmp_path):
    db_path = tmp_path / "articles.db"
    articles = [
        {
            "link": "http://a.com/1",
            "title": "AI 芯片新闻",
            "summary": "关于芯片",
            "content": "芯片正文",
            "source": "src",
            "published": "2026-01-01",
        },
        {
            "link": "http://a.com/2",
            "title": "体育新闻",
            "summary": "足球",
            "content": "比赛",
            "source": "src",
            "published": "2026-01-01",
        },
    ]
    assert upsert_articles(articles, db_path=db_path) == 2
    # 重复写入应被唯一键忽略
    assert upsert_articles(articles, db_path=db_path) == 0
    assert len(search_articles(db_path=db_path)) == 2
