# -*- coding: utf-8 -*-
"""连续跑 N 次单 Agent 评测，汇总稳定性。

用法：
    .venv/bin/python eval/stability.py --runs 3 --model deepseek-flash

输出：
    eval/runs/<tag>/run-N.{md,json,log}
    eval/runs/<tag>/summary.{md,json}
    eval/stability_report.{md,json}   # 最近一次
"""
import argparse
import json
import os
import subprocess
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable


def _agg(summaries, key, digits=2):
    values = [s[key] for s in summaries
              if isinstance(s.get(key), (int, float))]
    if not values:
        return None
    return {
        'values': values,
        'mean': round(sum(values) / len(values), digits),
        'min': min(values),
        'max': max(values),
        'stable': len(set(values)) == 1,
    }


def _per_question(results):
    ids = [r['id'] for r in results[0]]
    maps = [{r['id']: r for r in rows} for rows in results]
    rows = []
    for qid in ids:
        runs = [m[qid] for m in maps if qid in m]
        tools = sorted({tuple(r['actual_tools']) for r in runs})
        missing = sorted({str(v) for r in runs for v in r['missing_values']})
        unstable = len({r['passed'] for r in runs}) > 1
        rows.append({
            'id': qid,
            'category': runs[0]['category'],
            'passes': sum(r['passed'] for r in runs),
            'n': len(runs),
            'tool_sets': [list(t) for t in tools],
            'missing_values': missing,
            'answers': [r['answer'] for r in runs] if unstable else [],
        })
    return rows


def _fmt_run(values):
    return ' / '.join(str(v) for v in values)


def _report(tag, model, summaries, per):
    n = len(summaries)
    metrics = [
        ('通过 / 总题', 'passed', 0),
        ('通过率 %', 'pass_rate', 1),
        ('工具完全匹配 %', 'tool_selection_exact', 1),
        ('工具覆盖 %', 'tool_selection_cover', 1),
        ('数值覆盖 %', 'value_coverage', 1),
        ('平均延迟 s', 'avg_latency_s', 2),
        ('P95 延迟 s', 'p95_latency_s', 2),
        ('总 tokens', 'total_tokens', 0),
        ('异常数', 'errors', 0),
    ]
    always = [p for p in per if p['passes'] == p['n']]
    flipped = [p for p in per if 0 < p['passes'] < p['n']]
    never = [p for p in per if p['passes'] == 0]
    tool_var = [p for p in per if len(p['tool_sets']) > 1]
    missing = [p for p in per if p['missing_values']]

    lines = [
        '# 单 Agent 稳定性报告', '',
        f'- 模型：`{model}`',
        f'- 次数：{n}',
        f'- 时间：{datetime.now().strftime("%Y-%m-%d %H:%M:%S")}',
        f'- 输出：`eval/runs/{tag}/`', '',
        '## 汇总', '',
        '| 指标 | 各次 | 均值 | 最小 | 最大 | 稳定 |',
        '|---|---:|---:|---:|---:|---|',
    ]
    for label, key, digits in metrics:
        agg = _agg(summaries, key, digits)
        if not agg:
            continue
        lines.append(
            f"| {label} | {_fmt_run(agg['values'])} | {agg['mean']} | "
            f"{agg['min']} | {agg['max']} | "
            f"{'是' if agg['stable'] else '否'} |")

    lines += [
        '', '## 逐题稳定性', '',
        f'- 每次全部通过：{len(always)} / {len(per)}',
        f'- 通过情况波动：{len(flipped)}',
        f'- {n} 次都未通过：{len(never)}',
        f'- 工具集合变化：{len(tool_var)}',
        f'- 出现缺失值：{len(missing)}', '',
    ]

    def table(title, rows):
        if not rows:
            return
        lines.extend([f'### {title}', '',
                      '| 题号 | 分类 | 通过 | 工具集合 | 缺失值 |',
                      '|---|---|---:|---|---|'])
        for p in rows:
            tools = '；'.join('+'.join(t) or '-' for t in p['tool_sets'])
            miss = ','.join(p['missing_values']) or '-'
            lines.append(f"| {p['id']} | {p['category']} | "
                         f"{p['passes']}/{p['n']} | {tools} | {miss} |")
        lines.append('')

    table('通过情况波动', flipped)
    table('全部未通过', never)
    table('工具集合变化（含全部通过）', tool_var)
    table('出现缺失值', missing)
    if not (flipped or never or tool_var or missing):
        lines.append('所有题目每次通过，工具集合一致，无缺失值。')

    return '\n'.join(lines) + '\n'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--runs', type=int, default=3)
    ap.add_argument('--model', default='deepseek-flash')
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--tag', default='')
    args = ap.parse_args()

    tag = args.tag or datetime.now().strftime('%Y%m%d-%H%M%S')
    run_dir = os.path.join(ROOT, 'eval', 'runs', tag)
    os.makedirs(run_dir, exist_ok=True)

    runs = []
    for i in range(1, args.runs + 1):
        out = os.path.join(run_dir, f'run-{i}')
        cmd = [PY, os.path.join(ROOT, 'eval', 'run_agent.py'),
               '--model', args.model, '--out', out]
        if args.limit:
            cmd += ['--limit', str(args.limit)]
        log_path = os.path.join(run_dir, f'run-{i}.log')
        print(f'===== run {i}/{args.runs} =====', flush=True)
        with open(log_path, 'w', encoding='utf-8') as log:
            proc = subprocess.run(cmd, cwd=ROOT, stdout=log,
                                  stderr=subprocess.STDOUT)
        print(f'run {i} 结束，exit={proc.returncode}，日志 {log_path}',
              flush=True)
        if proc.returncode not in (0, 1):
            with open(log_path, encoding='utf-8') as log:
                print(log.read()[-3000:], file=sys.stderr)
            raise SystemExit(f'run {i} 异常退出：{proc.returncode}')
        with open(f'{out}.json', encoding='utf-8') as f:
            runs.append(json.load(f))

    summaries = [r['summary'] for r in runs]
    per = _per_question([r['results'] for r in runs])
    model = summaries[0].get('model', args.model)
    text = _report(tag, model, summaries, per)

    with open(os.path.join(run_dir, 'summary.md'), 'w',
              encoding='utf-8') as f:
        f.write(text)
    with open(os.path.join(run_dir, 'summary.json'), 'w',
              encoding='utf-8') as f:
        json.dump({'tag': tag, 'model': model,
                   'summaries': summaries, 'questions': per},
                  f, ensure_ascii=False, indent=2)
        f.write('\n')
    for name in ('stability_report.md', 'stability_report.json'):
        src = os.path.join(run_dir, 'summary.' + name.split('.')[-1])
        dst = os.path.join(ROOT, 'eval', name)
        with open(src, encoding='utf-8') as f:
            data = f.read()
        with open(dst, 'w', encoding='utf-8') as f:
            f.write(data)

    print(text)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
