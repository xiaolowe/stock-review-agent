# A股复盘 Agent（stock-review-agent）

![CI](https://github.com/xiaolowe/stock-review-agent/actions/workflows/ci.yml/badge.svg)

把每日 A 股题材复盘的数据能力整理成一组**只读工具**，作为后续对话式复盘 agent 的底座。仓库只提交代码，不包含任何行情数据。

当前版本是确定性 CLI：所有数字来自本地快照和缓存，不联网取实时行情，也不做交易。

## 快速开始

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -r requirements-dev.txt   # 跑测试时再装
pytest -q
```

数据不随仓库提供，按下面的结构放到 `data/`（也可以软链到已有的数据目录）：

```text
data/
  limit_up_snapshots.csv     # 每日涨停快照（日期/代码/名称/涨停高度/主题材/封板时间…）
  sentiment.csv              # 每日情绪温度
  intraday/web/              # 盘中 60 秒快照（可选，用于事件表）
  auction_full/              # 9:25 全市场竞价快照（可选）
  money_flow/                # 每日资金流（可选）
```

```bash
# 数据目录不在项目内时，可建软链（不会进 git）
ln -s /path/to/your/data data
```

## 命令行

```bash
python -m agent.cli days                       # 有数据的交易日
python -m agent.cli summary --date 20261216    # 情绪 + 排名 + 天梯 + 10日涨跌
python -m agent.cli sentiment --date 20261216
python -m agent.cli ranking --date 20261216
python -m agent.cli breadth --date 20261216
python -m agent.cli ladder --date 20261216
python -m agent.cli members --theme 机器人 --date 20261216
```

输出为 JSON，字段直接可被后续 LLM 工具层消费。

## 工具服务（P1）

同一套工具也提供 HTTP 契约，供后续 Java 平台或 LLM 工具调用：

```bash
.venv/bin/uvicorn agent.api:app --port 8010 --workers 4
# OpenAPI: http://127.0.0.1:8010/openapi.json
# Swagger: http://127.0.0.1:8010/docs
```

工具层对日级结果做 300 秒 TTL 缓存（`TOOLS_CACHE_TTL` 可改），每个 worker
启动时预热；日更文件更新后最多等一个 TTL 刷新。100 并发、2000 请求压测：
QPS 176.8，P95 1.49s，成功率 100%。

```bash
.venv/bin/python eval/load_test.py --concurrency 100 --requests 2000 \
  --warmup-rounds 2
```

| 端点 | 说明 |
|---|---|
| `GET /health` | 服务和数据可用性 |
| `GET /days` | 有快照的交易日 |
| `GET /tools/sentiment?date=` | 情绪温度 |
| `GET /tools/ranking?date=` | 题材排名 |
| `GET /tools/breadth?date=` | 10 日成员涨跌 |
| `GET /tools/ladder?date=&top_n=` | 连板天梯 |
| `GET /tools/members?theme=&date=&window=` | 题材成员 |
| `GET /tools/summary?date=` | 以上四块的最小上下文 |
| `GET /tools/series?metric=&start=&end=&days=` | 区间序列（逐日情绪/涨停家数） |
| `GET /tools/extremes?metric=&n=&order=&start=&end=&days=` | 区间最热/最冷 N 天 |
| `GET /tools/stats?metric=&start=&end=&days=` | 区间均值/中位数/极值/变化 |
| `GET /tools/theme_series?theme=&start=&end=&days=` | 题材每日涨停家数与最高板 |
| `GET /tools/screen?date=&boards_min=&seal_amount_min=&theme=` | 按板数/封单筛选个股 |
| `GET /tools/ranking_diff?days=` | 题材排名变化、新进/掉出 |
| `GET /tools/run_length?metric=&op=&value=&end=` | 连续满足条件的天数 |
| `GET /tools/persistence?days=&top=&streak=` | 连续进前 N 名的题材 |
| `GET /chat/suggestions` | 首屏建议问题（按最新交易日生成） |
| `POST /chat` | 单轮对话：`{"message": "..."}` |

`date` 缺省为最新交易日；格式错返回 422，日期无数据返回 404，数据文件缺失返回 503。所有端点只读。

## 聊天页

```bash
.venv/bin/uvicorn agent.api:app --port 8010
# 浏览器打开 http://127.0.0.1:8010/
```

首屏会按最新交易日生成 6 个建议问题；回答下方展示工具调用（耗时/成功）、trace_id
和 token 用量。页面是纯静态 HTML/CSS/JS（`agent/static/`），没有前端构建步骤。

`POST /chat` 需要 DeepSeek key（同上）；未配置时页面会直接显示配置提示，
不会伪造回答。当前是单轮、非流式对话；多轮和流式留给后续阶段。

## 单 Agent（DeepSeek）

```bash
export DEEPSEEK_API_KEY=sk-...        # 或写入 ~/.config/deepseek/api_key（chmod 600）
.venv/bin/python -m agent.agent "2026-12-18 的情绪和题材排名"
.venv/bin/python -m agent.agent "机器人近 10 日有哪些成员？" --trace
```

模型走 OpenAI 兼容的 `https://api.deepseek.com/v1`，默认 `deepseek-flash`；
可用 `DEEPSEEK_MODEL`、`DEEPSEEK_BASE_URL` 覆盖。Agent 只调用 `agent/tools.py`
的只读工具，最多 4 步；达到上限后会禁用工具、强制基于已有结果回答。
未接新闻/RAG，问到原因时会明确说明数据不足。
模型名不确定时先跑 `python -m agent.agent --list-models` 看账号可用 ID。

## Trace（P1）

每次 Agent 调用都会生成一棵 OpenTelemetry span 树，默认写入
`data/traces/spans-YYYYMMDD.jsonl`：

```text
agent.run
  └─ agent.step
       ├─ llm.chat
       └─ tool.get_sentiment / tool.get_ranking / ...
```

每行是一个 span，包含 `trace_id`、`span_id`、`parent_span_id`、`duration_ms`、
`status`、`attributes` 和事件。CLI 的 `--trace` 会同时打印 `trace_id`；HTTP
服务在每个响应头返回 `X-Trace-Id`，方便把一次请求和整棵 span 树对上。

```bash
TRACE_ENABLED=0 python -m agent.agent "..."          # 关闭落盘
TRACE_DIR=/path/to/traces python -m agent.agent "..." # 改输出目录

OTEL_EXPORTER_OTLP_ENDPOINT=https://cloud.langfuse.com/api/public/otel \
OTEL_EXPORTER_OTLP_HEADERS='Authorization=Basic <base64>' \
  python -m agent.agent "..."                        # 同时推 Langfuse/Jaeger
```

Langfuse 的 OTLP 地址：EU 区 `https://cloud.langfuse.com/api/public/otel`，
US 区 `https://us.cloud.langfuse.com/api/public/otel`；header 用 public key 和
secret key 拼 Base64。key 只放环境变量，不写进仓库。

## 评测

```bash
.venv/bin/python eval/run.py          # 确定性工具基线
.venv/bin/python eval/coverage.py     # 真实问法覆盖（60 题，无需 LLM key）
.venv/bin/python eval/run_agent.py    # DeepSeek 单 Agent（需要 key）
.venv/bin/python eval/stability.py    # 连续 3 次，汇总稳定性
```

101 题金标里 91 题当前可评（确定性工具），10 题（拒答/RAG）由单 Agent 评测。
另有 60 题真实问法覆盖评测（C/N/R/X/M 五类）。2026-12-25 单 Agent 实测
**100/100**、工具完全匹配 90.4%、数字覆盖 100%、P95 6.15s（见 `docs/metrics.md`）。
报告写入 `eval/report.md` / `eval/agent_report.md`，题库与口径见 [eval/README.md](eval/README.md)。

GitHub Actions 在每次 push/PR 跑 `compileall` + `pytest`；有本地数据的机器上
额外跑 `eval/run.py` 和 `eval/coverage.py` 作为回归门禁。

## 目录

```text
core/
  theme_rank_v1.py      题材归类（关键词表 + 自动学习）
  sentiment_util.py     情绪温度
  stock_names.py        最新名称缓存（剔除 ST/退市用）
fetch/
  snapshot.py           每日涨停快照
  fuyao_sentiment.py    情绪温度数据
  money_flow.py         新浪日资金流
  break_snapshot.py     炸板池快照
  auction_snapshot.py   9:25 竞价快照
analysis/
  theme_breadth.py      题材 10 日成员涨/跌 >5% 家数
  intraday_events.py    分钟级封板/炸板事件
  seal_first_vs_break.py 首封封流 vs 炸板
  strong_seal_auction.py 强封票的竞价额/昨日成交额
agent/
  tools.py              只读查询工具
  api.py                FastAPI 工具端点（P1）
  schemas.py            Pydantic 请求/响应契约
  tool_specs.py         LLM function schema + 进程内调度
  agent.py              DeepSeek 单 Agent 循环
  tracing.py            OpenTelemetry span（JSONL / OTLP）
  cli.py                命令行入口
  prompts.py            agent 系统提示
  static/               聊天页（index.html / app.js / style.css）
eval/                   50 题金标与评测脚本
tests/                  工具契约测试
theme_dict.json         自动学到的题材
theme_synonyms.json     自动归并的同义词
```

## 共享代码主源

本仓库是**共享代码主源**。下面这些两边都要用的确定性模块只在这里改：

```text
core/      theme_rank_v1.py · sentiment_util.py · stock_names.py
fetch/     snapshot.py · fuyao_sentiment.py · money_flow.py ·
           break_snapshot.py · auction_snapshot.py
analysis/  theme_breadth.py · intraday_events.py ·
           seal_first_vs_break.py · strong_seal_auction.py · gen_theme_doc.py
```

下游 video 用 `scripts/sync_shared.py` 逐字节校验并拉平，`daily_run.sh` 每天
开跑前自动同步，随后再把同一套文件 rsync 到腾讯云 `/opt/stock-video/`。
所以 **video 仓库和云端目录里的这些文件不要手改**，否则下次日更会被覆盖。

`theme_dict.json` / `theme_synonyms.json` 是运行时自动学习的数据，不参与同步；
渲染、看板、选股策略和私有脚本只存在于 video，不在共享清单里。

改完共享代码后：

```bash
cd ../stock-assistant/video
python3 scripts/sync_shared.py --check   # 先看两端是否一致
python3 scripts/sync_shared.py           # 一致后手动拉平
```

## 文档

- [面试素材与决策记录](docs/interview-notes.md)
- [架构决策记录（ADR）](docs/adr/)
- [指标日志](docs/metrics.md)
- [失败案例集](docs/failure-cases.md)

## 口径

- 连板：只有「N天N板」（N≥2）算纯连板；「N天M板」且 N≠M 是断板反包。
- 情绪温度：涨停家数、封板率、跌停家数、二板晋级率四项分位平均。
- 题材 10 日成员：近 10 个交易日（不含当天）涨停过、归入该题材的票，按代码去重。

## 边界

- **只读**：agent 只查询和解释数据，不修改快照、不发布内容、不接交易接口。
- **不预测、不荐股**：输出是复盘数据，不构成投资建议。
- **T+1**：任何涉及交易的讨论都必须考虑 A 股 T+1。
- API key放在本机 `~/.config/` 或环境变量，不写进仓库。

## 后续

- P2：覆盖评测扩到 100+ 题（含多轮、模糊表述）；图表由前端渲染（工具只返回数据点）；加 CI 门禁。
- P3：接 RAG（每日 audit、题材新闻、规则），让「为什么/有什么消息」类问题可答并带引用。
- P4：单 Agent vs 多 Agent 的准确率/延迟/成本对比；P5：Java 平台层（会员/权限/配额/审计）。
