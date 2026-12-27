# -*- coding: utf-8 -*-
"""数据新鲜度检查与告警。

用法：
    python -m agent.healthcheck                  # 只打印并返回退出码
    ALERT_WEBHOOK=https://... python -m agent.healthcheck
    python -m agent.healthcheck --webhook https://...
"""
import argparse
import json
import os
import sys
import urllib.request

from . import tools


def evaluate(info):
    """把 tools.health() 的结果转成告警负载。"""
    lag = info.get('lag_days')
    status = 'no_data' if not info.get('latest_day') else (
        'stale' if lag is not None and lag > 4 else 'ok')
    return {'status': status, 'latest_day': info.get('latest_day') or '',
            'lag_days': lag, 'files': info.get('files') or {},
            'source': 'stock-agent'}


def notify(url, payload, timeout=5):
    body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    req = urllib.request.Request(
        url, data=body, headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--webhook', default='')
    args = ap.parse_args()
    payload = evaluate(tools.health())
    text = json.dumps(payload, ensure_ascii=False)
    if payload['status'] == 'ok':
        print(text)
        return 0
    print(text, file=sys.stderr)
    webhook = (args.webhook or os.environ.get('ALERT_WEBHOOK') or '').strip()
    if webhook:
        try:
            notify(webhook, payload)
        except Exception as exc:  # noqa: BLE001
            print(f'[healthcheck] 告警发送失败：{exc}', file=sys.stderr)
    return 2


if __name__ == '__main__':
    raise SystemExit(main())
