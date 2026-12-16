# -*- coding: utf-8 -*-
import os as _os, sys as _sys
HERE = _os.path.dirname(_os.path.abspath(__file__))
ROOT = _os.path.dirname(HERE)
for _p in (ROOT, HERE) + tuple(_os.path.join(ROOT, _d)
                               for _d in ('core', 'fetch', 'analysis', 'render')):
    if _os.path.exists(_p) and _p not in _sys.path:
        _sys.path.insert(0, _p)

"""每日炸板池快照：和涨停快照并列的独立文件。

为什么单独一份、不并进 limit_up_snapshots.csv：
  - 有十几个分析脚本在读涨停快照，把炸板混进去会被当成涨停统计，题材/连板全部失真
  - 扶摇炸板池没有「涨停原因」字段，本来就没法像涨停池那样直接归类题材
  - 两表用「日期+代码」join 即可，需要题材时回查涨停历史

列尽量和涨停快照对齐，方便并表。

用法:
    python3 fetch/break_snapshot.py                 # 今天（休市自动回退到最近交易日）
    python3 fetch/break_snapshot.py --date 20261204
    python3 fetch/break_snapshot.py --start 20261101 --end 20261204
    python3 fetch/break_snapshot.py --backfill 10    # 补最近 10 个交易日里缺的
    python3 fetch/break_snapshot.py --seed-json      # 从 data/fuyao_pools.json 导入历史
"""
import argparse
import collections
import csv
import datetime
import json
import os
import sys

import fuyao_pools as F

CSV_PATH = os.path.join(ROOT, 'data', 'limit_break_snapshots.csv')
UP_CSV = os.path.join(ROOT, 'data', 'limit_up_snapshots.csv')
COLUMNS = ['日期', '代码', '名称', '首次封板', '末次封板', '开板次数',
           '换手率', '成交额', '收盘价', '涨跌幅', '是否ST',
           '主题材', '题材依据', '距涨停']
MAX_GAP = 60          # 前后最多看这么多交易日，太远的题材算过期


def _fmt(x, nd=2):
    try:
        return f'{float(x):.{nd}f}'
    except (TypeError, ValueError):
        return ''


def rows_from_items(date, items):
    out = []
    for x in items:
        name = x.get('name') or ''
        out.append({
            '日期': date,
            '代码': x.get('ticker') or x.get('code') or '',
            '名称': name,
            '首次封板': x.get('first_seal_time') or x.get('seal') or '',
            '末次封板': x.get('last_seal_time') or '',
            '开板次数': str(x.get('open_times') or 0),
            '换手率': _fmt(x.get('turnover_ratio_pct')),
            '成交额': _fmt(x.get('turnover'), 0),
            '收盘价': _fmt(x.get('last_price') or x.get('close')),
            '涨跌幅': _fmt(x.get('price_change_ratio_pct') or x.get('pct')),
            '是否ST': '1' if 'ST' in name.upper() else '0',
        })
    return out


def fetch_date(date):
    items = F.fetch_pool('limit-break-pool', date)
    return rows_from_items(date, items or [])


def latest_trading(end=None, max_back=8):
    """从 end（含）往前找第一个有炸板数据的交易日。"""
    d = end or datetime.date.today()
    for _ in range(max_back):
        if d.weekday() < 5:
            date = d.strftime('%Y%m%d')
            rows = fetch_date(date)
            if rows:
                return date, rows
        d -= datetime.timedelta(days=1)
    return None, []


def read_csv():
    if not os.path.exists(CSV_PATH):
        return []
    with open(CSV_PATH, encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def _write_all(rows):
    rows = sorted(rows, key=lambda r: (r['日期'], r['代码']))
    os.makedirs(os.path.dirname(CSV_PATH), exist_ok=True)
    tmp = CSV_PATH + '.tmp'
    with open(tmp, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, extrasaction='ignore')
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, CSV_PATH)


def write_rows(new_rows):
    """按日期覆盖：新行替换同日期旧行，其他日期保留。"""
    new_dates = {r['日期'] for r in new_rows}
    old = [r for r in read_csv() if r['日期'] not in new_dates]
    all_rows = old + new_rows
    _write_all(all_rows)
    return len(old), len(new_rows), len(all_rows)


def build_hist():
    """从涨停快照建 代码 -> [(日期, 主题材)]，并给交易日编序号。"""
    hist = collections.defaultdict(list)
    dates = set()
    if not os.path.exists(UP_CSV):
        return hist, {}
    with open(UP_CSV, encoding='utf-8-sig') as f:
        for r in csv.DictReader(f):
            c = r.get('代码') or r.get('code')
            d = r.get('日期') or r.get('date')
            th = r.get('主题材') or r.get('group') or ''
            if c and d:
                hist[c].append((d, th))
                dates.add(d)
    for c in hist:
        hist[c].sort()
    cal = sorted(dates)
    return hist, {d: i for i, d in enumerate(cal)}


def _theme_of(hist, idx, code, date):
    """炸板票的题材：取前后最近一次涨停的题材，优先更近的，平手取之前的。

    炸板池没有涨停原因，只能靠这只票自己的涨停历史反推；超过 MAX_GAP 个交易日
    算过期，归「未归类」。
    """
    if date not in idx:
        return '', '无', ''
    i = idx[date]
    best = None
    for dd, th in hist.get(code, []):
        if not th or dd not in idx:
            continue
        gap = idx[dd] - i            # <0 之前，>0 之后（未来）
        dist = abs(gap)
        if dist == 0 or dist > MAX_GAP:
            continue
        if best is None or dist < best[0] or (dist == best[0] and gap < 0):
            best = (dist, gap, th)
    if not best:
        return '', '无', ''
    _, gap, th = best
    return th, ('上次涨停' if gap < 0 else '下次涨停'), str(gap)


def classify_file():
    """给缺题材的炸板行补「主题材 / 题材依据 / 距涨停」。"""
    hist, idx = build_hist()
    rows = read_csv()
    hits = 0
    for r in rows:
        th, src, gap = _theme_of(hist, idx, r['代码'], r['日期'])
        r['主题材'] = th or '未归类'
        r['题材依据'] = src
        r['距涨停'] = gap
        if th:
            hits += 1
    _write_all(rows)
    return hits, len(rows)


def seed_from_json():
    """把已经拉好的 data/fuyao_pools.json 里的炸板记录写成历史快照。"""
    path = os.path.join(ROOT, 'data', 'fuyao_pools.json')
    data = json.load(open(path, encoding='utf-8'))
    rows = []
    for date, v in data.items():
        rows.extend(rows_from_items(date, v.get('break') or []))
    return write_rows(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--date', default=None)
    ap.add_argument('--start', default=None)
    ap.add_argument('--end', default=None)
    ap.add_argument('--backfill', type=int, default=0)
    ap.add_argument('--seed-json', action='store_true')
    ap.add_argument('--classify', action='store_true', help='只补题材归类，不抓数据')
    args = ap.parse_args()

    if args.classify:
        hits, total = classify_file()
        print(f'题材归类完成：{hits}/{total} 有题材（{hits / total * 100:.0f}%）')
        return 0

    if args.seed_json:
        old, new, total = seed_from_json()
        hits, total = classify_file()
        print(f'从 fuyao_pools.json 导入炸板 {new} 条，共 {total} 条 → {CSV_PATH}')
        print(f'题材归类：{hits}/{total}（{hits / total * 100:.0f}%）')
        return 0

    collected = []
    if args.start and args.end:
        d0 = datetime.datetime.strptime(args.start, '%Y%m%d').date()
        d1 = datetime.datetime.strptime(args.end, '%Y%m%d').date()
        d = d0
        while d <= d1:
            if d.weekday() < 5:
                date = d.strftime('%Y%m%d')
                rows = fetch_date(date)
                if rows:
                    collected.append((date, rows))
            d += datetime.timedelta(days=1)
    elif args.backfill:
        have = {r['日期'] for r in read_csv()}
        d = datetime.date.today()
        got = 0
        for _ in range(args.backfill * 3):
            if got >= args.backfill:
                break
            if d.weekday() < 5:
                date = d.strftime('%Y%m%d')
                if date not in have:
                    rows = fetch_date(date)
                    if rows:
                        collected.append((date, rows))
                        got += 1
            d -= datetime.timedelta(days=1)
    else:
        date = args.date
        if date:
            rows = fetch_date(date)
        else:
            date, rows = latest_trading()
        if not rows:
            print(f'{date}：无炸板数据（休市或接口无返回）')
            return 0
        collected = [(date, rows)]

    all_rows = []
    for d, rows in collected:
        all_rows.extend(rows)
        print(f'{d}：{len(rows)} 家炸板')
    if not all_rows:
        print('没有可写入的数据')
        return 0
    old, new, total = write_rows(all_rows)
    print(f'写入 {new} 条（替换同日旧数据），共 {total} 条 → {CSV_PATH}')
    hits, total = classify_file()
    print(f'题材归类：{hits}/{total}（{hits / total * 100:.0f}%）')
    return 0


if __name__ == '__main__':
    sys.exit(main())
