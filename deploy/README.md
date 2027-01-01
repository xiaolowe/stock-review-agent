# systemd 定时任务

云端安装：

```bash
install -m 644 deploy/stock-agent-maintenance.service \
  deploy/stock-agent-maintenance.timer \
  deploy/stock-agent-health.service \
  deploy/stock-agent-health.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now stock-agent-maintenance.timer stock-agent-health.timer
systemctl list-timers 'stock-agent-*'
```

- `stock-agent-maintenance.timer`：每天 17:10 清理 90 天前的 usage/cache/conversations 等，
  trace JSONL 保留 30 天；
- `stock-agent-health.timer`：每小时检查数据新鲜度；`stale`/`no_data` 时退出码 2，日志进 journal；
- 要推送告警，在 `/opt/stock-agent/app.env` 设 `SERVERCHAN_KEY=<Server酱 SendKey>`
  或 `ALERT_WEBHOOK=<接收 JSON 的 webhook>`；healthcheck 优先用 Server酱，
  也支持 `python -m agent.healthcheck --test` 发测试通知。
