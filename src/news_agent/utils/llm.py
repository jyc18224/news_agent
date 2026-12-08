import os
import time

from openai import OpenAI

from news_agent.utils.logger import logger


_client: OpenAI | None = None

DEFAULT_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"
DEFAULT_MODEL = "qwen-turbo"


def get_client() -> OpenAI:
    """惰性构造 OpenAI 客户端，避免在 import 阶段因缺少 API Key 抛错。"""
    global _client
    if _client is None:
        _client = OpenAI(
            api_key=os.getenv("DASHSCOPE_API_KEY"),
            base_url=os.getenv("DASHSCOPE_BASE_URL", DEFAULT_BASE_URL),
        )
    return _client


def chat(
    prompt: str,
    *,
    model: str = DEFAULT_MODEL,
    max_tokens: int = 500,
    temperature: float = 0.3,
) -> tuple[str, dict]:
    """统一 LLM 调用入口，返回 (文本, token 用量)，并记录耗时与用量日志。"""
    start = time.perf_counter()
    resp = get_client().chat.completions.create(
        model=model,
        temperature=temperature,
        max_tokens=max_tokens,
        messages=[{"role": "user", "content": prompt}],
    )

    usage: dict = {}
    if getattr(resp, "usage", None):
        u = resp.usage
        usage = {
            "prompt_tokens": getattr(u, "prompt_tokens", 0),
            "completion_tokens": getattr(u, "completion_tokens", 0),
            "total_tokens": getattr(u, "total_tokens", 0),
        }

    text = resp.choices[0].message.content.strip() if resp.choices else ""
    logger.info(
        "LLM %s 调用完成 | tokens=%s | 耗时=%.2fs",
        model,
        usage,
        time.perf_counter() - start,
    )
    return text, usage
