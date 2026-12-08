from datetime import datetime
from collections import defaultdict

from news_agent.config import PROJECT_ROOT
from ..utils.logger import logger
from ..utils.llm import chat


def pick_editor_recommend(articles: list) -> str:
    if not articles:
        return "暂无推荐内容。"

    # 上下文裁剪：只取前 15 篇，每条摘要截断到 100 字，避免 prompt 无界膨胀
    news_text = ""
    for idx, art in enumerate(articles[:15]):
        summary = (art.get("summary") or "")[:100]
        news_text += (
            f"{idx + 1}. 标题：{art.get('title', '')}\n摘要：{summary}\n\n"
        )

    prompt = f"""你是资深的新闻编辑。请从以下新闻列表中选出一条最有价值的新闻，并给出简洁的推荐理由（30-60字）。
格式要求：
推荐：【新闻标题】
理由：...

新闻列表：
{news_text}
"""
    try:
        recommendation, _ = chat(
            prompt, model="qwen-turbo", max_tokens=200, temperature=0.3
        )
        return recommendation
    except Exception as e:
        logger.error(f"生成编辑推荐失败: {e}")
        return "无法生成推荐。"


def generate_markdown_report(state: dict) -> str:
    articles = state.get("classified_articles", [])
    category_summary = state.get("category_summary", {})
    today = datetime.now().strftime("%Y-%m-%d")

    grouped = defaultdict(list)
    for art in articles:
        cat = art.get("category", "其他")
        grouped[cat].append(art)

    md = f"# AI 新闻简报 {today}\n\n"
    md += f"📊 今日抓取总量：{len(articles)} 篇\n\n"

    for cat, items in grouped.items():
        md += f"## 【{cat}】 ({len(items)} 篇)\n\n"

        summary = category_summary.get(cat, {}).get("summary", "暂无汇总摘要。")
        md += f"📝 类别综述：{summary}\n\n"

        md += "| 标题 | 摘要 |\n"
        md += "| :--- | :--- |\n"
        for art in items:
            title = art.get("title", "无标题").replace("|", " ").replace("\n", " ")
            summary = art.get("summary", "无摘要").replace("|", " ").replace("\n", " ")
            md += f"| {title} | {summary} |\n"
        md += "\n"

    md += "---\n\n# 🎯 编辑推荐\n\n"
    md += pick_editor_recommend(articles) + "\n"

    report_dir = PROJECT_ROOT / "report"
    report_dir.mkdir(exist_ok=True)
    filename = report_dir / f"news_daily_{today}.md"
    try:
        filename.write_text(md, encoding="utf-8")
        logger.info(f"Markdown 报告已生成：{filename}")
    except Exception as e:
        logger.error(f"保存报告文件失败: {e}")

    return md


def report_node(state: dict) -> dict:
    logger.info("正在生成最终报告...")
    start_time = datetime.now()

    report_content = generate_markdown_report(state)

    cost = (datetime.now() - start_time).total_seconds()
    logger.info(f"报告生成完成 | 耗时: {cost:.2f}s")

    return {"report": report_content}
