# -*- coding: utf-8 -*-
"""P4 补充实验：单 Agent vs 并行 Data + News + Writer。

用法：
    .venv/bin/python eval/parallel_experiment.py [--limit N]
"""
import argparse
import json
import math
import os
import re
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from agent.agent import run as run_single  # noqa: E402
from agent.parallel import DATA_TOOLS, NEWS_TOOLS, run as run_parallel  # noqa: E402

QUESTIONS = os.path.join(ROOT, 'eval', 'parallel_questions.json')
OUT_BASE = os.path.join(ROOT, 'eval', 'parallel_report')


def _tools(out):
    return [t.get('tool') for t in out.get('trace') or []]


def _score(out):
    tools = set(_tools(out))
    answer = out.get('answer') or ''
    data_ok = bool(tools & DATA_TOOLS)
    news_ok = bool(tools & NEWS_TOOLS)
    url_ok = 'https://' in answer or 'http://' in answer
    num_ok = bool(re.search(r'\d', answer))
    return {
        'data_ok': data_ok,
        'news_ok': news_ok,
        'both': data_ok and news_ok,
        'url_ok': url_ok,
        'num_ok': num_ok,
        'pass': bool(answer.strip()) and data_ok and news_ok and url_ok
        and num_ok and len(answer) >= 60,
        'answer_len': len(answer),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--out', default=OUT_BASE)
    args = ap.parse_args()
    spec = json.load(open(QUESTIONS, encoding='utf-8'))
    qs = spec['questions'][:args.limit or None]
    rows = []
    for q in qs:
        row = {'id': q['id'], 'question': q['question']}
        for mode, fn in (('single', run_single), ('parallel', run_parallel)):
            t0 = time.perf_counter()
            out = fn(q['question'], max_steps=4)
            elapsed = round(time.perf_counter() - t0, 2)
            row[mode] = {
                **_score(out),
                'latency_s': elapsed,
                'tokens': (out.get('usage') or {}).get('total_tokens', 0),
                'tools': _tools(out),
                'answer': out.get('answer') or '',
            }
            if mode == 'parallel':
                row[mode]['parallel'] = out.get('parallel')
        rows.append(row)
        print(f"{q['id']} single={row['single']['pass']} "
              f"parallel={row['parallel']['pass']} "
              f"{row['single']['latency_s']}s/{row['parallel']['latency_s']}s")

    def agg(mode):
        items = [r[mode] for r in rows]
        lat = sorted(x['latency_s'] for x in items)
        p95 = lat[min(len(lat) - 1, math.ceil(0.95 * len(lat)) - 1)]
        return {
            'pass': sum(x['pass'] for x in items),
            'both': sum(x['both'] for x in items),
            'url': sum(x['url_ok'] for x in items),
            'avg_latency_s': round(sum(x['latency_s'] for x in items)
                                   / len(items), 2),
            'p95_latency_s': p95,
            'tokens': sum(x['tokens'] for x in items),
        }

    summary = {'questions': len(rows), 'single': agg('single'),
               'parallel': agg('parallel')}
    os.makedirs(os.path.dirname(args.out) or '.', exist_ok=True)
    with open(args.out + '.json', 'w', encoding='utf-8') as f:
        json.dump({'summary': summary, 'rows': rows}, f,
                  ensure_ascii=False, indent=2)
    lines = ['# 并行多 Agent 实验', '',
             '| 指标 | 单 Agent | Data+News+Writer |',
             '|---|---:|---:|']
    for key, label in (('pass', '完整通过'), ('both', '同时用到数据+资讯'),
                       ('url', '回答含链接'), ('avg_latency_s', '平均延迟'),
                       ('p95_latency_s', 'P95 延迟'), ('tokens', 'tokens')):
        lines.append(f"| {label} | {summary['single'][key]} | "
                     f"{summary['parallel'][key]} |")
    with open(args.out + '.md', 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f'报告：{args.out}.md / .json')


if __name__ == '__main__':
    main()
