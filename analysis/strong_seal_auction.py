# -*- coding: utf-8 -*-
"""强封票的「竞价金额 / 昨日成交额」分布。

强封＝封流比（封单金额/(流通股本×收盘价)）≥1.5%，与看板「强」标一致。
竞价金额取全市场竞价快照 (data/auction_full/)，昨日成交额从东财日线取，
按股票缓存到 data/replay/kline_amount_cache.json。

用法:
    python3 analysis/strong_seal_auction.py
    python3 analysis/strong_seal_auction.py --start 20261201 --end 20261214
输出:
    data/replay/strong_seal_auction.md
"""
import argparse
import csv
import json
import os
import ssl
import statistics
import time
import urllib.request

import certifi

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, 'data')
OUT = os.path.join(DATA, 'replay')
CACHE = os.path.join(OUT, 'kline_amount_cache.json')
_CTX = ssl.create_default_context(cafile=certifi.where())

BUCKETS = [(5, '<5%'), (10, '5~10%'), (20, '10~20%'), (30, '20~30%'),
           (50, '30~50%'), (100, '50~100%'), (float('inf'), '≥100%')]


def read_csv(path):
    with open(path, encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


def load_cache():
    try:
        with open(CACHE, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {}


def save_cache(c):
    os.makedirs(OUT, exist_ok=True)
    with open(CACHE, 'w', encoding='utf-8') as f:
        json.dump(c, f, ensure_ascii=False)


def fetch_amounts(code):
    """代码 -> {日期: 成交额(元)}。新浪日线成交量(股)×均价估算成交额。"""
    sym = ('sh' if code.startswith(('60', '68', '9')) else 'sz') + code
    url = ('https://quotes.sina.cn/cn/api/json_v2.php/'
           f'CN_MarketDataService.getKLineData?symbol={sym}&scale=240&ma=no'
           '&datalen=250')
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    raw = urllib.request.urlopen(req, timeout=8, context=_CTX).read()
    rows = json.loads(raw.decode('utf-8', 'replace')) or []
    out = {}
    for p in rows:
        try:
            o = float(p['open'])
            c = float(p['close'])
            h = float(p['high'])
            l = float(p['low'])
            vol = float(p['volume'])          # 股
        except (KeyError, TypeError, ValueError):
            continue
        out[p['day'].replace('-', '')] = vol * (o + c + h + l) / 4
    return out


def prev_amount(series, day):
    earlier = [d for d in series if d < day]
    return series[max(earlier)] if earlier else None


def quantile(vals, q):
    vals = sorted(vals)
    if not vals:
        return None
    k = (len(vals) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(vals) - 1)
    return vals[lo] + (vals[hi] - vals[lo]) * (k - lo)


def bucket(ratio):
    for edge, label in BUCKETS:
        if ratio * 100 < edge:
            return label
    return BUCKETS[-1][1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--start', default='')
    ap.add_argument('--end', default='')
    args = ap.parse_args()

    dates = sorted(f[:8] for f in os.listdir(os.path.join(DATA, 'auction_full'))
                   if f.endswith('.csv'))
    dates = [d for d in dates if (not args.start or d >= args.start)
             and (not args.end or d <= args.end)]
    snap = {}
    for r in read_csv(os.path.join(DATA, 'limit_up_snapshots.csv')):
        snap.setdefault(r['日期'], []).append(r)

    cache = load_cache()
    rows = []
    for day in dates:
        sh = {}
        auction = {}
        for r in read_csv(os.path.join(DATA, 'auction_full', f'{day}.csv')):
            code = r['代码']
            try:
                sh[code] = float(r['流通股本(股)'] or 0)
                auction[code] = float(r['竞价额(万)'] or 0)
            except ValueError:
                continue
        for r in snap.get(day, []):
            code = r['代码']
            try:
                amt = float(r['封单金额'] or 0)
                price = float(r['收盘价'] or 0)
            except ValueError:
                continue
            shares = sh.get(code) or 0
            auc = auction.get(code)
            if not (shares and price and amt and auc):
                continue
            mv = amt / (shares * price) * 100
            if mv < 1.5:
                continue
            series = cache.get(code)
            if series is None:
                try:
                    series = fetch_amounts(code)
                except Exception as e:
                    print(f'kline {code} failed: {e}', flush=True)
                    continue
                cache[code] = series
                time.sleep(0.15)
            prev = prev_amount(series, day)
            if not prev:
                continue
            rows.append({
                'day': day, 'code': code, 'name': r['名称'],
                'board': '首板' if (r['涨停高度'] or '') == '首板' else '连板',
                'mv': mv, 'ratio': auc * 1e4 / prev, 'auc': auc,
                'prev': prev,
            })
    save_cache(cache)

    if not rows:
        print('没有样本', flush=True)
        return 1
    ratios = [x['ratio'] for x in rows]
    lines = [f'# 强封票的竞价金额 / 昨日成交额（{dates[0]}~{dates[-1]}）', '',
             f'强封样本 {len(rows)} 只（封流比≥1.5%，{len(dates)} 个交易日）。', '',
             '| 分位 | 竞价额/昨日成交额 |', '|---|---:|']
    for q, label in ((0, '最小'), (0.1, 'p10'), (0.25, 'p25'), (0.5, '中位'),
                     (0.75, 'p75'), (0.9, 'p90'), (1, '最大')):
        lines.append(f'| {label} | {quantile(ratios, q) * 100:.2f}% |')
    lines += ['', '| 区间 | 只数 | 占比 |', '|---|---:|---:|']
    for _edge, label in BUCKETS:
        grp = [r for r in rows if bucket(r['ratio']) == label]
        if grp:
            lines.append(f'| {label} | {len(grp)} | '
                         f'{len(grp) / len(rows) * 100:.0f}% |')
    lines += ['', '按板位：']
    for label in ('首板', '连板'):
        grp = [r['ratio'] for r in rows if r['board'] == label]
        if grp:
            lines.append(f"- {label}：{len(grp)} 只，中位 "
                         f"{statistics.median(grp) * 100:.2f}%")
    lines += ['', '按封流比档：']
    for lo, hi, label in ((1.5, 3, '1.5~3%'), (3, 5, '3~5%'),
                          (5, 1e9, '≥5%')):
        grp = [r['ratio'] for r in rows if lo <= r['mv'] < hi]
        if grp:
            lines.append(f"- {label}：{len(grp)} 只，中位 "
                         f"{statistics.median(grp) * 100:.2f}%")
    top = sorted(rows, key=lambda r: -r['ratio'])[:5]
    low = sorted(rows, key=lambda r: r['ratio'])[:5]
    lines += ['', '最高 5 只：' + '、'.join(
        f"{r['name']}({r['day'][4:6]}-{r['day'][6:]} {r['ratio'] * 100:.0f}%)"
        for r in top)]
    lines += ['最低 5 只：' + '、'.join(
        f"{r['name']}({r['day'][4:6]}-{r['day'][6:]} {r['ratio'] * 100:.1f}%)"
        for r in low)]
    lines += ['', '> 竞价额取 9:25 全市场竞价快照；昨日成交额用新浪日线成交量×'
                  '均价估算（不是交易所口径）。全市场竞价数据目前只有 '
                  f'{dates[0]}~{dates[-1]} 这 {len(dates)} 天，样本有限。']
    text = '\n'.join(lines) + '\n'
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, 'strong_seal_auction.md'), 'w',
              encoding='utf-8') as f:
        f.write(text)
    print(text)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
