# -*- coding: utf-8 -*-
"""模糊表述的工具选择评测：只比较模型选了哪个工具，不校验回答内容。

用法：
    .venv/bin/python eval/tool_choice.py            # 跑 coverage 里全部 C 类模糊题
    .venv/bin/python eval/tool_choice.py --ids f-01,f-02
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from agent.agent import api_key, run  # noqa: E402
from eval.run_agent import TOOL_EQUIV  # noqa: E402

QUESTIONS = os.path.join(ROOT, 'eval', 'coverage_questions.json')


def expected_tools(q):
    return {t['name'] for t in q.get('tools') or []}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--ids', default='')
    ap.add_argument('--model', default='')
    args = ap.parse_args()

    try:
        api_key()
    except RuntimeError as e:
        print(f'跳过：{e}', file=sys.stderr)
        return 2

    data = json.load(open(QUESTIONS, encoding='utf-8'))['questions']
    picked = [q for q in data
              if q['class'] == 'C' and q['id'].startswith('f-')]
    if args.ids:
        wanted = {x.strip() for x in args.ids.split(',') if x.strip()}
        picked = [q for q in data if q['id'] in wanted]

    rows = []
    for q in picked:
        want = expected_tools(q)
        out = run(q['question'], args.model or None)
        got = [t['tool'] for t in out.get('trace') or []]
        covered = set(got)
        for name in got:
            covered |= TOOL_EQUIV.get(name, set())
        ok = want <= covered
        rows.append((q['id'], q['question'], sorted(want), got, ok))
        print(f"{q['id']} {'PASS' if ok else 'FAIL'}  {q['question']}  "
              f"want={sorted(want)} got={got}")

    n = len(rows)
    passed = sum(1 for r in rows if r[4])
    print(f'\n工具选择：{passed}/{n}（{passed / n * 100:.1f}%）')
    return 0 if passed == n else 1


if __name__ == '__main__':
    raise SystemExit(main())
