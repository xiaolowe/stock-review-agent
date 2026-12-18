# -*- coding: utf-8 -*-
"""跑 50 题金标集，输出确定性工具基线。

用法：
    .venv/bin/python eval/run.py

当前阶段只评确定性工具：题目按期望步骤调用 HTTP 契约，校验状态码和数字。
拒答/RAG 题（pending_agent）留到单 Agent 阶段，不计入分母。
"""
import argparse
import json
import math
import os
import statistics
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from fastapi.testclient import TestClient  # noqa: E402

from agent.api import app  # noqa: E402

GOLD = os.path.join(ROOT, 'eval', 'golden', 'questions.json')
OUT_MD = os.path.join(ROOT, 'eval', 'report.md')
OUT_JSON = os.path.join(ROOT, 'eval', 'report.json')


def resolve(obj, path):
    cur = obj
    for part in path.split('.'):
        cur = cur[int(part)] if isinstance(cur, list) else cur[part]
    return cur


def pct(values, q):
    if not values:
        return None
    values = sorted(values)
    i = min(len(values) - 1, max(0, math.ceil(q / 100 * len(values)) - 1))
    return values[i]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--verbose', action='store_true', help='打印全部失败明细')
    args = ap.parse_args()

    gold = json.load(open(GOLD, encoding='utf-8'))
    client = TestClient(app)

    results = []
    latencies = []
    status_checks = 0
    status_failed = 0
    failures = []
    pending = Counter()

    for question in gold['questions']:
        if question['status'] != 'ready':
            pending[question['category']] += 1
            results.append({'id': question['id'],
                            'category': question['category'],
                            'status': 'pending_agent'})
            continue

        q_ok = True
        q_checks = 0
        q_failed = []
        for step in question['steps']:
            t0 = time.perf_counter()
            resp = client.get(step['path'], params=step['params'])
            latencies.append((time.perf_counter() - t0) * 1000)
            status_checks += 1
            if resp.status_code != step['status']:
                q_ok = False
                status_failed += 1
                q_failed.append({
                    'step': step['tool'],
                    'check': 'status',
                    'expected': step['status'],
                    'actual': resp.status_code,
                    'detail': resp.text[:200],
                })
                continue
            if step['status'] != 200:
                continue
            body = resp.json()
            for check in step['checks']:
                q_checks += 1
                try:
                    actual = resolve(body, check['path'])
                    expected = (check['length'] if 'length' in check
                                else check['value'])
                    if 'length' in check:
                        actual = len(actual)
                    ok = (abs(actual - expected) < 1e-6
                          if isinstance(expected, (int, float))
                          and isinstance(actual, (int, float))
                          else actual == expected)
                except (KeyError, IndexError, TypeError) as e:
                    ok, actual, expected = False, f'<{e}>', check
                if not ok:
                    q_ok = False
                    q_failed.append({
                        'step': step['tool'],
                        'check': check['path'],
                        'expected': expected,
                        'actual': actual,
                    })
        results.append({
            'id': question['id'], 'category': question['category'],
            'status': 'passed' if q_ok else 'failed',
            'checks': q_checks, 'failures': q_failed,
        })
        if not q_ok:
            failures.append((question, q_failed))

    ready = [r for r in results if r['status'] != 'pending_agent']
    passed = [r for r in ready if r['status'] == 'passed']
    total_checks = sum(r['checks'] for r in ready)
    failed_checks = sum(len(r['failures']) for r in ready)
    by_cat = defaultdict(lambda: {'n': 0, 'passed': 0})
    for r in ready:
        by_cat[r['category']]['n'] += 1
        by_cat[r['category']]['passed'] += r['status'] == 'passed'

    summary = {
        'generated_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'data_through': gold['data_through'],
        'total_questions': len(gold['questions']),
        'ready': len(ready),
        'pending_agent': sum(pending.values()),
        'questions_passed': len(passed),
        'question_pass_rate': round(len(passed) / len(ready) * 100, 1)
        if ready else None,
        'checks': total_checks,
        'checks_failed': failed_checks,
        'status_checks': status_checks,
        'status_failed': status_failed,
        'number_accuracy': round((total_checks - failed_checks)
                                 / total_checks * 100, 2)
        if total_checks else None,
        'latency_p50_ms': round(pct(latencies, 50), 1),
        'latency_p95_ms': round(pct(latencies, 95), 1),
        'latency_max_ms': round(max(latencies), 1) if latencies else None,
        'pending_by_category': dict(pending),
        'by_category': dict(by_cat),
    }

    lines = [
        '# 金标集评测报告', '',
        f"生成时间：{summary['generated_at']}　数据截至：{summary['data_through']}", '',
        '## 总览', '',
        '| 指标 | 值 |', '|---|---:|',
        f"| 总题数 | {summary['total_questions']} |",
        f"| 本轮可评（确定性） | {summary['ready']} |",
        f"| 待单 Agent 启用 | {summary['pending_agent']} |",
        f"| 题目通过 | {summary['questions_passed']} |",
        f"| 题目通过率 | {summary['question_pass_rate']}% |",
        f"| 数字断言 / 失败 | {summary['checks']} / {summary['checks_failed']} |",
        f"| 状态断言 / 失败 | {summary['status_checks']} / {summary['status_failed']} |",
        f"| 数字精确率 | {summary['number_accuracy']}% |",
        f"| 延迟 P50 / P95 / max | {summary['latency_p50_ms']} / "
        f"{summary['latency_p95_ms']} / {summary['latency_max_ms']} ms |",
        '', '## 分类', '',
        '| 分类 | 通过 / 可评 |', '|---|---:|',
    ]
    for cat in sorted(by_cat):
        v = by_cat[cat]
        lines.append(f"| {cat} | {v['passed']} / {v['n']} |")
    if pending:
        lines += ['', '待启用：' + '、'.join(
            f'{k} {v}' for k, v in sorted(pending.items()))]

    if failures:
        lines += ['', '## 失败明细', '',
                  '| 题号 | 步骤 | 检查 | 期望 | 实际 |',
                  '|---|---|---|---|---|']
        for question, fails in failures:
            for f in fails:
                detail = ''
                if f.get('detail'):
                    detail = ' ' + str(f['detail']).replace('\n', ' ')[:80]
                lines.append(
                    f"| {question['id']} | {f['step']} | {f['check']} | "
                    f"{f['expected']} | {f['actual']}{detail} |")
    lines += ['', '> 本轮只测确定性工具，不含 LLM；拒答/RAG 题不计入分母。', '']

    with open(OUT_MD, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines))
    with open(OUT_JSON, 'w', encoding='utf-8') as f:
        json.dump({'summary': summary, 'results': results},
                  f, ensure_ascii=False, indent=2)
        f.write('\n')

    print('\n'.join(lines))
    if args.verbose and failures:
        for question, fails in failures:
            print(question['id'], fails)
    print(f'\n报告：{OUT_MD}')
    return 0 if not failures else 1


if __name__ == '__main__':
    raise SystemExit(main())
