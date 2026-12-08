# NewsAgent

NewsAgent 是一个面向个人和团队的 AI 新闻早报 Agent。它从多个 RSS 新闻源抓取内容，自动完成去重、清洗、分类、单篇摘要与分类综述，生成 Markdown 日报并可通过邮件推送；同时提供 HTTP API、Web 控制台和命令行入口。

## 核心能力

- **完整新闻流水线**：基于 LangGraph `StateGraph` 编排 9 个节点——异步并发抓取 RSS → 标题去重（精确 + 模糊）→ 文本清洗 → AI 分类 → 单篇摘要 → 分类综述 → Markdown 日报 → 可选邮件推送。
- **意图识别与分流**：HTTP 入口自动区分「看今日简报」与「查某主题」两类请求，分别进入日报生成流程与主题检索流程。
- **主题检索**：实时抓取新闻并写入本地 SQLite 文章索引，检索时结合历史文章按关键词相关性评分排序，无命中时给出友好提示。
- **健壮性**：单个 RSS 源失败不会中断整条链路，网络错误自动重试，并有并发上限控制。
- **成本与上下文控制**：分类、摘要、分类综述三个 LLM 环节均带本地缓存（TTL 默认 24 小时）；分类分批调用、编辑推荐与摘要输入做长度截断，控制 token 消耗。
- **可观测与持久化**：日志轮转 + 请求 ID + 各环节耗时统计；可选 Langfuse 链路追踪；SQLite 持久化任务历史与节点级执行记录。

技术栈：Python 3.11、FastAPI + uvicorn、LangGraph、aiohttp + feedparser、阿里云百炼 DashScope 兼容接口（qwen-turbo）、SQLite、Docker。

## 快速开始

### 安装

需要 Python 3.11+，建议使用 [uv](https://docs.astral.sh/uv/) 管理依赖：

```bash
git clone https://github.com/jyc18224/news_agent.git
cd news_agent
uv sync
```

### 无密钥演示

不配置 API Key、邮箱即可生成一份产品示例日报（不访问网络、不调用模型）：

```bash
uv run python main/demo_product.py
```

运行后生成 `examples/demo_report.md`。

### 配置环境变量

```bash
cp .env.example .env
```

按需填写 `.env`：

| 变量 | 必填 | 说明 |
| :--- | :--- | :--- |
| `DASHSCOPE_API_KEY` | 日报流程必需 | 阿里云百炼 qwen-turbo 的 API Key |
| `EMAIL_SENDER` / `EMAIL_AUTH_CODE` / `EMAIL_TO` | 否 | 163 SMTP 邮件推送 |
| `LANGFUSE_ENABLED` / `LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY` / `LANGFUSE_HOST` | 否 | 开启 Langfuse 链路追踪 |
| `NEWS_AGENT_DB_PATH` | 否 | SQLite 数据库路径，默认 `data/news_agent.db` |
| `NEWS_AGENT_CACHE_PATH` | 否 | 本地缓存文件路径，默认 `data/cache.json` |
| `NEWS_AGENT_CACHE_TTL_SECONDS` | 否 | 缓存有效期（秒），默认 86400 |
| `NEWS_AGENT_LOG_DIR` | 否 | 日志目录，默认 `logs` |

新闻源在 `config/sources.yaml` 中配置，默认接入 OpenAI Blog、Hacker News 和 TechCrunch AI；`config` 段可调整单源抓取条数、超时、User-Agent 与并发上限。

> 说明：主题检索与无密钥演示不调用 LLM，因此无需 `DASHSCOPE_API_KEY`；只有日报流程需要。

### 运行 Web 服务

```bash
uv run uvicorn news_agent.api:app --port 8000 --env-file .env
```

访问：

- Web 控制台：http://localhost:8000
- API 文档：http://localhost:8000/docs
- 健康检查：http://localhost:8000/health

如需让局域网其他设备访问，请加上 `--host 0.0.0.0`，并确认防火墙放行 `8000` 端口。

### 命令行运行

推荐使用安装后的 `news-agent` 命令（会写入任务历史与追踪）：

```bash
# 生成今日简报（禁止发送邮件）
uv run news-agent -q "看今日简报" --no-send

# 主题检索
uv run news-agent -q "查一下 AI Agent"

# 自定义报告输出位置
uv run news-agent -q "看今日简报" --no-send --output report.md

# 邮件发送前要求 Y/N 确认
uv run news-agent -q "看今日简报" --confirm-email
```

等价地，也可以使用模块方式：`uv run python -m news_agent -q "看今日简报" --no-send`。

历史遗留的脚本入口 `main/run_graph.py`（`uv run python main/run_graph.py`）仍可直接运行流水线，但不会写入任务历史或 Langfuse 追踪。`main/auto_run.py` 可作为定时任务包装入口，配合 cron、systemd timer 或云调度器使用。

## HTTP API

| 方法 | 路径 | 说明 |
| :--- | :--- | :--- |
| GET | `/` | Web 控制台 |
| GET | `/health` | 健康检查 |
| GET | `/api/demo` | 获取内置演示日报 |
| POST | `/api/agent/run` | 运行 Agent，自动识别意图 |
| GET | `/api/tasks` | 查询历史任务 |
| GET | `/api/tasks/{task_id}` | 查询任务详情 |

请求体支持 `query`、`send_email` 和 `confirm_email`，其中 `send_email` 默认 `false`。

```bash
curl -X POST http://localhost:8000/api/agent/run \
  -H "Content-Type: application/json" \
  -d '{"query":"看今日简报","send_email":false}'
```

主题检索示例：

```bash
curl -X POST http://localhost:8000/api/agent/run \
  -H "Content-Type: application/json" \
  -d '{"query":"查一下 AI Agent","send_email":false}'
```

## 部署

### Docker

```bash
docker build -t news-agent .
docker run --rm -p 8000:8000 \
  -e DASHSCOPE_API_KEY=your_key \
  news-agent
```

需要邮件、Langfuse 等更多配置时，使用 Docker Compose：

```bash
docker compose up --build
```

### Render 与 Railway

项目根目录包含 `render.yaml` 和 `railway.toml`，选择 Dockerfile 构建，按 `.env.example` 配置环境变量即可；服务健康检查路径为 `/health`。

> 注意：Render / Railway 免费层的文件系统为临时盘，容器重启后 `data/`（SQLite 与缓存）、`logs/`、`report/` 会被清空。如需持久化任务历史，请在平台为 `/app/data` 挂载持久卷。

## 项目结构

```text
main/
  run_graph.py              # 旧脚本入口（直接运行流水线）
  demo_product.py           # 无密钥演示日报
  auto_run.py               # 定时任务包装入口
src/news_agent/
  cli.py                    # 命令行入口（news-agent 命令）
  __main__.py               # python -m news_agent 入口
  api.py                    # FastAPI 服务与 Web 入口
  service.py                # 业务服务层（意图分流、日报/主题检索编排）
  graph.py                  # LangGraph 工作流装配
  state.py                  # 状态定义
  intent.py                 # 意图识别
  config.py                 # 配置加载
  storage.py                # SQLite 持久化（任务、文章索引、节点记录）
  observability.py          # Langfuse 链路追踪
  nodes/
    fetch_async.py          # 异步并发抓取 RSS
    dedup.py                # 标题去重
    classify.py             # AI 分类
    summarize.py            # 单篇摘要、分类综述、额外校验
    report.py               # Markdown 日报生成
    send.py                 # 邮件推送
  utils/
    cleaner.py              # 文本清洗
    cache.py                # 本地缓存（TTL）
    llm.py                  # 统一 LLM 客户端
    logger.py               # 日志配置（轮转 + 请求 ID）
  web/index.html            # Web 控制台
config/sources.yaml         # RSS 新闻源与抓取配置
examples/demo_report.md     # 示例日报
tests/                      # 自动化测试
Dockerfile                  # 容器镜像
docker-compose.yml          # 本地容器编排
render.yaml                 # Render 部署配置
railway.toml                # Railway 部署配置
```

## 测试

```bash
uv run pytest tests/
```

测试覆盖配置解析、运行环境、文本清洗、标题去重（含模糊去重）、正文提取、意图识别、分类分批、缓存 TTL、文章索引、SQLite 持久化、邮件发送、HTTP API 与产品演示输出。
