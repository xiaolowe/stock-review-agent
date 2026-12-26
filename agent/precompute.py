# -*- coding: utf-8 -*-
"""每日收盘后预生成首屏问题的回答，命中缓存的请求不再消耗 token。

用法：
    .venv/bin/python -m agent.precompute [--limit N] [--day 20261225] [--force]
"""
import argparse
import sys
import time

from . import accounts, suggestions
from .agent import api_key, run


def precompute(limit=0, day='', force=False):
    api_key()
    data = suggestions.build(day)
    day = data['latest_day']
    questions = data['questions'][:limit or None]
    created, cached = [], []
    tokens = 0
    for question in questions:
        if not force and accounts.cache_get(question, day):
            cached.append(question)
            continue
        started = time.perf_counter()
        out = run(question)
        elapsed = (time.perf_counter() - started) * 1000
        steps = [{k: t.get(k) for k in
                  ('step', 'tool', 'ok', 'latency_ms', 'error')}
                 for t in out.get('trace') or []]
        usage = out.get('usage') or {}
        accounts.cache_put(question, day, out.get('answer') or '',
                           steps, usage)
        accounts.log_usage(None, question, usage.get('total_tokens', 0),
                           False, elapsed, source='precompute',
                           status='precompute')
        created.append(question)
        tokens += int(usage.get('total_tokens') or 0)
    return {'day': day, 'created': created, 'cached': cached,
            'tokens': tokens}


def main():
    ap = argparse.ArgumentParser(prog='review-agent-precompute')
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--day', default='')
    ap.add_argument('--force', action='store_true')
    args = ap.parse_args()
    try:
        result = precompute(args.limit, args.day, args.force)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(f"day={result['day']} created={len(result['created'])} "
          f"cached={len(result['cached'])} tokens={result['tokens']}")
    for q in result['created']:
        print('  +', q)
    for q in result['cached']:
        print('  =', q)
    return 0


if __name__ == '__main__':
    sys.exit(main())
