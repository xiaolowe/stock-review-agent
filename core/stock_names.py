# -*- coding: utf-8 -*-
"""最新股票名称：腾讯行情批量拉取，按天缓存在 data/stock_names.json。

快照里的名称停在最后一次涨停那天，之后才戴帽的 ST、或退市整理的票会漏判；
池子口径要按「当前名称」剔除，和问财的「非ST」对齐。
"""
import json
import os
import ssl
import time
import urllib.request

import certifi

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, 'data')
CACHE = os.path.join(DATA, 'stock_names.json')


def _sym(code):
    if code.startswith('6'):
        return 'sh' + code
    if code.startswith(('0', '3')):
        return 'sz' + code
    return 'bj' + code


def _fetch(codes):
    ctx = ssl.create_default_context(cafile=certifi.where())
    out = {}
    for i in range(0, len(codes), 60):
        url = ('https://qt.gtimg.cn/q='
               + ','.join(_sym(c) for c in codes[i:i + 60]))
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        try:
            raw = urllib.request.urlopen(req, timeout=8, context=ctx).read()
            raw = raw.decode('gbk', 'replace')
        except Exception:
            continue
        for line in raw.split(';'):
            if '="' not in line:
                continue
            p = line.split('="', 1)[1].strip('"').split('~')
            if len(p) >= 3 and p[1]:
                out[p[2]] = p[1]
    return out


def latest_names(codes):
    """{代码: 当前名称}；当天已拉过的代码直接用缓存。"""
    codes = sorted(set(codes))
    day = time.strftime('%Y%m%d')
    try:
        with open(CACHE, encoding='utf-8') as f:
            cache = json.load(f)
    except Exception:
        cache = {}
    if cache.get('day') != day:
        cache = {'day': day, 'names': {}}
    names = cache['names']
    missing = [c for c in codes if c not in names]
    if missing:
        names.update(_fetch(missing))
        os.makedirs(DATA, exist_ok=True)
        with open(CACHE, 'w', encoding='utf-8') as f:
            json.dump(cache, f, ensure_ascii=False)
    return {c: names.get(c, '') for c in codes}


def is_excluded(name):
    return 'ST' in (name or '').upper() or '退' in (name or '')
