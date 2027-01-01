# -*- coding: utf-8 -*-
"""题材强度：当天涨停家数前 10 题材的 7 维评分（0–100）。

维度与权重：
  涨停家数 25（相对当日最高）、题材内最高板 10（5 板封顶）、
  2 板及以上家数 15（4 家封顶）、10 日成员涨>5%/跌<-5% 宽度 15、
  近 5 个交易日进入前 10 的天数 15、当日涨停股资金净流入 10、
  封板质量 10（1 - 炸板占比）。
≥70 强，50–69 中，<50 弱。

用法:
    python3 analysis/theme_strength.py --date 20261230
"""
import argparse
import collections
import csv
import os
import sys
from decimal import Decimal, ROUND_HALF_UP

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _d in ('core', 'fetch', 'analysis', 'render'):
    _p = os.path.join(ROOT, _d)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import theme_breadth  # noqa: E402

SNAP = os.path.join(ROOT, 'data', 'limit_up_snapshots.csv')
BREAK = os.path.join(ROOT, 'data', 'limit_break_snapshots.csv')
MF = os.path.join(ROOT, 'data', 'money_flow')
TOP_N = 10
PERSIST_DAYS = 5
WEIGHTS = {
    'count': 25,        # 涨停家数
    'height': 10,       # 题材内最高板
    'ladder': 15,       # 2 板及以上家数
    'breadth': 15,      # 近 10 日成员涨>5%/跌<-5% 宽度
    'persistence': 15,  # 近 5 个交易日进入前 10 的天数
    'money': 10,        # 当日涨停股资金净流入
    'seal': 10,         # 封板质量（1 - 炸板占比）
}


def _rows(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


def _clean(name):
    return bool(name) and 'ST' not in name.upper() and '退' not in name


def _rint(x):
    """四舍五入到整数（和 Python 的银行家舍入区分开）。"""
    return int(Decimal(str(x)).quantize(Decimal('1'), rounding=ROUND_HALF_UP))


def _boards(hd):
    hd = (hd or '').strip()
    if '板' in hd:
        digits = hd.replace('天', ' ').replace('板', ' ').split()
        try:
            return int(digits[-1])
        except (ValueError, IndexError):
            return 1
    return 1


def _day_stats(rows, day):
    """当日题材 -> 涨停家数/最高板/2板+家数。"""
    out = {}
    for r in rows:
        if r.get('日期') != day or not _clean(r.get('名称') or ''):
            continue
        th = (r.get('主题材') or '').strip()
        if th in ('', '其他', '未归类'):
            continue
        b = _boards(r.get('涨停高度'))
        slot = out.setdefault(th, {'count': 0, 'max_board': 0, 'ladder2': 0})
        slot['count'] += 1
        slot['max_board'] = max(slot['max_board'], b)
        if b >= 2:
            slot['ladder2'] += 1
    return out


def _ranked(stats):
    return sorted(stats, key=lambda th: (-stats[th]['count'],
                                         -stats[th]['max_board'], th))


def _money_by_theme(rows, day):
    """{题材: 净流入(元)}，只汇总当日涨停股；无资金流数据返回 None。"""
    path = os.path.join(MF, f'{day}.csv')
    flows = {}
    for r in _rows(path):
        try:
            flows[r['代码']] = float(r.get('净流入') or 0)
        except (KeyError, TypeError, ValueError):
            continue
    if not flows:
        return None
    out, seen = collections.defaultdict(float), set()
    for r in rows:
        if r.get('日期') != day or not _clean(r.get('名称') or ''):
            continue
        th = (r.get('主题材') or '').strip()
        if th in ('', '其他', '未归类'):
            continue
        code = r['代码']
        if code in flows:
            out[th] += flows[code]
            seen.add(th)
    return {th: out[th] for th in seen}


_CACHE = {}


def build(day='', top_n=TOP_N):
    rows = _rows(SNAP)
    dates = sorted({r['日期'] for r in rows if r.get('日期')})
    if not dates:
        return None
    day = day or dates[-1]
    if day not in dates:
        return None
    top_n = max(1, min(int(top_n or TOP_N), 20))
    if day in _CACHE:
        full = _CACHE[day]
        return {'date': full['date'], 'weights': full['weights'],
                'themes': full['themes'][:top_n]}
    stats = _day_stats(rows, day)
    if not stats:
        return None
    # 始终按涨停家数前 10 评分后再截取，避免 top_n 改变归一化基准
    picked = _ranked(stats)[:TOP_N]

    bmap = {}
    try:
        bdata = theme_breadth.build(day)
        for x in (bdata or {}).get('themes') or []:
            bmap[x['theme']] = x
    except Exception as e:  # noqa: BLE001 - 宽度缺失只影响该项得分
        sys.stderr.write(f'[strength] 跳过题材宽度：{e}\n')

    mmap = _money_by_theme(rows, day)

    breaks_by = collections.Counter()
    for r in _rows(BREAK):
        if r.get('日期') != day or not _clean(r.get('名称') or ''):
            continue
        th = (r.get('主题材') or '').strip()
        if th:
            breaks_by[th] += 1

    days = [d for d in dates if d <= day][-PERSIST_DAYS:]
    top_sets = {d: set(_ranked(_day_stats(rows, d))[:TOP_N]) for d in days}

    w = WEIGHTS
    max_count = max(stats[t]['count'] for t in picked) or 1
    max_net = max((v for v in (mmap or {}).values() if v > 0), default=0) or 0
    themes = []
    for i, th in enumerate(picked):
        s = stats[th]
        br = bmap.get(th)
        covered = (br.get('covered') or br.get('n') or 0) if br else 0
        if br and covered:
            ratio = (br['up'] - br['down']) / covered
            bscore = w['breadth'] * (max(-1.0, min(1.0, ratio)) + 1) / 2
        else:
            bscore = 0.0
        persist_days = sum(1 for d in days if th in top_sets[d])
        net = (mmap or {}).get(th)
        mscore = (w['money'] * min(1.0, net / max_net)
                  if net is not None and net > 0 and max_net else 0.0)
        brk = breaks_by.get(th, 0)
        touched = s['count'] + brk
        seal_score = w['seal'] * (s['count'] / touched) if touched else 0.0
        parts = {
            'count': round(w['count'] * s['count'] / max_count, 1),
            'height': round(w['height'] * min(s['max_board'], 5) / 5, 1),
            'ladder': round(w['ladder'] * min(s['ladder2'], 4) / 4, 1),
            'breadth': round(bscore, 1),
            'persistence': round(
                w['persistence'] * persist_days / len(days), 1) if days else 0.0,
            'money': round(mscore, 1),
            'seal': round(seal_score, 1),
        }
        score = round(sum(parts.values()), 1)
        score_int = _rint(score)
        missing = []
        if not br:
            missing.append('breadth')
        if mmap is None or net is None:
            missing.append('money')
        themes.append({
            'theme': th, 'rank': i + 1, 'count_rank': i + 1,
            'score': score, 'score_int': score_int,
            'level': '强' if score_int >= 70 else ('中' if score_int >= 50 else '弱'),
            'count': s['count'], 'max_board': s['max_board'],
            'ladder2': s['ladder2'],
            'breadth': ({'up5': br['up'], 'down5': br['down'],
                         'covered': covered} if br else None),
            'persist_days': persist_days, 'persist_window': len(days),
            'net': net, 'breaks': brk,
            'parts': parts, 'missing': missing,
        })
    themes.sort(key=lambda x: (-x['score'], x['count_rank']))
    for i, x in enumerate(themes):
        x['rank'] = i + 1
    result = {'date': day, 'weights': dict(w), 'themes': themes}
    _CACHE[day] = result
    return {'date': day, 'weights': dict(w), 'themes': themes[:top_n]}


def markdown(day=''):
    d = build(day)
    if not d:
        return ''
    lines = [
        '## 题材强度', '',
        f"对象：当日涨停家数前 {len(d['themes'])} 题材，按强度得分从高到低排序。"
        '满分 100 = 涨停家数 25 + 最高板 10 + 2板+梯队 15 + 10日宽度 15 + '
        '近5日进前10 15 + 资金净流入 10 + 封板质量 10；≥70 强，50–69 中，<50 弱。',
        '',
        '| 排名 | 题材 | 得分 | 档位 | 涨停家数 | 最高板 | 2板+ | '
        '10日涨>5% | 10日跌<-5% | 近5日进前10 | 净流入(亿) | 炸板 |',
        '|---:|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|',
    ]
    for x in d['themes']:
        br = x.get('breadth') or {}
        up = br.get('up5', '-') if br else '-'
        down = br.get('down5', '-') if br else '-'
        net = x.get('net')
        net_s = f'{net / 1e8:+.1f}' if isinstance(net, (int, float)) else '-'
        lines.append(
            f"| {x['rank']} | {x['theme']} | **{x['score_int']}** | {x['level']} | "
            f"{x['count']} | {x['max_board']} | {x['ladder2']} | {up} | {down} | "
            f"{x['persist_days']}/{x['persist_window']} | {net_s} | {x['breaks']} |")
    top = d['themes'][0]
    lines += ['', f"**强度第一**：{top['theme']}（{top['score_int']} 分 · {top['level']}）",
              '', '**得分构成（前五）**', '',
              '| 题材 | 家数/25 | 高度/10 | 梯队/15 | 宽度/15 | 持续/15 | '
              '资金/10 | 封板/10 |',
              '|---|---:|---:|---:|---:|---:|---:|---:|']
    for x in d['themes'][:5]:
        p = x['parts']
        lines.append(
            f"| {x['theme']} | {_rint(p['count'])} | {_rint(p['height'])} | "
            f"{_rint(p['ladder'])} | {_rint(p['breadth'])} | "
            f"{_rint(p['persistence'])} | {_rint(p['money'])} | "
            f"{_rint(p['seal'])} |")
    lines += ['',
              '> 仅对当日涨停家数前 10 题材打分；10日宽度＝近 10 日成员中涨>5% / '
              '跌<-5% 家数；近5日进前10＝含当日在内最近 5 个交易日进入家数前 10 的天数；'
              '净流入为当日涨停股资金流合计；封板质量＝涨停家数/(涨停家数+炸板家数)。'
              '缺数据的维度计 0 分。分数和分项均四舍五入取整，分项相加可能与总分差 1。', '']
    return '\n'.join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--date', default='')
    args = ap.parse_args()
    text = markdown(args.date)
    if not text:
        print('没有可评分的题材', file=sys.stderr)
        return 1
    print(text)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
