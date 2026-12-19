# -*- coding: utf-8 -*-
"""Read-only data tools for the review agent.

Every number here comes from the local snapshot CSV / cached sentiment CSV.
No tool modifies snapshots or reports and no tool calls a live quote API,
so answers are reproducible and can always be traced back to a date. The only
possible write is refreshing `data/stock_names.json` (a name cache).
"""
import csv
import os
import re
import sys
import threading
import time
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _d in ('core', 'fetch', 'analysis'):
    _p = os.path.join(ROOT, _d)
    if _p not in sys.path:
        sys.path.insert(0, _p)

from sentiment_util import sentiment as _sentiment  # noqa: E402
import theme_breadth as _breadth  # noqa: E402

DATA = os.path.join(ROOT, 'data')
SNAPSHOT = os.path.join(DATA, 'limit_up_snapshots.csv')

# 读数结果按天缓存；日更文件更新后最多等 TTL 再刷新。
_CACHE_TTL = float(os.environ.get('TOOLS_CACHE_TTL', '300'))
_CACHE = {}
_CACHE_LOCKS = defaultdict(threading.Lock)


def _cached(key, build):
    now = time.monotonic()
    hit = _CACHE.get(key)
    if hit and now - hit[0] < _CACHE_TTL:
        return hit[1]
    # 同一 key 只算一次，避免 100 并发时重复解析和重复补行情。
    with _CACHE_LOCKS[key]:
        hit = _CACHE.get(key)
        now = time.monotonic()
        if hit and now - hit[0] < _CACHE_TTL:
            return hit[1]
        value = build()
        _CACHE[key] = (time.monotonic(), value)
        return value


def _load_rows():
    if not os.path.exists(SNAPSHOT):
        raise FileNotFoundError(f'找不到涨停快照：{SNAPSHOT}')
    with open(SNAPSHOT, encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


def _rows():
    return _cached(('rows',), _load_rows)


def available_days():
    return sorted({r['日期'] for r in _rows()})


def latest_day():
    days = available_days()
    if not days:
        raise RuntimeError('涨停快照为空')
    return days[-1]


def _day(day):
    return day or latest_day()


def _boards(hd):
    m = re.match(r'(\d+)天(\d+)板', hd or '')
    return int(m.group(2)) if m else 1


def _norm_theme(value):
    """题材名归一化：忽略空格、斜杠、间隔符和大小写。"""
    return ''.join(ch for ch in (value or '')
                   if ch not in ' /／·-—_').lower()


def _match_theme(query, themes):
    q = _norm_theme(query)
    if not q:
        return None
    for theme in themes:
        if _norm_theme(theme) == q:
            return theme
    candidates = [t for t in themes
                  if q in _norm_theme(t) or _norm_theme(t) in q]
    return candidates[0] if len(candidates) == 1 else None


def _hd_key(label):
    """板数降序；同板数连续板（N天N板）优先，再按天数少优先。"""
    m = re.match(r'(\d+)天(\d+)板', label or '')
    if not m:
        return (-1, 1, 99)
    days, boards = int(m.group(1)), int(m.group(2))
    return (-boards, 0 if days == boards else 1, days)


def _clean(name):
    return bool(name) and 'ST' not in name.upper() and '退' not in name


def day_rows(day=''):
    """当天涨停股原始行（未归类的也在）。"""
    day = _day(day)
    return [r for r in _rows() if r['日期'] == day]


def sentiment(day=''):
    """情绪温度：(分数, 档位, 近一年分位)；没有数据返回 None。"""
    day = _day(day)

    def build():
        s = _sentiment(day)
        if not s:
            return None
        return {'date': day, 'score': round(s[0], 1), 'label': s[1],
                'percentile': round(s[2], 1)}

    return _cached(('sentiment', day), build)


def ranking(day=''):
    """题材排名（不含「其他」）：家数 → 题材内最高板 → 名称。"""
    day = _day(day)

    def build():
        counts, tops = {}, {}
        for r in day_rows(day):
            th = (r.get('主题材') or '').strip()
            name = r.get('名称') or ''
            if th in ('', '其他', '未归类') or not _clean(name):
                continue
            counts[th] = counts.get(th, 0) + 1
            tops[th] = max(tops.get(th, 0), _boards(r.get('涨停高度')))
        out = [{'theme': th, 'count': n, 'max_board': tops[th]}
               for th, n in counts.items()]
        out.sort(key=lambda x: (-x['count'], -x['max_board'], x['theme']))
        return {'date': day, 'total_limit_up': len(day_rows(day)),
                'themes': out}

    return _cached(('ranking', day), build)


def breadth(day=''):
    """每个题材近 10 日成员涨>5%、跌>5% 家数（收盘快照口径）。"""
    day = _day(day)

    def build():
        d = _breadth.build(day)
        if not d:
            return None
        return {'date': d['day'], 'window': d['win'], 'members': d['total'],
                'covered': d['covered'], 'up5': d['up'],
                'down5': d['down'], 'themes': d['themes']}

    return _cached(('breadth', day), build)


def ladder(day='', top_n=10):
    """前 top_n 题材内两板以上的票，按板数分层（保留原始 N天M板）。"""
    day = _day(day)

    def build():
        ranked = ranking(day)['themes'][:top_n]
        keep = {x['theme'] for x in ranked}
        levels = {}
        for r in day_rows(day):
            th = (r.get('主题材') or '').strip()
            if th not in keep:
                continue
            b = _boards(r.get('涨停高度'))
            if b < 2:
                continue
            label = r.get('涨停高度') or f'{b}板'
            levels.setdefault(label, []).append({
                'code': r['代码'], 'name': r['名称'], 'theme': th,
                'boards': b, 'first_time': r.get('封板时间') or '',
            })
        out = []
        for label in sorted(levels, key=_hd_key):
            items = sorted(levels[label],
                           key=lambda x: x['first_time'] or '99:99')
            out.append({'label': label, 'boards': _boards(label),
                        'stocks': items})
        return {'date': day, 'levels': out}

    return _cached(('ladder', day, top_n), build)


def members(theme, day='', window=10):
    """某题材近 window 个交易日（不含当天）的涨停成员，按代码去重。"""
    day = _day(day)

    def build():
        days = [d for d in available_days() if d < day][-window:]
        rows = [r for r in _rows() if r['日期'] in days]
        themes = {(r.get('主题材') or '').strip() for r in rows}
        matched = _match_theme(theme, themes)
        latest = {}
        for r in rows:
            if matched and (r.get('主题材') or '').strip() == matched:
                latest[r['代码']] = {
                    'code': r['代码'], 'name': r.get('名称') or r['代码'],
                    'last_date': r['日期'],
                    'high_days': r.get('涨停高度') or '首板',
                }
        return {'date': day, 'theme': matched or theme, 'query': theme,
                'window': days,
                'members': sorted(latest.values(),
                                  key=lambda x: x['code'])}

    return _cached(('members', theme, day, window), build)


def summary(day=''):
    """一次给 agent 的最小上下文：情绪、题材排名、天梯、10 日涨跌。"""
    day = _day(day)
    return {'date': day, 'sentiment': sentiment(day),
            'ranking': ranking(day), 'ladder': ladder(day),
            'breadth': breadth(day)}
