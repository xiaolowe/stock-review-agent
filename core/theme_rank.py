# -*- coding: utf-8 -*-
import os as _os, sys as _sys
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
for _d in ('core', 'fetch', 'analysis', 'render'):
    _p = _os.path.join(ROOT, _d)
    if _p not in _sys.path:
        _sys.path.insert(0, _p)
"""今日涨停题材统计：按同花顺「涨停原因」的标签顺序归类，保证每只股票都有归属。

归类规则：
    1. 按标签顺序逐个匹配关键词表（第一个标签优先，匹配不上再看第二个）；
    2. 名字梗/资本运作类标签（东方系、三季报、控制权变更…）跳过；
    3. 所有标签都匹配不上时，用第一个有效标签新建一个题材组——这条会写进
       theme_dict.json，下次自动生效，所以关键词表会随交易日自动扩充；
    4. 因此每一只涨停股都必然归入某个题材，不会被静默丢弃。

人工维护：theme_dict.json 可以随时手工编辑，往已有题材的列表里加同义词。
"""
import json
import csv
import os
import re
import ssl
import urllib.request

import certifi

_CTX = ssl.create_default_context(cafile=certifi.where())
_UA = {
    'User-Agent': ('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) '
                   'AppleWebKit/537.36 (KHTML, like Gecko) '
                   'Chrome/120.0.0.0 Safari/537.36'),
    'Referer': 'https://data.10jqka.com.cn/',
}

HERE = ROOT
DICT_PATH = os.path.join(HERE, 'core', 'theme_dict.json')
SYN_PATH = os.path.join(HERE, 'core', 'theme_synonyms.json')
DATA_DIR = os.path.join(HERE, 'data')

SHARE_CACHE = {}
MF_CACHE = {}


def load_shares(day):
    """流通股本：取当日或之前最近的竞价快照（股本变化慢，近似即可）。"""
    if day in SHARE_CACHE:
        return SHARE_CACHE[day]
    out = {}
    d = os.path.join(DATA_DIR, 'auction_full')
    files = sorted(f for f in os.listdir(d)
                   if f.endswith('.csv') and f[:8] <= day) if os.path.isdir(d) else []
    if files:
        with open(os.path.join(d, files[-1]), encoding='utf-8-sig') as f:
            for r in csv.DictReader(f):
                try:
                    out[r['代码']] = float(r['流通股本(股)'] or 0)
                except ValueError:
                    continue
    SHARE_CACHE[day] = out
    return out


def load_money(day):
    """当日资金流：代码 -> {net: 净流入率%, r0: 超大单占比%}。"""
    if day in MF_CACHE:
        return MF_CACHE[day]
    out = {}
    path = os.path.join(DATA_DIR, 'money_flow', f'{day}.csv')
    if os.path.exists(path):
        with open(path, encoding='utf-8-sig') as f:
            for r in csv.DictReader(f):
                try:
                    out[r['代码']] = {'net': float(r['净流入率']),
                                      'r0': float(r['超大单占比'])}
                except (KeyError, TypeError, ValueError):
                    continue
    MF_CACHE[day] = out
    return out

# 词表放在私有数据文件 theme_keywords.json（不进公开仓库）；找不到时降级为空表。
KEYWORDS_FILE = 'theme_keywords.json'


def _keywords_path():
    candidates = [
        # 私有镜像构建时把词表放进 core/，跟 theme_rank.py 同目录
        os.path.join(os.path.dirname(os.path.abspath(__file__)), KEYWORDS_FILE),
        # 本机 agent/云端 agent 的数据目录指到取数项目 data/，词表在它的 core/
        os.path.join(os.path.dirname(os.path.realpath(DATA_DIR)), 'core', KEYWORDS_FILE),
        os.path.join(HERE, KEYWORDS_FILE),
        os.path.join(DATA_DIR, KEYWORDS_FILE),
        os.path.join(os.path.dirname(os.path.realpath(DATA_DIR)), KEYWORDS_FILE),
    ]
    for path in candidates:
        if os.path.exists(path):
            return path
    return ''


def _load_keywords():
    path = _keywords_path()
    if not path:
        _sys.stderr.write('[theme_rank] 缺少 theme_keywords.json，题材词表为空\n')
        return {}
    with open(path, encoding='utf-8') as f:
        return json.load(f) or {}


_KEYWORDS = _load_keywords()
THEMES = [(str(name), tuple(str(k) for k in (kws or [])))
          for name, kws in _KEYWORDS.get('themes') or []]
PINNED_LEARNED = {str(k): tuple(str(x) for x in (v or []))
                  for k, v in (_KEYWORDS.get('pinned_learned') or {}).items()}
NOISE_TAGS = tuple(str(x) for x in (_KEYWORDS.get('noise_tags') or []))
TAG_PINS = tuple((str(a), str(b)) for a, b in (_KEYWORDS.get('tag_pins') or []))


def _pool_page(date, page):
    url = ('https://data.10jqka.com.cn/dataapi/limit_up/limit_up_pool'
           f'?page={page}&limit=200&field=199112,10,9001,330323,330324,330325,9002,'
           '330329,133971,133970,1968584,3475914,9003,9004'
           '&filter=HS,GEM2STAR&order_field=330324&order_type=0'
           f'&date={date}')
    req = urllib.request.Request(url, headers=_UA)
    raw = urllib.request.urlopen(req, timeout=15, context=_CTX).read().decode()
    data = json.loads(raw)
    info = (data.get('data') or {}).get('info') or []
    pg = (data.get('data') or {}).get('page') or {}
    return info, pg.get('total') or len(info)


def fetch_pool(date):
    """涨停池；超过一页（200 条）时逐页取完。2026-11-27 有 413 家，只取首页会漏一半。"""
    info, total = _pool_page(date, 1)
    out = list(info)
    page = 2
    while len(out) < total and page <= 10:
        more, _ = _pool_page(date, page)
        if not more:
            break
        out.extend(more)
        page += 1
    return out, total


_ZERO_WIDTH = re.compile(r'[​‌‍﻿]')
_QUOTED = re.compile(r'“[^”]*”')


def clean_tag(tag):
    """去掉标签里的零宽字符，避免「MAS​​H」这类词匹配不上。"""
    return _ZERO_WIDTH.sub('', tag).strip()


def split_tags(reason):
    """按 + 切标签，但引号内的「“AI+零售”」算一个标签，不能拆。"""
    s = _QUOTED.sub(lambda m: m.group(0).replace('+', '\x00'), reason)
    return [clean_tag(t.replace('\x00', '+'))
            for t in s.split('+') if t.strip()]


def parse_time(ts):
    """同花顺给的是秒级时间戳，转成 HH:MM:SS。"""
    if not ts:
        return ''
    try:
        import datetime
        return datetime.datetime.fromtimestamp(int(ts)).strftime('%H:%M:%S')
    except Exception:
        return ''


def fmt_amount(v):
    """封单金额（元）：≥1 亿写成 X.X亿，否则 X万。视频和审计共用。"""
    if not v:
        return ''
    if v >= 1e8:
        s = f'{v / 1e8:.1f}'
        return (s[:-2] if s.endswith('.0') else s) + '亿'
    if v >= 1e4:
        return f'{v / 1e4:.0f}万'
    return f'{v:.0f}元'


def is_noise(tag):
    return any(n in tag for n in NOISE_TAGS)


# ---------------------------------------------------------------- 自动学习
# 词表没覆盖的标签会进这两个文件：theme_dict.json 存新题材，
# theme_synonyms.json 存「标签 → 已有题材」的映射。调用方负责保存。

def load_learned():
    try:
        with open(DICT_PATH, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {}


def save_learned(learned):
    with open(DICT_PATH, 'w', encoding='utf-8') as f:
        json.dump(learned, f, ensure_ascii=False, indent=2, sort_keys=True)


def load_synonyms():
    try:
        with open(SYN_PATH, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {}


def save_synonyms(syn):
    with open(SYN_PATH, 'w', encoding='utf-8') as f:
        json.dump(syn, f, ensure_ascii=False, indent=2, sort_keys=True)


def _lcs_len(a, b):
    """最长公共子串长度，用来判断新标签最像哪个已有题材。"""
    best = 0
    for i in range(len(a)):
        for j in range(i + best + 1, len(a) + 1):
            if a[i:j] in b:
                best = j - i
            else:
                break
    return best


def auto_map_tag(tag, themes):
    """把表外标签挂到最相似的已有题材组；相似度不足返回 None。

    打分依次看：公共子串长度 → 关键词是否是标签的开头/结尾。
    2 个字的公共子串太容易撞车（「AI床垫」会挂到「AI智能通信」、
    「集成灶」挂到「集成吊顶」），只有整个关键词落在标签首尾时才认。
    """
    best, best_score = None, (0, 0)
    for name, keys in themes:
        for k in keys:
            n = _lcs_len(tag, k)
            if n < 2:
                continue
            edge = 1 if (tag.startswith(k) or tag.endswith(k)) else 0
            if n == 2 and not edge:
                continue
            score = (n, edge)
            if score > best_score:
                best, best_score = name, score
    return best


def all_themes(learned):
    """内置题材在前，自动学到的在后。"""
    return list(THEMES) + [(name, tuple(kws)) for name, kws in learned.items()]



def pin_of(tag):
    for key, name in TAG_PINS:
        if key in tag:
            return name
    return None


def _kw_hit(tag, keys):
    """关键词是否命中标签；短词 'IP' 不能吃 'IPO'。"""
    for k in keys:
        if k not in tag:
            continue
        if k == 'IP' and 'IPO' in tag.upper():
            continue
        return True
    return False


def match_group(tags, themes):
    """按标签顺序匹配，返回 (题材名, 命中的标签)。

    先看题材关键词，匹配不上才考虑是不是噪音——像「算力PCB订单饱满」
    虽然含噪音词「订单」，但里面有算力、PCB，应当正常归类。
    """
    for tag in tags:
        p = pin_of(tag)
        if p:
            return p, tag
        for name, keys in themes:
            if _kw_hit(tag, keys):
                return name, tag
    return None, None


def all_groups(tags, themes):
    """命中该股票的全部题材组（按标签顺序去重），用来识别叠加票。"""
    out = []
    for tag in tags:
        p = pin_of(tag)
        if p:
            if p not in out:
                out.append(p)
            continue
        for name, keys in themes:
            if _kw_hit(tag, keys):
                if name not in out:
                    out.append(name)
                break
    return out


def first_valid_tag(tags):
    """第一个不是名字梗/资本运作的标签；全是噪音时返回 None。"""
    for tag in tags:
        if not is_noise(tag):
            return tag
    return None


def classify_stocks(stocks, learned, synonyms):
    """给每只票打上 group / matched_tag / groups_all。

    词表 = 内置表 + learned（自动学到的新题材）；synonyms 负责把表外标签
    挂到已有题材。两个 dict 由调用方持有、由调用方落盘，所以 reclassify.py
    可以从空表重建，保证同一份快照重算两次结果完全一致。
    返回 (counts, new_themes, new_syn, pending)。
    """
    themes = all_themes(learned)
    counts, new_themes, new_syn, pending = {}, [], {}, {}

    # 预扫：每个首标签当天被几只股票用到。表外标签只有 ≥3 只共用才建新题材，
    # 孤立杂标签归「其他」，避免词表越学越碎。
    for s in stocks:
        s['first_tag'] = first_valid_tag(s['reason'])
    first_freq = {}
    for s in stocks:
        t = s['first_tag']
        if t:
            first_freq[t] = first_freq.get(t, 0) + 1

    for s in stocks:
        group, matched = match_group(s['reason'], themes)
        if group is None:
            tag = s['first_tag']
            if tag is None:
                group, matched = '其他', ''
            else:
                mapped = synonyms.get(tag) or auto_map_tag(tag, themes)
                if mapped:
                    if synonyms.get(tag) != mapped:
                        synonyms[tag] = mapped
                        new_syn[tag] = mapped
                    group, matched = mapped, tag
                elif first_freq.get(tag, 0) >= 3:
                    group = tag.strip('“”"')
                    matched = tag
                    if group not in learned:
                        learned[group] = [tag]
                        themes.append((group, (tag,)))
                        new_themes.append(group)
                else:
                    group, matched = '其他', tag
                    pending[tag] = pending.get(tag, 0) + 1
        s['group'] = group
        s['matched_tag'] = matched
        s['groups_all'] = all_groups(s['reason'], themes)
        if group not in s['groups_all']:
            s['groups_all'].insert(0, group)
        counts.setdefault(group, []).append(s)
    return counts, new_themes, new_syn, pending


def analyze(date):
    info, total = fetch_pool(date)
    stocks = [{
        'code': x['code'],
        'name': x['name'],
        'reason': split_tags(x.get('reason_type') or ''),
        'high_days': x.get('high_days') or '',
        'first_time': parse_time(x.get('first_limit_up_time')),
        'limit_type': x.get('limit_up_type') or '',
        'turnover': float(x.get('turnover_rate') or 0),
        'latest': float(x.get('latest') or 0),
        'order_amount': float(x.get('order_amount') or 0),
    } for x in info]

    # 和情绪温度（fuyao 口径）对齐：ST 一律不进榜单。filter 里已经去掉 ST，
    # 这里再按名称兜一道，防止接口仍返回 ST 票导致家数对不上。
    kept = [s for s in stocks if 'ST' not in s['name'].upper()]
    total -= len(stocks) - len(kept)
    stocks = kept

    learned = load_learned()
    synonyms = load_synonyms()
    counts, new_themes, new_syn, pending = classify_stocks(stocks, learned, synonyms)
    if new_themes:
        save_learned(learned)
    if new_syn:
        save_synonyms(synonyms)

    # 「其他」是兜底桶，不参与题材排名，只在核对里体现
    other_count = len(counts.pop('其他', []))
    ranked = sorted(counts.items(), key=theme_sort_key)

    top = []
    for name, items in ranked[:10]:
        items = sorted(items, key=stock_sort_key)
        top.append({'theme': name, 'stocks': items, 'count': len(items)})

    return {'date': date, 'total_limit_up': total,
            'stock_count': len(stocks),
            'ranked': [{'theme': n, 'count': len(v)} for n, v in ranked],
            'top10': top,
            'top5': top[:5],
            'top3': top[:3],
            'stocks': stocks,
            'pending_tags': pending,
            'new_themes': new_themes,
            'new_synonyms': new_syn,
            'other_count': other_count,
            'unclassified': [s for s in stocks if not s['group']]}


def _streak(high_days):
    """'4天3板' -> 3；'首板' -> 1。"""
    if not high_days:
        return 0
    if '板' in high_days:
        digits = high_days.replace('天', ' ').replace('板', ' ').split()
        try:
            return int(digits[-1])
        except Exception:
            return 1
    return 1


def _hd_parts(high_days):
    """'5天4板' -> (5, 4)；'首板' -> (1, 1)。"""
    m = re.match(r'(\d+)天(\d+)板', high_days or '')
    if m:
        return int(m.group(1)), int(m.group(2))
    return 1, 1


def stock_sort_key(s):
    """题材内个股顺序：两板以上按天梯规则（板数降序→连续优先→天数少优先
    →同档封板时间早的在前），首板排在后面、按封板时间从早到晚。"""
    days, boards = _hd_parts(s['high_days'])
    first = s.get('first_time') or '99:99'
    if boards >= 2:
        return (0, -boards, 0 if days == boards else 1, days, first)
    return (1, 0, 0, 0, 0, first)


def theme_sort_key(kv):
    """题材排名：先比家数，并列时比该题材内最高连板数。"""
    name, items = kv
    top_streak = max((_streak(s['high_days']) for s in items), default=0)
    return (-len(items), -top_streak, name)


def classification_report(data):
    """归类情况报告：未归类、新学题材、自动归并、待补标签，逐条列出。"""
    lines = [f"【归类报告】{data['date']}"]
    lines.append(f"涨停 {data['stock_count']} 家，"
                 f"未归类 {len(data['unclassified'])} 家")

    if data['new_themes']:
        lines.append(f"本次新学题材 {len(data['new_themes'])} 个："
                     + '、'.join(data['new_themes']))
    if data.get('new_synonyms'):
        pairs = '、'.join(f'{k}→{v}' for k, v in data['new_synonyms'].items())
        lines.append(f"自动归并标签 {len(data['new_synonyms'])} 个：{pairs}")

    pending = data.get('pending_tags') or {}
    if pending:
        top = sorted(pending.items(), key=lambda x: -x[1])[:8]
        detail = '、'.join(f'{t}({n})' for t, n in top)
        lines.append(f"待补标签 {len(pending)} 个（词表没覆盖，已归「其他」）：{detail}")
    else:
        lines.append("待补标签：无（关键词表已覆盖全部首标签）")

    others = [s for s in data['stocks'] if s['group'] == '其他']
    if others:
        lines.append(f"归入「其他」{len(others)} 家（无明确产业题材，不参与排名）："
                     + '、'.join(s['name'] for s in others))

    fallback = [s for s in data['stocks']
                if s.get('matched_tag') and s['matched_tag'] != s['first_tag']]
    if fallback:
        lines.append(f"首标签未命中、由后续标签归类 {len(fallback)} 家：")
        for s in fallback:
            lines.append(f"  - {s['name']}：首标签「{s['first_tag']}」"
                         f" → 命中「{s['matched_tag']}」 → {s['group']}")
    else:
        lines.append("首标签未命中、由后续标签归类：无（全部按首标签归类）")

    if data['unclassified']:
        lines.append("未归类明细：")
        for s in data['unclassified']:
            lines.append(f"  - {s['name']}：{'+'.join(s['reason'])}")
    return '\n'.join(lines)


TITLE_LIMIT = 30


def fit_title(candidates, limit=TITLE_LIMIT):
    """抖音标题限 30 字符：按顺序挑第一个不超长的，都超就硬截断。"""
    for c in candidates:
        c = c.strip()
        if len(c) <= limit:
            return c
    last = candidates[-1].strip()
    return last if len(last) <= limit else last[:limit - 1] + '…'


def build_title(data):
    """标题放在 30 字符内：只带月日，不带年份。

    前五题材优先用简称全列；塞不下再退回前三（全称三名 → 简写三名 → 全称两名
    → 只留主线一）。fit_title 取第一个够短的。
    """
    d = str(data['date'])
    day = f"{int(d[4:6])}月{int(d[6:8])}日"
    tops = [t['theme'].replace(' / ', '/').replace(' ', '') for t in data['top3']]
    short = [t.split('/')[0] for t in tops]
    a, b, c = tops
    sa, sb, sc = short
    five = '·'.join(t['theme'].split('/')[0].replace(' ', '')
                    for t in data.get('top5') or data['top3'])
    return fit_title([
        f"{day}题材涨停榜：{five}",
        f"{day}题材榜：{five}",
        f"{day}A股题材个股涨停榜：{a}·{b}·{c}",
        f"{day}题材个股涨停榜：{a}·{b}·{c}",
        f"{day}题材个股涨停榜：{sa}·{sb}·{sc}",
        f"{day}题材个股涨停前三：{sa}·{sb}·{sc}",
        f"{day}题材个股涨停榜：{sa}·{sb}·{sc}",
        f"{day}题材个股涨停榜：{a}·{b}",
        f"{day}主线：{sa}·{sb}·{sc}",
        f"{day}A股题材个股涨停榜：{a}",
        f"{day}题材个股涨停榜：{a}",
    ])


def detail_rows(data):
    """按题材排名顺序逐只铺开，产出 (序号, 各列字典)。

    纯文本和 CSV 共用同一份顺序，避免两边排出来不一样。
    """
    buckets = {}
    for s in data['stocks']:
        buckets.setdefault(s['group'] or '未归类', []).append(s)

    groups = [r['theme'] for r in data['ranked'] if r['theme'] in buckets]
    groups += [g for g in ('其他', '未归类') if g in buckets]
    groups += [g for g in buckets if g not in groups]

    i = 0
    for g in groups:
        for s in sorted(buckets[g], key=stock_sort_key):
            i += 1
            yield i, s


def classification_markdown(data):
    """逐只明细的 Markdown 表格，一个题材一张表。

    封流比＝封单金额/(流通股本×收盘价)，封成比＝封单金额/收盘价÷成交量，
    强封沿用看板口径（封流比≥1.5%），资金流取当日 money_flow。
    """
    shares = load_shares(data['date'])
    mf = load_money(data['date'])
    rank = {r['theme']: i for i, r in enumerate(data['ranked'], 1)}
    out, state = [], {'group': None, 'rows': []}

    def seal_cells(s):
        amt = s.get('order_amount') or 0
        price = s.get('latest') or 0
        sh = shares.get(s['code']) or 0
        turnover = s.get('turnover') or 0
        mv = amt / (sh * price) * 100 if (amt and sh and price) else None
        vol = turnover / 100 * sh
        st = amt / price / vol * 100 if (amt and price and vol) else None
        f = mf.get(s['code']) or {}
        net, r0 = f.get('net'), f.get('r0')
        return [
            f"{mv:.2f}%" if mv is not None else '-',
            f"{st:.0f}%" if st is not None else '-',
            '强' if (mv or 0) >= 1.5 else '-',
            f"{net:+.1f}%" if net is not None else '-',
            f"{r0:+.1f}%" if r0 is not None else '-',
        ]

    def flush():
        if state['group'] is None:
            return
        num = rank.get(state['group'])
        title = f"{num}. {state['group']}" if num else state['group']
        out.append(f"### {title}（{len(state['rows'])} 家）")
        out.append('')
        out.append('| 序号 | 代码 | 名称 | 板数 | 时间 | 封单金额 | 封流比 '
                   '| 封成比 | 强封 | 净流入 | 超大单 | 命中标签 | 涨停原因 |')
        out.append('|---:|:---:|:---:|---:|---:|---:|---:|---:|:---:|---:|---:|:---:|---|')
        out.extend(state['rows'])
        out.append('')

    for i, s in detail_rows(data):
        g = s['group'] or '未归类'
        if g != state['group']:
            flush()
            state = {'group': g, 'rows': []}
        cells = seal_cells(s)
        state['rows'].append(
            f"| {i} | {s['code']} | {s['name']} | {s['high_days'] or '首板'} | "
            f"{s.get('first_time') or '-'} | "
            f"{fmt_amount(s.get('order_amount')) or '-'} | "
            + ' | '.join(cells) + ' | '
            f"{s.get('matched_tag') or '-'} | "
            f"{'+'.join(s['reason'])} |")
    flush()
    out.append('> 封流比＝封单金额/(流通股本×收盘价)；封成比＝封单金额/收盘价÷'
               '(换手率×流通股本)；强封＝封流比≥1.5%；净流入/超大单为当日'
               '资金流占比（东方财富口径）。')
    return '\n'.join(out).rstrip()


def ranking_markdown(data):
    """题材涨停排名的 Markdown 表格。"""
    base = max(1, data['stock_count'])
    lines = ['| 序号 | 题材 | 涨停家数 | 占比 |',
             '|---:|---|---:|---:|']
    for i, r in enumerate(data['ranked'], 1):
        lines.append(f"| {i} | {r['theme']} | {r['count']} | "
                     f"{r['count'] / base * 100:.0f}% |")
    return '\n'.join(lines)


def reconciliation(data):
    """核对：各题材家数 + 其他 + 未归类，是否等于当日涨停总数。"""
    ranked_sum = sum(r['count'] for r in data['ranked'])
    other = data.get('other_count', 0)
    unclassified = len(data['unclassified'])
    total = data['total_limit_up']
    got = ranked_sum + other + unclassified
    if got == total == data['stock_count']:
        verdict = f"与涨停总数 {total} 家一致 ✓"
    else:
        verdict = f"与涨停总数 {total} 家【不一致】✗"
    return '\n'.join([
        f"当日涨停：{total} 家（接口返回 {data['stock_count']} 条）",
        f"各题材家数合计：{ranked_sum} 家",
        f"无明确题材（其他）：{other} 家",
        f"未归类：{unclassified} 家",
        f"核对结果：{ranked_sum} + {other} + {unclassified} = {got}，{verdict}",
    ])


if __name__ == '__main__':
    import sys
    d = analyze(sys.argv[1] if len(sys.argv) > 1 else '20261113')
    print(classification_report(d))
    print('--- 排名 ---')
    for r in d['ranked'][:12]:
        print(f"  {r['count']:2d}  {r['theme']}")
