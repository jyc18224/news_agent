import contextvars
import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]

LOG_DIR = Path(os.getenv("NEWS_AGENT_LOG_DIR", str(PROJECT_ROOT / "logs")))
LOG_DIR.mkdir(parents=True, exist_ok=True)

_request_id: contextvars.ContextVar[str] = contextvars.ContextVar(
    "request_id", default="-"
)


class RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = _request_id.get()
        return True


_file_handler = RotatingFileHandler(
    LOG_DIR / "news_agent.log",
    encoding="utf-8",
    maxBytes=5 * 1024 * 1024,
    backupCount=5,
)
_file_handler.addFilter(RequestIdFilter())

_stream_handler = logging.StreamHandler()
_stream_handler.addFilter(RequestIdFilter())

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - [%(request_id)s] - %(levelname)s - %(message)s",
    handlers=[_file_handler, _stream_handler],
)

logger = logging.getLogger("news_agent")


def set_request_id(request_id: str) -> None:
    _request_id.set(request_id)


def clear_request_id() -> None:
    _request_id.set("-")
