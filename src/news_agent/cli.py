import argparse
import asyncio

from dotenv import load_dotenv

from news_agent.config import PROJECT_ROOT
from news_agent.service import route_agent_request


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="AI 自动新闻摘要 Agent")
    parser.add_argument(
        "-q",
        "--query",
        default="看今日简报",
        help="任务描述：如「看今日简报」或「查一下 AI Agent」",
    )
    parser.add_argument("--sources", default="config/sources.yaml")
    parser.add_argument("--output", default=None, help="额外将报告保存到指定路径")
    parser.add_argument(
        "--confirm-email", action="store_true", help="发送邮件前要求 Y/N 确认"
    )
    parser.add_argument("--no-send", action="store_true", help="禁止发送邮件")
    return parser


async def run(argv=None) -> None:
    args = build_parser().parse_args(argv)
    send_email = False if args.no_send else None

    result = await route_agent_request(
        query=args.query,
        confirm_email=args.confirm_email,
        send_email=send_email,
        sources_path=args.sources,
    )

    print(result.get("report", ""))
    if args.output and result.get("report"):
        output = PROJECT_ROOT / args.output
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(result["report"], encoding="utf-8")
        print(f"\n报告已保存至: {output}")


def main() -> None:
    load_dotenv()
    asyncio.run(run())


if __name__ == "__main__":
    main()
