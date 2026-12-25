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
from statistics import mean, median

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


METRICS = {
    'sentiment': {'name': '情绪温度', 'unit': '分'},
    'limit_up_count': {'name': '涨停家数', 'unit': '家'},
}
_METRIC_ALIAS = {
    'sentiment': 'sentiment', '情绪': 'sentiment', '情绪温度': 'sentiment',
    'temperature': 'sentiment',
    'limit_up_count': 'limit_up_count', 'limitup': 'limit_up_count',
    '涨停': 'limit_up_count', '涨停家数': 'limit_up_count',
    '涨停数': 'limit_up_count',
}


def metric_name(value=''):
    key = str(value or 'sentiment').strip().lower()
    if key not in _METRIC_ALIAS:
        raise ValueError('metric 只支持 sentiment / limit_up_count')
    return _METRIC_ALIAS[key]


def _metric_point(day, metric):
    if metric == 'sentiment':
        s = sentiment(day)
        if not s:
            return None
        return {'date': day, 'value': s['score'], 'label': s['label'],
                'percentile': s['percentile']}
    if metric == 'limit_up_count':
        return {'date': day, 'value': ranking(day)['total_limit_up']}
    raise ValueError(f'不支持的指标：{metric}')


def _window_days(start='', end='', days=0):
    win = available_days()
    if start:
        win = [d for d in win if d >= start]
    if end:
        win = [d for d in win if d <= end]
    if days:
        win = win[-int(days):]
    return win


def series(metric='sentiment', start='', end='', days=0):
    """区间序列：逐交易日的情绪温度 / 涨停家数，附均值、极值和区间变化。"""
    m = metric_name(metric)
    win = _window_days(start, end, days)
    pts = [p for p in (_metric_point(d, m) for d in win) if p]
    if not pts:
        return None
    vals = [p['value'] for p in pts]
    return {'metric': m, 'name': METRICS[m]['name'], 'unit': METRICS[m]['unit'],
            'start': pts[0]['date'], 'end': pts[-1]['date'], 'n': len(pts),
            'points': pts,
            'stats': {'mean': round(mean(vals), 1),
                      'median': round(median(vals), 1),
                      'min': min(vals), 'max': max(vals),
                      'change': round(vals[-1] - vals[0], 1)}}


def extremes(metric='sentiment', n=5, order='bottom',
             start='', end='', days=0):
    """区间极值：最热（top）或最冷（bottom）的 n 个交易日。"""
    m = metric_name(metric)
    key = str(order or 'bottom').strip().lower()
    if key in ('top', 'max', 'high', '最热', '最高'):
        key = 'top'
        reverse = True
    elif key in ('bottom', 'min', 'low', '最冷', '最低'):
        key = 'bottom'
        reverse = False
    else:
        raise ValueError('order 只支持 top / bottom')
    win = _window_days(start, end, days)
    pts = [p for p in (_metric_point(d, m) for d in win) if p]
    if not pts:
        return None
    pts.sort(key=lambda p: ((-p['value'] if reverse else p['value']), p['date']))
    picked = pts[:int(n)]
    return {'metric': m, 'name': METRICS[m]['name'], 'unit': METRICS[m]['unit'],
            'order': key, 'n': len(picked),
            'start': win[0] if win else '', 'end': win[-1] if win else '',
            'points': picked}


def stats(metric='sentiment', start='', end='', days=0):
    """区间统计：均值、中位数、最小/最大和首尾变化。"""
    s = series(metric, start, end, days)
    if not s:
        return None
    return {'metric': s['metric'], 'name': s['name'], 'unit': s['unit'],
            'start': s['start'], 'end': s['end'], 'n': s['n'], **s['stats']}


def theme_series(theme, start='', end='', days=0):
    """某题材在区间内的每日涨停家数与最高板；含统计和最热几天。"""
    query = str(theme or '').strip()
    if not query:
        raise ValueError('theme 不能为空')

    def build():
        win = _window_days(start, end, days)
        if not win:
            return None
        win_set = set(win)
        rows = [r for r in _rows() if r['日期'] in win_set]
        matched = _match_theme(query,
                               {(r.get('主题材') or '').strip() for r in rows})
        if not matched:
            return None
        per = defaultdict(list)
        for r in rows:
            if (r.get('主题材') or '').strip() == matched:
                per[r['日期']].append(r)
        points = []
        for d in win:
            rs = per.get(d) or []
            points.append({
                'date': d, 'value': len(rs),
                'max_board': max((_boards(x.get('涨停高度')) for x in rs),
                                 default=0),
            })
        vals = [p['value'] for p in points]
        top = sorted(points, key=lambda p: (-p['value'], -p['max_board'],
                                            p['date']))[:5]
        return {'theme': matched, 'query': query,
                'start': points[0]['date'], 'end': points[-1]['date'],
                'n': len(points), 'points': points,
                'stats': {'mean': round(mean(vals), 1),
                          'median': round(median(vals), 1),
                          'min': min(vals), 'max': max(vals),
                          'change': vals[-1] - vals[0]},
                'top_days': top}

    return _cached(('theme_series', query, start, end, days), build)


def screen(day='', boards_min=1, seal_amount_min=0, theme=''):
    """按板数与封单金额筛选当日涨停股（剔除 ST/退市）。"""
    day = _day(day)
    query = str(theme or '').strip()

    def build():
        rows = [r for r in day_rows(day) if _clean(r.get('名称') or '')]
        matched = ''
        if query:
            matched = _match_theme(
                query, {(r.get('主题材') or '').strip() for r in rows}) or ''
            if not matched:
                return {'date': day, 'filters': {
                    'boards_min': boards_min,
                    'seal_amount_min': seal_amount_min,
                    'theme': query}, 'n': 0, 'stocks': []}
        out = []
        for r in rows:
            th = (r.get('主题材') or '').strip()
            if matched and th != matched:
                continue
            b = _boards(r.get('涨停高度'))
            if b < boards_min:
                continue
            try:
                amt = float(r.get('封单金额') or 0)
            except (TypeError, ValueError):
                amt = 0.0
            if amt < seal_amount_min:
                continue
            out.append({'code': r['代码'], 'name': r['名称'], 'theme': th,
                        'boards': b, 'streak': r.get('涨停高度') or '',
                        'seal_amount': int(amt),
                        'first_time': r.get('封板时间') or ''})
        out.sort(key=lambda x: (-x['boards'], -x['seal_amount'], x['code']))
        return {'date': day, 'filters': {
            'boards_min': boards_min,
            'seal_amount_min': seal_amount_min,
            'theme': matched}, 'n': len(out), 'stocks': out}

    return _cached(('screen', day, boards_min, seal_amount_min, query), build)


def ranking_diff(days=3):
    """最近 N 个交易日题材排名变化：升/降幅、新进、掉出。"""
    def build():
        n = int(days)
        win = available_days()[-n:]
        if len(win) < 2:
            return None
        ranks, counts = {}, {}
        for d in win:
            r = ranking(d)
            ranks[d] = {t['theme']: i + 1 for i, t in enumerate(r['themes'])}
            counts[d] = {t['theme']: t['count'] for t in r['themes']}
        first, last = win[0], win[-1]
        themes = set(ranks[first]) | set(ranks[last])
        movers = []
        for th in themes:
            r0, r1 = ranks[first].get(th), ranks[last].get(th)
            base0 = r0 if r0 else 999
            base1 = r1 if r1 else 999
            movers.append({
                'theme': th, 'rank_start': r0, 'rank_end': r1,
                'change': base0 - base1,
                'counts': [counts[d].get(th, 0) for d in win],
            })
        movers.sort(key=lambda m: (-abs(m['change']), m['theme']))
        return {'days': win, 'start': first, 'end': last,
                'new_themes': sorted(set(ranks[last]) - set(ranks[first])),
                'dropped': sorted(set(ranks[first]) - set(ranks[last])),
                'movers': movers[:10]}

    return _cached(('ranking_diff', int(days)), build)


_RUN_OPS = ('<', '<=', '>', '>=', '==', '!=')


def run_length(metric='sentiment', op='<', value=50, end=''):
    """指标连续满足条件的天数（从区间最后一天往前数）。"""
    m = metric_name(metric)
    op = str(op or '<').strip()
    if op not in _RUN_OPS:
        raise ValueError('op 只支持 < <= > >= == !=')
    try:
        value = float(value)
    except (TypeError, ValueError):
        raise ValueError('value 必须是数字')

    def cond(x):
        return {'<': x < value, '<=': x <= value, '>': x > value,
                '>=': x >= value, '==': x == value, '!=': x != value}[op]

    def build():
        win = _window_days('', end, 250)
        pts = [p for p in (_metric_point(d, m) for d in win) if p]
        if not pts:
            return None
        streak = 0
        for p in reversed(pts):
            if cond(p['value']):
                streak += 1
            else:
                break
        last = pts[-1]
        start = pts[-streak]['date'] if streak else last['date']
        return {'metric': m, 'name': METRICS[m]['name'],
                'unit': METRICS[m]['unit'], 'op': op, 'value': value,
                'streak': streak, 'start': start, 'end': last['date'],
                'last_value': last['value'], 'checked': len(pts)}

    return _cached(('run_length', m, op, value, end), build)


def persistence(days=20, top=5, streak=3):
    """最近 N 个交易日里，连续至少 K 天进入前 top 名的题材。"""
    def build():
        n, top_n, min_streak = int(days), int(top), int(streak)
        win = available_days()[-n:]
        if len(win) < min_streak:
            return None
        tops = {d: [t['theme'] for t in ranking(d)['themes'][:top_n]]
                for d in win}
        runs = []
        for th in {x for v in tops.values() for x in v}:
            cur, start = 0, None
            for d in win + [None]:
                if d is not None and th in tops[d]:
                    cur += 1
                    start = start or d
                    continue
                if cur >= min_streak:
                    runs.append({'theme': th, 'start': start,
                                 'end': win[win.index(d) - 1] if d else win[-1],
                                 'days': cur})
                cur, start = 0, None
        runs.sort(key=lambda r: (-r['days'], r['end'], r['theme']))
        return {'days': win, 'top': top_n, 'min_streak': min_streak,
                'streaks': runs}

    return _cached(('persistence', int(days), int(top), int(streak)), build)


def summary(day=''):
    """一次给 agent 的最小上下文：情绪、题材排名、天梯、10 日涨跌。"""
    day = _day(day)
    return {'date': day, 'sentiment': sentiment(day),
            'ranking': ranking(day), 'ladder': ladder(day),
            'breadth': breadth(day)}
