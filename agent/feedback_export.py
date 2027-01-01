# -*- coding: utf-8 -*-
"""把差评导出成评测候选，供人工复盘和补 gold 集。

用法：
    python -m agent.feedback_export --days 30
    python -m agent.feedback_export --days 30 --out data/feedback/negative.md
"""
import argparse
from datetime import datetime
from pathlib import Path

from . import accounts


def build(days=30, limit=200):
    """只取 rating=-1 的反馈，压缩 answer 避免文件过大。"""
    items = []
    for row in accounts.feedback_list(days, limit):
        if int(row.get('rating') or 0) != -1:
            continue
        items.append({
            'day': row.get('day') or '',
            'question': row.get('question') or '',
            'comment': row.get('comment') or '',
            'answer': (row.get('answer') or '')[:400],
            'trace_id': row.get('trace_id') or '',
            'source': row.get('source') or '',
            'created_at': row.get('created_at') or '',
        })
    return {
        'generated_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'days': int(days),
        'items': items,
    }


def markdown(data):
    items = data.get('items') or []
    lines = [
        f"# 差评候选（最近 {data.get('days', '')} 天）", '',
        f"生成时间：{data.get('generated_at', '')} ｜ 共 {len(items)} 条", '',
        '> 只用于人工复盘和补评测集；不要直接把回答当标准答案。', '',
    ]
    for i, x in enumerate(items, 1):
        lines += [
            f"## {i}. {x['day']} · {x['source'] or 'web'}", '',
            f"**问题**：{x['question']}", '',
            f"**用户备注**：{x['comment'] or '（无）'}", '',
            f"**回答摘录**：{x['answer'] or '（空）'}", '',
        ]
        if x.get('trace_id'):
            lines += [f"`trace_id`：{x['trace_id']}", '']
    return '\n'.join(lines).rstrip() + '\n'


def write(path, data):
    p = Path(path).expanduser()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(markdown(data), encoding='utf-8')
    return str(p)


def main():
    ap = argparse.ArgumentParser(description='导出差评为评测候选')
    ap.add_argument('--days', type=int, default=30)
    ap.add_argument('--limit', type=int, default=200)
    ap.add_argument('--out', default='')
    args = ap.parse_args()
    data = build(args.days, args.limit)
    if args.out:
        path = write(args.out, data)
        print(f"导出 {len(data['items'])} 条 -> {path}")
    else:
        print(markdown(data))


if __name__ == '__main__':
    main()
