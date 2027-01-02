# ADR 0024：东财请求统一节流

- **状态**：Accepted
- **日期**：2027-01-01
- **相关**：取数项目 `fetch/em_throttle.py`、`fetch/disclosure_text.py`、`fetch/news_text.py`、`fetch/disclosure_cache.py`、`render/theme_news.py`

## 背景

公告/资讯正文抓取曾出现大面积空结果。原来的做法是每个线程各自 `sleep`：

- `disclosure_text.py`：4 个 worker，单请求前 0.2 秒
- `news_text.py`：6 个 worker，单请求前 0.1 秒

按线程 sleep 不是全局限速；4/6 个线程同时开始，聚合速率仍可能超过东财的 IP 风控。
东财接口在这种情况会返回空内容或临时封 IP，表现和「没有数据」很像，导致回填失败。

## 决策

- 新增 `fetch/em_throttle.py`，所有东财请求走统一入口：
  - 进程内全局最小间隔 1 秒（`EM_MIN_INTERVAL` 可调）
  - 每次请求叠加 0.1–0.5 秒随机抖动
  - 同时在途请求上限 2（`EM_MAX_CONCURRENCY` 可调）
  - 统一 UA、`curl -sS -f -L --compressed`，HTTP 4xx/5xx 直接失败，不把错误页当正文
- 正文/列表/搜索脚本改用这个入口，抓取 worker 降到 1–2，不再依赖 per-thread delay。
- 批量任务通过环境变量进一步降速，例如 `EM_MIN_INTERVAL=1.5`、`EM_MAX_CONCURRENCY=1`。

## 备选方案

- **继续加 per-thread sleep**：无法约束全局聚合速率，worker 越多越容易穿透。
- **代理池/IP 轮换**：能绕过单 IP 限制，但不稳定，也可能违反数据方条款；不采用。
- **requests + Keep-Alive**：连接复用更好，但当前项目依赖 curl 的 TLS 指纹；通过子进程 curl 实现，
  先保证正确性，后续再评估 Session。
- **完全换源**：行情类可换腾讯/新浪；mootdx 是第三方非官方库，暂不采用；公告、龙虎榜、解禁等东财独有数据仍需要节流。

## 代价

- 抓取变慢：445 条公告正文按 1 秒间隔约 8–10 分钟；这是为了避免封 IP 的必要成本。
- 仍是单机进程内节流；多进程/多机同时抓取时需要文件锁或集中式限流，目前没有。
- 东财接口可能改风控阈值，`EM_MIN_INTERVAL` 要能按实测调整。

## 证据

- 节流后单次公告 PDF/文章抓取正常；连续调用间隔约 1 秒。
- 已接入公告正文、资讯正文、公告列表和题材资讯搜索；尚未重跑全量缺失回填。
- 原 `disclosure_text.py` 4 worker + 0.2s、`news_text.py` 6 worker + 0.1s 是本次修改前的高风险配置。

## 何时重审

- 回填成功率仍低时，降到串行并延长冷却，或增加非东财数据源。
- 需要多进程/多机抓取时，改为 Redis/文件锁的集中式令牌桶。
