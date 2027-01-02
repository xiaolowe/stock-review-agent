# -*- coding: utf-8 -*-
"""Read-only data tools for the review agent.

Every number here comes from the local snapshot CSV / cached sentiment CSV.
No tool modifies snapshots or reports and no tool calls a live quote API,
so answers are reproducible and can always be traced back to a date. The only
possible write is refreshing `data/stock_names.json` (a name cache).
"""
import csv
import glob
import json
import os
import re
import sys
import threading
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from statistics import mean, median

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _d in ('core', 'fetch', 'analysis'):
    _p = os.path.join(ROOT, _d)
    if _p not in sys.path:
        sys.path.insert(0, _p)

from sentiment_util import sentiment as _sentiment  # noqa: E402
import theme_breadth as _breadth  # noqa: E402
import theme_strength as _theme_strength  # noqa: E402

from . import profile  # noqa: E402

DATA = os.path.join(ROOT, 'data')
SNAPSHOT = os.path.join(DATA, 'limit_up_snapshots.csv')

# 读数结果按天缓存；日更文件更新后最多等 TTL 再刷新。
# 自用版默认 300 秒（未来盘中会变），用户版默认 1 小时（收盘数据不变）。
_CACHE_TTL = profile.tools_cache_ttl()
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


# data 常是软链（云端链到 /opt/stock-video/data），别名表要和数据同源
THEME_BASE = os.path.dirname(os.path.realpath(DATA))


def _read_theme_file(name):
    """按顺序找：data/<name> → data/theme/<name> → 数据项目 core/<name> → 项目根/<name>。
    云端没有数据项目，靠 datastore 把 theme/*.json 随数据包落盘。"""
    for path in (os.path.join(DATA, name),
                 os.path.join(DATA, 'theme', name),
                 os.path.join(THEME_BASE, 'core', name),
                 os.path.join(THEME_BASE, name)):
        try:
            with open(path, encoding='utf-8') as f:
                return json.load(f) or {}
        except (OSError, ValueError):
            continue
    return {}


def _theme_core():
    """取数项目的归类核心（core/theme_rank.py）；缺失时退回本地简化实现。"""
    try:
        import theme_rank as tr
    except Exception:  # noqa: BLE001
        return None
    return tr


def _theme_keyword_groups():
    """(题材, 关键词) 列表，顺序与取数项目一致：内置表在前，学习到的题材在后。"""
    def build():
        groups = []
        try:
            from theme_rank import THEMES as builtin
            groups.extend([(name, tuple(words or ())) for name, words in builtin])
        except Exception:  # noqa: BLE001
            pass
        for theme, words in _read_theme_file('theme_dict.json').items():
            name = str(theme or '').strip()
            if name:
                groups.append((name, tuple(str(w) for w in (words or []))))
        return groups
    return _cached(('theme_keyword_groups',), build)


def _theme_key(name):
    """题材名的顺序无关键：「百货 / 消费」与「消费 / 百货」视为同一个。"""
    parts = [p.strip() for p in str(name or '').split('/') if p.strip()]
    return '|'.join(sorted(parts)) if parts else ''


def theme_aliases():
    """题材别名表：内置关键词优先，学习别名只补缺，且目标题材必须真实存在。"""
    def build():
        aliases = {}
        try:
            from theme_rank import THEMES as builtin
        except Exception:  # noqa: BLE001
            builtin = ()
        valid = {}
        keyword_theme = {}
        for name, words in builtin:
            if not name:
                continue
            valid[_theme_key(name)] = name
            aliases.setdefault(_norm_theme(name), name)
            for word in words or []:
                key = _norm_theme(str(word))
                if key:
                    keyword_theme.setdefault(key, name)
                    aliases.setdefault(key, name)
        # 学习表可能出现新题材（快照里真实存在的主题材也算有效目标）
        try:
            for row in _rows():
                theme = (row.get('主题材') or '').strip()
                if theme:
                    valid.setdefault(_theme_key(theme), theme)
        except Exception:  # noqa: BLE001
            pass

        def canonical(target):
            """把旧名对齐到现行题材：
            - 换序/改名后的同名题材（百货 / 消费 → 消费 / 百货）
            - 旧题材名如今是某题材的关键词（人形机器人 → 机器人）
            """
            name = str(target or '').strip()
            return (valid.get(_theme_key(name))
                    or keyword_theme.get(_norm_theme(name)))

        for raw, target in _read_theme_file('theme_synonyms.json').items():
            key, name = _norm_theme(raw), canonical(str(target or ''))
            if key and name:
                aliases.setdefault(key, name)
        for theme, words in _read_theme_file('theme_dict.json').items():
            name = canonical(str(theme or ''))
            if not name:
                continue
            aliases.setdefault(_norm_theme(name), name)
            for word in words or []:
                key = _norm_theme(str(word))
                if key:
                    aliases.setdefault(key, name)
        return aliases
    return _cached(('theme_aliases',), build)


def _match_theme(query, themes):
    text = str(query or '').strip()
    q = _norm_theme(text)
    if not q:
        return None
    by_norm = {_norm_theme(t): t for t in themes}
    # 1) 题材名完全一致
    if q in by_norm:
        return by_norm[q]
    # 2) 显式钉住的歧义标签（与取数项目 TAG_PINS 一致）
    core = _theme_core()
    pin = core.pin_of(text) if core else None
    if pin and _norm_theme(pin) in by_norm:
        return by_norm[_norm_theme(pin)]
    # 3) 关键词子串命中（「算力PCB订单饱满」→ 算力 / 数据中心），按内置表顺序
    for name, words in _theme_keyword_groups():
        for word in words:
            word = str(word or '')
            if word and word in text and _norm_theme(name) in by_norm:
                return by_norm[_norm_theme(name)]
    # 4) 别名表（同义词/学习结果）
    alias = theme_aliases().get(q)
    if alias and _norm_theme(alias) in by_norm:
        return by_norm[_norm_theme(alias)]
    # 5) 包含关系兜底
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


FLOW_DIR = os.path.join(DATA, 'money_flow')


def flow_days():
    if not os.path.isdir(FLOW_DIR):
        return []
    return sorted(f[:-4] for f in os.listdir(FLOW_DIR) if f.endswith('.csv'))


def _flow_changes(day):
    def build():
        out = {}
        path = os.path.join(FLOW_DIR, f'{day}.csv')
        with open(path, encoding='utf-8-sig') as f:
            for row in csv.DictReader(f):
                code = (row.get('代码') or '').strip()
                try:
                    out[code] = float(row.get('涨跌幅'))
                except (TypeError, ValueError):
                    continue
        return out
    return _cached(('flow', day), build)


def premium(day='', theme='', top=3):
    """涨停次日表现：涨跌幅均值、上涨占比、继续涨停（晋级）与最好/最差个股。"""
    days = flow_days()
    if not str(day or '').strip():
        usable = [d for d in available_days()
                  if any(f > d for f in days)]
        if not usable:
            raise ValueError('还没有可用于计算次日表现的交易日')
        day = usable[-1]
    else:
        day = _day(day)
    nxt = next((d for d in days if d > day), '')
    if not nxt:
        raise ValueError(f'{day} 之后还没有下一交易日的资金流数据')
    rows = [r for r in day_rows(day) if _clean(r.get('名称') or '')]
    query = str(theme or '').strip()
    matched = ''
    if query:
        matched = _match_theme(
            query, {(r.get('主题材') or '').strip() for r in rows}) or ''
        if not matched:
            raise ValueError(f'{day} 没有题材「{query}」的涨停股')
        rows = [r for r in rows if (r.get('主题材') or '').strip() == matched]
    if not rows:
        raise ValueError(f'{day} 没有可统计的涨停股')

    changes = _flow_changes(nxt)
    try:
        again_codes = {r['代码'] for r in day_rows(nxt)}
    except Exception:  # 次日没有快照，只是无法判断晋级
        again_codes = set()

    items = []
    for r in rows:
        code = r['代码']
        items.append({'code': code, 'name': r['名称'],
                      'theme': (r.get('主题材') or '').strip(),
                      'boards': _boards(r.get('涨停高度')),
                      'change': changes.get(code),
                      'again': code in again_codes})
    valued = [x for x in items if x['change'] is not None]
    vals = [x['change'] for x in valued]
    up = sum(1 for v in vals if v > 0)
    again = sum(1 for x in items if x['again'])
    ordered = sorted(valued, key=lambda x: x['change'])
    return {
        'date': day, 'next_date': nxt, 'theme': matched,
        'n': len(items), 'covered': len(valued),
        'avg_change': round(mean(vals), 2) if vals else None,
        'median_change': round(median(vals), 2) if vals else None,
        'up': up, 'down': sum(1 for v in vals if v < 0),
        'up_ratio': round(up / len(vals) * 100, 1) if vals else None,
        'again': again,
        'again_ratio': round(again / len(items) * 100, 1),
        'best': ordered[-top:][::-1],
        'worst': ordered[:top],
    }


def resolve_stock(query):
    """按代码或名称定位涨停过的股票；重名或找不到时抛出可读的错误。"""
    q = str(query or '').strip()
    if not q:
        raise ValueError('代码或名称不能为空')
    names = {}
    for r in _rows():
        names[r['代码']] = r.get('名称') or r['代码']
    if len(q) == 6 and q.isdigit():
        if q not in names:
            raise ValueError(f'没有代码 {q} 的涨停记录')
        return q, names[q]
    exact = [c for c, n in names.items() if n == q]
    if exact:
        return exact[0], q
    part = {n: c for c, n in names.items() if q in n}
    if len(part) == 1:
        name, code = next(iter(part.items()))
        return code, name
    if not part:
        raise ValueError(f'没有找到「{q}」的涨停记录')
    sample = '、'.join(sorted(part)[:5])
    raise ValueError(f'「{q}」匹配到多只股票：{sample}，请给出 6 位代码')


def stock_profile(query, n=10):
    """个股涨停档案：历史涨停次数、最高板、所属题材、最近几次涨停与次日表现。"""
    code, name = resolve_stock(query)
    n = max(1, min(int(n or 10), 30))

    def build():
        rows = sorted((r for r in _rows() if r['代码'] == code),
                      key=lambda r: r['日期'])
        days = flow_days()
        changes, agains = {}, {}
        items = []
        for row in rows[-n:]:
            day = row['日期']
            nxt = next((d for d in days if d > day), '')
            change, again = None, False
            if nxt:
                if nxt not in changes:
                    changes[nxt] = _flow_changes(nxt)
                    try:
                        agains[nxt] = {x['代码'] for x in day_rows(nxt)}
                    except Exception:  # 次日没有快照
                        agains[nxt] = set()
                change = changes[nxt].get(code)
                again = code in agains[nxt]
            items.append({
                'date': day,
                'boards': _boards(row.get('涨停高度')),
                'streak': row.get('涨停高度') or '',
                'theme': (row.get('主题材') or '').strip(),
                'seal_time': row.get('封板时间') or '',
                'seal_amount': int(float(row.get('封单金额') or 0)),
                'next_change': change,
                'next_again': again,
            })
        vals = [x['next_change'] for x in items if x['next_change'] is not None]
        return {
            'code': code, 'name': name,
            'limit_up_count': len(rows),
            'max_boards': max(_boards(r.get('涨停高度')) for r in rows),
            'themes': sorted({(r.get('主题材') or '').strip()
                              for r in rows if (r.get('主题材') or '').strip()}),
            'last_date': rows[-1]['日期'],
            'recent': items[::-1],
            'next_avg_change': round(mean(vals), 2) if vals else None,
            'next_up_ratio': (round(sum(1 for v in vals if v > 0)
                                    / len(vals) * 100, 1) if vals else None),
        }
    return _cached(('stock', code, n), build)


BREAK_FILE = os.path.join(DATA, 'limit_break_snapshots.csv')
AUCTION_DIR = os.path.join(DATA, 'auction_full')


def _break_rows(day):
    def build():
        rows = []
        if not os.path.exists(BREAK_FILE):
            return rows
        with open(BREAK_FILE, encoding='utf-8-sig') as f:
            for row in csv.DictReader(f):
                if row.get('日期') == day and _clean(row.get('名称') or ''):
                    rows.append(row)
        return rows
    return _cached(('breaks', day), build)


def breaks(day='', theme='', min_opens=1):
    """当日炸板池：开板股数、炸板率、按开板次数排序的个股；可按题材筛选。"""
    day = _day(day)
    rows = _break_rows(day)
    if not rows:
        raise ValueError(f'{day} 没有炸板记录（可能当天无炸板或数据未采集）')
    query = str(theme or '').strip()
    matched = ''
    if query:
        matched = _match_theme(
            query, {(r.get('主题材') or '').strip() for r in rows}) or ''
        if not matched:
            raise ValueError(f'{day} 炸板池里没有题材「{query}」')
        rows = [r for r in rows if (r.get('主题材') or '').strip() == matched]
    stocks = []
    for r in rows:
        try:
            opens = int(float(r.get('开板次数') or 0))
        except (TypeError, ValueError):
            opens = 0
        if opens < int(min_opens or 1):
            continue
        try:
            change = float(r.get('涨跌幅'))
        except (TypeError, ValueError):
            change = None
        stocks.append({'code': r['代码'], 'name': r['名称'],
                       'theme': (r.get('主题材') or '').strip(),
                       'opens': opens,
                       'first_seal': r.get('首次封板') or '',
                       'last_seal': r.get('末次封板') or '',
                       'change': change})
    stocks.sort(key=lambda x: (-x['opens'], x['code']))
    limit_up = len([r for r in day_rows(day) if _clean(r.get('名称') or '')])
    total = len(stocks) + limit_up
    by_theme = {}
    for x in stocks:
        if x['theme']:
            by_theme[x['theme']] = by_theme.get(x['theme'], 0) + 1
    return {
        'date': day, 'theme': matched,
        'n': len(stocks),
        'limit_up': limit_up,
        'break_ratio': round(len(stocks) / total * 100, 1) if total else None,
        'by_theme': sorted(by_theme.items(), key=lambda kv: -kv[1])[:5],
        'stocks': stocks[:20],
    }


def auction(day=''):
    """当日集合竞价概览：高开占比、平均竞价涨幅、竞价涨停家数、竞价额前列。"""
    day = _day(day)
    path = os.path.join(AUCTION_DIR, f'{day}.csv')
    if not os.path.exists(path):
        raise ValueError(f'{day} 没有竞价快照（只有近期交易日才有全市场竞价）')

    def build():
        rows = []
        with open(path, encoding='utf-8-sig') as f:
            for r in csv.DictReader(f):
                name = r.get('名称') or ''
                if name[:1] in ('N', 'C'):  # 新股/次新首日会严重拉偏均值
                    continue
                try:
                    chg = float(r.get('竞价涨幅%'))
                except (TypeError, ValueError):
                    continue
                rows.append({
                    'code': r.get('代码') or '', 'name': r.get('名称') or '',
                    'change': chg,
                    'amount': float(r.get('竞价额(万)') or 0),
                    'price': float(r.get('竞价价') or 0),
                    'limit': float(r.get('涨停价') or 0),
                })
        return rows
    rows = _cached(('auction', day), build)
    if not rows:
        raise ValueError(f'{day} 竞价数据为空')
    up = sum(1 for r in rows if r['change'] > 0)
    down = sum(1 for r in rows if r['change'] < 0)
    limit_up = sum(1 for r in rows
                   if r['limit'] and r['price'] >= r['limit'] - 0.001)
    top = sorted(rows, key=lambda r: -r['amount'])[:5]
    return {
        'date': day, 'n': len(rows),
        'up': up, 'down': down,
        'up_ratio': round(up / len(rows) * 100, 1),
        'avg_change': round(mean([r['change'] for r in rows]), 2),
        'limit_up_at_auction': limit_up,
        'top_amount': [{'code': r['code'], 'name': r['name'],
                        'change': r['change'], 'amount_wan': r['amount']}
                       for r in top],
    }


_OPS = {
    '<': lambda a, b: a < b,
    '>': lambda a, b: a > b,
    '<=': lambda a, b: a <= b,
    '>=': lambda a, b: a >= b,
}


def conditional(metric='sentiment', op='<', value=20,
                target='limit_up_count', days=250, end=''):
    """历史同条件统计：满足条件的交易日，其次日 target 的分布（不是预测）。"""
    name = metric_name(metric)
    tname = metric_name(target)
    s = series(name, end=end, days=days)
    t = series(tname, end=end, days=days)
    if not s or not t:
        raise ValueError('可用数据不足，算不出条件统计')
    key = str(op or '').strip().strip('\"\'').replace('≤', '<=').replace('≥', '>=')
    verdict = _OPS.get(key)
    if verdict is None:
        raise ValueError(f'不支持的比较符：{op}（支持 < > <= >=）')
    target_map = {p['date']: p['value'] for p in t['points']}
    dates = [p['date'] for p in t['points']]
    order = {d: i for i, d in enumerate(dates)}
    matched = []
    for p in s['points']:
        if not verdict(p['value'], float(value)):
            continue
        i = order.get(p['date'])
        if i is None or i + 1 >= len(dates):
            continue
        nxt = dates[i + 1]
        base = target_map.get(p['date'])
        if base is None:
            continue
        matched.append({'date': p['date'], 'value': p['value'],
                        'next_date': nxt, 'next_value': target_map[nxt],
                        'next_change': round(target_map[nxt] - base, 1)})
    if not matched:
        raise ValueError(
            f'最近 {days} 个交易日里没有满足「{s["name"]} {op} {value}」且翌日有数据的日子')
    vals = [x['next_value'] for x in matched]
    changes = [x['next_change'] for x in matched]
    return {
        'metric': name, 'metric_name': s['name'], 'op': str(op), 'value': value,
        'target': tname, 'target_name': t['name'], 'unit': t['unit'],
        'window': {'start': s['start'], 'end': s['end']},
        'n': len(matched),
        'next_mean': round(mean(vals), 1),
        'next_median': round(median(vals), 1),
        'next_min': min(vals), 'next_max': max(vals),
        'change_mean': round(mean(changes), 1),
        'up_ratio': round(sum(1 for c in changes if c > 0) / len(changes) * 100, 1),
        'examples': matched[-5:][::-1],
    }


def data_health():
    """关键数据文件与新鲜度：最新快照日、距今天数、各文件是否就绪。"""
    from datetime import date, datetime
    days = available_days()
    latest = days[-1] if days else ''
    lag = None
    if latest:
        try:
            lag = (date.today() - datetime.strptime(latest, '%Y%m%d').date()).days
        except ValueError:
            lag = None
    files = {
        'snapshots': os.path.exists(SNAPSHOT),
        'sentiment': os.path.exists(os.path.join(DATA, 'sentiment.csv')),
        'breaks': os.path.exists(BREAK_FILE),
    }
    flow = flow_days()
    files['money_flow_day'] = flow[-1] if flow else ''
    auctions = []
    if os.path.isdir(AUCTION_DIR):
        auctions = sorted(f[:-4] for f in os.listdir(AUCTION_DIR)
                          if f.endswith('.csv'))
    files['auction_day'] = auctions[-1] if auctions else ''
    return {'latest_day': latest, 'lag_days': lag, 'files': files}


def reasons(day='', top=10, min_count=1):
    """当日涨停原因的词频：把「涨停原因」按 + 、 ， / 拆成标签统计。"""
    day = _day(day)
    rows = [r for r in day_rows(day) if _clean(r.get('名称') or '')]
    if not rows:
        raise ValueError(f'{day} 没有涨停股')
    counts = Counter()
    examples = defaultdict(list)
    for row in rows:
        raw = row.get('涨停原因') or ''
        core = _theme_core()
        parts = core.split_tags(raw) if core else re.split(r'[+＋、,，/]', raw)
        for tag in parts:
            tag = str(tag).strip()
            if len(tag) < 2:
                continue
            counts[tag] += 1
            if len(examples[tag]) < 3:
                examples[tag].append(row.get('名称') or row['代码'])
    floor = max(1, int(min_count or 1))
    tags = []
    for tag, count in counts.most_common():
        if count < floor:
            continue
        tags.append({'tag': tag, 'count': count, 'stocks': examples[tag]})
        if len(tags) >= int(top or 10):
            break
    return {'date': day, 'n': len(rows),
            'tag_total': sum(counts.values()),
            'tag_unique': len(counts),
            'min_count': floor,
            'tags': tags}


def classification(day='', query='', limit=10):
    """归类依据：某只票/某题材为什么归到这个题材（首标签/命中标签/原因）。"""
    day = _day(day)
    rows = [r for r in day_rows(day) if _clean(r.get('名称') or '')]
    if not rows:
        raise ValueError(f'{day} 没有涨停股')
    query = str(query or '').strip()
    limit = max(1, min(int(limit or 10), 50))

    def item(r):
        high = r.get('涨停高度') or ''
        first = (r.get('首标签') or '').strip()
        matched = (r.get('命中标签') or '').strip()
        raw = r.get('涨停原因') or ''
        core = _theme_core()
        parts = core.split_tags(raw) if core else re.split(r'[+＋、,，/]', raw)
        return {
            'code': r['代码'], 'name': r.get('名称') or r['代码'],
            'theme': (r.get('主题材') or '').strip(),
            'all_themes': [x.strip() for x in
                           (r.get('全部题材') or '').split('|') if x.strip()],
            'boards': _boards(high), 'high': high,
            'first_tag': first, 'matched_tag': matched,
            'fallback': bool(matched and first and matched != first),
            'reason': [str(x).strip() for x in parts if str(x).strip()],
            'first_time': r.get('封板时间') or '',
        }

    if not query:
        missing = [item(r) for r in rows
                   if not (r.get('命中标签') or '').strip()]
        themes = Counter((r.get('主题材') or '').strip() for r in rows
                         if (r.get('主题材') or '').strip())
        return {'date': day, 'query': '', 'mode': 'summary',
                'total_limit_up': len(rows),
                'theme_count': len(themes),
                'missing_matched': missing[:limit],
                'themes': [{'theme': k, 'count': v}
                           for k, v in themes.most_common(limit)]}

    exact = [r for r in rows if query in (r['代码'], r.get('名称') or '')]
    if exact:
        stocks = [item(r) for r in exact[:limit]]
        return {'date': day, 'query': query, 'mode': 'stock',
                'count': len(exact), 'stocks': stocks}

    themes = {(r.get('主题材') or '').strip() for r in rows
              if (r.get('主题材') or '').strip()}
    matched = _match_theme(query, themes)
    if matched:
        members = [r for r in rows
                   if (r.get('主题材') or '').strip() == matched]
        members.sort(key=lambda r: (-_boards(r.get('涨停高度')),
                                    r.get('封板时间') or '99:99'))
        return {'date': day, 'query': query, 'mode': 'theme',
                'theme': matched, 'count': len(members),
                'stocks': [item(r) for r in members[:limit]]}

    # 最后才按名称/涨停原因做模糊匹配，避免题材名被单只票的原因抢走
    contains = [r for r in rows
                if query in (r.get('名称') or '')
                or query in (r.get('涨停原因') or '')]
    if contains:
        stocks = [item(r) for r in contains[:limit]]
        return {'date': day, 'query': query, 'mode': 'stock',
                'count': len(contains), 'stocks': stocks}
    raise ValueError(f'{day} 的涨停股里没有「{query}」')


def compare_themes(first, second, days=10, end=''):
    """两个题材的横向对比：涨停家数、均值、最高板、最好的一天。"""
    days = max(2, min(int(days or 10), 120))
    out = []
    window = None
    for query in (first, second):
        ts = theme_series(str(query or '').strip(), end=end, days=days)
        if not ts or not ts.get('points'):
            raise ValueError(f'「{query}」在最近 {days} 个交易日没有数据')
        window = window or (ts['start'], ts['end'])
        counts = [p['value'] for p in ts['points']]
        best = max(ts['points'], key=lambda p: (p['value'], p['date']))
        out.append({
            'theme': ts['theme'],
            'total': sum(counts),
            'avg': round(mean(counts), 1),
            'max_boards': max((p.get('max_board') or 0) for p in ts['points']),
            'best_day': best['date'],
            'best_count': best['value'],
            'counts': counts,
        })
    return {'start': window[0], 'end': window[1], 'days': len(out[0]['counts']),
            'themes': out}


def cap_breadth(day=''):
    """按流通市值分档看当日涨停结构：小盘/中盘/大盘各几家、最高几板。"""
    day = _day(day)
    path = os.path.join(AUCTION_DIR, f'{day}.csv')
    if not os.path.exists(path):
        raise ValueError(f'{day} 没有竞价快照，拿不到流通市值（只有近期交易日有）')

    def build():
        caps = {}
        with open(path, encoding='utf-8-sig') as f:
            for row in csv.DictReader(f):
                code = (row.get('代码') or '').strip()
                try:
                    caps[code] = float(row.get('流通市值(亿)') or 0)
                except (TypeError, ValueError):
                    continue
        return caps
    caps = _cached(('caps', day), build)

    rows = [r for r in day_rows(day) if _clean(r.get('名称') or '')]
    buckets = [
        ('小盘（<50 亿）', 0, 50),
        ('中盘（50-200 亿）', 50, 200),
        ('大盘（≥200 亿）', 200, float('inf')),
    ]
    stats = [{'label': label, 'n': 0, 'max_boards': 0, 'stocks': []}
             for label, _, _ in buckets]
    covered, unknown = 0, []
    for row in rows:
        cap = caps.get(row['代码'])
        if cap is None:
            unknown.append(row.get('名称') or row['代码'])
            continue
        covered += 1
        for idx, (_, low, high) in enumerate(buckets):
            if low <= cap < high:
                stats[idx]['n'] += 1
                stats[idx]['max_boards'] = max(
                    stats[idx]['max_boards'], _boards(row.get('涨停高度')))
                if len(stats[idx]['stocks']) < 3:
                    stats[idx]['stocks'].append(row.get('名称') or row['代码'])
                break
    return {'date': day, 'total': len(rows), 'covered': covered,
            'unknown': unknown[:5], 'buckets': stats}


MONEY_DIR = os.path.join(DATA, 'money_flow')


def _money_flows(day):
    def build():
        path = os.path.join(MONEY_DIR, f'{day}.csv')
        if not os.path.exists(path):
            raise ValueError(f'{day} 没有资金流数据')
        out = {}
        with open(path, encoding='utf-8-sig') as f:
            for row in csv.DictReader(f):
                code = (row.get('代码') or '').strip()
                try:
                    out[code] = {
                        'net': float(row.get('净流入') or 0),
                        'rate': float(row.get('净流入率') or 0),
                        'change': float(row.get('涨跌幅') or 0),
                    }
                except (TypeError, ValueError):
                    continue
        return out
    return _cached(('money', day), build)


def money_flow(day='', theme='', top=5):
    """当日涨停股的资金流向：题材净流入汇总，以及净流入最多/最少的个股。"""
    day = _day(day)
    flows = _money_flows(day)
    rows = [r for r in day_rows(day) if _clean(r.get('名称') or '')]
    matched = ''
    query = str(theme or '').strip()
    if query:
        matched = _match_theme(
            query, {(r.get('主题材') or '').strip() for r in rows}) or ''
        if not matched:
            raise ValueError(f'{day} 没有题材「{query}」的涨停股')
    items = []
    for row in rows:
        flow = flows.get(row['代码'])
        if flow is None:
            continue
        th = (row.get('主题材') or '').strip()
        if matched and th != matched:
            continue
        items.append({'code': row['代码'], 'name': row.get('名称') or '',
                      'theme': th, 'net': int(flow['net']),
                      'rate': flow['rate'], 'change': flow['change']})
    if not items:
        raise ValueError(f'{day} 的涨停股没有资金流数据')
    by_theme = {}
    for item in items:
        slot = by_theme.setdefault(item['theme'] or '未归类',
                                   {'theme': item['theme'] or '未归类',
                                    'net': 0, 'n': 0})
        slot['net'] += item['net']
        slot['n'] += 1
    themes = sorted(by_theme.values(), key=lambda x: -x['net'])
    ordered = sorted(items, key=lambda x: -x['net'])
    top = max(1, min(int(top or 5), 20))
    return {
        'date': day, 'theme': matched, 'n': len(rows), 'covered': len(items),
        'total_net': sum(x['net'] for x in items),
        'themes': themes[:top],
        'best': ordered[:top],
        'worst': ordered[::-1][:top],
    }


def theme_strength(day='', top_n=10):
    """题材强度：涨停家数前 top_n 题材的 7 维评分（0–100）与分项。"""
    day = _day(day)
    top_n = max(1, min(int(top_n or 10), 20))

    def build():
        out = _theme_strength.build(day, top_n)
        if not out:
            raise ValueError(f'{day} 没有可评分的题材')
        return out

    return _cached(('theme_strength', day, top_n), build)


def theme_profile(theme, days=10, end=''):
    """题材档案：当日家数排名、区间走势、成员规模、连续性、资金净流入。"""
    query = str(theme or '').strip()
    if not query:
        raise ValueError('theme 不能为空')
    day = _day(end)
    rank = ranking(day)
    matched = _match_theme(query, {t['theme'] for t in rank['themes']}) or ''
    if not matched:
        # 当天没上榜的题材，用区间走势里的正式名兜底
        ts_probe = theme_series(query, end=end, days=days)
        if not ts_probe:
            raise ValueError(f'「{query}」最近 {days} 个交易日没有数据')
        matched = ts_probe['theme']
    ts = theme_series(matched, end=end, days=days)
    if not ts:
        raise ValueError(f'「{matched}」最近 {days} 个交易日没有涨停数据')
    counts = [p['value'] for p in ts['points']]
    best = max(ts['points'], key=lambda p: (p['value'], p['date']))
    today_row = next((t for t in rank['themes'] if t['theme'] == matched), None)
    rank_pos = next((i + 1 for i, t in enumerate(rank['themes'])
                     if t['theme'] == matched), None)
    mem = members(matched, day=day, window=10)
    persist = persistence(days=20, top=5)
    streak = next((x['days'] for x in persist['streaks']
                   if x['theme'] == matched), 0)
    money = None
    try:
        mf = money_flow(day, theme=matched, top=1)
        money = {'total_net': mf['total_net'], 'covered': mf['covered']}
    except ValueError:
        pass
    return {
        'date': day, 'theme': matched, 'query': query,
        'today': {'count': today_row['count'] if today_row else 0,
                  'rank': rank_pos,
                  'max_boards': today_row['max_board'] if today_row else 0},
        'window': {'start': ts['start'], 'end': ts['end'], 'days': len(counts)},
        'total': sum(counts), 'avg': round(mean(counts), 1),
        'max_day': {'date': best['date'], 'count': best['value']},
        'member_count': len(mem['members']) if mem else 0,
        'top5_streak': streak,
        'money': money,
        'points': ts['points'],
    }


NEWS = os.path.join(DATA, 'news_cache.json')
NEWS_TEXT = os.path.join(DATA, 'news_text.json')
MARKET_NEWS = os.path.join(DATA, 'market_news_cache.json')
STOCK_NEWS = os.path.join(DATA, 'stock_news_cache.json')
DISCLOSURE = os.path.join(DATA, 'disclosure_cache.json')
DISCLOSURE_TEXT = os.path.join(DATA, 'disclosure_text.json')
ATTRIBUTION_DIR = os.path.join(DATA, 'replay')

# 与取数项目 render/theme_news.py 的过滤保持一致：行情播报模板稿不算催化。
_NEWS_NOISE = (
    '板块拉升', '板块异动', '概念拉升', '概念股走强', '板块走强', '板块回调',
    '概念回调', '涨停潮', '跌幅居前', '涨幅居前', '主力资金', '净流入',
    '龙虎榜', '融资余额', '盘中', '早盘', '午盘', '收评', '午评', '开盘',
    '收盘', 'ETF', '融资融券', '大宗交易', '限售股', '股东减持',
    '个股异动', '主力加仓', '主力减仓', '获主力', '资金流入', '资金流出',
    '今日这些个股', '异动股', '盘中异动', '短线拉升', '涨势扩大',
    '概念走强', '盘中拉升', '拉升', '震荡', '走高',
    '涨停', '涨超', '跌停', '大跌',
)


def _news_cache():
    def build():
        try:
            with open(NEWS, encoding='utf-8') as f:
                data = json.load(f)
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}
    return _cached(('news',), build)


def _news_by_theme():
    """把 news_cache 的「日期|关键词」键合并成 {关键词: 原始条目}。"""
    def build():
        out = defaultdict(list)
        for key, items in _news_cache().items():
            if '|' not in key or not isinstance(items, list):
                continue
            keyword = key.split('|', 1)[1].strip()
            if keyword:
                out[keyword].extend(i for i in items if isinstance(i, dict))
        return dict(out)
    return _cached(('news_by_theme',), build)


def _news_keyword(theme):
    """把用户说法落到资讯缓存的关键词上；返回 (关键词, 正式题材名)。"""
    keywords = sorted(_news_by_theme())
    if not keywords:
        return '', ''
    by_key = {_norm_theme(k): k for k in keywords}
    try:
        themes = {r.get('主题材', '').strip() for r in _rows()}
    except Exception:  # noqa: BLE001
        themes = set()
    matched = _match_theme(theme, themes) if themes else None
    if matched:
        # 与取数项目的 theme_news.keyword_of 一致：取斜杠前第一段
        keyword = matched.split('/')[0].strip()
        if _norm_theme(keyword) in by_key:
            return by_key[_norm_theme(keyword)], matched
    matched = _match_theme(theme, keywords)
    return (matched, matched) if matched else ('', '')


def _news_digest(text, n=120):
    text = re.sub(r'\s+', ' ', str(text or '')).strip()
    return text[:n] + ('…' if len(text) > n else '')


def _news_text():
    def build():
        try:
            with open(NEWS_TEXT, encoding='utf-8') as f:
                data = json.load(f)
        except (OSError, ValueError):
            return {}
        return data.get('items') or {} if isinstance(data, dict) else {}
    return _cached(('news_text',), build)


def _news_snippets(items, terms, limit, fallback=True):
    """从资讯正文缓存摘出和题材/大盘最相关的段落。"""
    if limit <= 0:
        return []
    texts = _news_text()
    if not texts:
        return []
    terms = sorted({str(t) for t in terms if len(str(t)) >= 2},
                   key=len, reverse=True)
    picked, firsts = [], []
    for rank, it in enumerate(items):
        url = str(it.get('url') or '').strip()
        slot = texts.get(url) or {}
        chunks = _text_chunks(slot.get('text'))
        if not chunks:
            continue
        firsts.append((rank, it, chunks[0]))
        lead_idx = next((i for i, c in enumerate(chunks) if len(c) >= 24),
                        None)
        for idx, chunk in enumerate(chunks):
            score = sum(min(len(t), 6) for t in terms if t in chunk)
            if idx == lead_idx:
                score = max(score, 8)
            elif idx == 0 and score:
                score += 2
            elif idx == 1 and score:
                score += 1
            if score:
                picked.append((score, -rank, -idx, it, chunk))
    if not picked and fallback:
        for rank, it, chunk in firsts[:min(3, max(1, limit))]:
            picked.append((1, -rank, 0, it, chunk))
    if not picked:
        return []
    picked.sort(key=lambda x: (x[0], x[1], x[2]), reverse=True)

    seen, out, per_url = set(), [], Counter()
    for score, neg_rank, neg_idx, it, chunk in picked:
        key = re.sub(r'\s+', '', chunk)[:40]
        if key in seen:
            continue
        url = it.get('url') or ''
        if per_url[url] >= 1:
            continue
        plain = re.sub(r'\s+', '', chunk)
        if any(plain[i:i + 24] in re.sub(r'\s+', '', x['text'])
               for x in out for i in range(0, max(1, len(plain) - 23))):
            continue
        seen.add(key)
        per_url[url] += 1
        out.append({
            'kind': 'news',
            'date': it.get('date') or '',
            'title': it.get('title') or '',
            'media': it.get('media') or '',
            'url': it.get('url') or '',
            'text': chunk[:300],
        })
        if len(out) >= limit:
            break
    return out


def theme_news(theme, date='', days=3, limit=5, snippets=2):
    """某题材近 days 个自然日的资讯（读取数项目生成的 news_cache）。

    只读缓存、不联网。缓存由数据项目收盘后按热门前 10 题材预热（出片侧也会
    补前 5），保留 45 天；冷门题材或更早日期可能没有。返回条目带原文链接，
    正文缓存存在时同时返回 snippets（相关段落）。
    """
    query = str(theme or '').strip()
    if not query:
        raise ValueError('theme 不能为空')
    by_theme = _news_by_theme()
    if not by_theme:
        raise ValueError('没有资讯缓存')
    all_dates = sorted({
        str(it.get('date') or '')[:10]
        for items in by_theme.values() for it in items
        if str(it.get('date') or '')[:10]
    })
    if not all_dates:
        raise ValueError('资讯缓存为空')
    end = str(date or '').strip() or all_dates[-1].replace('-', '')
    end_dt = datetime.strptime(end, '%Y%m%d')
    days = max(1, min(int(days or 3), 30))
    start_dt = end_dt - timedelta(days=days - 1)
    start_s = start_dt.strftime('%Y-%m-%d')
    end_s = end_dt.strftime('%Y-%m-%d')

    def in_window(item):
        d = str(item.get('date') or '')[:10]
        return start_s <= d <= end_s

    keyword, matched = _news_keyword(query)
    items, seen = [], set()
    for it in by_theme.get(keyword, []):
        title = (it.get('title') or '').strip()
        url = (it.get('url') or '').strip()
        if not title or not url or not in_window(it):
            continue
        if any(noise in title for noise in _NEWS_NOISE):
            continue
        if title in seen:
            continue
        seen.add(title)
        items.append({
            'date': str(it.get('date'))[:10],
            'title': title,
            'media': (it.get('mediaName') or '').strip(),
            'url': url,
            'digest': _news_digest(it.get('content')),
        })
    # 同日内按标题排序，避免抓取顺序变化导致结果不稳定
    items.sort(key=lambda x: (x['date'], x['title']), reverse=True)
    available = sorted({
        k for k, pool in by_theme.items()
        if any(in_window(it) and (it.get('title') or '').strip()
               for it in pool)
    })
    limit = max(1, min(int(limit or 5), 20))
    snips = _news_snippets(
        items, _snippet_terms(query, matched or query, '', ''),
        max(0, min(int(snippets or 0), 8)))
    return {
        'theme': matched, 'keyword': keyword, 'query': query,
        'date': end, 'days': days,
        'window': {'start': start_dt.strftime('%Y%m%d'), 'end': end},
        'count': len(items), 'items': items[:limit],
        'available': available,
        'snippets': snips, 'snippet_count': len(snips),
    }


def _stock_news_cache():
    def build():
        try:
            with open(STOCK_NEWS, encoding='utf-8') as f:
                data = json.load(f)
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}
    return _cached(('stock_news',), build)


def stock_news(query, end='', days=7, limit=8, snippets=2):
    """某只涨停池个股近几日的媒体资讯（读取数据项目的 stock_news_cache）。"""
    q = str(query or '').strip()
    if not q:
        raise ValueError('query 不能为空')
    try:
        code, name = resolve_stock(q)
    except ValueError as exc:
        raise ValueError(str(exc))
    cache = _stock_news_cache()
    slot = (cache.get('stocks') or {}).get(code)
    if not slot:
        raise ValueError(f'{name or code} 没有个股资讯缓存')
    end_day = str(end or '').strip().replace('-', '').replace('/', '') \
        or str(cache.get('date') or '')
    if len(end_day) != 8 or not end_day.isdigit():
        raise ValueError('date 必须是 YYYYMMDD')
    end_dt = datetime.strptime(end_day, '%Y%m%d')
    days = max(1, min(int(days or 7), 30))
    start_dt = end_dt - timedelta(days=days - 1)
    start_s, end_s = start_dt.strftime('%Y-%m-%d'), end_dt.strftime('%Y-%m-%d')
    items = [it for it in slot.get('items') or []
             if start_s <= str(it.get('date') or '')[:10] <= end_s]
    items.sort(key=lambda x: (x.get('date') or '', x.get('title') or ''),
               reverse=True)
    items.sort(key=lambda x: x.get('specific'), reverse=True)
    limit = max(1, min(int(limit or 8), 20))
    snips = _news_snippets(
        items, _snippet_terms(q, '', code, name or slot.get('name') or ''),
        max(0, min(int(snippets or 0), 8)))
    return {
        'query': q, 'code': code, 'stock': name or slot.get('name') or code,
        'date': end_day, 'days': days,
        'window': {'start': start_dt.strftime('%Y%m%d'), 'end': end_day},
        'count': len(items), 'items': items[:limit],
        'snippets': snips, 'snippet_count': len(snips),
    }


def _market_news_cache():
    def build():
        try:
            with open(MARKET_NEWS, encoding='utf-8') as f:
                data = json.load(f)
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}
    return _cached(('market_news',), build)


def stock_dossier(query, date='', days=30, news_days=7):
    """个股档案：基本信息、涨停历史、题材位置、资金、个股资讯、公告/研报、归因卡。"""
    q = str(query or '').strip()
    if not q:
        raise ValueError('query 不能为空')
    code, name = resolve_stock(q)
    profile = stock_profile(code)
    recent = profile.get('recent') or []
    theme = (recent[0].get('theme') if recent
             else (profile.get('themes') or [''])[0])
    day = _day(str(date or '').strip()) if str(date or '').strip() else _day('')
    missing = []
    theme_prof = strength = flow = None
    if theme:
        try:
            theme_prof = theme_profile(theme, days=10, end=day)
        except ValueError:
            missing.append('题材档案')
        try:
            rank = theme_strength(day, 20)
            strength = next((x for x in rank.get('themes') or []
                             if x.get('theme') == theme), None)
            if strength is None:
                missing.append('题材强度')
        except ValueError:
            missing.append('题材强度')
        try:
            flow = money_flow(day, theme=theme, top=1)
        except ValueError:
            missing.append('题材资金流')
    news = disc_data = attribution = None
    try:
        news = stock_news(code, day, days=news_days, limit=6, snippets=2)
    except ValueError:
        missing.append('个股资讯')
    try:
        disc_data = disclosures(code, day, days=days, limit=5, snippets=3)
    except ValueError:
        missing.append('公告/研报')
    try:
        attr = limitup_attribution(day, stock=code, top=1)
        attribution = (attr.get('cards') or [None])[0]
    except ValueError:
        missing.append('涨停归因')
    return {
        'query': q, 'code': code, 'name': name, 'date': day,
        'theme': theme, 'profile': profile,
        'theme_profile': theme_prof, 'theme_strength': strength,
        'money_flow': flow, 'news': news, 'disclosures': disc_data,
        'attribution': attribution, 'missing': missing,
        'note': '各区块覆盖范围不同；missing 里的区块是当前缓存没有，不代表没有发生。',
    }


def market_news(end='', days=3, limit=8, snippets=2):
    """市场级资讯（A 股/大盘），只读数据项目收盘后生成的缓存；正文有缓存时带 snippets。"""
    cache = _market_news_cache()
    items = cache.get('items') or []
    if not items:
        raise ValueError('没有市场资讯缓存')
    end_day = str(end or '').strip().replace('-', '').replace('/', '') \
        or str(cache.get('generated_at') or '')
    if len(end_day) != 8 or not end_day.isdigit():
        raise ValueError('date 必须是 YYYYMMDD')
    end_dt = datetime.strptime(end_day, '%Y%m%d')
    days = max(1, min(int(days or 3), 30))
    start_dt = end_dt - timedelta(days=days - 1)
    start_s, end_s = start_dt.strftime('%Y-%m-%d'), end_dt.strftime('%Y-%m-%d')
    picked = [it for it in items
              if start_s <= str(it.get('date') or '')[:10] <= end_s]
    picked.sort(key=lambda x: (x.get('date') or '', x.get('title') or ''),
                reverse=True)
    limit = max(1, min(int(limit or 8), 20))
    terms = ('A股', '沪指', '上证', '深证', '创业板', '科创板', '央行',
             '证监会', '政策', '监管', '大盘', '降准', '降息', 'IPO',
             '退市', '指数', '成交额', '市值')
    snips = _news_snippets(
        picked, terms, max(0, min(int(snippets or 0), 8)))
    return {
        'date': end_day, 'days': days,
        'window': {'start': start_dt.strftime('%Y%m%d'), 'end': end_day},
        'count': len(picked), 'items': picked[:limit],
        'snippets': snips, 'snippet_count': len(snips),
    }


def _disclosure_cache():
    def build():
        try:
            with open(DISCLOSURE, encoding='utf-8') as f:
                data = json.load(f)
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}
    return _cached(('disclosures',), build)


def _theme_words(theme):
    words = set()
    for part in str(theme or '').split('/'):
        part = part.strip()
        if len(part) >= 2:
            words.add(part)
    for name, group in _theme_keyword_groups():
        if _norm_theme(name) == _norm_theme(theme):
            words.update(str(w) for w in group if len(str(w)) >= 2)
    return sorted(words, key=len, reverse=True)


ANNOUNCEMENT_KINDS = (
    ('调研', ('调研', '投资者关系')),
    ('问询', ('问询', '监管函', '关注函')),
    ('增减持', ('增持', '减持', '权益变动')),
    ('回购', ('回购',)),
    ('诉讼', ('诉讼', '仲裁')),
    ('业绩', ('业绩', '预告', '快报', '年度报告', '半年度报告', '季度报告')),
    ('解禁', ('解禁', '限售')),
    ('重组', ('重组', '收购', '重大资产', '股权转让')),
    ('异常波动', ('异常波动',)),
    ('人事', ('任职', '辞职', '聘任', '选举')),
    ('质押', ('质押', '冻结')),
    ('担保', ('担保',)),
    ('关联交易', ('关联交易',)),
)


def _announcement_kind(item):
    text = f"{item.get('type') or ''} {item.get('title') or ''}"
    for kind, words in ANNOUNCEMENT_KINDS:
        if any(w in text for w in words):
            return kind
    return '其他'


def _disclosure_items(items, start, end):
    out = []
    for it in items or []:
        day = str(it.get('date') or '')[:10]
        if start <= day <= end:
            out.append(it)
    out.sort(key=lambda x: (x.get('date') or '', x.get('title') or ''),
             reverse=True)
    return out


def _disclosure_text():
    def build():
        try:
            with open(DISCLOSURE_TEXT, encoding='utf-8') as f:
                data = json.load(f)
        except (OSError, ValueError):
            return {}
        return data.get('items') or {} if isinstance(data, dict) else {}
    return _cached(('disclosure_text',), build)


def _text_chunks(text, size=280):
    blocks, buf = [], ''
    for raw in str(text or '').splitlines():
        line = re.sub(r'\s+', ' ', raw).strip()
        if not line:
            if buf:
                blocks.append(buf)
                buf = ''
            continue
        if '证券代码' in line and '公告编号' in line:
            if buf:
                blocks.append(buf)
                buf = ''
            blocks.append(line)
            continue
        heading = len(line) <= 20 and line[-1] not in '。！？；'
        if buf and (buf[-1] in '。！？；' or (line.endswith(('：', ':'))
                                             and len(line) <= 24)
                    or heading):
            blocks.append(buf)
            buf = ''
        if heading:
            blocks.append(line)
            continue
        buf += line
    if buf:
        blocks.append(buf)

    chunks = []
    for block in blocks:
        if len(block) <= size:
            chunks.append(block)
            continue
        buf = ''
        for part in re.findall(r'[^。！？；]+[。！？；]?', block):
            if len(buf) + len(part) <= size:
                buf += part
            else:
                if buf:
                    chunks.append(buf)
                buf = part
        if buf:
            chunks.append(buf)
    return [c for c in chunks if len(c) >= 16]


def _stock_theme(code):
    rows = [r for r in _rows() if r.get('代码') == code]
    if not rows:
        return ''
    row = max(rows, key=lambda r: r.get('日期') or '')
    return (row.get('主题材') or '').strip()


def _snippet_terms(query, theme, code, name):
    terms = set()
    if theme:
        terms.update(_theme_words(theme))
    if name:
        terms.add(name)
    if code:
        terms.add(code)
    for part in re.split(r'[\s,，。；;、/|]+', str(query or '')):
        part = part.strip()
        if len(part) >= 2 and part not in {
                '公告', '研报', '消息', '内容', '具体', '什么', '最近',
                '说了', '怎么', '如何', '一下', '这只', '那个'}:
            terms.add(part)
    return sorted((t for t in terms if len(t) >= 2), key=len, reverse=True)


def _disclosure_snippets(codes, theme, query, start_s, end_s, limit):
    """从公告/研报正文缓存里摘出和题材/个股最相关的段落。"""
    items = _disclosure_text()
    if not items or limit <= 0:
        return []
    code_set = {c for c in codes if c}
    theme_query = bool(theme)
    code = next(iter(code_set), '') if not theme and len(code_set) == 1 else ''
    name = ''
    if code:
        try:
            name = resolve_stock(code)[1]
        except ValueError:
            name = ''
        if not theme:
            theme = _stock_theme(code)
    words = _theme_words(theme) if theme else []
    terms = _snippet_terms(query, theme, code, name)
    theme_terms = set(words)
    focus_words = ('中标', '订单', '合同', '收购', '重组', '业绩', '预增',
                   '减持', '增持', '回购', '异常波动', '风险', '项目', '投产',
                   '产能', '涨价', '获批', '合作', '协议', '控制权', '问询',
                   '诉讼', '股权')
    dull_words = ('律师事务所', '表决结果', '出席会议', '授权委托',
                  '会议通知', '登记')

    picked = []
    for it in items.values():
        day = str(it.get('date') or '')[:10]
        if not (start_s <= day <= end_s):
            continue
        stock_code = str(it.get('stock_code') or '')
        if theme_query:
            in_scope = stock_code in code_set or (
                it.get('kind') == 'report'
                and any(w in (it.get('title') or '') for w in words))
        else:
            in_scope = stock_code in code_set
        if not in_scope:
            continue
        title = it.get('title') or ''
        if (theme_query and stock_code in code_set
                and it.get('kind') == 'announcement'):
            blob = title + (it.get('text') or '')
            if not any(w in blob for w in words):
                continue
        title_score = sum(4 for w in words if w in title)
        title_score += 4 if any(f in title for f in focus_words) else 0
        title_score -= 4 if any(d in title for d in dull_words) else 0
        try:
            age = (datetime.strptime(end_s, '%Y-%m-%d')
                   - datetime.strptime(day, '%Y-%m-%d')).days
        except ValueError:
            age = 99
        date_score = 3 if age <= 0 else 1 if age <= 3 else 0
        chunks = _text_chunks(it.get('text'))
        for idx, chunk in enumerate(chunks):
            if '证券代码' in chunk and '公告编号' in chunk:
                continue
            score = title_score + date_score + sum(
                3 if t in theme_terms else min(len(t), 6)
                for t in terms if t in chunk)
            if any(w in chunk for w in focus_words):
                score += 3
            if any(w in chunk for w in dull_words):
                score -= 3
            if idx < 2 and score > 0:
                score += 1
            if score <= 0:
                continue
            picked.append((score, idx, it, chunk))
    if not picked:
        return []

    picked.sort(key=lambda x: (-x[0], x[2].get('date') or '', x[1]))
    seen, out, per_item = set(), [], Counter()
    for score, idx, it, chunk in picked:
        key = re.sub(r'\s+', '', chunk)[:40]
        if key in seen:
            continue
        url = it.get('url') or ''
        if per_item[url] >= 2:
            continue
        plain = re.sub(r'\s+', '', chunk)
        if any(plain[i:i + 24] in re.sub(r'\s+', '', x['text'])
               for x in out for i in range(0, max(1, len(plain) - 23))):
            continue
        seen.add(key)
        per_item[url] += 1
        out.append({
            'kind': it.get('kind') or '',
            'kind_label': '公告' if it.get('kind') == 'announcement' else '研报',
            'date': it.get('date') or '',
            'title': it.get('title') or '',
            'stock_code': it.get('stock_code') or '',
            'stock_name': it.get('stock_name') or '',
            'org': it.get('org') or '',
            'url': url,
            'text': chunk[:300],
        })
        if len(out) >= limit:
            break
    return out


def disclosures(query, end='', days=30, limit=8, snippets=3,
                announcement_type=''):
    """个股或题材近期的公告与研报（读取数项目的 disclosure_cache）。

    缓存覆盖最近 5 个交易日涨停过的股票：公告近 7 天、个股研报近 30 天，
    另有全市场行业研报近 30 天；不是全市场、也不是全部历史。
    """
    q = str(query or '').strip()
    if not q:
        raise ValueError('query 不能为空')
    cache = _disclosure_cache()
    if not cache or not cache.get('stocks'):
        raise ValueError('没有公告/研报缓存')
    end_day = str(end or '').strip().replace('-', '').replace('/', '') \
        or str(cache.get('generated_at') or '')
    if len(end_day) != 8 or not end_day.isdigit():
        raise ValueError('date 必须是 YYYYMMDD')
    end_dt = datetime.strptime(end_day, '%Y%m%d')
    days = max(1, min(int(days or 30), 90))
    start_dt = end_dt - timedelta(days=days - 1)
    start_s, end_s = start_dt.strftime('%Y-%m-%d'), end_dt.strftime('%Y-%m-%d')

    stock_error = None
    code = name = theme = ''
    try:
        code, name = resolve_stock(q)
    except ValueError as exc:
        stock_error = exc
        try:
            themes = {(r.get('主题材') or '').strip() for r in _rows()}
            theme = _match_theme(q, themes) or ''
        except Exception:  # noqa: BLE001
            theme = ''
        if not theme:
            raise stock_error

    stocks = cache.get('stocks') or {}
    members_list = []
    if theme:
        try:
            members_list = members(theme, _day(''), 10)['members']
        except ValueError:
            members_list = []
        codes = [m['code'] for m in members_list if m['code'] in stocks]
        label = theme
    else:
        codes = [code] if code in stocks else []
        label = name or code

    announcements, reports = [], []
    for c in codes:
        slot = stocks.get(c) or {}
        stock_name = slot.get('name') or c
        for it in _disclosure_items(slot.get('announcements'),
                                    start_s, end_s):
            announcements.append({**it, 'stock_code': c,
                                  'stock_name': stock_name,
                                  'announcement_kind': _announcement_kind(it)})
        for it in _disclosure_items(slot.get('reports'), start_s, end_s):
            reports.append({**it, 'stock_code': c,
                            'stock_name': stock_name})

    industry = []
    if theme:
        words = _theme_words(theme)
        for it in _disclosure_items(cache.get('industry_reports'),
                                    start_s, end_s):
            if any(w in (it.get('title') or '') for w in words):
                industry.append(it)

    def _dedupe(items, key):
        seen, out = set(), []
        for it in items:
            k = key(it)
            if k in seen:
                continue
            seen.add(k)
            out.append(it)
        return out

    announcements = _dedupe(
        announcements, lambda x: (x.get('stock_code'), x.get('date'),
                                  x.get('title')))
    type_counts = Counter(x.get('announcement_kind') or '其他'
                          for x in announcements)
    wanted = str(announcement_type or '').strip()
    if wanted:
        announcements = [x for x in announcements
                         if wanted == x.get('announcement_kind')
                         or wanted in (x.get('type') or '')
                         or wanted in (x.get('title') or '')]
    reports = _dedupe(
        reports, lambda x: (x.get('stock_code'), x.get('date'),
                            x.get('title'), x.get('org')))
    industry = _dedupe(industry, lambda x: (x.get('date'), x.get('title'),
                                            x.get('org')))
    limit = max(1, min(int(limit or 8), 20))
    snippet_limit = max(0, min(int(snippets or 0), 8))
    snips = _disclosure_snippets(codes, theme, q, start_s, end_s,
                                 snippet_limit)
    count = len(announcements) + len(reports) + len(industry)
    return {
        'query': q,
        'type': 'theme' if theme else 'stock',
        'theme': theme,
        'stock': '' if theme else (name or code),
        'date': end_day, 'days': days,
        'window': {'start': start_dt.strftime('%Y%m%d'), 'end': end_day},
        'stocks': len(codes),
        'count': count,
        'announcement_type': wanted,
        'announcement_types': dict(type_counts),
        'announcement_count': len(announcements),
        'announcements': announcements[:limit],
        'reports': reports[:limit],
        'industry_reports': industry[:limit],
        'snippets': snips,
        'snippet_count': len(snips),
    }



def limitup_attribution(date='', stock='', theme='', top=10):
    """读取数据侧生成的涨停归因卡（只读缓存）。"""
    day = str(date or '').strip().replace('-', '').replace('/', '')
    if day and (len(day) != 8 or not day.isdigit()):
        raise ValueError('date 必须是 YYYYMMDD')
    files = sorted(glob.glob(os.path.join(ATTRIBUTION_DIR,
                                          'attribution-*.json')))
    if not files:
        raise ValueError('没有涨停归因缓存，需要数据管线先生成')
    path = (os.path.join(ATTRIBUTION_DIR, f'attribution-{day}.json')
            if day else files[-1])
    if day and not os.path.exists(path):
        raise ValueError(f'{day} 没有涨停归因缓存')
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError) as exc:
        raise ValueError(f'归因缓存读取失败：{exc}')

    cards = list(data.get('cards') or [])
    q = str(stock or '').strip()
    if q:
        cards = [c for c in cards
                 if q == c.get('code') or q == c.get('name')]
    theme_q = str(theme or '').strip()
    if theme_q:
        cards = [c for c in cards
                 if _norm_theme(c.get('theme')) == _norm_theme(theme_q)]
    top = max(1, min(int(top or 10), 20))
    return {
        'date': data.get('date') or day,
        'count': len(cards),
        'cards': cards[:top],
        'note': '只是封板/公告/资讯/同题材对照的线索，不确认因果、不预测次日。',
    }

def week_review(end='', days=5):
    """一周复盘：区间情绪/涨停统计、题材累计、最高板和最强一天。"""
    day = _day(end)
    days = max(2, min(int(days or 5), 20))
    senti = series('sentiment', days=days, end=day)
    limits = series('limit_up_count', days=days, end=day)
    if not senti or not limits:
        raise ValueError('该区间没有足够的复盘数据')
    dates = [p['date'] for p in limits['points']]
    by_theme = {}
    max_board = 0
    for d in dates:
        for t in ranking(d)['themes']:
            slot = by_theme.setdefault(t['theme'], {
                'theme': t['theme'], 'total': 0, 'days': 0,
                'max_board': 0, 'best_day': {'date': '', 'count': 0}})
            slot['total'] += t['count']
            slot['days'] += 1
            slot['max_board'] = max(slot['max_board'], t['max_board'])
            if t['count'] > slot['best_day']['count']:
                slot['best_day'] = {'date': d, 'count': t['count']}
            max_board = max(max_board, t['max_board'])
    top = sorted(by_theme.values(),
                 key=lambda x: (-x['total'], -x['max_board'], x['theme']))
    points = limits['points']
    best = max(points, key=lambda p: (p['value'], p['date']))
    worst = min(points, key=lambda p: (p['value'], p['date']))
    return {
        'end': day,
        'window': {'start': limits['start'], 'end': limits['end'],
                   'days': len(points)},
        'sentiment': senti,
        'limit_up': {**limits,
                     'total': sum(p['value'] for p in points)},
        'top_themes': top[:5],
        'max_board': max_board,
        'best_day': {'date': best['date'], 'limit_up': best['value']},
        'worst_day': {'date': worst['date'], 'limit_up': worst['value']},
    }


def market_review(day='', days=3, limit=8):
    """大盘复盘：情绪/排名/天梯/宽度 + 近几日市场资讯。资讯只是线索，不确认因果。"""
    day = _day(day)
    out = summary(day)
    try:
        out['market_news'] = market_news(day, days, limit)
    except ValueError:
        out['market_news'] = {'date': day, 'days': days, 'window': {},
                              'count': 0, 'items': []}
    out['note'] = '市场资讯只是报道线索，不能确认涨跌原因。'
    return out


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


def health():
    """服务与数据可用性；/health 和 agent.healthcheck 共用。"""
    try:
        info = data_health()
    except Exception:  # noqa: BLE001
        return {'status': 'no_data', 'latest_day': '', 'lag_days': None,
                'files': {}}
    lag = info.get('lag_days')
    status = 'no_data' if not info.get('latest_day') else (
        'stale' if lag is not None and lag > 4 else 'ok')
    return {'status': status, 'latest_day': info['latest_day'],
            'lag_days': lag, 'files': info['files']}
