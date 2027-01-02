# -*- coding: utf-8 -*-
import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
for _d in ('core', 'fetch', 'analysis', 'render'):
    _p = _os.path.join(ROOT, _d)
    if _p not in _sys.path:
        _sys.path.insert(0, _p)
"""9:26 抓集合竞价快照，替代同花顺的 OPENVOL（它不提供历史）。

9:26 时腾讯行情里：成交量=竞价量、成交额=竞价额、现价=竞价成交价（=开盘价）。
抓取范围默认是上一交易日的涨停股，存成 data/auction/<日期>.csv，一天一个文件。

用法:
    python3 auction_snapshot.py            # 今天 9:26 自动跑
    python3 auction_snapshot.py --date 20261120
"""
import argparse
import csv
import datetime
import json
import os
import ssl
import sys
import time
import urllib.request

try:
    from em_throttle import get_json as _em_json
except ImportError:
    _em_json = None

import certifi

import analyze_mainline_top as A

CTX = ssl.create_default_context(cafile=certifi.where())

OUT_DIR = 'data/auction'
ALL_DIR = 'data/auction_full'  # 全市场竞价（2026-11-28 起）
HEADER = ['日期', '代码', '名称', '竞价价', '昨收', '竞价涨幅%', '竞价量(手)',
          '竞价额(万)', '流通市值(亿)', '流通股本(股)', '竞价换手率%',
          '涨停价', '跌停价', '腾讯量比', '采集时间']


def _symbol(code):
    if code[0] == '6':
        return 'sh' + code
    if code[0] in '03':
        return 'sz' + code
    return 'bj' + code


def fetch_quotes(codes, batch=50):
    """批量取腾讯实时快照；返回 {code: 字段列表}。"""
    out = {}
    for i in range(0, len(codes), batch):
        chunk = codes[i:i + batch]
        url = 'https://qt.gtimg.cn/q=' + ','.join(_symbol(c) for c in chunk)
        raw = None
        for _ in range(2):               # 单批失败重试一次，别让一次抖动毁掉整天
            try:
                req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
                raw = urllib.request.urlopen(req, timeout=15,
                                             context=CTX).read().decode('gbk', 'replace')
                break
            except Exception:
                time.sleep(1)
        if raw is None:
            print(f'⚠ 行情批次 {i // batch + 1} 连续失败，跳过 {len(chunk)} 只')
            continue
        for line in raw.split(';'):
            line = line.strip()
            if not line.startswith('v_') or '="' not in line:
                continue
            body = line.split('="', 1)[1].rstrip('"')
            p = body.split('~')
            if len(p) < 50:
                continue
            out[p[2]] = p
        time.sleep(0.3)      # 竞价时段接口敏感，别打太快
    return out


def _codes_em():
    """东财全市场列表（本机可用；腾讯云上 push2 常被拒）。"""
    codes, pn = [], 1
    while True:                       # 接口每页最多 100 条，得翻页
        url = ('https://push2.eastmoney.com/api/qt/clist/get'
               f'?pn={pn}&pz=100&po=1&np=1&fltt=2&invt=2&fid=f12'
               '&fs=m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23,m:0+t:81+s:2048'
               '&fields=f12')
        if _em_json:
            data = (_em_json(url, timeout=20) or {}).get('data') or {}
            data = data.get('diff') or []
        else:
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
            raw = urllib.request.urlopen(req, timeout=20, context=CTX).read().decode()
            data = (json.loads(raw).get('data') or {}).get('diff') or []
        if not data:
            break
        codes.extend(x['f12'] for x in data if x.get('f12'))
        pn += 1
        if pn > 80:
            break
    return codes


def _codes_sina():
    """新浪 hs_a 全市场（5,500+ 只，含科创/北交，约 10 秒）。"""
    codes = []
    for pn in range(1, 101):
        url = ('https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/'
               f'Market_Center.getHQNodeData?page={pn}&num=100'
               '&sort=symbol&asc=1&node=hs_a')
        req = urllib.request.Request(
            url, headers={'User-Agent': 'Mozilla/5.0',
                          'Referer': 'https://finance.sina.com.cn'})
        raw = urllib.request.urlopen(req, timeout=15, context=CTX).read().decode('gbk', 'replace')
        rows = json.loads(raw) if raw.strip() else []
        if not rows:
            break
        codes.extend(r['symbol'][2:] for r in rows if r.get('symbol'))
    return codes


def all_codes():
    """全市场 A 股代码：优先新浪，东财只做兜底。"""
    try:
        codes = _codes_sina()
        if len(codes) > 3000:
            return codes
    except Exception as e:
        print(f'新浪列表失败（{e}），改走东财')
    try:
        return _codes_em()
    except Exception as e:
        print(f'东财列表失败（{e}），返回空列表')
        return []


def build_rows(codes, quotes, date):
    """把行情字段转成快照行；返回 (rows, 行情时间)。"""
    stamp, rows = '', []
    for code in codes:
        p = quotes.get(code)
        if not p:
            continue
        stamp = p[30][8:12]                 # 行情时间 HHMM
        price, prev_close = num(p[3]), num(p[4])
        vol = num(p[6])                     # 手；科创板腾讯返回的是「股」
        if code.startswith('688'):
            vol /= 100                      # 股 → 手，和主板口径对齐
        amount = num(p[37])                 # 万
        float_cap = num(p[44]) * 1e8        # 元
        float_shares = float_cap / price if price else 0
        rows.append({
            '日期': date, '代码': code, '名称': p[1],
            '竞价价': f'{price:.2f}', '昨收': f'{prev_close:.2f}',
            '竞价涨幅%': f'{(price / prev_close - 1) * 100:.2f}' if prev_close else '',
            '竞价量(手)': f'{vol:.0f}', '竞价额(万)': f'{amount:.0f}',
            '流通市值(亿)': f'{float_cap / 1e8:.2f}',
            '流通股本(股)': f'{float_shares:.0f}',
            '竞价换手率%': f'{vol * 100 / float_shares * 100:.3f}' if float_shares else '',
            '涨停价': p[47], '跌停价': p[48],
            '腾讯量比': p[49] if len(p) > 49 else '',
            '采集时间': p[30],
        })
    return rows, stamp


def universe(date):
    """上一交易日的涨停股；今天没有更早数据时返回空。"""
    by_day, days = A.load()
    earlier = [d for d in days if d < date]
    if not earlier:
        return []
    rows = by_day[earlier[-1]]
    return [r['代码'] for r in rows]


def num(s, default=0.0):
    try:
        return float(s)
    except (TypeError, ValueError):
        return default


def warn_lb(rows, tag=''):
    """腾讯 p[49] 只有盘中（含 9:25）是量比，收盘后字段会前移 2 位；
    整列为空/0 说明取错字段了，日志里提醒一下。"""
    lbs = [num(r['腾讯量比']) for r in rows]
    if lbs and not any(v > 0 for v in lbs):
        print(f'⚠ {tag}腾讯量比整列为空/0，p[49] 可能不是量比字段，需核对')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--date', default=None, help='YYYYMMDD，默认今天')
    ap.add_argument('--full', action='store_true',
                    help='同时采集全市场（写 data/auction_full/）')
    ap.add_argument('--full-only', action='store_true',
                    help='只采全市场，不写 data/auction/')
    args = ap.parse_args()
    date = args.date or datetime.date.today().strftime('%Y%m%d')

    rows = []
    if not args.full_only:
        codes = universe(date)
        if not codes:
            print('没有上一交易日的涨停数据，跳过')
            return 1

        rows, stamp = build_rows(codes, fetch_quotes(codes), date)
        os.makedirs(OUT_DIR, exist_ok=True)

        # 行情时间不在 9:24-9:35 说明机器睡过了，抓到的不是竞价数据：
        # 单独存 _late.csv，不污染正式记录
        on_time = '0924' <= stamp <= '0935'
        path = os.path.join(OUT_DIR, f"{date}.csv" if on_time else f"{date}_late.csv")

        with open(path, 'w', encoding='utf-8-sig', newline='') as f:
            w = csv.DictWriter(f, fieldnames=HEADER)
            w.writeheader()
            w.writerows(rows)

        if not on_time:
            print(f'⚠ 行情时间 {stamp}（不在 9:24-9:35），机器可能在睡眠——'
                  f'已存 {path}，不计入正式数据')
        print(f'{date} 竞价快照 {len(rows)}/{len(codes)} 只 → {path}')

    if args.full or args.full_only:
        allc = all_codes()
        frows, fstamp = build_rows(allc, fetch_quotes(allc, batch=60), date)
        frows = [r for r in frows if float(r['竞价量(手)']) > 0]   # 没有竞价成交的不要
        os.makedirs(ALL_DIR, exist_ok=True)
        fon_time = '0924' <= fstamp <= '0935'
        fpath = os.path.join(ALL_DIR, f'{date}.csv' if fon_time else f'{date}_late.csv')
        with open(fpath, 'w', encoding='utf-8-sig', newline='') as f:
            w = csv.DictWriter(f, fieldnames=HEADER)
            w.writeheader()
            w.writerows(frows)
        print(f'{date} 全市场竞价 {len(frows)}/{len(allc)} 只 → {fpath}')
        if not fon_time:
            print(f'⚠ 全市场行情时间 {fstamp}，不计入正式数据')
        warn_lb(frows, '全市场')

    for r in rows[:8]:
        print(f"  {r['名称']:<8}{r['竞价涨幅%']:>7}%  量{r['竞价量(手)']:>7}手  "
              f"额{r['竞价额(万)']:>8}万  换手{r['竞价换手率%']:>6}%  "
              f"量比{r['腾讯量比']:>6}")
    if rows:
        warn_lb(rows, '')
    return 0


if __name__ == '__main__':
    sys.exit(main())
