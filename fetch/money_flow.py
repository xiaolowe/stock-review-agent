#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""新浪日资金流：按日落盘 data/money_flow/<日期>.csv。

字段（新浪 MoneyFlow 接口）：
  净流入      netamount，元
  净流入率    ratioamount，转成 %
  超大单净额  r0_net，元
  超大单占比  r0_ratio，转成 %

用法:
    python3 fetch/money_flow.py --backfill        # 回补快照里出现过的全部股票（约 4000 只，20 分钟）
    python3 fetch/money_flow.py --update          # 只补当天 40 日池（约 1350 只，5 分钟）
    python3 fetch/money_flow.py --update --date 20261211
    python3 fetch/money_flow.py --backfill --limit 50   # 小样本试跑
"""
import argparse
import collections
import csv
import datetime
import json
import os
import ssl
import sys
import time
import urllib.request

import certifi

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for _p in (ROOT, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

UP = os.path.join(ROOT, 'data', 'limit_up_snapshots.csv')
BR = os.path.join(ROOT, 'data', 'limit_break_snapshots.csv')
OUT_DIR = os.path.join(ROOT, 'data', 'money_flow')
COLS = ['日期', '代码', '名称', '收盘价', '涨跌幅',
        '净流入', '净流入率', '超大单净额', '超大单占比']
URL = ('https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/'
       'MoneyFlow.ssl_qsfx_zjlrqs?page=1&num={n}&sort=opendate&asc=0&daima={sym}')
HEADERS = {'User-Agent': 'Mozilla/5.0'}
CTX = ssl.create_default_context(cafile=certifi.where())


def sym(code):
    return ('sh' if code[0] == '6' else 'sz' if code[0] in '03' else 'bj') + code


def read_snapshot_dates():
    by_day = collections.defaultdict(set)
    names = {}
    for path in (UP, BR):
        if not os.path.exists(path):
            continue
        with open(path, encoding='utf-8-sig') as f:
            for r in csv.DictReader(f):
                by_day[r['日期']].add(r['代码'])
                names[r['代码']] = r.get('名称') or names.get(r['代码'], r['代码'])
    return by_day, names


def fetch(code, n, retries=2):
    url = URL.format(n=n, sym=sym(code))
    for i in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            raw = urllib.request.urlopen(req, timeout=10, context=CTX).read().decode('utf-8', 'replace')
            data = json.loads(raw)
            return data if isinstance(data, list) else []
        except Exception as e:
            if i == retries:
                print(f'  {code} 失败: {e}', flush=True)
                return []
            time.sleep(1.0 + i)
    return []


def rows_of(code, name, rec):
    try:
        return {
            '日期': rec['opendate'].replace('-', ''),
            '代码': code,
            '名称': name,
            '收盘价': f"{float(rec['trade']):.2f}",
            '涨跌幅': f"{float(rec['changeratio']) * 100:.2f}",
            '净流入': f"{float(rec['netamount']):.0f}",
            '净流入率': f"{float(rec['ratioamount']) * 100:.2f}",
            '超大单净额': f"{float(rec['r0_net']):.0f}",
            '超大单占比': f"{float(rec['r0_ratio']) * 100:.2f}",
        }
    except (KeyError, TypeError, ValueError):
        return None


def pool_codes(day, names):
    """当前 40 日池：day 之前 40 个交易日的涨停股（不含当日）。"""
    by_day, _ = read_snapshot_dates()
    days = sorted(d for d in by_day if d < day)
    if not days:
        return []
    win = days[-40:]
    return sorted({c for d in win for c in by_day[d]})


def write_dates(by_date):
    os.makedirs(OUT_DIR, exist_ok=True)
    for d, rows in sorted(by_date.items()):
        path = os.path.join(OUT_DIR, f'{d}.csv')
        if os.path.exists(path):
            with open(path, encoding='utf-8-sig') as f:
                old = {r['代码']: r for r in csv.DictReader(f)}
            for r in rows:
                old[r['代码']] = r
            rows = list(old.values())
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8-sig', newline='') as f:
            w = csv.DictWriter(f, fieldnames=COLS)
            w.writeheader()
            w.writerows(sorted(rows, key=lambda r: r['代码']))
        os.replace(tmp, path)


def backfill(limit=0, days=300):
    by_day, names = read_snapshot_dates()
    codes = sorted({c for d in by_day for c in by_day[d]})
    if limit:
        codes = codes[:limit]
    print(f'回补 {len(codes)} 只，历史 {days} 个交易日', flush=True)
    chunk = 200
    for start in range(0, len(codes), chunk):
        part = codes[start:start + chunk]
        by_date = collections.defaultdict(list)
        for i, code in enumerate(part, 1):
            recs = fetch(code, days)
            for rec in recs:
                row = rows_of(code, names.get(code, code), rec)
                if row:
                    by_date[row['日期']].append(row)
            time.sleep(0.10)
            if (start + i) % 100 == 0:
                print(f'  {start + i}/{len(codes)}', flush=True)
        write_dates(by_date)
        print(f'  chunk {start + len(part)} 完成，已落 {len(by_date)} 个日期', flush=True)
    print('回补完成', flush=True)


def update(day):
    by_day, names = read_snapshot_dates()
    # 当日涨停股也要补：首次涨停的票不在前 40 日池里，否则当晚选股缺资金列
    codes = sorted(set(pool_codes(day, names)) | by_day.get(day, set()))
    print(f'{day} 当日池 {len(codes)} 只', flush=True)
    by_date = collections.defaultdict(list)
    for i, code in enumerate(codes, 1):
        recs = fetch(code, 2)
        for rec in recs:
            row = rows_of(code, names.get(code, code), rec)
            if row and row['日期'] <= day:
                by_date[row['日期']].append(row)
        time.sleep(0.10)
        if i % 100 == 0:
            print(f'  {i}/{len(codes)}', flush=True)
    write_dates(by_date)
    got = {d: len(v) for d, v in by_date.items()}
    print('已写入', got, flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--backfill', action='store_true')
    ap.add_argument('--update', action='store_true')
    ap.add_argument('--date', default='')
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--days', type=int, default=300)
    a = ap.parse_args()
    if not a.backfill and not a.update:
        a.update = True
    if a.backfill:
        backfill(limit=a.limit, days=a.days)
    if a.update:
        day = a.date or datetime.datetime.now().strftime('%Y%m%d')
        update(day)


if __name__ == '__main__':
    main()
