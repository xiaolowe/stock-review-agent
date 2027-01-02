# 变更日志

记录用户可见或工程行为上的变化，按日期倒序。文档分工见 [`docs/documentation.md`](documentation.md)。数字明细见
[`docs/metrics.md`](metrics.md)，面试叙事见
[`docs/interview-notes.md`](interview-notes.md)；git log 保留原始提交历史。

## 2027-01-02

### 数据与检索

- **个股档案 `get_stock_dossier`**：一次返回基本信息、涨停历史、题材位置/强度/资金、个股资讯、公告研报和归因卡，缺失区块放 `missing`。
- **个股资讯缓存**：新增 `fetch/stock_news.py`，抓最近 5 日涨停池个股近 7 天媒体资讯（本次 180 只、814 条）；`get_stock_news` 工具返回标题/媒体/链接/片段，并区分点名与顺带提及。
- **公告类型检索**：`get_disclosures` 支持 `announcement_type`，按调研/问询/增减持/回购/诉讼/业绩/解禁/重组过滤，并返回类型计数。
- **涨停归因卡**：新增 `analysis/limitup_attribution.py`，输出封板、公告、题材资讯时间线、同题材未涨停对照和启发式分类（Markdown 显示中文、JSON 保留代码）；新增 `get_limitup_attribution` 只读工具，报告见 `docs/limitup-attribution.md`。
- **研报 PDF 全文兜底**：详情页摘要少于 1,200 字时尝试 PDF，抽全文最多 20,000 字；`--refresh-reports` 可分批升级历史正文。
- **K 线/代码列表换源**：K 线优先腾讯 → 新浪 → 东财兜底；全市场代码优先新浪 → 东财兜底，东财兜底走节流。
- **节流熔断**：`em_throttle` 增加空响应/`success=0`/连接失败识别，连续 5 次失败冷却 300 秒，并输出请求统计。

- **东财请求统一节流**：新增 `fetch/em_throttle.py`，全局最小间隔 1 秒 + 0.1–0.5 秒抖动、
  最多 2 个并发；公告、资讯、列表、题材搜索统一接入，抓取 worker 降到 1–2。
- **修复资讯正文嵌套 `div` 截断**：`ContentBody` 现在按 div 层级取完整内容，不再在图片位置提前结束。
- **回填结果**：公告正文 459/459、资讯正文 740/741；公告/研报总正文 1,922 条。

### 自用研究

- 新增 `analysis/backtest_limitup.py`：涨停次日溢价回测，支持 close 和 auction 两种入场口径，
  输出 JSON/Markdown 报告到 `data/decision/`（生成物不入库）。
- 首轮结论：close 口径假设涨停封板价可买入，失真；12 月 auction 口径大部分超额消失，
  仅 2 板子集小样本略正，不进入 Phase 2。报告见
  [`docs/backtest-limitup.md`](backtest-limitup.md)。

### 评测与产品

- RAG 提示词增加“每条带数字/事实的结论后直接跟来源链接”；逐条 RAG claim 引用覆盖 93.5%、工具 claim 标注 100%；表格强制来源列，
  口径排除检索窗口和免责声明。
- 聊天页新增「功能说明」弹窗：每日复盘、题材分析、个股与盘面、消息与原文四块能力，
  附示例问题和边界说明。

## 2027-01-02

- 反馈候选 → 金标草稿：`agent.feedback_candidates --golden-out` 输出 `status=draft` 的 JSON，
  不自动进评测；人工补 steps/期望值后放入 `eval/golden/feedback.json`，由 `build_golden.py` 合并。
  使用流程见 [`docs/feedback-golden.md`](feedback-golden.md)。

## 2027-01-01

- 公告/研报正文片段：新增 `fetch/disclosure_text.py`，API 为空时回退 PDF；
  `get_disclosures` 增加 `snippets`，RAG 5/5、确定性 106/106。
- 资讯正文片段：新增 `fetch/news_text.py`，`get_theme_news` / `get_market_news`
  增加 `snippets`，返回开头段落和相关片段。
- 差评反哺：新增 `agent.feedback_candidates`，差评去重、分类、建议工具，
  管理页可导出评测候选。
- RAG 评测扩展：来源计数、引用支持率、忠实度、recall@k、无答案判定、
  逐条 claim 引用覆盖。
- 管理页增加最近 7 天用量看板和提问/能力缺口看板。
- 新增 `get_theme_strength` 与 `get_classification` 工具，工具总数 33。
