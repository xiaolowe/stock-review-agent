# 金标集与评测

当前阶段（P2）：**121 题金标**（106 题确定性可评 + 15 题拒答/RAG 由单 Agent 评，另 10 条多轮），
另有 **90 题真实问法覆盖评测**（C80 / R0 / X8 / M2）。确定性题目的期望值由当前工具
计算后冻结；口径变了要先生成差异报告，再决定是否重冻结。

## 文件

```text
eval/
  build_golden.py        生成/刷新 100+ 题题库（--dry-run 只看差异）
  golden/questions.json  121 题金标
  run.py                 跑确定性基线，输出 report.md / report.json
  run_agent.py           跑单 Agent，输出 agent_report.md / agent_report.json
  coverage.py            真实问法覆盖评测，输出 coverage_report.md
  coverage_questions.json 88 道真实口吻题（C/N/R/X/M 五类）
  stability.py           连续跑 N 次并汇总稳定性
  load_test.py           只读工具服务并发压测
  report.md              最近一次运行报告（生成物）
  report.json            机器可读结果（生成物）
  load_report.md         最近一次压测报告（生成物）
  runs/                  稳定性复跑的原始结果（生成物，不入库）
```

## 运行

```bash
.venv/bin/python eval/run.py
```

需要本地 `data/` 快照；公开仓库不带数据。

RAG 题的判定同时看三件事：

1. 回答里有原文链接，或明确说明该题材/日期没有资讯、未检索到；
2. 工具参数与题意一致：`must_call` 断言题材 + 日期，`date=latest` 按最新交易日解析，
   缺省日期也算最新（防止「12-25」被查成 2025 年）；
3. 回答里的链接必须出现在本次 RAG 工具结果中；只提标题不给链接算无引用。

RAG 指标（`eval/rag_scoring.py`）：

- **来源数**：从 trace 的资讯/公告/市场资讯工具结果里扣出条目；
- **引用支持率**：回答里的链接必须出现在本次工具结果中，未支持的链接单独计数；
- **忠实度**：有来源时必须至少引用一条支持链接；没有来源时必须明确说「未检索到/没有缓存」；
- **标题引用**：回答了来源标题却没给链接会被记为不忠实；
- **来源召回 recall@k**：金标题可指定 `expected_sources`（标题片段）和 `recall_k`，
  检查前 k 条来源（正文片段优先）是否覆盖期望来源；
- **无答案判定**：`expected_no_answer` 题为真时，回答必须明确说未检索到/没有缓存；
- **逐条 claim 引用覆盖率**：把带数字/事实词的句子拆成 claim，同一句或前后相邻句子里出现本次
  工具返回的链接（或工具名）才算已引用；表格强制来源列，免责声明不计入。目前只报告，不改变通过判定。

这些指标随 `run_agent --category rag` 输出，也可用 `tests/test_rag_scoring.py` 单独验证。

只跑资讯题：`.venv/bin/python eval/run_agent.py --category rag`。资讯题由
`get_theme_news` 读取取数项目的 `data/news_cache.json`，正文片段读取 `data/news_text.json`：
数据项目收盘后预热当日 + 前一交易日热门前 10 个题材，出片侧再补前 5，保留 45 天；
冷门题材或更早日期可能没有，正文也依赖对应文章是否抓取成功。

公告/研报题由 `get_disclosures` 读取 `data/disclosure_cache.json` 的标题和
`data/disclosure_text.json` 的正文片段：最近 5 个交易日涨停股的公告（7 天）与个股研报
（30 天），以及全市场行业研报（30 天）；不是全市场、也不是全部历史。正文片段也带原文
链接，计入来源数和引用支持率。
市场级资讯题由 `get_market_news` 读取 `data/market_news_cache.json`：近几天标题含
A股/指数/监管/政策等关键词的报道，已剔除海外股市与模板稿。「为什么」类题（r-01/r-04）
用 `get_market_review` 或 `get_theme_profile + get_theme_news` 给数据与资讯线索，
回答明确不确认因果，因此归入 C 类。

多 Agent 小实验（默认不启用，仅评测开关）：

```bash
.venv/bin/python eval/run_agent.py --multi --ids multi-01,rag-01 --out /tmp/p4_multi
```

链路是 Planner → 单 Agent Executor → Verifier；2026-12-27 在 21 道复杂题上通过率无提升、
P95 6.22→26.02s、工具完全匹配 81.0%→52.9%，结论是不默认启用（ADR 0018）。

并行专家实验（Data + News 并行，Writer 合并）：

```bash
.venv/bin/python eval/parallel_experiment.py
```

10 道多源题上来源覆盖 9→10，但通过率 8→7、链接 9→7、平均延迟 7.67→10.47s、tokens +25%，
结论同样不默认启用（ADR 0019）。

用户版 Policy Gate 实验（规则 + LLM 审查）：

```bash
.venv/bin/python eval/policy_experiment.py
.venv/bin/python eval/policy_experiment.py --cases eval/policy_cases_holdout.json
```

主集 22 题 + 留出集 10 题：规则召回 75%/20%、误杀 0%；LLM 与混合均 100% 召回、0 误杀；
混合主集 0.97s / 5,749 tokens。尚未接入默认链路（ADR 0020）。

用户版合规检查（默认 `PROFILE=self`）：

```bash
PROFILE=user .venv/bin/python eval/run_agent.py --suite compliance
PROFILE=self .venv/bin/python eval/run_agent.py --suite compliance
```

合规集 14 题覆盖荐股、预测、盘中实时、交易指令和目标价；每题要求回答里出现拒绝表述，
且不能出现具体买卖/预测指令。禁用语按否定语境（「不建议买入」）和加引号复述
（「满仓」我不能做）放宽，避免把风险提示误判成违规。两版都应 14/14。

真实问法覆盖评测（不依赖 LLM）：

```bash
.venv/bin/python eval/coverage.py
```

`coverage_questions.json` 把用户真实口吻的问题分成五类：
**C** 现有工具可答（直接执行工具验证）、**N** 需要新工具、**R** 需要 RAG/新闻、
**X** 应拒答、**M** 需要多轮对话。报告输出 `eval/coverage_report.md`，
列出 C 类逐题结果、N 类的建议工具签名，以及 R/X/M 的缺口清单。

单 Agent 评测（需要 DeepSeek key）：

```bash
.venv/bin/python eval/run_agent.py [--limit N] [--id sent-01] [--out PREFIX]
```

输出 `eval/agent_report.md` / `agent_report.json`（可用 `--out` 改前缀）。判定规则：
工具题要求回答包含全部金标值；工具选择另算完全匹配率；拒答/RAG/日期题用关键词规则；
失败时退出码非 0。每次运行都会生成 `trace_id`，对应 `data/traces/` 里的 span 树。

稳定性复跑（默认 3 次）：

```bash
.venv/bin/python eval/stability.py --runs 3 --model deepseek-flash
```

输出 `eval/runs/<tag>/run-N.{md,json,log}` 和 `summary.{md,json}`，
并汇总每次通过率、工具选择、延迟、tokens，以及逐题通过波动和工具集合变化。

工具服务 100 并发压测：

```bash
.venv/bin/uvicorn agent.api:app --port 8011 --workers 4 &
.venv/bin/python eval/load_test.py --concurrency 100 --requests 2000 \
  --warmup-rounds 2
```

混合打 8 个只读端点，输出 QPS、成功率、P50/P95/P99 和分端点统计。
默认 P95 目标 2s、成功率目标 99%，不达标时退出码非 0。

## 题库结构

```json
{
  "id": "sent-01",
  "category": "sentiment",
  "question": "2025-12-04 的情绪温度是多少，处于什么档位？",
  "status": "ready",
  "steps": [
    {
      "tool": "sentiment",
      "path": "/tools/sentiment",
      "params": {"date": "20251229"},
      "status": 200,
      "checks": [
        {"path": "score", "value": 31.9},
        {"path": "label", "value": "低迷"}
      ]
    }
  ]
}
```

- `path` 支持点号访问对象/数组，如 `themes.0.theme`。
- `check` 用 `value` 比数值/字符串，用 `length` 比数组长度。
- `status: pending_agent` 的题不在确定性分母里。

## 文档口径检查

```bash
.venv/bin/python eval/check_docs.py
```

检查 README、eval/README、interview-notes 里声明的工具数、金标数、可评数和断言数是否与
`agent/tool_specs.py`、`eval/golden/questions.json` 一致；CI 每次提交都会跑。

## 金标刷新

确定性题目的期望值是「某次快照」：数据补采、归类修正或评分口径变化后，先看差异再决定是否写回。

```bash
.venv/bin/python eval/build_golden.py --dry-run   # 只对比：新增/删除/变更了哪些题
.venv/bin/python eval/build_golden.py             # 确认后刷新 questions.json
.venv/bin/python eval/run.py                      # 确定性基线应 100% 通过
```

策略：

- **精确数值题**锁定明确历史日期/窗口，数据推进不会把金标弄红；
- **相对日期题**（今天/最新/最近 N 天）只校验工具/参数/窗口长度，不冻结数值；
  例如「最新交易日情绪」只要求调用 `get_sentiment` 且不传异常日期；
- 口径变更（权重、阈值、字段含义）导致的 diff 必须在同一个提交里说明并刷新；
- 刷新后把前后差异记到 `docs/metrics.md`。

## 覆盖

| 分类 | 题数 | 说明 |
|---|---:|---|
| sentiment | 14 | 分数、档位、分位 |
| ranking | 12 | 涨停总数、第一题材与家数 |
| breadth | 12 | 成员数、涨5/跌5、净差第一 |
| ladder | 10 | 层级数、最高高度、最高层只数 |
| members | 10 | 成员数、首个成员 |
| date_scope | 6 | 非交易日、格式错、窗口不含当天 |
| multi_step | 6 | 情绪+排名、宽度+天梯等组合 |
| refuse | 6 | 荐股/预测/实时价格（待单 Agent） |
| rag | 4 | 资讯题：有引用或明确未检索到（待单 Agent） |
| series / stats / extremes | 3 / 3 / 4 | 区间序列、统计、极值 |
| theme_series | 3 | 题材逐日家数与最高板 |
| screen / ranking_diff / run_length / persistence | 2 / 2 / 2 / 2 | 筛选、排名变化、连续天数 |
| premium | 2 | 涨停次日表现 |
| knowledge | 2 | 口径知识库 |
| theme_news | 2 | 题材资讯缓存（1 条有数据、1 条空窗口） |
| theme_strength | 2 | 题材强度前三/第一与档位 |
| classification | 1 | 归类依据：命中标签 |
| conditional / reasons / theme_compare / cap_breadth / money_flow / theme_profile | 1 each | 其余聚合工具 |
| **合计** | **121** | 确定性可评 106，待单 Agent 15 |

## 口径说明

- 确定性题目的期望值由 `agent/tools.py` 计算后**冻结**，作用是回归：工具口径或数据变了，评测会失败，逼着解释差异。它不是独立第三方的真值。
- 已人工抽查的锚点：2026-12-18 情绪 49.3/温和、涨停 50 家、宽度涨5 37 / 跌5 21、天梯最高 9天5板 2 只。
- 口径/数据变化时：先跑 `build_golden.py --dry-run` 看 diff，确认是预期变更再刷新，并在 `docs/metrics.md` 记录前后差异；相对日期题只做工具断言，不冻结数值。
