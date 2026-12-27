# -*- coding: utf-8 -*-
"""每日复盘报告：收盘后生成一份结构化总结，缓存后首页直接展示。

用法：
    .venv/bin/python -m agent.daily_report [--day 20261225] [--force]
"""
import argparse
import json
import time
from datetime import datetime

from . import accounts, db, tools
from .agent import api_key, run

TEMPLATE = (
    '请生成 {date} 的复盘总结，按下面的结构输出，全部使用 Markdown：\n'
    '1. 一句话结论：情绪档位 + 涨停家数\n'
    '2. 今日最强题材前 3：涨停家数、最高板\n'
    '3. 连板高度与最高板个股\n'
    '4. 昨日涨停股今日表现：查报告日的前一交易日（get_premium 的 date 传前一交易日，'
    '不要传报告日）；数字直接用返回值，不要自行换算或补充家数\n'
    '5. 题材资讯：对今日最强题材调用 get_theme_news 看近 3 日资讯，列 2–3 条的标题、'
    '媒体和原文链接；没有就写「未检索到资讯缓存」。资讯只是线索，不要写成涨跌原因。\n'
    '6. 市场资讯：调用 get_market_news 列 3–5 条 A股/大盘消息的标题、媒体和链接；'
    '没有就写「未检索到市场资讯」。预测性标题只作媒体观点。\n'
    '7. 明日观察点：只列数据事实（例如情绪所处位置、晋级率高低），'
    '不要给买卖建议、不要预测涨跌\n'
    '数字必须来自工具，写清楚是哪一天的数据。')


def question_for(day):
    human = f'{day[:4]}-{day[4:6]}-{day[6:]}' if day else '今天'
    return TEMPLATE.format(date=human)


def _now():
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def _save(day, answer, usage, steps):
    conn = db.connect()
    try:
        db.execute(
            conn,
            'REPLACE INTO reports(day, answer, `usage`, steps, created_at) '
            'VALUES(?, ?, ?, ?, ?)',
            (day, answer, json.dumps(usage or {}, ensure_ascii=False),
             json.dumps(steps or [], ensure_ascii=False), _now()))
        conn.commit()
    finally:
        conn.close()


def _load(day):
    conn = db.connect()
    try:
        row = db.fetchone(conn, 'SELECT * FROM reports WHERE day=?', (day,))
    finally:
        conn.close()
    if not row:
        return None
    return {'day': row['day'], 'answer': row['answer'],
            'usage': json.loads(row.get('usage') or '{}'),
            'steps': json.loads(row.get('steps') or '[]')}


def _title(answer):
    for line in (answer or '').splitlines():
        text = line.strip().lstrip('#').strip()
        if text:
            return text[:40]
    return ''


def list_recent(limit=30):
    conn = db.connect()
    try:
        rows = db.fetchall(
            conn,
            'SELECT day, answer, created_at FROM reports '
            'ORDER BY day DESC LIMIT ?', (int(limit),))
    finally:
        conn.close()
    return [{'day': r['day'], 'title': _title(r['answer']),
             'created_at': r['created_at']} for r in rows]


def get(day=''):
    """读已生成的报告；没有返回 None。"""
    day = day or tools.latest_day()
    row = _load(day)
    if row:
        return row
    cached = accounts.cache_get(question_for(day), day)
    if not cached:
        return None
    _save(day, cached['answer'], cached.get('usage') or {},
          cached.get('steps') or [])
    return {'day': day, 'answer': cached['answer'],
            'usage': cached.get('usage') or {},
            'steps': cached.get('steps') or []}


def generate(day='', force=False, max_steps=6):
    """生成（或读缓存）当日复盘报告。"""
    api_key()
    day = day or tools.latest_day()
    question = question_for(day)
    if not force:
        cached = accounts.cache_get(question, day)
        if cached:
            return {'day': day, 'answer': cached['answer'], 'cached': True,
                    'usage': cached.get('usage') or {},
                    'steps': cached.get('steps') or []}
    started = time.perf_counter()
    out = run(question, max_steps=max_steps)
    elapsed = (time.perf_counter() - started) * 1000
    steps = [{k: t.get(k) for k in ('step', 'tool', 'ok', 'latency_ms', 'error')}
             for t in out.get('trace') or []]
    usage = out.get('usage') or {}
    accounts.cache_put(question, day, out.get('answer') or '', steps, usage)
    _save(day, out.get('answer') or '', usage, steps)
    accounts.log_usage(None, question, usage.get('total_tokens', 0), False,
                       elapsed, source='report', status='report')
    return {'day': day, 'answer': out.get('answer') or '', 'cached': False,
            'usage': usage, 'steps': steps, 'trace_id': out.get('trace_id')}


def backfill(count=5, force=False):
    """回填最近 count 个交易日的报告；已有的跳过。"""
    days = tools.available_days()[-max(1, int(count)):]
    result = []
    for day in days:
        if not force and _load(day):
            result.append({'day': day, 'status': 'cached'})
            continue
        try:
            out = generate(day, force=force)
            result.append({'day': day, 'status': 'created',
                           'tokens': out['usage'].get('total_tokens', 0)})
        except Exception as exc:  # noqa: BLE001
            result.append({'day': day, 'status': f'error: {exc}'})
    return result


def main():
    ap = argparse.ArgumentParser(prog='review-agent-report')
    ap.add_argument('--day', default='')
    ap.add_argument('--backfill', type=int, default=0,
                    help='回填最近 N 个交易日')
    ap.add_argument('--force', action='store_true')
    args = ap.parse_args()
    if args.backfill:
        for item in backfill(args.backfill, force=args.force):
            print(item)
        return 0
    try:
        out = generate(args.day, force=args.force)
    except RuntimeError as exc:
        print(f'跳过：{exc}')
        return 2
    print(f"day={out['day']} cached={out['cached']} "
          f"chars={len(out['answer'])} tokens={out['usage'].get('total_tokens', 0)}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
