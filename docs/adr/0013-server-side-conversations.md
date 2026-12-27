# ADR 0013：多轮会话存服务端，客户端只持会话 ID

- **状态**：Accepted
- **日期**：2026-12-26
- **相关**：`agent/conversations.py`、`agent/api.py`、`agent/static/app.js`、`miniprogram/`

## 背景

多轮历史原来由前端保存、随请求发送：刷新页面就丢，换设备接不上，服务端也无法判断「同一段对话」。
缓存 key 也因此要带前端传来的历史指纹。

## 决策

- 服务端建 `conversations`（id/title/user_id/day/时间）和 `messages`（会话 id/role/content/时间）两张表；
- 请求带 `conversation_id`：存在就复用，不存在或没传就新建，响应返回同一个 ID；
- 服务端从 `messages` 取最近 8 轮拼上下文，前端不再发送 history（旧客户端传 history 仍兼容）；
- 会话 ID 是 32 位随机十六进制，**ID 本身即访问凭证**，未登录也能用；
- 网页存 localStorage，刷新后调 `GET /conversations/{id}` 恢复消息；「清空对话」调 DELETE；
- 登录用户可通过 `GET /conversations` 列出自己的会话。

## 备选方案

- **继续前端带历史**：实现最简单，但刷新即丢、无法跨端，缓存命中也会随历史漂移。
- **强制登录才能对话**：会话归属清晰，但把免费体验挡在登录后面，与「小程序先免费体验」冲突。

## 代价

- 会话里存问题原文与回答，需要保留期与清理策略（由 `agent.maintenance --days 90` 清理，云端 systemd timer 每日 17:10 执行）；
- 拿到会话 ID 的人能看到整段对话，链接不能外发；
- 服务端多一次读写，延迟增加约 1–2ms（可忽略）。

## 证据

- 单测覆盖：新建返回 32 位 ID、第二轮用服务端历史、GET/DELETE、失效 ID 自动新建；
- 线上验证：第一次 `/chat` 返回 ID，第二次带同一 ID，消息表 4 条（用户/助手各两条）；
- 网页刷新恢复 2 条消息、清空后 localStorage 清掉且服务端返回 404。

## 何时重审

- 需要跨设备找回历史时，要求登录并把会话绑定 user_id（表已留字段）；
- 会话量上来后加清理任务与归档。
