# 项目开发约束

详细说明见 [`docs/documentation.md`](docs/documentation.md)；这里只放每次开发都要遵守的短规则。

@docs/documentation.md

## 提交与部署

- 不擅自 `git commit` / `git push` / 部署；先说明改动并询问，一次授权只覆盖当次。
- 提交信息写清楚“为什么改”，不加 Claude 署名。
- 部署前确认目标环境、数据同步范围和回滚方式。

## 功能完成顺序

1. 代码 + 测试
2. 有数字：更新 `docs/metrics.md`
3. 有行为变化：更新 `docs/CHANGELOG.md`
4. 值得面试讲：更新 `docs/interview-notes.md`（没有就不写）
5. 有架构取舍：补 `docs/adr/`
6. 有失败复盘：补 `docs/failure-cases.md`

## 文档分工

- `docs/CHANGELOG.md`：发生了什么变化
- `docs/metrics.md`：变化带来的数字，数字以它为准
- `docs/interview-notes.md`：哪些变化值得面试讲
- `git log`：原始提交历史
- `docs/backlog.md`：未开发/待验证事项

## 验证

- 改代码后跑 `pytest`；改文档口径后跑 `eval/check_docs.py`。
- 改前端启动 preview，在桌面和 375px 移动端各看一次。
- 改数据脚本先用小样本跑通，再跑全量；注意东财节流 `fetch/em_throttle.py`。

## 产品边界

- 用户版只读、不荐股、不接交易；自用交易决策只在 `PROFILE=self`。
- 已否决的方向不擅自恢复：多 Agent 默认链路、操作规则 RAG、用户版实盘交易。
