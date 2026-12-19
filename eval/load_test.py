# -*- coding: utf-8 -*-
"""只读工具服务并发压测。

用法：
    .venv/bin/uvicorn agent.api:app --port 8011 &
    .venv/bin/python eval/load_test.py --concurrency 100 --requests 2000

输出：
    eval/load_report.md / load_report.json
"""
import argparse
import asyncio
import json
import math
import os
import time
from collections import Counter, defaultdict
from datetime import datetime

import httpx

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_PATHS = [
    '/health',
    '/days',
    '/tools/sentiment?date=20261218',
    '/tools/ranking?date=20261218',
    '/tools/breadth?date=20261218',
    '/tools/ladder?date=20261218',
    '/tools/members?theme=机器人&date=20261218',
    '/tools/summary?date=20261218',
]


def pct(values, p):
    if not values:
        return None
    ordered = sorted(values)
    idx = min(len(ordered) - 1, math.ceil(p / 100 * len(ordered)) - 1)
    return round(ordered[max(0, idx)], 1)


async def hit(client, path):
    t0 = time.perf_counter()
    try:
        r = await client.get(path)
        return {
            'endpoint': path.split('?')[0],
            'status': r.status_code,
            'ok': 200 <= r.status_code < 300,
            'latency_ms': (time.perf_counter() - t0) * 1000,
            'bytes': len(r.content),
            'error': None,
        }
    except Exception as e:
        return {
            'endpoint': path.split('?')[0],
            'status': None,
            'ok': False,
            'latency_ms': (time.perf_counter() - t0) * 1000,
            'bytes': 0,
            'error': f'{type(e).__name__}: {e}',
        }


async def worker(client, paths, count, offset, results):
    for i in range(count):
        results.append(await hit(client, paths[(offset + i) % len(paths)]))


def summarize(rows, elapsed, args):
    lat = [r['latency_ms'] for r in rows]
    ok = [r for r in rows if r['ok']]
    by_ep = defaultdict(list)
    for r in rows:
        by_ep[r['endpoint']].append(r)

    endpoints = []
    for path, items in sorted(by_ep.items()):
        endpoints.append({
            'endpoint': path,
            'requests': len(items),
            'success': sum(1 for x in items if x['ok']),
            'p50_ms': pct([x['latency_ms'] for x in items], 50),
            'p95_ms': pct([x['latency_ms'] for x in items], 95),
            'p99_ms': pct([x['latency_ms'] for x in items], 99),
            'max_ms': round(max(x['latency_ms'] for x in items), 1),
        })

    status = Counter(str(r['status']) for r in rows)
    errors = Counter(r['error'] for r in rows if r['error'])
    summary = {
        'generated_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'base_url': args.base_url,
        'concurrency': args.concurrency,
        'requests': len(rows),
        'elapsed_s': round(elapsed, 2),
        'qps': round(len(rows) / elapsed, 1) if elapsed else None,
        'success': len(ok),
        'success_rate': round(len(ok) / len(rows) * 100, 2) if rows else None,
        'avg_ms': round(sum(lat) / len(lat), 1) if lat else None,
        'p50_ms': pct(lat, 50),
        'p95_ms': pct(lat, 95),
        'p99_ms': pct(lat, 99),
        'max_ms': round(max(lat), 1) if lat else None,
        'status': dict(status),
        'errors': dict(errors),
        'endpoints': endpoints,
        'p95_target_ms': args.p95_target_ms,
        'success_target': args.success_target,
        'p95_target_met': (pct(lat, 95) or 0) <= args.p95_target_ms,
        'success_target_met': (len(ok) / len(rows) * 100 if rows else 0)
        >= args.success_target,
    }
    return summary


def report_md(s):
    lines = [
        '# 工具服务并发压测', '',
        f"- 时间：{s['generated_at']}",
        f"- 地址：`{s['base_url']}`",
        f"- 并发：{s['concurrency']}　请求：{s['requests']}　耗时：{s['elapsed_s']}s　QPS：{s['qps']}",
        '', '## 汇总', '',
        '| 指标 | 值 |', '|---|---:|',
        f"| 成功 / 总数 | {s['success']} / {s['requests']}"
        f"（{s['success_rate']}%） |",
        f"| 平均延迟 | {s['avg_ms']} ms |",
        f"| P50 / P95 / P99 / max | {s['p50_ms']} / {s['p95_ms']} / "
        f"{s['p99_ms']} / {s['max_ms']} ms |",
        f"| 状态码 | {s['status']} |",
        f"| P95 目标 | ≤{s['p95_target_ms']} ms："
        f"{'达标' if s['p95_target_met'] else '未达标'} |",
        f"| 成功率目标 | ≥{s['success_target']}%："
        f"{'达标' if s['success_target_met'] else '未达标'} |",
        '', '## 分端点', '',
        '| 端点 | 请求 | 成功 | P50 | P95 | P99 | max |',
        '|---|---:|---:|---:|---:|---:|---:|',
    ]
    for e in s['endpoints']:
        lines.append(
            f"| `{e['endpoint']}` | {e['requests']} | {e['success']} | "
            f"{e['p50_ms']} | {e['p95_ms']} | {e['p99_ms']} | "
            f"{e['max_ms']} |")
    if s['errors']:
        lines += ['', '## 错误', '', '| 错误 | 次数 |', '|---|---:|']
        for err, n in s['errors'].items():
            lines.append(f'| `{err}` | {n} |')
    lines.append('')
    return '\n'.join(lines)


async def run(args):
    paths = args.path or DEFAULT_PATHS
    limits = httpx.Limits(max_connections=args.concurrency,
                          max_keepalive_connections=args.concurrency)
    async with httpx.AsyncClient(base_url=args.base_url, timeout=args.timeout,
                                 limits=limits) as client:
        for _ in range(args.warmup_rounds):
            for path in paths:
                await hit(client, path)
        base, extra = divmod(args.requests, args.concurrency)
        counts = [base + (1 if i < extra else 0)
                  for i in range(args.concurrency)]
        results = []
        offsets = []
        cursor = 0
        for count in counts:
            offsets.append(cursor)
            cursor += count
        t0 = time.perf_counter()
        await asyncio.gather(*[
            worker(client, paths, count, offsets[i], results)
            for i, count in enumerate(counts) if count
        ])
        elapsed = time.perf_counter() - t0
    return summarize(results, elapsed, args)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--base-url', default='http://127.0.0.1:8011')
    ap.add_argument('--concurrency', type=int, default=100)
    ap.add_argument('--requests', type=int, default=2000)
    ap.add_argument('--timeout', type=float, default=30)
    ap.add_argument('--warmup-rounds', type=int, default=1,
                    help='预热轮数；多 worker 时建议 8 轮让每个进程都建缓存')
    ap.add_argument('--p95-target-ms', type=float, default=2000)
    ap.add_argument('--success-target', type=float, default=99.0)
    ap.add_argument('--path', action='append', default=None,
                    help='自定义端点，可重复；默认混合打 8 个只读端点')
    args = ap.parse_args()

    summary = asyncio.run(run(args))
    md = report_md(summary)
    with open(os.path.join(ROOT, 'eval', 'load_report.md'), 'w',
              encoding='utf-8') as f:
        f.write(md)
    with open(os.path.join(ROOT, 'eval', 'load_report.json'), 'w',
              encoding='utf-8') as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
        f.write('\n')
    print(md)
    return 0 if (summary['success_target_met']
                 and summary['p95_target_met']) else 1


if __name__ == '__main__':
    raise SystemExit(main())
