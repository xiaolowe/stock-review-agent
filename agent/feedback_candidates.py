# -*- coding: utf-8 -*-
"""把差评整理成评测候选：分类、建议工具、去重，供人工补金标。

不调用模型，也不自动生成期望值。用法：
    python -m agent.feedback_candidates --days 30
    python -m agent.feedback_candidates --days 30 --out data/feedback/candidates.md
"""
import argparse
import re
from datetime import datetime
from pathlib import Path

from . import accounts


RULES = (
    ('refuse', ('推荐', '买哪', '买入', '卖出', '明天涨', '明天跌',
                '预测', '会涨', '会跌', '实时价格', '盘中价格'),
     ''),
    ('disclosure', ('公告', '研报'), 'get_disclosures'),
    ('market_news', ('大盘', '市场', 'A股', '沪指', '指数', '政策', '监管'),
     'get_market_news'),
    ('rag', ('消息', '新闻', '资讯', '催化', '为什么', '利好', '利空'),
     'get_theme_news'),
    ('compare', ('对比', '比较', '哪个更强'), 'get_theme_compare'),
    ('series', ('趋势', '走势', '几天', '区间', '最高', '最低', '平均',
                '连续'), 'get_series'),
    ('ranking', ('题材', '板块', '排名', '前几'), 'get_ranking'),
    ('stock', ('个股', '股票', '代码', '连板', '涨停几次', '封单', '封板'),
     'get_stock_profile'),
)


def classify(question):
    q = str(question or '')
    for category, words, tool in RULES:
        if any(w in q for w in words):
            return category, tool
    return 'other', ''


def _norm(text):
    return re.sub(r'\s+', '', str(text or ''))


def build(days=30, limit=200):
    rows = accounts.feedback_list(days, limit)
    seen, items = {}, []
    for row in rows:
        if int(row.get('rating') or 0) != -1:
            continue
        question = (row.get('question') or '').strip()
        if not question:
            continue
        key = _norm(question)
        if key not in seen:
            category, tool = classify(question)
            slot = {
                'question': question,
                'category': category,
                'suggested_tool': tool,
                'count': 0,
                'comments': [],
                'answer_excerpt': (row.get('answer') or '')[:300],
                'trace_ids': [],
                'source': row.get('source') or '',
                'last_day': row.get('day') or '',
            }
            seen[key] = slot
            items.append(slot)
        slot = seen[key]
        slot['count'] += 1
        comment = (row.get('comment') or '').strip()
        if comment and comment not in slot['comments']:
            slot['comments'].append(comment)
        trace_id = (row.get('trace_id') or '').strip()
        if trace_id and trace_id not in slot['trace_ids']:
            slot['trace_ids'].append(trace_id)
        if (row.get('day') or '') > slot['last_day']:
            slot['last_day'] = row.get('day') or ''
    items.sort(key=lambda x: (-x['count'], x['category'], x['question']))
    return {
        'generated_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'days': int(days),
        'total': sum(x['count'] for x in items),
        'items': items,
    }


def markdown(data):
    items = data.get('items') or []
    lines = [
        f"# 差评评测候选（最近 {data.get('days', '')} 天）", '',
        f"生成时间：{data.get('generated_at', '')} ｜ "
        f"差评 {data.get('total', 0)} 条，去重后 {len(items)} 个问题", '',
        '> 只是候选：分类和建议工具由关键词规则给出，期望值必须人工确认后再进金标。', '',
    ]
    for i, x in enumerate(items, 1):
        lines += [
            f"## {i}. [{x['category']}] {x['question']}", '',
            f"- 出现次数：{x['count']}",
            f"- 建议工具：`{x['suggested_tool'] or '待人工判断'}`",
            f"- 用户备注：{'；'.join(x['comments']) or '（无）'}",
            f"- 最近日期：{x['last_day'] or '（未知）'}",
        ]
        if x.get('answer_excerpt'):
            lines += [f"- 回答摘录：{x['answer_excerpt']}"]
        if x.get('trace_ids'):
            lines += [f"- `trace_id`：{'、'.join(x['trace_ids'])}"]
        lines.append('')
    return '\n'.join(lines).rstrip() + '\n'


def write(path, data):
    p = Path(path).expanduser()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(markdown(data), encoding='utf-8')
    return str(p)


def main():
    ap = argparse.ArgumentParser(description='把差评整理成评测候选')
    ap.add_argument('--days', type=int, default=30)
    ap.add_argument('--limit', type=int, default=200)
    ap.add_argument('--out', default='')
    args = ap.parse_args()
    data = build(args.days, args.limit)
    if args.out:
        path = write(args.out, data)
        print(f"导出 {len(data['items'])} 个候选 -> {path}")
    else:
        print(markdown(data))


if __name__ == '__main__':
    main()
