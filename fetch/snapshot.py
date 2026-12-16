# -*- coding: utf-8 -*-
import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
for _d in ('core', 'fetch', 'analysis', 'render'):
    _p = _os.path.join(ROOT, _d)
    if _p not in _sys.path:
        _sys.path.insert(0, _p)
"""每日涨停快照：把当天涨停股和题材归类追加到 CSV，供事后统计延续性。

用法:
    python3 snapshot.py                          # 今天；休市则自动取最近交易日
    python3 snapshot.py --date 20261113          # 指定某一天
    python3 snapshot.py --start 20261101 --end 20261113   # 指定区间
    python3 snapshot.py --backfill 10            # 回补最近 10 个交易日

同一日期重复运行会覆盖该日数据，不会重复追加。
"""
import argparse
import csv
import datetime
import os
import sys

import theme_rank_v1 as T

HERE = ROOT
DATA_DIR = os.path.join(HERE, 'data')
CSV_PATH = os.path.join(DATA_DIR, 'limit_up_snapshots.csv')

# (内部字段, CSV 表头)。表头用中文，方便 Excel 查看；
# 读取时同时认内部字段名和中文表头，旧文件也能继续读。
COLUMNS = [
    ('date', '日期'),
    ('code', '代码'),
    ('name', '名称'),
    ('streak', '连板数'),
    ('high_days', '涨停高度'),
    ('group', '主题材'),
    ('groups_all', '全部题材'),
    ('overlap', '是否叠加'),
    ('matched_tag', '命中标签'),
    ('first_tag', '首标签'),
    ('first_time', '封板时间'),
    ('turnover', '换手率'),
    ('rel_turnover', '相对换手'),
    ('latest', '收盘价'),
    ('open', '开盘价'),
    ('order_amount', '封单金额'),
    ('reason', '涨停原因'),
]
HEADER = [h for _, h in COLUMNS]
_ALIASES = {k: (k, h) for k, h in COLUMNS}


def cell(row, key):
    """取一列值，兼容旧版英文表头和新版中文表头。"""
    for alias in _ALIASES[key]:
        if alias in row:
            return row[alias]
    return ''


def _normalize(row):
    return {h: cell(row, k) for k, h in COLUMNS}


def rows_from_data(data):
    """从已分析好的数据里生成快照记录（中文表头）。"""
    out = []
    for s in data['stocks']:
        groups = s.get('groups_all') or []
        out.append({
            '日期': data['date'],
            '代码': s['code'],
            '名称': s['name'],
            '连板数': str(T._streak(s['high_days'])),
            '涨停高度': s['high_days'],
            '主题材': s['group'] or '',
            '全部题材': '|'.join(groups),
            '是否叠加': '1' if len(groups) > 1 else '0',
            '命中标签': s.get('matched_tag') or '',
            '首标签': s.get('first_tag') or '',
            '封板时间': s['first_time'],
            '换手率': f"{s['turnover']:.2f}",
            '相对换手': '',      # 由 backfill_rel.py 按日 K 缓存补
            '收盘价': f"{s['latest']:.2f}",
            '开盘价': '',      # 由 backfill_open.py 按日 K 补
            '封单金额': str(int(s['order_amount'])),
            '涨停原因': '+'.join(s['reason']),
        })
    return out


def rows_for(date):
    """返回该日所有涨停股的记录；非交易日返回空列表。"""
    return rows_from_data(T.analyze(date))


def recent_weekdays(n, end=None):
    """从今天往前取 n 个工作日（含今天），跳过周末。"""
    day = end or datetime.date.today()
    out = []
    while len(out) < n:
        if day.weekday() < 5:
            out.append(day.strftime('%Y%m%d'))
        day -= datetime.timedelta(days=1)
    return out


def date_range(start, end):
    """闭区间内的所有工作日。"""
    d0 = datetime.datetime.strptime(start, '%Y%m%d').date()
    d1 = datetime.datetime.strptime(end, '%Y%m%d').date()
    out, d = [], d0
    while d <= d1:
        if d.weekday() < 5:
            out.append(d.strftime('%Y%m%d'))
        d += datetime.timedelta(days=1)
    return out


def latest_with_data(start_date, max_back=10):
    """从 start_date 往前找最近一个有涨停数据的交易日。"""
    d = start_date
    for _ in range(max_back):
        if d.weekday() < 5:
            date = d.strftime('%Y%m%d')
            rows = rows_for(date)
            if rows:
                return date, rows
        d -= datetime.timedelta(days=1)
    return None, []


def write_rows(new_rows):
    """按日期覆盖写入，保留其他日期的历史数据。"""
    os.makedirs(DATA_DIR, exist_ok=True)
    new_dates = {cell(r, 'date') for r in new_rows}

    old_rows = []
    if os.path.exists(CSV_PATH):
        with open(CSV_PATH, encoding='utf-8-sig', newline='') as f:
            old_rows = [_normalize(r) for r in csv.DictReader(f)
                        if cell(r, 'date') not in new_dates]

    all_rows = old_rows + [_normalize(r) for r in new_rows]
    all_rows.sort(key=lambda r: (r['日期'], r['代码']))
    with open(CSV_PATH, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=HEADER)
        w.writeheader()
        w.writerows(all_rows)
    return len(old_rows), len(new_rows), len(all_rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--date', default=None, help='YYYYMMDD，指定某一天')
    ap.add_argument('--start', default=None, help='区间起始 YYYYMMDD')
    ap.add_argument('--end', default=None, help='区间结束 YYYYMMDD')
    ap.add_argument('--backfill', type=int, default=0,
                    help='回补最近 N 个交易日（有数据的工作日）')
    args = ap.parse_args()

    collected = []
    if args.start or args.end:
        if not (args.start and args.end):
            ap.error('--start 和 --end 需要同时指定')
        collected = [(d, rows_for(d))
                     for d in date_range(args.start, args.end)]
        collected = [(d, r) for d, r in collected if r]
    elif args.date:
        collected = [(args.date, rows_for(args.date))]
    elif args.backfill:
        # 只补已收盘的交易日：盘中抓当天会拿到残缺的涨停池，写进去会污染数据
        today = datetime.date.today().strftime('%Y%m%d')
        for d in recent_weekdays(args.backfill * 3):
            if d >= today:
                continue
            if len(collected) >= args.backfill:
                break
            rows = rows_for(d)
            if rows:
                collected.append((d, rows))
    else:
        today = datetime.date.today()
        date, rows = latest_with_data(today)
        if date and date != today.strftime('%Y%m%d'):
            print(f'今天 {today:%Y%m%d} 休市，改为记录最近交易日 {date}')
        if rows:
            collected = [(date, rows)]

    all_rows = []
    for d, rows in collected:
        if not rows:
            print(f'{d}：非交易日或无涨停数据，跳过')
            continue
        all_rows.extend(rows)
        print(f'{d}：{len(rows)} 家涨停')

    if not all_rows:
        print('没有可写入的数据（休市日无需记录）')
        return 0

    old, new, total = write_rows(all_rows)
    print(f'已写入 {CSV_PATH}')
    print(f'本次 {len(collected)} 个交易日 / {new} 条，'
          f'历史保留 {old} 条，累计 {total} 条')

    # 记录完顺手打一份延续性统计
    try:
        import analyze_continuation
        stats = analyze_continuation.summary()
    except Exception as e:
        stats = None
        print(f'[warn] 统计失败：{e}')
    if stats:
        print()
        print(stats)
    return 0


if __name__ == '__main__':
    sys.exit(main())
