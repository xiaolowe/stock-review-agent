# -*- coding: utf-8 -*-
import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
for _d in ('core', 'fetch', 'analysis', 'render'):
    _p = _os.path.join(ROOT, _d)
    if _p not in _sys.path:
        _sys.path.insert(0, _p)
"""回补每日涨停强度统计（封板率 / 炸板 / 各板晋级率）。

数据源：同花顺金融数据服务 /api/a-share/special-data/limit-up-statistics
（KEY 从 ~/.config/fuyao/api_key 读，不写进代码）

用法:
    python3 fuyao_sentiment.py               # 回补本地快照覆盖的全部交易日
    python3 fuyao_sentiment.py --start 20251103 --end 20261119
"""
import argparse
import csv
import json
import os
import ssl
import sys
import time
import urllib.request

KEY_PATH = os.path.expanduser('~/.config/fuyao/api_key')
BASE = 'https://fuyao.aicubes.cn/api/a-share/special-data/limit-up-statistics'
DOWN = 'https://fuyao.aicubes.cn/api/a-share/special-data/limit-down-pool'
OUT = 'data/sentiment.csv'
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE

HEADER = ['日期', '跌停家数', '封板率', '涨停家数', '触板家数', '炸板家数',
          '一板', '二板', '二板晋级率', '三板', '三板晋级率',
          '四板', '四板晋级率', '五板以上', '五板以上晋级率']

LEVELS = {'one': 0, 'two': 1, 'three': 2, 'four': 3, 'five_plus': 4}


def key():
    with open(KEY_PATH) as f:
        return f.read().strip()


def _date_ms(d):
    """YYYYMMDD → 上海时区零点的毫秒时间戳（跌停池用这个参数）。"""
    import datetime as _dt
    tz = _dt.timezone(_dt.timedelta(hours=8))
    return int(_dt.datetime.strptime(d, '%Y%m%d').replace(tzinfo=tz).timestamp() * 1000)


def fetch_down(date, api_key):
    """跌停家数：只数非 ST（与涨停家数剔 ST 口径一致）。"""
    total = 0
    page = 1
    while True:
        url = f'{DOWN}?date_ms={_date_ms(date)}&size=200&page={page}'
        req = urllib.request.Request(url, headers={'X-api-key': api_key,
                                                   'User-Agent': 'research'})
        d = json.loads(urllib.request.urlopen(req, timeout=20, context=CTX).read().decode())
        if d.get('code') != 0:
            return None
        data = d.get('data') or {}
        for it in data.get('item') or []:
            if 'ST' not in (it.get('name') or '').upper():
                total += 1
        pages = int((data.get('pagination') or {}).get('pages') or 1)
        if page >= pages:
            break
        page += 1
    return total


def fetch(date, api_key):
    url = f'{BASE}?date={date[:4]}-{date[4:6]}-{date[6:]}'
    req = urllib.request.Request(url, headers={'X-api-key': api_key,
                                               'User-Agent': 'research'})
    raw = urllib.request.urlopen(req, timeout=20, context=CTX).read().decode()
    d = json.loads(raw)
    if d.get('code') != 0:
        return None
    return d.get('data') or {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--start', default=None)
    ap.add_argument('--end', default=None)
    args = ap.parse_args()

    with open('data/limit_up_snapshots.csv', encoding='utf-8-sig') as f:
        days = sorted({r['日期'] for r in csv.DictReader(f)})
    if args.start:
        days = [d for d in days if d >= args.start]
    if args.end:
        days = [d for d in days if d <= args.end]

    api_key = key()
    rows, failed = [], []
    for i, d in enumerate(days, 1):
        try:
            x = fetch(d, api_key)
        except Exception:
            x = None
        if not x:
            failed.append(d)
            time.sleep(0.2)
            continue
        board = {b['board_level']: b for b in (x.get('page_boards') or [])}
        try:
            down = fetch_down(d, api_key)
        except Exception:
            down = None
        row = {'日期': d,
               '跌停家数': down if down is not None else '',
               '封板率': f"{(x.get('seal_rate') or 0) * 100:.2f}",
               '涨停家数': x.get('limit_up_stock_count') or 0,
               '触板家数': x.get('touched_limit_up_stock_count') or 0,
               '炸板家数': x.get('open_stock_count') or 0}
        names = ['一板', '二板', '三板', '四板', '五板以上']
        for lv, idx in LEVELS.items():
            b = board.get(lv) or {}
            row[names[idx]] = b.get('stock_count') or 0
            if lv == 'one':      # 一板没有晋级率（它是起点）
                continue
            row[names[idx] + '晋级率'] = (
                '' if b.get('promotion_rate') is None
                else f"{b['promotion_rate'] * 100:.1f}")
        rows.append(row)
        if i % 40 == 0:
            print(f'  {i}/{len(days)} …')
        time.sleep(0.2)

    # 增量：保留已有日期的数据，只覆盖本次拉到的日期
    merged = {}
    if os.path.exists(OUT):
        with open(OUT, encoding='utf-8-sig') as f:
            for r in csv.DictReader(f):
                merged[r['日期']] = r
    for r in rows:
        merged[r['日期']] = r

    with open(OUT, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=HEADER)
        w.writeheader()
        for d in sorted(merged):
            w.writerow(merged[d])

    print(f'写入 {OUT}：本次 {len(rows)} 天（失败 {len(failed)} 天），'
          f'累计 {len(merged)} 天')
    if failed:
        print('失败日期：', '、'.join(failed[:10]))
    return 0


if __name__ == '__main__':
    sys.exit(main())
