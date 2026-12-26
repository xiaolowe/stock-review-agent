# ADR 0011：流式回答用 SSE，图表由后端给数据点、前端画 SVG

- **状态**：Accepted
- **日期**：2026-12-26
- **相关**：`agent/llm.py`、`agent/agent.py`、`agent/api.py`、`agent/chart.py`、`agent/static/`

## 背景

非流式对话要等模型把整段回答生成完才返回，实测 2–6 秒才有内容；用户会以为页面卡住。
另外趋势类回答只能给表格，读图比读表快。

## 决策

- 新增 `POST /chat/stream`，用 SSE（`text/event-stream`）推三类事件：
  `delta`（回答片段）、`step`（工具调用结果）、`done`（完整回答、trace、usage、quota、chart）。
- 模型层加 `llm.chat_stream()`，逐块产出 OpenAI 兼容 chunk；`agent.run_stream()`
  在循环里拼接 `content` 和 `tool_calls`，工具阶段结束后继续流式输出最终回答。
- 页面优先走流式；服务端不支持（404/5xx/无 body）时自动退回 `POST /chat`。
- 图表不交给模型：后端扫描 trace，把 `get_series`/`get_theme_series`/`get_extremes`/
  `get_ranking` 的结果压成 `{type,title,labels,values,unit}`（最多 30 点 / 10 条），
  前端用 SVG 画折线和横向柱状图。
- 小程序保持 `POST /chat`：`tt.request` 对 SSE 支持不好，且表格本来就是纯文本。

## 备选方案

- **WebSocket**：双向、可做打字机中途打断，但服务端要维护连接状态，代理/负载均衡配置更重；
  这里只需要单向推送，SSE 足够。
- **前端解析工具 JSON 自己画图**：前端要知道每个工具的结构，工具一改就要跟着改；
  压成统一 `chart` 契约后，前端只认一种格式。
- **让模型生成图表配置**：数字可能被写错、结构不稳定，违反「数字只来自工具」的原则。

## 代价

- 同步生成器在 Starlette 线程池里跑，一个流占一个线程；并发高了要调 worker 数（当前单 worker）。
- 流式响应不能缓存「进行中」，只能结束后整体写入缓存；重复问题第二次直接返回 `done`（无 delta）。
- 需要关闭中间层缓冲（`X-Accel-Buffering: no`），否则 Nginx 一类反代会攒够才发。
- 部分兼容接口的流式 chunk 不带 `usage`，token 统计会偏小；DeepSeek/豆包当前都带。

## 证据

- 本地实测：同一问题首字约 1.5s、整段 2.3s；非流式要等完整 2–4s。
- 线上 `curl -N` 首包即为 `step` 事件，随后连续 `delta`。
- `/chat` 返回 `chart`：情绪走势 5 点折线、极值 5 条柱状；前端截图确认渲染正常。
- 新增 `tests/test_stream.py`（流式循环、SSE 端点、额度错误）与 `tests/test_chart.py`（四种图表来源与边界）。

## 何时重审

- 并发上来后需要连接数控制或横向扩容时，评估改为 WebSocket / 专用推理网关；
- 小程序端要流式效果时，改用分段请求或平台支持的长连接能力。
