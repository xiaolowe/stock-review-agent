# ADR 0003：OpenTelemetry trace 与工具层 TTL 缓存

- **状态**：Accepted
- **日期**：2026-12-19（P1 稳定性与压测）
- **相关**：`agent/tracing.py`、`agent/tools.py`、`agent/api.py`、`eval/load_test.py`

## 背景

Agent 答错时，很难判断是模型选错工具、工具参数错、工具报错，还是步数耗尽。
另一方面，100 并发压测第一次 2000 请求 5 分钟没跑完，服务 CPU 99%：每个请求
都重新解析 21k 行快照，最新交易日的 `breadth` 还会重复触发腾讯行情补缺。

## 决策

### Trace

- 用 OpenTelemetry span 树：`agent.run → agent.step → llm.chat / tool.*`。
- 默认写本地 JSONL（`data/traces/spans-YYYYMMDD.jsonl`），设置
  `OTEL_EXPORTER_OTLP_ENDPOINT` 时额外批量推 OTLP（Langfuse/Jaeger）。
- HTTP 响应头返回 `X-Trace-Id`，把一次请求和整棵 span 树对上。
- span 记录模型、token、工具参数、成功/失败、耗时、返回字节数；不记录原始行情。

### 缓存

- 工具层对日级结果做 300 秒 TTL 缓存（`TOOLS_CACHE_TTL`）。
- 同一 key 加锁只算一次，避免 100 并发缓存穿透。
- 每个 worker 在 lifespan 启动阶段预热 `summary`，多进程都有缓存。
- HTTP 服务用 4 worker；同步线程池上限从 40 提到 200。

## 备选方案

- **直接接 Langfuse SDK**：功能全，但绑定厂商；OTel 更通用，Langfuse 也接受 OTLP。
- **不缓存，加机器/worker**：CPU 仍被重复解析打满，加机器只是线性烧钱。
- **Redis 共享缓存**：多机部署更合适；当前单机多 worker 用进程内缓存足够。
- **调到 5 步解决截断**：只推迟问题；选择“步数耗尽后禁用工具、强制收口回答”。

## 代价

- Trace 是同步 JSONL 写入，压测时本身有开销；更高 QPS 应换 BatchSpanProcessor
  或采样。
- 缓存最多让日更数据延迟 5 分钟可见；需要立即刷新时重启服务或调小 TTL。
- 多 worker 各有一份缓存，内存随 worker 数增加；换多机时要考虑共享缓存。

## 证据

- Trace 单测覆盖 span 父子关系、成功/失败状态、关闭开关和 `X-Trace-Id`。
- 缓存后 100 并发 2000 请求：11.31s，QPS 176.8，P95 1.49s，P99 2.21s，
  成功率 100%；分端点 P95 均低于 1.72s。
- 单 worker 在 100 并发时约 104–150 QPS，是主要瓶颈。

## 何时重审

- 多机部署：缓存换 Redis，trace 换集中采集。
- QPS 超过 500：JSONL 改批量/采样，或把 trace 下沉到网关。
- 数据需要秒级新鲜：缓存改成文件 mtime 失效，或加主动刷新接口。
