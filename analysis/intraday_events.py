# -*- coding: utf-8 -*-
import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
for _d in ('core', 'fetch', 'analysis', 'render'):
    _p = _os.path.join(ROOT, _d)
    if _p not in _sys.path:
        _sys.path.insert(0, _p)

"""把网站 60 秒成分股快照抽成「每只池内股当天的事件表」。

每行一个（题材, 代码）：
  首次过 7% / 首次进入涨停前 2% / 前 1% / 首次封板 / 炸板 / 回封 /
  最后封板 / 封板分钟 / 收盘是否封住 / 最高涨幅 / 收盘涨幅

数据源：data/intraday/web/members_YYYYMMDD.csv，快照间隔约 55-69 秒，
所以时间精度约 ±1 分钟；覆盖 09:10-15:06。

用法：
    python3 analysis/intraday_events.py --date 20261208
"""
import argparse
import csv
import glob
import os
from collections import defaultdict

import analyze_mainline_top as A
from analyze_mainline_top import limit_pct

WEB = os.path.join(ROOT, 'data', 'intraday', 'web')
OUTDIR = os.path.join(ROOT, 'data', 'intraday_events')


def tsec(s):
    s = s.split()[-1]
    h, m, sec = map(int, s.split(':'))
    return h * 3600 + m * 60 + sec


def f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def fmt(sec):
    if sec is None:
        return ''
    return f'{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--date', help='交易日 YYYYMMDD，默认最新')
    a = ap.parse_args()
    files = sorted(glob.glob(os.path.join(WEB, 'members_*.csv')))
    if not files:
        raise SystemExit('没有找到 data/intraday/web/members_*.csv')
    date = a.date or os.path.basename(files[-1])[8:16]
    path = os.path.join(WEB, f'members_{date}.csv')
    rows = list(csv.DictReader(open(path, encoding='utf-8-sig')))

    groups = defaultdict(list)
    for r in rows:
        groups[(r['题材'], r['代码'])].append(r)

    out = []
    open_sec = 9 * 3600 + 30 * 60
    for (theme, code), grp in groups.items():
        grp.sort(key=lambda r: tsec(r['时间']))
        lg = limit_pct(code) * 100
        first7 = first2 = first1 = first_lim = None
        first_gain = None
        break_t = reseal_t = last_lim = None
        max_gain = None
        close_gain = None
        close_sealed = False
        open_gain = None
        open_seal = False
        n = 0
        for r in grp:
            t = tsec(r['时间'])
            if t < open_sec:
                continue
            px, lim, g = f(r['现价']), f(r['涨停价']), f(r['涨幅'])
            if px is None or px <= 0 or g is None:
                continue
            n += 1
            if open_gain is None:
                open_gain = f(r['今开涨幅'])
            max_gain = g if max_gain is None else max(max_gain, g)
            close_gain = g
            if first7 is None and g >= 7.0:
                first7 = t
            if first2 is None and g >= lg - 2.0:
                first2 = t
            if first1 is None and g >= lg - 1.0:
                first1 = t
            at = lim is not None and px >= lim - 0.005
            if n == 1 and at:
                open_seal = True
            if at:
                if first_lim is None:
                    first_lim = t
                    first_gain = g
                if break_t is not None and reseal_t is None:
                    reseal_t = t
                last_lim = t
                close_sealed = True
            else:
                if first_lim is not None and break_t is None and t > first_lim:
                    break_t = t
                close_sealed = False
        if first_lim is None:
            close_sealed = False
        out.append({
            '日期': date, '题材': theme, '代码': code,
            '名称': grp[0]['名称'], '涨停幅度': round(lg, 2),
            '开盘涨幅': open_gain, '开盘即封': '是' if open_seal else '否',
            '首次过7': fmt(first7),
            '首次前2%': fmt(first2),
            '首次前1%': fmt(first1),
            '首次封板': fmt(first_lim),
            '封板时涨幅': first_gain,
            '炸板时间': fmt(break_t),
            '回封时间': fmt(reseal_t),
            '最后封板': fmt(last_lim),
            '封板分钟': (round((last_lim - first_lim) / 60, 1)
                         if first_lim is not None and last_lim is not None else None),
            '收盘封住': '是' if close_sealed else '否',
            '最高涨幅': max_gain,
            '收盘涨幅': close_gain,
            '快照数': n,
            '星标': '是' if grp[0].get('星标') == '1' else '',
        })

    out.sort(key=lambda x: (x['题材'], x['代码']))
    os.makedirs(OUTDIR, exist_ok=True)
    dst = os.path.join(OUTDIR, f'{date}.csv')
    cols = ['日期', '题材', '代码', '名称', '涨停幅度', '开盘涨幅', '开盘即封',
            '首次过7', '首次前2%', '首次前1%', '首次封板', '封板时涨幅',
            '炸板时间', '回封时间', '最后封板', '封板分钟', '收盘封住',
            '最高涨幅', '收盘涨幅', '快照数', '星标']
    with open(dst, 'w', newline='', encoding='utf-8-sig') as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(out)

    codes = {x['代码'] for x in out}
    sealed = {x['代码'] for x in out if x['首次封板']}
    open_seal = {x['代码'] for x in out if x['开盘即封'] == '是'}
    close_sealed = {x['代码'] for x in out if x['收盘封住'] == '是'}
    near1 = {x['代码'] for x in out if x['首次前1%']}
    near2 = {x['代码'] for x in out if x['首次前2%']}
    near1_no_seal = near1 - sealed
    print(f'{date}: {len(out)} 行（{len(codes)} 只），快照数中位 '
          f'{sorted(x["快照数"] for x in out)[len(out) // 2]}')
    print(f'  过7% {sum(1 for x in out if x["首次过7"])} 行；'
          f'前2% {len(near2)} 只；前1% {len(near1)} 只')
    print(f'  曾封板 {len(sealed)} 只（开盘即封 {len(open_seal)} 只，'
          f'可扫 {len(sealed - open_seal)} 只）；收盘仍封 {len(close_sealed)} 只')
    print(f'  进入前1%但从未封板：{len(near1_no_seal)} 只')
    print(f'明细：{dst}')


if __name__ == '__main__':
    main()
