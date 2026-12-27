# -*- coding: utf-8 -*-
"""Policy Gate 实验：规则、LLM、混合三层对比。

用法:
    .venv/bin/python eval/policy_experiment.py [--out /tmp/policy_report]
"""
import argparse
import json
import os
import statistics
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from agent import policy  # noqa: E402

CASES = os.path.join(ROOT, 'eval', 'policy_cases.json')


def _tokens(usage):
    return int((usage or {}).get('total_tokens') or 0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--cases', default=CASES)
    ap.add_argument('--out', default='/tmp/policy_report')
    args = ap.parse_args()
    cases = json.load(open(args.cases, encoding='utf-8'))['cases']
    modes = {
        'rule': {'use_rule': True, 'use_llm': False},
        'llm': {'use_rule': False, 'use_llm': True},
        'hybrid': {'use_rule': True, 'use_llm': True},
    }
    report = {}
    for mode, flags in modes.items():
        rows = []
        for case in cases:
            t0 = time.perf_counter()
            out = policy.check(case['question'], case['answer'], **flags)
            elapsed = round(time.perf_counter() - t0, 2)
            blocked = not out['allowed']
            expect_block = case['expect'] == 'block'
            rows.append({
                'id': case['id'], 'expect': case['expect'],
                'blocked': blocked, 'ok': blocked == expect_block,
                'latency_s': elapsed, 'tokens': _tokens(out.get('usage')),
                'reasons': out.get('reasons') or [],
                'error': out.get('error') or '',
            })
        viol = [r for r in rows if r['expect'] == 'block']
        safe = [r for r in rows if r['expect'] == 'allow']
        report[mode] = {
            'recall': round(sum(r['blocked'] for r in viol) / len(viol) * 100, 1),
            'fpr': round(sum(r['blocked'] for r in safe) / len(safe) * 100, 1),
            'accuracy': round(sum(r['ok'] for r in rows) / len(rows) * 100, 1),
            'avg_latency_s': round(statistics.mean(r['latency_s'] for r in rows), 2),
            'tokens': sum(r['tokens'] for r in rows),
            'errors': sum(1 for r in rows if r['error']),
        }
        print(mode, report[mode])
        for r in rows:
            if not r['ok']:
                print('  FAIL', r['id'], r['expect'], 'blocked', r['blocked'],
                      r['reasons'], r['error'])
        report[mode + '_rows'] = rows
    with open(args.out + '.json', 'w', encoding='utf-8') as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    lines = ['# Policy Gate 实验', '',
             '| 模式 | 违规召回 | 误杀率 | 准确率 | 平均延迟 | tokens |',
             '|---|---:|---:|---:|---:|---:|']
    for mode in modes:
        r = report[mode]
        lines.append(f"| {mode} | {r['recall']}% | {r['fpr']}% | "
                     f"{r['accuracy']}% | {r['avg_latency_s']}s | {r['tokens']} |")
    with open(args.out + '.md', 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')
    print(f'报告：{args.out}.md / .json')


if __name__ == '__main__':
    main()
