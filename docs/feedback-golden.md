# 差评 → 金标草稿使用说明

## 1. 生成草稿

先在网页对回答点踩并写备注，然后：

```bash
cd stock-review-agent
.venv/bin/python -m agent.feedback_candidates --days 30 \
  --golden-out eval/golden/feedback_drafts.json
```

草稿里每个问题都是 `status: draft`，包含：

- `question`、`category`、`suggested_tool`
- `comments`、`trace_ids`、`last_day`
- 空的 `steps`

`draft` 不参与评测；`build_golden` 也不会读取它。

## 2. 人工确认

打开 `eval/golden/feedback_drafts.json`，逐条判断：

- 问题是否值得进金标
- 分类和工具是否正确
- 是否需要补日期、题材、股票参数
- 期望值是否可验证

### 确定性题

补 `steps`，把 `status` 改成 `ready`：

```json
{
  "id": "fb-001",
  "category": "sentiment",
  "question": "2026-12-31 的情绪温度是多少？",
  "status": "ready",
  "steps": [
    {
      "tool": "get_sentiment",
      "path": "/tools/sentiment",
      "params": {"date": "20261231"},
      "status": 200,
      "checks": [
        {"path": "score", "value": 51.1},
        {"path": "label", "value": "温和"}
      ]
    }
  ]
}
```

### RAG / 拒答题

这类题由 Agent 评，`status` 用 `pending_agent`，`steps` 留空，补 `must_call`：

```json
{
  "id": "fb-002",
  "category": "rag",
  "question": "2026-12-31 大庆华科的公告说了什么？",
  "status": "pending_agent",
  "steps": [],
  "must_call": {
    "tool": "get_disclosures",
    "args": {"query": "大庆华科", "date": "20261231"}
  },
  "expected_sources": ["股票交易异常波动"],
  "recall_k": 3
}
```

## 3. 合并进金标

**不要直接改 `questions.json`**，它会被 `build_golden.py` 重新生成覆盖。

把确认后的题目放进 `eval/golden/feedback.json` 的 `questions` 数组：

```json
{
  "version": 1,
  "note": "人工确认后的反馈金标",
  "questions": [ ... ]
}
```

然后：

```bash
.venv/bin/python eval/build_golden.py --dry-run   # 先看新增/变更
.venv/bin/python eval/build_golden.py             # 合并进 questions.json
```

`build_golden` 会把自动生成的题和 `feedback.json` 合并；重复 id 会直接报错。

## 4. 验证

```bash
.venv/bin/python eval/run.py --id fb-001
.venv/bin/python eval/run_agent.py --id fb-002
.venv/bin/python eval/check_docs.py
```

如果题目数变了，同步 README / eval README / interview-notes 里的金标数。

## 5. 规则

- 草稿不自动写金标，期望值必须人工确认
- 不把用户原回答当标准答案
- 固定日期题注意数据窗口；数据推进后按 `build_golden --dry-run` 看 diff
- 点踩样本少时，不要为了凑数把低质量问题塞进金标
