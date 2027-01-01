# ADR 索引

| 编号 | 决策 | 状态 |
|---|---|---|
| [0001](0001-java-python-split.md) | Java 平台 + Python 数据/Agent 双层架构 | Accepted |
| [0002](0002-readonly-tool-contract.md) | 只读工具契约：FastAPI + Pydantic + OpenAPI | Accepted |
| [0003](0003-otel-trace-and-cache.md) | OpenTelemetry trace 与工具层 TTL 缓存 | Accepted |
| [0004](0004-range-trend-tools.md) | 区间/趋势聚合放在工具层，不让模型自己算 | Accepted |
| [0005](0005-static-chat-mvp.md) | 聊天页 MVP 用静态页面 + 单轮 /chat，不引入前端构建 | Accepted |
| [0006](0006-douyin-miniprogram-skeleton.md) | 抖音小程序先做原生骨架，类目未定不提交 | Accepted |
| [0007](0007-membership-codes-and-quota.md) | 会员用兑换码交付，额度只计未命中缓存的问题 | Accepted |
| [0008](0008-douyin-cloud-migration.md) | 抖音云迁移采用模型适配 + 存储适配，本地开发路径不变 | Accepted |
| [0009](0009-miniprogram-free-only.md) | 小程序不承载付费，付费留在网页/私域 | Accepted |
| [0010](0010-multiturn-history.md) | 多轮追问由前端携带历史，缓存按历史分键 | Accepted |
| [0011](0011-streaming-and-charts.md) | 流式用 SSE，图表由后端给数据点、前端画 SVG | Accepted |
| [0012](0012-self-and-user-profiles.md) | 自用版与用户版共用一套代码，用 profile 区分 | Accepted |
| [0013](0013-server-side-conversations.md) | 多轮会话存服务端，客户端只持会话 ID | Accepted |
| [0014](0014-single-source-data-repo.md) | 共享代码与关键词表统一以取数项目为主源 | Accepted |
| [0015](0015-news-cache-rag.md) | 题材资讯用缓存检索，不引入向量库 | Accepted |
| [0016](0016-disclosure-cache.md) | 公告与研报用收盘缓存检索 | Accepted |
| [0017](0017-market-news-cache.md) | 市场级资讯用收盘缓存检索 | Accepted |
| [0018](0018-multi-agent-experiment.md) | 多 Agent 先做可退出的小实验 | Rejected（未达标） |
| [0019](0019-parallel-specialists.md) | 并行 Data + News 实验 | Rejected（未达标） |
| [0020](0020-policy-gate.md) | 用户版合规闸门用「规则 + LLM 审查」 | Accepted（可选开关，默认关闭） |
| [0021](0021-parallel-tool-calls.md) | 单 Agent 同一 step 的工具并发 | Accepted（默认开启，可关闭） |
| [0022](0022-disclosure-body-snippets.md) | 公告/研报正文做收盘缓存与片段检索 | Accepted |
| [0023](0023-news-body-snippets.md) | 资讯正文做收盘缓存与片段检索 | Accepted |
| [0024](0024-eastmoney-throttle.md) | 东财请求统一节流与降并发 | Accepted |

写新 ADR 时复制任意一篇，编号递增；状态用 Proposed / Accepted / Rejected / Superseded。
