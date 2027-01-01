#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""检查 README/docs 里声明的数量是否和代码/金标一致。

    .venv/bin/python eval/check_docs.py [--verbose]

在 CI 里跑，防止「加了工具/金标但忘记更新文档」。
"""
import argparse
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from agent import tool_specs  # noqa: E402

GOLD = os.path.join(ROOT, 'eval', 'golden', 'questions.json')


def metrics():
    gold = json.load(open(GOLD, encoding='utf-8'))
    questions = gold.get('questions') or []
    ready = [q for q in questions if q.get('status') == 'ready']
    status_checks = sum(len(q.get('steps') or []) for q in ready)
    value_checks = sum(
        len(s.get('checks') or [])
        for q in ready for s in q.get('steps') or []
        if s.get('status') == 200)
    return {
        'tools': len(tool_specs.TOOLS),
        'golden': len(questions),
        'evaluable': len(ready),
        'checks': value_checks,
        'status_checks': status_checks,
        'assertions': value_checks + status_checks,
    }


def read(path):
    return open(os.path.join(ROOT, path), encoding='utf-8').read()


def find(pattern, text):
    m = re.search(pattern, text, re.S)
    return m.groups() if m else None


def check(name, pattern, text, expect):
    got = find(pattern, text)
    if got is None:
        return False, f'{name}: 找不到声明'
    bad = [(old, new) for old, new in zip(got, expect) if old != str(new)]
    if bad:
        detail = '、'.join(f'{old}（应为 {new}）' for old, new in bad)
        return False, f'{name}: {detail}'
    return True, f'{name}: ok'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--verbose', action='store_true')
    args = ap.parse_args()
    m = metrics()
    checks = [
        ('README 金标', r'(\d+) 题金标里 (\d+) 题当前可评.*?(\d+) 数字 \+ (\d+) 状态',
         read('README.md'),
         [m['golden'], m['evaluable'], m['checks'], m['status_checks']]),
        ('README 工具数', r'当前共 (\d+) 个工具', read('README.md'),
         [m['tools']]),
        ('eval/README 金标',
         r'\*\*(\d+) 题金标\*\*（(\d+) 题确定性可评', read('eval/README.md'),
         [m['golden'], m['evaluable']]),
        ('eval/README 合计',
         r'\|\s*\*\*合计\*\*\s*\|\s*\*\*(\d+)\*\*\s*\|\s*确定性可评 (\d+)',
         read('eval/README.md'),
         [m['golden'], m['evaluable']]),
        ('interview 金标',
         r'搭建 (\d+) 题金标.*?(\d+)/(\d+)、断言 (\d+) 条全过',
         read('docs/interview-notes.md'),
         [m['golden'], m['evaluable'], m['evaluable'], m['assertions']]),
        ('interview 工具数', r'(\d+) 个工具/端点',
         read('docs/interview-notes.md'), [m['tools']]),
    ]
    failed = 0
    for name, pattern, text, expect in checks:
        ok, msg = check(name, pattern, text, expect)
        print(('✓ ' if ok else '✗ ') + msg)
        failed += 0 if ok else 1
    if args.verbose:
        print('metrics:', m)
    if failed:
        print(f'文档口径不一致：{failed} 项')
        return 1
    print(f'文档口径一致：{m["tools"]} 工具、{m["golden"]} 金标、'
          f'{m["evaluable"]} 可评、{m["assertions"]} 断言')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
