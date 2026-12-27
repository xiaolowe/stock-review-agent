# -*- coding: utf-8 -*-
"""数据新鲜度检查与告警。

用法：
    python -m agent.healthcheck                  # 只打印并返回退出码
    SERVERCHAN_KEY=SCT... python -m agent.healthcheck
    ALERT_WEBHOOK=https://... python -m agent.healthcheck
    python -m agent.healthcheck --webhook https://...
    python -m agent.healthcheck --test           # 发一条测试通知
"""
import argparse
import json
import os
import sys
import urllib.parse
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


SERVERCHAN_URL = 'https://sctapi.ftqq.com/{key}.send'


def serverchan_form(payload):
    status = payload.get('status') or 'unknown'
    title = ('复盘 Agent 测试告警' if status == 'test'
             else f'复盘 Agent 告警：{status}')
    desp = '\n'.join([
        f"- 状态：{status}",
        f"- 最新交易日：{payload.get('latest_day') or '无'}",
        f"- 落后天数：{payload.get('lag_days')}",
        f"- 来源：{payload.get('source') or 'stock-agent'}",
    ])
    return {'title': title, 'desp': desp}


def notify_serverchan(key, payload, timeout=8):
    body = urllib.parse.urlencode(serverchan_form(payload)).encode('utf-8')
    req = urllib.request.Request(
        SERVERCHAN_URL.format(key=key.strip()), data=body,
        headers={'Content-Type': 'application/x-www-form-urlencoded'})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
    try:
        return json.loads(raw or b'{}')
    except (TypeError, ValueError):
        return {'code': -1, 'message': '返回不是 JSON'}


def notify(url, payload, timeout=5):
    body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    req = urllib.request.Request(
        url, data=body, headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--webhook', default='')
    ap.add_argument('--serverchan', default='')
    ap.add_argument('--test', action='store_true',
                    help='发送一条测试告警（不论数据是否正常）')
    args = ap.parse_args()
    payload = evaluate(tools.health())
    if args.test:
        payload['status'] = 'test'
    text = json.dumps(payload, ensure_ascii=False)
    if payload['status'] == 'ok':
        print(text)
        return 0
    if not args.test:
        print(text, file=sys.stderr)
    key = (args.serverchan or os.environ.get('SERVERCHAN_KEY') or '').strip()
    webhook = (args.webhook or os.environ.get('ALERT_WEBHOOK') or '').strip()
    sent = False
    if key:
        try:
            result = notify_serverchan(key, payload)
            sent = result.get('code') in (0, None)
            print(f'[healthcheck] Server酱：{result}', file=sys.stderr)
        except Exception as exc:  # noqa: BLE001
            print(f'[healthcheck] Server酱发送失败：{exc}', file=sys.stderr)
    elif webhook:
        try:
            notify(webhook, payload)
            sent = True
        except Exception as exc:  # noqa: BLE001
            print(f'[healthcheck] 告警发送失败：{exc}', file=sys.stderr)
    if args.test:
        return 0 if sent else 1
    return 2


if __name__ == '__main__':
    raise SystemExit(main())
