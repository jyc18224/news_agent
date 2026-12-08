import os
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path


DEFAULT_DB_PATH = Path(os.getenv("NEWS_AGENT_DB_PATH", "data/news_agent.db"))
PROJECT_ROOT = Path(__file__).resolve().parents[2]


def resolve_db_path(db_path: str | Path | None = None) -> Path:
    if db_path:
        return Path(db_path)
    configured = os.getenv("NEWS_AGENT_DB_PATH")
    if configured:
        return Path(configured)
    return PROJECT_ROOT / DEFAULT_DB_PATH


def get_connection(db_path: str | Path | None = None) -> sqlite3.Connection:
    path = resolve_db_path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: str | Path | None = None) -> None:
    conn = get_connection(db_path)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS task_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id TEXT UNIQUE NOT NULL,
                user_input TEXT NOT NULL,
                intent TEXT NOT NULL,
                model_output TEXT,
                duration_ms INTEGER,
                status TEXT NOT NULL,
                error_message TEXT,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS articles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                url TEXT UNIQUE NOT NULL,
                title TEXT NOT NULL,
                content TEXT,
                summary TEXT,
                category TEXT,
                source TEXT,
                published TEXT,
                fetched_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_articles_fetched_at ON articles(fetched_at)
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS steps (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id TEXT NOT NULL,
                node TEXT NOT NULL,
                status TEXT NOT NULL,
                duration_ms INTEGER,
                prompt_tokens INTEGER,
                completion_tokens INTEGER,
                total_tokens INTEGER,
                error_message TEXT,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_steps_task ON steps(task_id)
            """
        )
        conn.commit()
    finally:
        conn.close()


def new_task_id() -> str:
    return uuid.uuid4().hex[:12]


def save_task_run(
    *,
    task_id: str | None = None,
    user_input: str,
    intent: str,
    model_output: str,
    duration_ms: int,
    status: str,
    error_message: str | None = None,
    db_path: str | Path | None = None,
) -> str:
    init_db(db_path)
    task_id = task_id or new_task_id()
    created_at = datetime.now(timezone.utc).isoformat()
    conn = get_connection(db_path)
    try:
        conn.execute(
            """
            INSERT OR REPLACE INTO task_runs (
                task_id, user_input, intent, model_output, duration_ms,
                status, error_message, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                task_id,
                user_input,
                intent,
                model_output,
                int(duration_ms),
                status,
                error_message,
                created_at,
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return task_id


def list_task_runs(limit: int = 20, db_path: str | Path | None = None) -> list[dict]:
    init_db(db_path)
    conn = get_connection(db_path)
    try:
        rows = conn.execute(
            """
            SELECT task_id, user_input, intent, status, duration_ms, created_at
            FROM task_runs
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def get_task_run(task_id: str, db_path: str | Path | None = None) -> dict | None:
    init_db(db_path)
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            """
            SELECT task_id, user_input, intent, model_output, duration_ms,
                   status, error_message, created_at
            FROM task_runs
            WHERE task_id = ?
            """,
            (task_id,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def upsert_articles(articles: list[dict], db_path: str | Path | None = None) -> int:
    """按 url 唯一键写入文章索引，重复则忽略，返回新增条数。"""
    if not articles:
        return 0
    init_db(db_path)
    conn = get_connection(db_path)
    fetched_at = datetime.now(timezone.utc).isoformat()
    inserted = 0
    try:
        for art in articles:
            url = (art.get("link") or art.get("url") or "").strip()
            title = art.get("title", "").strip()
            if not url or not title:
                continue
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO articles (
                    url, title, content, summary, category, source, published, fetched_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    url,
                    title,
                    art.get("content", ""),
                    art.get("summary", ""),
                    art.get("category", ""),
                    art.get("source", ""),
                    art.get("published", ""),
                    fetched_at,
                ),
            )
            inserted += cur.rowcount
        conn.commit()
    finally:
        conn.close()
    return inserted


def search_articles(
    db_path: str | Path | None = None, max_candidates: int = 500
) -> list[dict]:
    """返回最近入库的文章候选集（含历史），供主题检索评分排序。"""
    init_db(db_path)
    conn = get_connection(db_path)
    try:
        rows = conn.execute(
            """
            SELECT url, title, content, summary, category, source, published, fetched_at
            FROM articles
            ORDER BY fetched_at DESC, id DESC
            LIMIT ?
            """,
            (max_candidates,),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def save_step(
    *,
    task_id: str,
    node: str,
    status: str,
    duration_ms: int | None = None,
    prompt_tokens: int | None = None,
    completion_tokens: int | None = None,
    total_tokens: int | None = None,
    error_message: str | None = None,
    db_path: str | Path | None = None,
) -> None:
    init_db(db_path)
    created_at = datetime.now(timezone.utc).isoformat()
    conn = get_connection(db_path)
    try:
        conn.execute(
            """
            INSERT INTO steps (
                task_id, node, status, duration_ms, prompt_tokens,
                completion_tokens, total_tokens, error_message, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                task_id,
                node,
                status,
                duration_ms,
                prompt_tokens,
                completion_tokens,
                total_tokens,
                error_message,
                created_at,
            ),
        )
        conn.commit()
    finally:
        conn.close()


def list_steps(task_id: str, db_path: str | Path | None = None) -> list[dict]:
    init_db(db_path)
    conn = get_connection(db_path)
    try:
        rows = conn.execute(
            """
            SELECT node, status, duration_ms, prompt_tokens, completion_tokens,
                   total_tokens, error_message, created_at
            FROM steps
            WHERE task_id = ?
            ORDER BY id ASC
            """,
            (task_id,),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()
