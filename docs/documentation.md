# 文档分工

更新：2027-01-02。目标是同一件事只在一个地方维护，其他文档只引用，不复制。

## 四个核心文档

| 文档 | 管什么 | 不管什么 | 更新时机 |
|---|---|---|---|
| [`docs/CHANGELOG.md`](CHANGELOG.md) | 发生了什么行为/功能变化，按日期倒序 | 详细指标表、面试故事、代码 diff | 每个用户可见或工程行为变化 |
| [`docs/metrics.md`](metrics.md) | 变化带来的数字：基线、目标、实际值、限制 | 功能叙事、方案取舍、面试话术 | 有可量化结果时，先写这里 |
| [`docs/interview-notes.md`](interview-notes.md) | 哪些变化值得面试讲：背景、选择、失败、代价 | 全量流水账、重复维护另一套数字 | 有值得讲的决策或失败时 |
| `git log` | 原始提交历史：每次提交改了什么、为什么 | 完整项目叙事、指标汇总 | 每次提交 |

一句话：

- **CHANGELOG**：发生了什么
- **metrics**：带来了什么数字
- **interview-notes**：哪件事值得讲、怎么讲
- **git log**：代码层面到底改了哪几行

## 写作规则

1. **数字以 `metrics.md` 为准。** CHANGELOG 和 interview-notes 只引用，不另起一套口径；
   发现数字冲突时，先改 metrics，再同步引用。
2. **CHANGELOG 一行一件事。** 写清“改了什么、影响是什么”；不贴大段指标表，不展开方案对比。
3. **metrics 一行一个可测结果。** 至少包含日期、事项、基线/目标（可选）、实际值、限制。
   没有数字的功能也可以记在 CHANGELOG，但不要硬造 metrics 行。
4. **interview-notes 只留高信号内容。** 一个决策/失败/取舍写成一张价值卡或一条主线；
   不要把 metrics 的每一行都搬过去。
5. **git log 不承担叙事。** 提交信息写“为什么改”，详细背景放 CHANGELOG / ADR / failure-cases。
6. **不重复维护。** 同一事实只在一个主文档详细写，其他文档用链接或一句引用。

## 一次功能完成的推荐顺序

1. 代码 + 测试
2. 有数字：先写 `docs/metrics.md`
3. 行为变化：写 `docs/CHANGELOG.md`
4. 值得面试讲：再写 `docs/interview-notes.md`（没有就不写）
5. 有架构取舍：补 `docs/adr/`
6. 有失败复盘：补 `docs/failure-cases.md`
7. 提交 git，提交信息只写为什么

## 其它文档

- [`docs/backlog.md`](backlog.md)：还没做/待验证的事项和优先级，不是历史。
- [`docs/adr/`](adr/)：架构决策记录，一篇一个决策。
- [`docs/failure-cases.md`](failure-cases.md)：线上/评测失败的详细复盘。
- [`docs/self-use-trading.md`](self-use-trading.md)：自用交易决策的范围、阶段和风控。
- [`docs/backtest-limitup.md`](backtest-limitup.md)：回测首轮的方法、结果和限制。
- [`docs/feedback-golden.md`](feedback-golden.md)：差评候选到金标草稿的生成、确认、合并流程。
