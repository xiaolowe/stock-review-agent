# ADR 0008：抖音云迁移采用「模型适配 + 存储适配」，本地开发路径不变

- **状态**：Accepted
- **日期**：2026-12-26
- **相关**：`agent/llm.py`、`Dockerfile`、`docs/deployment-douyin-cloud.md`

## 背景

平台工单确认：个人主体做 AI 工具小程序，必须使用抖音云提供的 doubao 模型、
服务部署在抖音云容器、存储只能用抖音云内置 MySQL/MongoDB/Redis。
当前实现是 DeepSeek + 本地 CSV + SQLite，直接迁移会破坏本地开发与评测。

## 决策

- 增加 **模型适配层** `agent/llm.py`：DeepSeek 与 doubao 都走 OpenAI 兼容
  `chat/completions`，用 `LLM_PROVIDER` 切换；本地默认 DeepSeek。
- 增加 **容器化**：`Dockerfile` 只打包代码，不打包数据；抖音云上数据来自 MySQL。
- 数据与账户存储后续做「CSV/SQLite 本地默认 + MySQL 云端」双后端，接口不变。
- 在 `docs/deployment-douyin-cloud.md` 记录迁移步骤与待确认项。

## 备选方案

- **只保留 DeepSeek**：本地简单，但无法满足平台要求，小程序上不了。
- **整体重写成云原生**：一次性成本高，且本地调试和评测会被拖慢。
- **放弃小程序、只做网页**：规避迁移，但失去抖音入口。

## 代价

- 两套后端（CSV/SQLite 与 MySQL）需要同时维护，测试要覆盖两边；
- doubao 的工具调用质量与 DeepSeek 不同，101 题金标必须重跑；
- 容器无持久磁盘，trace/日志/缓存都要改成云端方案。

## 证据

- doubao 文档确认支持 `tools` / `tool_calls`，与现有 Agent 循环兼容；
- `tests/test_llm.py` 覆盖 provider 配置与 OpenAI 兼容请求；
- 本地 `LLM_PROVIDER=deepseek` 下 70 条测试通过，行为不变。
- 存储抽象完成：SQLite/MySQL 双后端；551 个数据文件 / 89.8MB 上传 1s、
  落地 0.5s，快照与情绪文件逐字节一致（72 条测试）。

## 何时重审

- 抖音云实测 doubao 后，如果质量或成本明显不合适，回到网页 + 私域方案；
- MySQL 迁移完成后，删除 CSV 后端或降级为离线导入工具；
- 有企业主体后，重新评估是否值得维护双后端。
