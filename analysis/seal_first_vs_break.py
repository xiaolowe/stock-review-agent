# -*- coding: utf-8 -*-
"""首封封流比 vs 后续是否炸板。

按封板瞬间的封流比（买一量/流通股本）分档，统计当天炸板率和收盘表现。
封流数据来自看板自选监控落盘（data/intraday/near_limit/），封板/炸板状态
来自分钟事件表（data/intraday_events/）。样本只覆盖当天进过自选的票。

用法:
    python3 analysis/seal_first_vs_break.py --date 20261214
输出:
    data/replay/seal_first_vs_break.md     最新一天的对照表
    data/replay/seal_first_break_history.csv  每天每档一行，累积用
"""
import argparse
import csv
import os
import statistics

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, 'data')
OUT_DIR = os.path.join(DATA, 'replay')
HIST = os.path.join(OUT_DIR, 'seal_first_break_history.csv')

BUCKETS = [(5.0, '≥5%'), (2.0, '2~5%'), (1.5, '1.5~2%'),
           (1.0, '1~1.5%'), (0.5, '0.5~1%'), (0.0, '0~0.5%')]


def read_csv(path):
    with open(path, encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


def load_shares(day):
    path = os.path.join(DATA, 'auction_full', f'{day}.csv')
    if not os.path.exists(path):
        return {}
    out = {}
    for r in read_csv(path):
        try:
            out[r['代码']] = float(r['流通股本(股)'] or 0)
        except ValueError:
            continue
    return out


def first_seal(day, shares):
    """代码 -> (首封采样封流比, 最高封流比)。

    已封状态下 60 秒采一次，所以「首封」是封板后最多 60 秒内的第一个采样。
    """
    path = os.path.join(DATA, 'intraday', 'near_limit', f'{day}.csv')
    if not os.path.exists(path):
        return {}
    acc = {}
    for r in read_csv(path):
        if r.get('已涨停') != '1':
            continue
        sh = shares.get(r['代码']) or 0
        if not sh:
            continue
        try:
            mv = float(r['买一量']) * 100 / sh * 100
        except ValueError:
            continue
        acc.setdefault(r['代码'], []).append(mv)
    return {c: (v[0], max(v)) for c, v in acc.items()}


def load_events(day):
    path = os.path.join(DATA, 'intraday_events', f'{day}.csv')
    if not os.path.exists(path):
        return {}
    out = {}
    for r in read_csv(path):
        out.setdefault(r['代码'], r)       # 同一只票多题材去重
    return out


def bucket_of(mv):
    if mv is None:
        return '无采样'
    for edge, label in BUCKETS:
        if mv >= edge:
            return label
    return '无采样'


def summarize(rows):
    out = []
    for _, label in BUCKETS + [(None, '无采样')]:
        grp = [x for x in rows if x['bucket'] == label]
        if not grp:
            continue
        broke = sum(1 for x in grp if x['broke'])
        closed = sum(1 for x in grp if x['sealed_close'])
        pcts = [x['close_pct'] for x in grp if x['close_pct'] is not None]
        out.append({
            'bucket': label, 'n': len(grp), 'broke': broke,
            'break_rate': broke / len(grp) * 100,
            'closed': closed, 'close_rate': closed / len(grp) * 100,
            'med_close': statistics.median(pcts) if pcts else None,
        })
    return out


def write_history(day, stats):
    rows = []
    if os.path.exists(HIST):
        rows = [r for r in read_csv(HIST) if r.get('日期') != day]
    for s in stats:
        rows.append({
            '日期': day, '首封封流': s['bucket'], '样本': s['n'],
            '炸板': s['broke'], '炸板率': round(s['break_rate'], 1),
            '收盘封住': s['closed'], '封住率': round(s['close_rate'], 1),
            '收盘涨幅中位': (round(s['med_close'], 2)
                              if s['med_close'] is not None else ''),
        })
    rows.sort(key=lambda r: (r['日期'], r['首封封流']))
    with open(HIST, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def report(day):
    shares = load_shares(day)
    seals = first_seal(day, shares)
    events = load_events(day)
    rows = []
    for code, e in events.items():
        if not e.get('首次封板'):
            continue                 # 当天没封过板的成员不进样本
        first, mx = seals.get(code, (None, None))
        try:
            close_pct = float(e.get('收盘涨幅') or '')
        except ValueError:
            close_pct = None
        rows.append({
            'code': code, 'name': e.get('名称') or code,
            'first': first, 'max': mx, 'bucket': bucket_of(first),
            'broke': bool(e.get('炸板时间')),
            'sealed_close': e.get('收盘封住') == '是',
            'close_pct': close_pct,
        })
    stats = summarize(rows)
    n_seal = len(rows)
    broke = sum(1 for x in rows if x['broke'])

    lines = [f'# {day} 当天首次封板时的封流 vs 炸板', '',
             f'封板样本 {n_seal} 只，其中炸板 {broke} 只'
             f'（{broke / n_seal * 100:.1f}%）。',
             '', '| 首封封流 | 样本 | 炸板 | 炸板率 | 收盘封住 | 封住率 | 收盘涨幅中位 |',
             '|---|---:|---:|---:|---:|---:|---:|']
    for s in stats:
        med = f"{s['med_close']:+.2f}%" if s['med_close'] is not None else '--'
        lines.append(f"| {s['bucket']} | {s['n']} | {s['broke']} | "
                     f"{s['break_rate']:.0f}% | {s['closed']} | "
                     f"{s['close_rate']:.0f}% | {med} |")
    strong = [x for x in rows if x['max'] is not None and x['max'] >= 1.5]
    weak = [x for x in rows if x['max'] is not None and x['max'] < 1.5]
    if strong or weak:
        lines += ['', '按当天最高封流是否到过 1.5%（强封）分：']
        for label, grp in (('到过强封', strong), ('没到强封', weak)):
            if not grp:
                continue
            b = sum(1 for x in grp if x['broke'])
            lines.append(f"- {label}：{len(grp)} 只，炸板 {b} 只"
                         f"（{b / len(grp) * 100:.0f}%）")
    lines += ['', '> 样本＝当天进过自选监控的池内成员（涨速触发），不是全市场；'
                  '「首封」是封板后最多 60 秒内的第一次采样，不是逐笔封单。']
    return '\n'.join(lines) + '\n', stats, n_seal, broke


def latest_day():
    d = os.path.join(DATA, 'intraday_events')
    files = [f[:-4] for f in os.listdir(d) if f.endswith('.csv')]
    return max(files) if files else ''


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--date', default=None)
    args = ap.parse_args()
    day = args.date or latest_day()
    if not day:
        print('没有分钟事件数据', flush=True)
        return 1
    text, stats, n, broke = report(day)
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(os.path.join(OUT_DIR, 'seal_first_vs_break.md'), 'w',
              encoding='utf-8') as f:
        f.write(text)
    write_history(day, stats)
    print(text)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
