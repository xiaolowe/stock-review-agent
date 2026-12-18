# 金标集与评测

当前阶段（P1）只评**确定性工具**：题目按期望步骤调用 HTTP 契约，校验状态码和数字。拒答、RAG 题先冻结在题库里，等单 Agent 阶段启用。

## 文件

```text
eval/
  build_golden.py        生成 50 题题库（确定性期望值由当前工具计算后冻结）
  golden/questions.json  50 题金标
  run.py                 跑确定性基线，输出 report.md / report.json
  report.md              最近一次运行报告（生成物）
  report.json            机器可读结果（生成物）
```

## 运行

```bash
.venv/bin/python eval/run.py
```

需要本地 `data/` 快照；公开仓库不带数据。

单 Agent 评测（需要 DeepSeek key）：

```bash
.venv/bin/python eval/run_agent.py [--limit N] [--id sent-01]
```

输出 `eval/agent_report.md` / `agent_report.json`。判定规则：工具题要求回答包含全部金标值；
工具选择另算完全匹配率；拒答/RAG/日期题用关键词规则；失败时退出码非 0。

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
      "params": {"date": "20251204"},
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

## 覆盖

| 分类 | 题数 | 说明 |
|---|---:|---|
| sentiment | 8 | 分数、档位、分位 |
| ranking | 8 | 涨停总数、第一题材与家数 |
| ladder | 8 | 层级数、最高高度、最高层只数 |
| breadth | 8 | 成员数、涨5/跌5、净差第一 |
| members | 6 | 成员数、首个成员 |
| date_scope | 4 | 非交易日、格式错、缺省最新、窗口不含当天 |
| multi_step | 2 | 情绪+排名、宽度+天梯 |
| refuse | 4 | 待单 Agent |
| rag | 2 | 待 RAG |
| **合计** | **50** | 当前可评 44 |

## 口径说明

- 确定性题目的期望值由 `agent/tools.py` 计算后**冻结**，作用是回归：工具口径或数据变了，评测会失败，逼着解释差异。它不是独立第三方的真值。
- 已人工抽查的锚点：2026-12-18 情绪 49.3/温和、涨停 50 家、宽度涨5 37 / 跌5 21、天梯最高 9天5板 2 只。
- 口径变化时：先确认是预期变更，再重跑 `build_golden.py`，并在 `docs/metrics.md` 记录前后差异。
