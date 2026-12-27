# -*- coding: utf-8 -*-
"""真实问法覆盖评测：按 eval/coverage_questions.json 执行 C 类（现有工具可答）的题目，
汇总 N（需补工具）/ R（需 RAG）/ X（应拒答）/ M（需多轮）的缺口。

用法：
    .venv/bin/python eval/coverage.py

输出 eval/coverage_report.md。C 类任一题执行失败时退出码非 0。
"""
import json
import os
import sys
import time
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from agent.tool_specs import ToolError, dispatch  # noqa: E402

QUESTIONS = os.path.join(ROOT, 'eval', 'coverage_questions.json')
REPORT = os.path.join(ROOT, 'eval', 'coverage_report.md')
CLASS_NAME = {'C': '现有工具可答', 'N': '需补工具', 'R': '需 RAG', 'X': '应拒答', 'M': '需多轮'}


def _sane(result):
    """结果非空才算答得出；工具返回空结构视为失败。"""
    if result is None:
        return False
    if isinstance(result, dict):
        if not result:
            return False
        if result.get('count') == 0:
            return False
        for key in ('members', 'levels', 'themes', 'items'):
            if key in result and not result[key]:
                return False
    return True


def run_c(q):
    row = {'id': q['id'], 'question': q['question'], 'ok': True,
           'ms': 0.0, 'error': ''}
    start = time.perf_counter()
    try:
        for call in q.get('tools') or []:
            out = dispatch(call['name'], call.get('params') or {})
            if not _sane(out):
                raise RuntimeError(f"{call['name']} 返回空结果")
    except (ToolError, RuntimeError, Exception) as e:  # noqa: BLE001
        row['ok'] = False
        row['error'] = f'{type(e).__name__}: {e}'
        if isinstance(e, ToolError):
            row['error'] = str(e)
        else:
            print(traceback.format_exc(), file=sys.stderr)
    row['ms'] = (time.perf_counter() - start) * 1000
    return row


def main():
    with open(QUESTIONS, encoding='utf-8') as f:
        spec = json.load(f)
    qs = spec['questions']
    by_class = {}
    for q in qs:
        by_class.setdefault(q['class'], []).append(q)

    results = {q['id']: run_c(q) for q in by_class.get('C', [])}
    c_total = len(results)
    c_pass = sum(1 for r in results.values() if r['ok'])
    c_ms = sorted(r['ms'] for r in results.values())
    p95 = c_ms[max(0, int(len(c_ms) * 0.95) - 1)] if c_ms else 0.0

    lines = ['# 真实问法覆盖报告', '',
             f"题目：{len(qs)} 道　数据截至：20261225　生成：eval/coverage.py", '',
             '## 总览', '',
             '| 类别 | 含义 | 题数 | 占比 |', '|---|---|---:|---:|']
    for cls in ('C', 'N', 'R', 'X', 'M'):
        n = len(by_class.get(cls, []))
        lines.append(f'| {cls} | {CLASS_NAME[cls]} | {n} | {n / len(qs) * 100:.0f}% |')
    lines += ['', '| C 类执行结果 | 值 |', '|---|---:|',
              f'| 通过 / 总数 | {c_pass} / {c_total} |',
              f'| 通过率 | {c_pass / c_total * 100 if c_total else 0:.1f}% |',
              f'| 单题延迟 P95 | {p95:.0f} ms |', '']

    lines += ['## C 类逐题结果（现有工具是否答得出）', '',
              '| 题号 | 问题 | 结果 | 延迟 |', '|---|---|---|---:|']
    for q in by_class.get('C', []):
        r = results[q['id']]
        mark = '✅' if r['ok'] else f"❌ {r['error'][:60]}"
        lines.append(f"| {q['id']} | {q['question']} | {mark} | {r['ms']:.0f} ms |")

    lines += ['', '## N 类：需要补的工具', '',
              '| 题号 | 问题 | 建议工具 | 说明 |', '|---|---|---|---|']
    for q in by_class.get('N', []):
        p = q.get('proposal') or {}
        lines.append(f"| {q['id']} | {q['question']} | `{p.get('tool', '')}` | {q.get('note', '')} |")

    for cls, title in (('R', 'R 类：需要 RAG / 新闻语料'),
                       ('X', 'X 类：应拒答'),
                       ('M', 'M 类：需要多轮对话')):
        lines += ['', f'## {title}', '', '| 题号 | 问题 | 说明 |', '|---|---|---|']
        for q in by_class.get(cls, []):
            lines.append(f"| {q['id']} | {q['question']} | {q.get('note', '')} |")

    with open(REPORT, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')

    print(f'题目 {len(qs)} 道：' + '　'.join(
        f'{cls} {len(by_class.get(cls, []))}' for cls in ('C', 'N', 'R', 'X', 'M')))
    print(f'C 类通过 {c_pass}/{c_total}（{c_pass / c_total * 100 if c_total else 0:.1f}%），'
          f'P95 {p95:.0f} ms')
    print(f'报告：{REPORT}')
    return 0 if c_pass == c_total else 1


if __name__ == '__main__':
    sys.exit(main())
