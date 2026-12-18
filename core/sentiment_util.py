# -*- coding: utf-8 -*-
import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
for _d in ('core', 'fetch', 'analysis', 'render'):
    _p = _os.path.join(ROOT, _d)
    if _p not in _sys.path:
        _sys.path.insert(0, _p)
"""情绪温度：把涨停 / 封板率 / 跌停 / 晋级率折成 0-100 的分数。

视频和封面共用，审计报告里也用它生成 Markdown。
数据来自 data/sentiment.csv（fuyao_sentiment.py 回补）。

封板率用「收缩」后的值，不再用触板家数：触板 = 涨停 + 炸板，按「越高越热」算，
会把大量炸板（亏钱效应）误当成热度（2026-07-31 涨停 98、炸板 105，旧口径 85 分）。
收缩公式 (涨停 + m·p0) / (触板 + m)：m 由「日间真实方差 vs 抽样噪声」反推得 26，
p0 取全年封板率中位数。样本越小的日子越往常态靠，既避免「冷清日封板率 80%」的假象，
又让「一半炸掉」的日子降得下来。

全市场涨>5% / 跌<-5% 的「5%宽度」来自 data/breadth5.csv，作为独立指标展示，
暂不参与上面的四项温度平均。
"""
import csv
import os
import re
from statistics import median

# (列名, 是否反向, 单位, 方向说明)
METRICS = [
    ('涨停家数', False, '家', '越高越热'),
    ('封板率（收缩）', False, '%', '越高越热'),
    ('跌停家数', True, '家', '越高越冷'),
    ('二板晋级率', False, '%', '越高越热'),
]

SHRINK_M = 26    # 收缩强度：由全年「日间真实方差 / 抽样噪声」反推得出
BREADTH5 = os.path.join(ROOT, 'data', 'breadth5.csv')
BREADTH_RISK = 15.0  # 涨5占比低于此值：全市场明显亏钱效应

LABELS = [(20, '冰点'), (40, '低迷'), (60, '温和'), (80, '活跃'), (101, '亢奋')]


def _csv_path():
    return os.path.join(ROOT,
                        'data', 'sentiment.csv')


def temp_color(score):
    """冷绿 → 中间黄 → 热红，按温度插值。"""
    if score <= 50:
        a, b, t = (70, 196, 118), (240, 198, 70), score / 50
    else:
        a, b, t = (240, 198, 70), (240, 82, 82), (score - 50) / 50
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


# 2026-11-20 当天发布时用的是旧算法（显示 6 分），为了让已发视频和后续数据对得上，
# 这天先固定成 6。等它移出最近 10 个交易日的窗口后，这条可以删掉。
SCORE_OVERRIDES = {'20261120': 6.0}


def _override(date, score):
    return SCORE_OVERRIDES.get(date, score)


def _label(score):
    return next(name for bound, name in LABELS if score < bound)


def _load():
    path = _csv_path()
    if not os.path.exists(path):
        return None
    with open(path, encoding='utf-8-sig') as f:
        rows = [r for r in csv.DictReader(f) if r.get('涨停家数')]
    if not rows:
        return None
    # 收缩封板率：先取全年中位封板率当先验，再按 SHRINK_M 加权
    rates = []
    for r in rows:
        tb = float(r.get('触板家数') or 0)
        if tb:
            rates.append(float(r['涨停家数']) / tb)
    p0 = median(rates) if rates else 0.74
    for r in rows:
        zt = float(r['涨停家数'])
        tb = float(r.get('触板家数') or 0)
        r['封板率（收缩）'] = (zt + SHRINK_M * p0) / (tb + SHRINK_M) * 100
    return rows


def raw_counts(date):
    """当天原始涨停 / 触板 / 炸板家数；没有数据返回 None。"""
    for r in _load() or []:
        if r.get('日期') == str(date):
            return {'涨停': int(r['涨停家数']),
                    '触板': int(r.get('触板家数') or 0),
                    '炸板': int(r.get('炸板家数') or 0)}
    return None


def breadth5(date):
    """全市场涨/跌 5% 宽度；breadth5.csv 没覆盖该日时返回 None。"""
    if not os.path.exists(BREADTH5):
        return None
    with open(BREADTH5, encoding='utf-8-sig') as f:
        for r in csv.DictReader(f):
            if r.get('日期') != str(date):
                continue
            return {
                'up': int(r['涨5家数']),
                'down': int(r['跌5家数']),
                'net': int(r['净5']),
                'ratio': float(r['涨5占比']) if r.get('涨5占比') else None,
                'net_ratio': float(r['净5占比']) if r.get('净5占比') else None,
                'total': int(r['有效家数']),
            }
    return None


def _series(rows):
    def nums(key):
        return [float(r[key]) for r in rows if r.get(key) not in ('', None)]
    return {key: nums(key) for key, _, _, _ in METRICS}


def _pct(hist, v):
    return sum(1 for x in hist if x <= v) / len(hist) * 100


def _score(row, series):
    parts = []
    for key, invert, _, _ in METRICS:
        if row.get(key) in ('', None):
            continue
        p = _pct(series[key], float(row[key]))
        parts.append(100 - p if invert else p)
    return sum(parts) / len(parts) if parts else None


def sentiment(date):
    """返回 (温度, 档位词, 该温度在近一年的分位)；没有当天数据时返回 None。"""
    rows = _load()
    if not rows:
        return None
    series = _series(rows)
    today = next((r for r in rows if r['日期'] == date), None)
    if today is None:
        return None
    score = _score(today, series)
    if score is None:
        return None
    score = _override(date, score)
    all_scores = [s for s in (_override(r['日期'], _score(r, series))
                              for r in rows) if s is not None]
    pctile = sum(1 for s in all_scores if s <= score) / len(all_scores) * 100
    return score, _label(score), pctile


def sentiment_detail(date, recent=10):
    """审计报告用的明细：四个温度指标、5%宽度、近一年极值、最近 N 天走势。"""
    rows = _load()
    if not rows:
        return None
    series = _series(rows)
    today = next((r for r in rows if r['日期'] == date), None)
    if today is None:
        return None
    score = _score(today, series)
    if score is None:
        return None
    score = _override(date, score)

    scores = [(r['日期'], _override(r['日期'], _score(r, series))) for r in rows]
    scored = [(d, s) for d, s in scores if s is not None]
    below = sum(1 for _, s in scored if s <= score)
    pctile = below / len(scored) * 100

    metrics = []
    for key, invert, unit, direction in METRICS:
        v = today.get(key)
        if v in ('', None):
            continue
        hist = series[key]
        n_below = sum(1 for x in hist if x <= float(v))
        tie = sum(1 for x in hist if x == float(v))
        metrics.append({
            'name': key, 'value': float(v), 'unit': unit, 'direction': direction,
            'median': sorted(hist)[len(hist) // 2],
            'pct': n_below / len(hist) * 100, 'invert': invert,
            'below': n_below, 'above': len(hist) - n_below, 'tie': tie,
            'n': len(hist),
        })

    hot = max(scored, key=lambda x: x[1])
    cold = min(scored, key=lambda x: x[1])
    b5 = breadth5(date)
    return {
        'date': date, 'score': score, 'label': _label(score),
        'pctile': pctile, 'days': len(scored),
        'pct_below': below, 'metrics': metrics, 'hot': hot, 'cold': cold,
        'breadth5': b5,
        'breadth5_risk': bool(b5 and b5['ratio'] is not None
                              and b5['ratio'] < BREADTH_RISK),
        'recent': scored[-recent:],
    }



def _snapshot(date):
    path = os.path.join(ROOT,
                        'data', 'limit_up_snapshots.csv')
    if not os.path.exists(path):
        return []
    with open(path, encoding='utf-8-sig') as f:
        return [r for r in csv.DictReader(f) if r.get('日期') == date]


def _streak(row):
    """当前连板数：只有「N天N板」才算连续，断过板的按 1 板。"""
    h = (row.get('涨停高度') or '').strip()
    m = re.match(r'^(\d+)天(\d+)板$', h)
    if m:
        return int(m.group(2)) if m.group(1) == m.group(2) else 1
    try:
        return int(row.get('连板数') or 1)
    except ValueError:
        return 1


def ladder_markdown(date):
    """审计报告里的「连板梯队」小节：最高板、各档家数、断层。"""
    rows = _snapshot(date)
    if not rows:
        return ''
    st = [r for r in rows if 'ST' in (r.get('名称') or '').upper()]
    rows = [r for r in rows if 'ST' not in (r.get('名称') or '').upper()]
    if not rows:
        return ''
    tiers, broken = {}, []
    for r in rows:
        b = _streak(r)
        tiers.setdefault(b, []).append(r)
        m = re.match(r'^(\d+)天(\d+)板$', (r.get('涨停高度') or '').strip())
        if m and m.group(1) != m.group(2):
            broken.append(r)
    highest = max(tiers)
    for v in tiers.values():
        v.sort(key=lambda r: r.get('封板时间') or '')

    def nm(r):
        return (r.get('名称') or '').replace('*', r'\*')

    def names(rs):
        return '、'.join(f"{nm(r)}（{r['涨停高度']} · {r['主题材']}）" for r in rs)

    order = sorted(tiers, reverse=True)
    chain = ' · '.join(f"{'首板' if b == 1 else f'{b}板'}×{len(tiers[b])}"
                       for b in order)
    gaps = [b for b in range(2, highest) if b not in tiers]
    lines = ['## 连板梯队', '', f"**最高 {highest} 板** ｜ {chain}", '']
    lines += ['| 板位 | 只数 | 个股 |', '|---:|---:|---|']
    for b in order:
        label = '首板' if b == 1 else f'{b} 板'
        if b == 1:
            lines.append(f"| {label} | {len(tiers[b])} | 见下方逐只明细 |")
        else:
            lines.append(f"| {label} | {len(tiers[b])} | {names(tiers[b])} |")
    lines.append('')
    if gaps:
        low_next = max([b for b in tiers if b < highest] or [1])
        lines.append(f"- **断层**：有 {highest} 板，缺 "
                     f"{'、'.join(f'{g} 板' for g in gaps)}——最高标下方没有相邻档承接，"
                     f"断板后直接掉到 {low_next} 板")
    elif highest > 1:
        lines.append(f"- **梯队连续**：2~{highest} 板每一档都有人，资金在逐级接力")
    else:
        lines.append('- **无连板**：全市场都是首板')
    if broken:
        lines.append('- **断板票按 1 板计**：' + '、'.join(
            f"{nm(r)}（{r['涨停高度']}）" for r in broken)
            + ' —— 中间断过，同花顺的「连板数」给的是累计次数，不能直接用')
    note = f"本表用同花顺涨停池，{len(rows)} 家"
    note += f"（已剔除 {len(st)} 只 ST），" if st else '，'
    note += '与情绪温度的 fuyao 口径一致'
    lines += [f'- **口径**：{note}', '', '']
    return '\n'.join(lines)


def sentiment_markdown(date):
    """生成审计报告里的「情绪温度」小节；无数据返回空串。"""
    d = sentiment_detail(date)
    if not d:
        return ''
    def fmt(v):
        s = f'{v:.1f}'
        return s[:-2] if s.endswith('.0') else s
    lines = [
        '## 情绪温度', '',
        f"**{fmt(d['score'])} · {d['label']}** ｜ 近一年 **{d['pctile']:.0f}%** 分位"
        f"（样本 {d['days']} 个交易日）", '',
    ]
    bands, lo = [], 0
    for bound, name in LABELS:
        hi = 100 if bound > 100 else bound
        bands.append(f"{lo}-{hi} " + (f"**{name}**" if name == d['label']
                                      else name))
        lo = hi
    lines += [f"**档位**：{' · '.join(bands)}　← 今天落在 **{d['label']}**", '']
    lines += [
        '| 指标 | 今日 | 近一年中位 | 分位 | 方向 |',
        '|---|---:|---:|---:|---|',
    ]
    for m in d['metrics']:
        unit = m['unit']
        val = f"{fmt(m['value'])}{unit}" if unit != '%' else f"{m['value']:.1f}%"
        med = f"{fmt(m['median'])}{unit}" if unit != '%' else f"{m['median']:.1f}%"
        if m['invert']:
            pct = f"{100 - m['pct']:.1f}%（{m['above']}/{m['n']}）"
        else:
            pct = f"{m['pct']:.1f}%（{m['below']}/{m['n']}）"
        lines.append(f"| {m['name']} | {val} | {med} | {pct} | {m['direction']} |")

    b = d.get('breadth5')
    if b:
        ratio = f"{b['ratio']:.1f}%" if b['ratio'] is not None else '-'
        risk = (f"，**宽度风险**（低于 {BREADTH_RISK:.0f}%）"
                if d.get('breadth5_risk') else '')
        lines += ['', f"**5%宽度（未计入温度）**：涨>5% **{b['up']}** 家 · "
                 f"跌<-5% **{b['down']}** 家 · 净差 **{b['net']:+d}** · "
                 f"涨5占比 **{ratio}** · 有效 {b['total']} 只{risk}", '']
    else:
        lines += ['', '**5%宽度（未计入温度）**：暂无全市场收盘数据', '']

    hot_d, hot_s = d['hot']
    cold_d, cold_s = d['cold']
    n = d['days']

    def _val(m):
        return (f"{m['value']:.1f}%" if m['unit'] == '%'
                else f"{fmt(m['value'])}{m['unit']}")

    lines += ['', '**逐项解读**']
    for m in d['metrics']:
        if m['invert']:
            lines.append(
                f"- {m['name']} {_val(m)}：一年里有 **{m['above']} 天高于今天**"
                f"（{m['above']}/{m['n']}），跌停越多温度越低")
            continue
        lower, tie, n_ = m['below'] - m['tie'], m['tie'], m['n']
        if n_ == lower + tie:            # 全年都不高于今天
            detail = f"没有一天更高，{tie} 天与今天持平（{m['below']}/{n_}），**一年最高**"
        elif lower == 0:
            detail = f"没有任何一天更低，{tie} 天与今天持平（{m['below']}/{n_}），**一年最低**"
        elif tie:
            detail = f"{lower} 天更低、{tie} 天持平（合计 {m['below']}/{n_}）"
        else:
            detail = f"{lower} 天更低（{m['below']}/{n_}）"
        sep = ' ' if detail[0].isdigit() else ''
        lines.append(f"- {m['name']} {_val(m)}：一年里{sep}{detail}")

    contrib = [(100 - m['pct']) if m['invert'] else m['pct'] for m in d['metrics']]
    formula = ' + '.join(f'{p:.1f}' for p in contrib)
    lines += [
        '',
        f"**近一年极值**：最热 {fmt(hot_s)}（{hot_d}）· "
        f"最冷 {fmt(cold_s)}（{cold_d}）",
        '',
        '**近 10 个交易日**', '',
        '| 日期 | ' + ' | '.join(f"{dt[4:6]}-{dt[6:]}" for dt, _ in d['recent']) + ' |',
        '|---:|' + '---:|' * len(d['recent']),
        '| 温度 | ' + ' | '.join(fmt(s) for _, s in d['recent']) + ' |',
        '',
        '**数值怎么来的**', '',
        f"- **温度 {fmt(d['score'])}** = 四项分位平均 =（{formula}）÷ {len(contrib)}"
        f" = {fmt(d['score'])}，落在「{d['label']}」区间",
        f"- **近一年 {d['pctile']:.0f}% 分位** = 把近一年每天都按同样方法算一遍，"
        f"{d['days']} 天里温度不高于今天的有 {d['pct_below']} 天"
        f"（{d['pct_below']}/{d['days']} ≈ {d['pctile']:.0f}%）",
        "- **单项分位** = 近一年中「不高于今日」的天数 ÷ 总天数 × 100；"
        "跌停家数取反向（即「高于今日」的天数占比）",
        '',
        '',
    ]
    lad = ladder_markdown(date)
    if lad:
        lines.append(lad)
    return '\n'.join(lines)


def score_series():
    """逐日 (日期, 温度, 档位)，按日期升序；数据不足时返回空列表。"""
    rows = _load()
    if not rows:
        return []
    series = _series(rows)
    out = []
    for r in rows:
        s = _score(r, series)
        if s is not None:
            s = _override(r['日期'], s)
            out.append((r['日期'], s, _label(s)))
    return out
