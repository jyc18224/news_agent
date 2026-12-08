import json
import os
import time
from pathlib import Path

from news_agent.utils.logger import logger

PROJECT_ROOT = Path(__file__).resolve().parents[2]

DEFAULT_TTL_SECONDS = 86400  # 24 小时
DEFAULT_CAPACITY = 1000
CACHE_VERSION = 1

CACHE_FILE = Path(
    os.getenv("NEWS_AGENT_CACHE_PATH", str(PROJECT_ROOT / "data" / "cache.json"))
)

SECTIONS = ("summary", "category", "category_summary")


def _ttl() -> int:
    try:
        return int(os.getenv("NEWS_AGENT_CACHE_TTL_SECONDS", DEFAULT_TTL_SECONDS))
    except ValueError:
        return DEFAULT_TTL_SECONDS


def _empty() -> dict:
    return {
        "_version": CACHE_VERSION,
        "summary": {},
        "category": {},
        "category_summary": {},
    }


def load_cache() -> dict:
    if not CACHE_FILE.exists():
        return _empty()

    try:
        data = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return _empty()

    # 旧格式（无 _version）或版本不匹配则整体重置
    if not isinstance(data, dict) or data.get("_version") != CACHE_VERSION:
        return _empty()

    for key in SECTIONS:
        if key not in data or not isinstance(data[key], dict):
            data[key] = {}
    return data


def save_cache(cache_data: dict) -> None:
    try:
        CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = CACHE_FILE.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(cache_data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        os.replace(tmp, CACHE_FILE)
    except Exception as e:
        logger.warning(f"保存缓存失败: {e}")


cache = load_cache()


def _is_valid(entry) -> bool:
    """校验条目是否为 {v, t} 新格式且在 TTL 内。"""
    if not isinstance(entry, dict) or "v" not in entry:
        return False
    ts = entry.get("t", 0)
    if not isinstance(ts, (int, float)):
        return False
    return (time.time() - ts) <= _ttl()


def _read(section: str, key: str):
    entry = cache.get(section, {}).get(key)
    return entry["v"] if _is_valid(entry) else None


def _write(section: str, key: str, value: str) -> None:
    section_data = cache.setdefault(section, {})
    section_data[key] = {"v": value, "t": int(time.time())}

    # 容量上限：超限按写入时间淘汰最旧条目
    if len(section_data) > DEFAULT_CAPACITY:
        overflow_count = len(section_data) - DEFAULT_CAPACITY
        oldest = sorted(section_data.items(), key=lambda kv: kv[1].get("t", 0))[
            :overflow_count
        ]
        for k, _ in oldest:
            del section_data[k]

    save_cache(cache)


def get_summary_cache(title: str):
    return _read("summary", title)


def set_summary_cache(title: str, summary: str):
    _write("summary", title, summary)


def get_category_cache(title: str):
    return _read("category", title)


def set_category_cache(title: str, category: str):
    _write("category", title, category)


def get_category_summary_cache(category: str):
    return _read("category_summary", category)


def set_category_summary_cache(category: str, summary: str):
    _write("category_summary", category, summary)


def clear_all_cache():
    global cache
    cache = _empty()
    save_cache(cache)
