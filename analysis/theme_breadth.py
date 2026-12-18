# -*- coding: utf-8 -*-
"""收盘后题材情绪：每个题材近 10 日成员里，涨 >5% 和跌 >5% 的家数。

成员口径与网站一致：近 10 个交易日（不含当天）涨停过、已归类的票，
按题材去重；ST/退市剔除。涨幅取当天收盘（优先网站收盘快照
data/intraday/web/pool_close_<日期>.csv，缺失时回退
data/money_flow/<日期>.csv；只有最新交易日才用腾讯行情补，
避免重出旧日期时把今天的涨幅当成历史）。

用法:
    python3 analysis/theme_breadth.py
    python3 analysis/theme_breadth.py --date 20261215
输出:
    data/replay/theme_breadth_<日期>.md
    data/replay/theme_breadth_history.csv（按日期累积）
"""
import argparse
import collections
import csv
import os
import ssl
import statistics
import sys
import urllib.request

import certifi

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _d in ('core', 'fetch', 'analysis', 'render'):
    _p = os.path.join(ROOT, _d)
    if _p not in sys.path:
        sys.path.insert(0, _p)

from stock_names import is_excluded, latest_names  # noqa: E402

SNAP = os.path.join(ROOT, 'data', 'limit_up_snapshots.csv')
WEB = os.path.join(ROOT, 'data', 'intraday', 'web')
MF = os.path.join(ROOT, 'data', 'money_flow')
OUT = os.path.join(ROOT, 'data', 'replay')
HIST = os.path.join(OUT, 'theme_breadth_history.csv')
_CTX = ssl.create_default_context(cafile=certifi.where())


def read_rows(path):
    with open(path, encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


def close_pct(day):
    """收盘快照里的代码 → 涨幅；没有快照返回空表。"""
    path = os.path.join(WEB, f'pool_close_{day}.csv')
    out = {}
    if not os.path.exists(path):
        return out
    for r in read_rows(path):
        try:
            out[r['代码']] = float(r['涨幅'])
        except (KeyError, TypeError, ValueError):
            continue
    return out


def money_flow_pct(day):
    """资金流文件里的代码 → 涨幅；用于没有收盘快照的历史日期。"""
    path = os.path.join(MF, f'{day}.csv')
    out = {}
    if not os.path.exists(path):
        return out
    for r in read_rows(path):
        try:
            out[r['代码']] = float(r['涨跌幅'])
        except (KeyError, TypeError, ValueError):
            continue
    return out


def _sym(code):
    if code.startswith('6'):
        return 'sh' + code
    if code.startswith(('0', '3')):
        return 'sz' + code
    return 'bj' + code


def fetch_pct(codes):
    """腾讯行情补收盘涨幅，只用于最新交易日。"""
    out = {}
    codes = sorted(codes)
    for i in range(0, len(codes), 60):
        url = ('https://qt.gtimg.cn/q='
               + ','.join(_sym(c) for c in codes[i:i + 60]))
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        try:
            raw = urllib.request.urlopen(req, timeout=8, context=_CTX).read()
            raw = raw.decode('gbk', 'replace')
        except Exception:
            continue
        for line in raw.split(';'):
            if '="' not in line:
                continue
            p = line.split('="', 1)[1].strip('"').split('~')
            if len(p) < 6:
                continue
            try:
                cur, pre = float(p[3]), float(p[4])
            except ValueError:
                continue
            if cur > 0 and pre > 0:
                out[p[2]] = (cur / pre - 1) * 100
    return out


def build(day=''):
    rows = read_rows(SNAP)
    dates = sorted({r['日期'] for r in rows})
    day = day or dates[-1]
    win = [d for d in dates if d < day][-10:]
    if len(win) < 10:
        return None
    sub = [r for r in rows if r['日期'] in win]

    names = latest_names({r['代码'] for r in sub})
    sub = [r for r in sub if not is_excluded(names.get(r['代码']) or r['名称'])]
    members = collections.defaultdict(set)
    for r in sub:
        th = (r.get('主题材') or '').strip()
        if th in ('', '其他', '未归类'):
            continue
        members[th].add(r['代码'])
    if not members:
        return None

    pct = close_pct(day)
    all_codes = {c for cs in members.values() for c in cs}
    missing = [c for c in all_codes if c not in pct]
    if missing:
        flow = money_flow_pct(day)
        for c in missing:
            if c in flow:
                pct[c] = flow[c]
        missing = [c for c in all_codes if c not in pct]
    if missing and day == dates[-1]:
        pct.update(fetch_pct(missing))

    agg = []
    for th, cs in members.items():
        vals = [pct[c] for c in cs if c in pct]
        up = sum(1 for v in vals if v > 5)
        down = sum(1 for v in vals if v < -5)
        agg.append({
            'theme': th, 'n': len(cs), 'up': up, 'down': down,
            'net': up - down,
            'avg': statistics.mean(vals) if vals else None,
            'covered': len(vals),
        })
    agg.sort(key=lambda x: (-x['net'], -x['up'], -x['n'], x['theme']))

    all_vals = [pct[c] for c in all_codes if c in pct]
    if not all_vals:               # 旧日期没有收盘快照时宁可不出这一节
        return None
    return {
        'day': day, 'win': win, 'themes': agg,
        'total': len(all_codes), 'covered': len(all_vals),
        'up': sum(1 for v in all_vals if v > 5),
        'down': sum(1 for v in all_vals if v < -5),
    }


def markdown(day=''):
    d = build(day)
    if not d:
        return ''
    day = d['day']
    themes = [x for x in d['themes'] if x['n'] > 10]
    if not themes:
        return (f'## 题材 10 日成员涨跌\n\n'
                f'窗口 {d["win"][0]}~{d["win"][-1]}，没有 10 日成员超过 10 只的题材。')
    total = sum(x['n'] for x in themes)
    covered = sum(x['covered'] for x in themes)
    up = sum(x['up'] for x in themes)
    down = sum(x['down'] for x in themes)
    lines = [f'## 题材 10 日成员涨跌', '',
             f"窗口 {d['win'][0]}~{d['win'][-1]}，纳入 {total} 只"
             f"（{len(themes)} 个题材，仅列 10 日成员 >10 只），"
             f"涨幅覆盖 {covered}/{total}。",
             f"纳入题材成员：涨 >5% **{up}** 只，跌 <-5% **{down}** 只，"
             f"净差 {up - down:+d}。", '',
             '| 题材 | 10日成员 | 涨>5% | 跌>5% | 净差 | 平均涨幅 |',
             '|---|---:|---:|---:|---:|---:|']
    for x in themes:
        avg = f"{x['avg']:+.2f}%" if x['avg'] is not None else '-'
        lines.append(f"| {x['theme']} | {x['n']} | {x['up']} | {x['down']} | "
                     f"{x['net']:+d} | {avg} |")
    top = themes[:5]
    low = themes[-5:][::-1]
    lines += ['', '**净差前五**：' + '、'.join(
        f"{x['theme']}（+{x['up']}/-{x['down']}）" for x in top),
        '', '**净差后五**：' + '、'.join(
            f"{x['theme']}（+{x['up']}/-{x['down']}）" for x in low), '',
        '> 仅统计 10 日成员 >10 只的题材；涨幅 >5% / <-5% 为严格大于；'
        '成员按近 10 个交易日（不含当天）的涨停记录去重，ST/退市已剔除。', '']
    return '\n'.join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--date', default='')
    args = ap.parse_args()

    d = build(args.date)
    if not d:
        print('没有可统计的题材成员', file=sys.stderr)
        return 1
    day = d['day']
    text = (f"# {day[:4]}-{day[4:6]}-{day[6:]} 题材 10 日成员涨跌分布\n\n"
            + markdown(day).split('\n', 2)[2])
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, f'theme_breadth_{day}.md'), 'w',
              encoding='utf-8') as f:
        f.write(text)

    old = []
    if os.path.exists(HIST):
        old = [r for r in read_rows(HIST) if r.get('日期') != day]
    with open(HIST, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=['日期', '题材', '成员数', '涨5',
                                          '跌5', '净差', '平均涨幅', '覆盖数'])
        w.writeheader()
        for r in old:
            w.writerow(r)
        for x in d['themes']:
            w.writerow({'日期': day, '题材': x['theme'], '成员数': x['n'],
                        '涨5': x['up'], '跌5': x['down'], '净差': x['net'],
                        '平均涨幅': '' if x['avg'] is None else f"{x['avg']:.4f}",
                        '覆盖数': x['covered']})
    print(text)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
