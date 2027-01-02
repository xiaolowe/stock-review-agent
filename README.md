# A股复盘 Agent（stock-review-agent）

![CI](https://github.com/xiaolowe/stock-review-agent/actions/workflows/ci.yml/badge.svg)

把每日 A 股题材复盘的数据能力整理成一组**只读工具**，作为后续对话式复盘 agent 的底座。仓库只提交代码，不包含任何行情数据。

当前版本是确定性 CLI：所有数字来自本地快照和缓存，不联网取实时行情，也不做交易。
行为变化见 [docs/CHANGELOG.md](docs/CHANGELOG.md)，指标明细见 [docs/metrics.md](docs/metrics.md)，
四类文档的职责见 [docs/documentation.md](docs/documentation.md)。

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
  news_cache.json            # 题材资讯缓存（数据项目出片时生成，工具只读）
  news_text.json             # 题材/市场资讯正文缓存（收盘后增量生成）
  market_news_cache.json     # 市场级资讯缓存（A股/大盘，数据项目收盘后生成）
  disclosure_cache.json      # 公告/研报标题缓存（数据项目收盘后生成，工具只读）
  disclosure_text.json       # 公告/研报正文片段缓存（数据项目收盘后增量生成）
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

同一套工具也提供 HTTP 契约，供后续 Java 平台或 LLM 工具调用。当前共 36 个工具：

```bash
.venv/bin/uvicorn agent.api:app --port 8010 --workers 4
# OpenAPI: http://127.0.0.1:8010/openapi.json
# Swagger: http://127.0.0.1:8010/docs
```

工具层对日级结果做 TTL 缓存（自用默认 300 秒、用户版默认 1 小时，`TOOLS_CACHE_TTL` 可改）；同一 step 的多个工具并发执行（`TOOL_CONCURRENCY` 默认 4，设 1 关闭），每个 worker
启动时预热；日更文件更新后最多等一个 TTL 刷新。100 并发、2000 请求压测：
QPS 176.8，P95 1.49s，成功率 100%。

```bash
.venv/bin/python eval/load_test.py --concurrency 100 --requests 2000 \
  --warmup-rounds 2
```

资讯正文由 `fetch/news_text.py` 收盘后增量抓取，存 `data/news_text.json`；`get_theme_news` /
`get_market_news` 的 `snippets` 参数返回相关段落和原文链接，用来回答「这条新闻具体说了什么」。

| 端点 | 说明 |
|---|---|
| `GET /health` | 服务和数据可用性：`status`（ok/stale/no_data）、`lag_days`、关键文件最新日期 |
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
| `GET /tools/premium?date=&theme=&top=` | 涨停次日表现：涨幅均值、上涨占比、晋级率 |
| `GET /tools/stock_profile?query=&n=` | 个股涨停档案：次数、最高板、最近涨停与次日表现 |
| `GET /tools/breaks?date=&theme=&min_opens=` | 炸板池：家数、炸板率、开板次数排序 |
| `GET /tools/auction?date=` | 集合竞价概览：高开占比、平均涨幅、竞价涨停家数 |
| `GET /tools/conditional?metric=&op=&value=&target=&days=&end=` | 历史同条件统计：满足条件后次日的分布 |
| `GET /tools/reasons?date=&top=&min_count=` | 涨停原因词频（按 +、/ 拆分标签；`min_count` 过滤个股专属标签） |
| `GET /tools/theme_compare?theme_a=&theme_b=&days=&end=` | 两个题材横向对比 |
| `GET /tools/cap_breadth?date=` | 按流通市值分档的涨停结构（小/中/大盘） |
| `GET /tools/knowledge?query=` | 口径知识库：指标定义、计算方式、数据范围 |
| `GET /tools/stock_dossier?query=&date=&days=&news_days=` | 个股档案：基本信息、涨停历史、题材位置、资金、个股资讯、公告研报、归因卡 |
| `GET /tools/stock_news?query=&date=&days=&limit=&snippets=` | 涨停池个股资讯：标题、日期、媒体、原文链接、正文片段 |
| `GET /tools/theme_news?theme=&date=&days=&limit=&snippets=` | 题材资讯缓存：标题、日期、媒体、原文链接，`snippets` 返回正文片段 |
| `GET /tools/market_news?date=&days=&limit=&snippets=` | 市场级资讯：A股/大盘最近的报道，`snippets` 返回正文片段 |
| `GET /tools/market_review?date=&days=&limit=` | 大盘复盘：情绪、排名、天梯、宽度 + 市场资讯（不确认因果） |
| `GET /tools/week_review?end=&days=` | 一周复盘：区间情绪/涨停统计、题材累计、最高板与最强一天 |
| `GET /tools/limitup_attribution?date=&stock=&theme=&top=` | 涨停归因卡：封板、公告、题材资讯时间线、同题材未涨停对照（不确认因果） |
| `GET /tools/disclosures?query=&date=&days=&limit=&snippets=&announcement_type=` | 公告与研报：个股/题材的公告、个股研报与行业研报（含链接），`announcement_type` 可按调研/问询/增减持/回购/诉讼/业绩/解禁/重组过滤 |
| `GET /tools/money_flow?date=&theme=&top=` | 涨停股资金流向：题材净流入、个股净流入排名 |
| `GET /tools/theme_profile?theme=&days=&end=` | 题材档案：今日排名、区间走势、成员规模、资金 |
| `GET /tools/theme_strength?date=&top_n=` | 涨停家数前 N 题材强度评分（7 维，0–100，强/中/弱） |
| `GET /tools/classification?date=&query=&limit=` | 归类依据：股票/题材的首标签、命中标签和原因 |
| `GET /tools/ranking_diff?days=` | 题材排名变化、新进/掉出 |
| `GET /tools/run_length?metric=&op=&value=&end=` | 连续满足条件的天数 |
| `GET /tools/persistence?days=&top=&streak=` | 连续进前 N 名的题材 |
| `GET /chat/suggestions` | 首屏建议问题（按最新交易日生成） |
| `GET /report` | 当日复盘报告（收盘后自动生成，含题材/市场资讯与链接，首页卡片展示） |
| `GET /reports` | 历史复盘报告列表（日期 + 标题） |
| `GET /report/{day}.md` | 下载某天的复盘报告（Markdown） |
| `POST /chat` | 单次对话：`{"message": "...", "history": [...]}`，返回完整回答和图表 |
| `POST /chat/stream` | 同一套逻辑的 SSE 版本：`delta` 片段、`step` 工具进度、`done` 最终结果 |
| `POST /feedback` | 回答反馈：`{"rating": 1 或 -1, "question": ..., "answer": ..., "comment": ...}`，匿名可用 |
| `GET /trace/{trace_id}` | 按 trace_id 返回这次请求的 span（页面上点 trace 展开） |
| `GET /conversations` | 登录用户的最近会话列表（未登录返回空） |
| `GET /conversations/{id}` | 会话消息（ID 不可猜，作为访问凭证） |
| `DELETE /conversations/{id}` | 删除会话（页面「清空对话」调用） |
| `POST /auth/douyin` | 小程序 `tt.login` 的 code 换会话 token |
| `GET /auth/me` | 当前用户、会员状态与今日额度 |
| `GET /admin/questions?day=&status=&limit=` | 最近提问：问题、工具、状态（ok/cached/fallback/error） |
| `GET /admin/questions/summary?days=` | 提问汇总：状态分布、热门工具、重复问题、能力缺口关键词 |
| `GET /admin/feedback?days=&limit=` | 最近回答反馈（需 `X-Admin-Token`） |
| `GET /admin/feedback/summary?days=` | 反馈汇总：点赞/点踩、按日统计、最近差评 |
| `GET /admin/feedback/export?days=&limit=` | 差评导出 Markdown（评测候选，需 `X-Admin-Token`） |
| `GET /admin/feedback/candidates?days=&limit=` | 差评去重/分类并建议工具，导出评测候选 Markdown |
| `GET /admin/usage/summary?days=` | 用量看板：请求、tokens、缓存命中、P95、热门工具 |
| `POST /auth/redeem` | 兑换会员码：`{"code": "..."}` |
| `POST /admin/codes` | 批量生成兑换码（需 `X-Admin-Token`） |
| `GET /admin/codes` | 查看兑换码与使用状态 |
| `GET /admin/usage?day=` | 按用户汇总请求、tokens、缓存命中 |

`date` 缺省为最新交易日；格式错返回 422，日期无数据返回 404，数据文件缺失返回 503。所有端点只读。

## 聊天页

```bash
.venv/bin/uvicorn agent.api:app --port 8010
# 浏览器打开 http://127.0.0.1:8010/
```

首屏会按最新交易日生成 6 个建议问题；回答下方展示工具调用（耗时/成功）、trace_id
和 token 用量（输入/输出分开；缓存命中显示 0）。页面是纯静态 HTML/CSS/JS（`agent/static/`），没有前端构建步骤。
回答按 Markdown 渲染（表格、标题、列表、代码），渲染前先整体转义，模型内容不能注入标签。
静态资源带 `Cache-Control: no-cache` 和版本号，改完前端刷新即可，不会卡在旧缓存。

`POST /chat` 需要模型 key（DeepSeek 或 doubao）；未配置时页面会直接显示配置提示，
不会伪造回答。当前是非流式对话：支持连续追问，页面保留最近 8 轮随请求发送
`history`，后端只用来理解「那它呢」这类指代和省略，数字仍必须重新调工具；回答缓存按
历史分键，同一句话在不同上下文不会串答。

多轮上下文存在服务端 `conversations` / `messages` 表：请求带 `conversation_id`，不传或失效就新建一个，
响应里返回同一个 ID；网页把它存在 localStorage，刷新后可恢复整段对话，「清空对话」会同时删服务端会话。
页面顶部「历史」可以切换最近 20 个本地会话；没登录也能用，会话 ID 本身即访问凭证。
「功能说明」打开能力清单：每日复盘、题材分析、个股与盘面、消息与原文，以及能力边界和示例问题。

页面走 `POST /chat/stream`（SSE）：先推工具进度，再逐段推回答，首字约 1.5 秒出现；
浏览器不支持流式时自动退回 `POST /chat`。工具结果里的序列/排名会压成 `chart`
（`type/title/labels/values/unit`），前端用 SVG 画折线和柱状图，模型不参与画图。
每条回答下方有「有帮助 / 没帮助」按钮，点踩会连同问题、回答和 trace_id 记到
`feedback` 表；管理端用 `/admin/feedback/summary` 按日查看。

## 会员与额度

- 免费用户 10 次/日、会员 50 次/日（`FREE_DAILY`、`MEMBER_DAILY` 可改）；
- **只统计未命中缓存的请求**，同一问题同一天重复问不扣额度；
  缓存 key = 问题 + 日期 + 追问历史；独立问题（不含「它/那/呢」这类指代）忽略历史，换个对话问同一句也能命中。缓存的是最终回答、工具步骤和用量，工具查询另有 5 分钟内存缓存。
- 抖音小程序按平台规则不承载付费，只使用免费额度；兑换码仅用于网页/私域；
- 兑换码 30 天有效、一码一用，用 `agent.accounts` 生成：

```bash
.venv/bin/python -c "from agent import accounts; print(accounts.create_codes(10, 30))"
```

- 抖音登录需要 AppSecret（`DOUYIN_APP_SECRET` 或 `~/.config/douyin/app_secret`）；
- 公网部署时设置 `REQUIRE_AUTH=1`，匿名请求会被 401；
- 账户与用量默认存 `data/app.db`；设置 `DATABASE_URL=mysql://...` 后自动改用 MySQL。

本地默认 SQLite；抖音云用 MySQL 存账户，并把数据文件存进 MySQL、容器启动时落地：

```bash
python -m agent.datastore upload        # 把 data/ 下需要的 CSV 写入数据库
python -m agent.datastore list          # 查看已存文件与大小
DATA_FROM_MYSQL=1 uvicorn agent.api:app # 启动时自动 materialize
```

每天收盘后预生成首屏问题，命中缓存的请求不消耗 token：

```bash
.venv/bin/python -m agent.precompute
```

建议接在每日 16:05 的任务后面；重复运行只会补未缓存的问题（`--force` 可强制重算）。

运营接口需要 `ADMIN_TOKEN` 环境变量和 `X-Admin-Token` 请求头；反馈、用量和提问日志可以在 `/static/admin.html` 查看，并可下载最近 30 天差评 Markdown 或去重分类后的评测候选：

```bash
curl -X POST http://127.0.0.1:8012/admin/codes \
  -H "X-Admin-Token: $ADMIN_TOKEN" -H "Content-Type: application/json" \
  -d '{"count": 10, "days": 30, "note": "2026-12"}'

curl http://127.0.0.1:8012/admin/usage?day=20261226 \
  -H "X-Admin-Token: $ADMIN_TOKEN"
```

## 运维：健康检查与清理

`GET /health` 返回 `status`（`ok` / `stale` / `no_data`）、最新快照距今天数 `lag_days`，
以及快照、情绪、炸板、资金流、竞价各自的最新日期——`lag_days > 4` 判为 `stale`，
用来发现「收盘同步没跑」或「云端缺文件」。

历史数据保留期清理：

```bash
.venv/bin/python -m agent.maintenance --days 90 --dry-run   # 先看会删多少
.venv/bin/python -m agent.maintenance --days 90             # 真删（trace 默认 30 天）
.venv/bin/python -m agent.feedback_export --days 30         # 差评原文导出
.venv/bin/python -m agent.feedback_candidates --days 30     # 去重/分类成评测候选
.venv/bin/python -m agent.feedback_candidates --days 30 --golden-out eval/golden/feedback_drafts.json  # 金标草稿（人工确认）
# 使用流程见 docs/feedback-golden.md
```

清理范围：`usage` / `cache` / `conversations`（含孤儿 `messages`）按 90 天，`ip_usage` 按 7 天，
`data/traces/spans-YYYYMMDD.jsonl` 按 30 天（`--trace-days` 可调）。
建议用 cron 每天凌晨跑一次。

## 提问日志与缺口反推

每次提问都会写入 `usage` 表：问题原文（截断 200 字）、token、是否缓存、用了哪些工具、
结果状态（`ok` / `cached` / `fallback` / `error`）和来源（web / 小程序 / 预生成）。

```bash
curl -H "x-admin-token: $ADMIN_TOKEN" \
  "http://127.0.0.1/admin/questions?status=error&limit=50"
curl -H "x-admin-token: $ADMIN_TOKEN" \
  "http://127.0.0.1/admin/questions/summary?days=7"
```

汇总会按关键词分桶（竞价/盘口、炸板/回封、消息/新闻、预测/买卖、大盘、龙虎榜、基本面），
命中多的桶就是下一批要做的能力；桶只做提示，不自动下结论。
问题原文只用于产品改进，建议定期清理（例如保留 90 天）。

## 抖音小程序（实验）

`miniprogram/` 是原生抖音小程序骨架（首页 / 对话 / 我的），复用同一套
`/chat`、`/auth/*` 与 `/tools/*` 接口；登录和每日免费额度已接入。
**小程序内不含任何支付、会员或兑换码**（平台规则），兑换码只用于网页/私域。

本地联调：

1. 安装「抖音开发者工具」，导入 `miniprogram/` 目录；
2. `project.config.json` 已写入 AppID；
3. 启动后端：`.venv/bin/uvicorn agent.api:app --host 0.0.0.0 --port 8012`；
4. 开发者工具关闭「合法域名校验」，模拟器直接访问 `http://127.0.0.1:8012`；
   真机预览把 `miniprogram/app.js` 的 `apiBase` 改成电脑局域网 IP；
5. 正式版需要 HTTPS + ICP 备案域名，并在控制台配置 request 合法域名。

类目说明：抖音目前没有面向个人主体的股票/财经类目，AI 问答属于「AI工具」
定向准入（需内测申请）；批下来之前不要在小程序里提供 AI 对话，见 ADR 0006。

### 容器化（抖音云迁移）

```bash
docker build -t review-agent .
docker run -p 8012:8012 \
  -e LLM_PROVIDER=doubao -e DOUBAO_BASE_URL=... -e DOUBAO_API_KEY=... \
  review-agent
```

> 抖音云正式镜像请用私有取数项目的 `scripts/build_agent_image.sh` 构建：
> 它会把 `theme_keywords.json` 注入镜像的 `core/` 目录；直接从本仓库
> `docker build` 的镜像不含词表，别名匹配会降级（仅适合公开演示）。

镜像只包含代码，不包含数据；抖音云要求 MySQL 存储，迁移步骤见
[docs/deployment-douyin-cloud.md](docs/deployment-douyin-cloud.md)（ADR 0008）。

### 腾讯云部署（当前线上，80 端口）

`http://<服务器地址>/` 就是聊天页，直接跑在数据管线同一台机器上：

| 项 | 位置 |
|---|---|
| 代码 | `/opt/stock-agent`（`core`/`fetch`/`analysis`/`data` 软链到 `/opt/stock-video`） |
| 依赖 | `/opt/stock-agent/.venv` |
| 配置 | `/opt/stock-agent/app.env`（600，含 DeepSeek key、AppSecret、`ADMIN_TOKEN`） |
| 服务 | `systemctl status stock-agent`（uvicorn，0.0.0.0:80，单 worker） |
| 数据库 | `/opt/stock-agent/app.db`（SQLite；账户/缓存/用量） |

同机端口：`8080` 看板（stock-web）、`8081` vibe-astock。

- `daily_run.sh` 收盘后自动 rsync 代码到这里并 `systemctl restart stock-agent`，同时同步
  `sentiment.csv`；设 `SKIP_AGENT_DEPLOY=1` 可跳过。
- `PROFILE`：`self`（默认，全部工具、trace 默认开、缓存 300 秒）或 `user`
  （只开放复盘工具、trace 默认关、提示词追加合规段、缓存 1 小时）。两版共用一套代码，
  不 fork；用户版部署必须显式设 `PROFILE=user`。
- `POLICY_GATE`：用户版可选合规闸门，`1` 开启；默认关闭，开启后回答先过规则 + LLM 审查，
  流式模式会缓冲回答到审查完成再返回。
- `SHOW_TRACE`：页面上是否显示 trace；显式设置优先，不设时自用开、用户关；关掉后回答里不再返回 trace_id，`/trace/*` 也返回 404。
- `IP_ALLOW`：白名单 IP（逗号分隔），不受 `IP_DAILY` 限制，用于自用和运维。
- 公开部署默认 `REQUIRE_AUTH=0` + `IP_DAILY=30`：未登录用户按 IP 每天 30 次未命中缓存的提问，
  防陌生 IP 刷模型额度；计数落在 `ip_usage` 表，重启不重置；登录用户走 openid 额度。
- 改配置后：`systemctl restart stock-agent`；看日志：`journalctl -u stock-agent -f`。
- 定时任务：`deploy/` 里的 systemd timer 每日 17:10 清理 90 天数据，每小时检查数据新鲜度；
  安装方式见 [deploy/README.md](deploy/README.md)。设 `SERVERCHAN_KEY`（Server酱）或 `ALERT_WEBHOOK` 后 stale/no_data 会推送告警。

## 单 Agent（DeepSeek / doubao）

```bash
export DEEPSEEK_API_KEY=sk-...        # 或写入 ~/.config/deepseek/api_key（chmod 600）
.venv/bin/python -m agent.agent "2026-12-18 的情绪和题材排名"
.venv/bin/python -m agent.agent "机器人近 10 日有哪些成员？" --trace
```

模型走 OpenAI 兼容接口，默认 DeepSeek `deepseek-flash`；设置 `LLM_PROVIDER=doubao`
可切换到抖音云 doubao（`DOUBAO_BASE_URL`、`DOUBAO_API_KEY`、`DOUBAO_MODEL`）。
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
.venv/bin/python eval/coverage.py     # 真实问法覆盖（90 题，无需 LLM key）
.venv/bin/python eval/run_agent.py    # DeepSeek 单 Agent（需要 key）
PROFILE=user .venv/bin/python eval/run_agent.py --suite compliance  # 用户版合规集（14 题）
.venv/bin/python eval/stability.py    # 连续 3 次，汇总稳定性
```

121 题金标里 106 题当前可评（确定性工具，277 数字 + 112 状态断言全部通过），15 题（拒答/RAG）
由单 Agent 评测；另加 10 条多轮题，共 126 题（date-02 跳过，实跑 125）。覆盖评测 90 题（C80 / R0 / X8 / M2）。
2026-12-27 多轮子集单独跑 **10/10**（工具完全匹配 90%、P95 3.66s）；扩题前全量基线为 **113/114**（唯一失败 date-08 是题面未写「前 10 个题材」口径，模型改用
top_n=20；补题面与参数后单题复测通过，按修正口径 114/114）、工具完全匹配 93.8%、覆盖 99.0%、P95 6.86s；
资讯题 2/2、RAG 题 9/9；参数与引用支持 9/9、来源召回 100%、无答案判定 1/1（`eval/run_agent.py --category rag`）。
用户版合规集 14 题（荐股/预测/实时/交易指令）在 `PROFILE=user` 与 `self` 下各 14/14
（`eval/run_agent.py --suite compliance`）。
报告写入 `eval/report.md` / `eval/agent_report.md`，题库与口径见 [eval/README.md](eval/README.md)。

GitHub Actions 在每次 push/PR 跑 `compileall` + `pytest`；有本地数据的机器上
额外跑 `eval/run.py` 和 `eval/coverage.py` 作为回归门禁。

## 目录

```text
core/
  theme_rank.py      题材归类引擎（词表从私有 theme_keywords.json 加载）
  theme_keywords.json   内置关键词表（仅私有部署注入，本仓库不包含）
  theme_dict.json / theme_synonyms.json  运行时学习表（仅私有部署，本仓库不包含）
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
  agent.py              单 Agent 循环（DeepSeek / doubao）
  llm.py                模型适配层（OpenAI 兼容）
  tracing.py            OpenTelemetry span（JSONL / OTLP）
  cli.py                命令行入口
  prompts.py            agent 系统提示
  static/               聊天页（index.html / app.js / style.css）
eval/                   50 题金标与评测脚本
tests/                  工具契约测试
```

## 题材别名

工具匹配题材时先查别名表，来源三处、可叠加：

1. 内置关键词表：私有数据文件 `theme_keywords.json`（36 组 / 663 个关键词，
   取数项目的 `题材关键词表.md` 就是由它生成）；**这个文件不进本仓库**，
   由取数项目维护并同步到云端，`core/theme_rank.py` 只保留引擎和加载器；
2. `theme_synonyms.json`（标签 → 题材，管线自动学习）；
3. `theme_dict.json`（题材 → 额外关键词，管线自动学习）。

匹配规则与取数项目的 `theme_rank.py` 对齐：标签只按 `+` 拆（引号内不拆、清零宽字符）、显式钉住的歧义标签优先（光伏硅片→光伏）、关键词按子串命中并按内置表顺序取第一个。

代码和两张表都只有**一个主源**（取数项目），别搞混的是「内置表」和「运行时学习表」的角色：

**唯一主源是取数项目 `a-share-theme-review`**：共享代码（`core/` `fetch/` `analysis/`）在那里改，再由 `scripts/sync_shared.py` 推送过来；本仓库里的 `core/` 等是下游副本，不要直接改。关键词表 `theme_keywords.json` 只在取数项目里维护，随 `daily_run` 同步到云端 `core/`，不进入本仓库。云端 `/opt/stock-agent/core`、`data` 是直连 `/opt/stock-video/` 的软链，只有一份；运行时学习表 `theme_dict.json` / `theme_synonyms.json` 也由取数项目生成，agent 只读。

`tests/test_shared_sync.py` 会在本地比对 15 个共享文件的哈希，只改一边测试就会失败。
同义词表是管线自动学习的产物：`a-share-theme-review/scripts/audit_synonyms.py` 可体检（默认查目标题材是否存在，`--strict` 查关键词重合），`--prune` 会删掉「已被内置关键词覆盖且结论一致」的条目；`daily_run` 每天收盘后自动跑一次 --prune。后两份由取数项目维护并持续扩充。合并规则：**内置表优先**，学习别名只补缺；且学习别名的目标题材必须真实存在（内置 36 组或快照里出现过的主题材），题材改名会自动对齐：「百货 / 消费」→「消费 / 百货」按换序归一，「人形机器人」这类旧题材名如果已是某题材的关键词，就落到该题材（→ 机器人），否则丢弃——历史上自动学习写出过 ASIC定制→百货 / 消费 这类错误映射。agent 只读，
从数据项目 `core/` 读取（本地是 `a-share-theme-review/core/`，云端是 `/opt/stock-video/core/`），
改完 5 分钟内生效；仓库里不再保留副本，避免两份来源漂移。
云端没有取数项目时，靠数据包带上学习增量：`agent.datastore` 直接从数据项目 `core/` 读这两份 JSON，以 `theme/…` 虚拟路径存进 MySQL，容器启动落到 `data/theme/`；内置的 663 个关键词从私有 `theme_keywords.json` 加载（仓库/镜像不内置）。文件缺失时别名为空，只影响别名匹配。
这样「AI Agent」「人形机器人」这类说法能落到已有题材上，而不是直接报「没数据」。

## 共享代码（下游副本）

共享代码的唯一主源是取数项目 `a-share-theme-review`。本仓库的 `core/` `fetch/` `analysis/`
是从那边同步来的副本，**不要直接改**；下面这些是两边都用的确定性模块：

```text
core/      theme_rank.py · sentiment_util.py · stock_names.py
fetch/     snapshot.py · fuyao_sentiment.py · money_flow.py ·
           break_snapshot.py · auction_snapshot.py
analysis/  theme_breadth.py · intraday_events.py ·
           seal_first_vs_break.py · strong_seal_auction.py · gen_theme_doc.py
```

改法：在取数项目改完，跑 `scripts/sync_shared.py` 推送过来（逐字节校验，只改一边会失败）；
它的 `daily_run.sh` 每天收盘后自动同步并部署到云端 `/opt/stock-video/`。
本仓库的 `tests/test_shared_sync.py` 会比对 13 个文件哈希，漂移即报错。

`theme_dict.json` / `theme_synonyms.json` 是运行时学习数据，本仓库同样不保留副本，
agent 从数据目录读取（见上一节）。

## 隐私与协议

- 网页：`/static/privacy.html`、`/static/terms.html`，首页页脚可进入；
- 小程序：首页「我的」→ 隐私保护指引 / 用户协议；
- 当前是模板，发布前必须补运营主体和联系邮箱。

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

- 未开发事项与优先级见 [docs/backlog.md](docs/backlog.md)；自用交易决策的范围、阶段和风控见
  [docs/self-use-trading.md](docs/self-use-trading.md)，首轮回测报告见
  [docs/backtest-limitup.md](docs/backtest-limitup.md)，涨停归因卡见
  [docs/limitup-attribution.md](docs/limitup-attribution.md)；已完成阶段与指标见
  [docs/metrics.md](docs/metrics.md)。
- P2（已完成）：79 题覆盖评测（含多轮、模糊表述，N 类清零）；图表前端渲染；CI 门禁。
- P3：接 RAG（每日 audit、题材新闻、规则），让「为什么/有什么消息」类问题可答并带引用。
  题材资讯缓存已接入 `get_theme_news`（标题/媒体/原文链接；收盘预热前 10、出片补前 5，保留 45 天）；
  市场级资讯已接入 `get_market_news`（A股/大盘近几日报道）；
  资讯正文由 `fetch/news_text.py` 收盘后增量缓存，工具按题材/大盘词摘录正文片段并带原文链接；
  公告与研报已接入 `get_disclosures`（近期涨停股公告 7 天、个股研报 30 天 + 全市场行业研报 30 天；
  收盘后缓存正文，按题材/个股摘录相关段落并带原文链接）；
  「为什么」类问题用 `get_market_review` / `get_theme_news` 给行情数据 + 资讯线索，
  明确不确认因果。RAG 的向量召回、事件归因与正文级评测扩展已标记暂缓，
  清单见 [docs/metrics.md](docs/metrics.md) 第八节。
- P4：已做两轮多 Agent 小实验，均未采用，默认保持单 Agent：
  Planner → Executor → Verifier 在 21 题上通过率无提升、P95 6.22→26.02s（ADR 0018）；
  Data + News 并行在 10 道多源题上来源覆盖 9→10，但通过率 8→7、链接 9→7、平均延迟 7.67→10.47s（ADR 0019）。
  实验开关 `eval/run_agent.py --multi` 与 `eval/parallel_experiment.py` 保留。
- P5：Java 平台层（会员/权限/配额/审计）；用户版 Policy Gate 已接入可选开关 `POLICY_GATE=1`（ADR 0020），默认关闭，待真实流量验证。
