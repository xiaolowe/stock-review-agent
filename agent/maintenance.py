# -*- coding: utf-8 -*-
"""保留期清理：usage / cache / ip_usage / conversations / messages / traces。

用法：
    python -m agent.maintenance --days 90           # 真删（trace 默认 30 天）
    python -m agent.maintenance --days 90 --dry-run # 只统计
"""
import argparse
import os
from datetime import date, timedelta
from pathlib import Path

from . import db


def _cutoff(days):
    return (date.today() - timedelta(days=max(1, int(days)))).strftime('%Y%m%d')


def _prune_traces(days, dry_run=False, root=None):
    """按 spans-YYYYMMDD.jsonl 的文件日期清理 trace；返回文件数与字节数。"""
    path = Path(root or os.environ.get('TRACE_DIR', 'data/traces')).expanduser()
    if not path.is_dir():
        return {'files': 0, 'bytes': 0}
    cut = _cutoff(days)
    files = size = 0
    for p in path.glob('spans-*.jsonl'):
        day = p.stem.replace('spans-', '', 1)
        if len(day) != 8 or not day.isdigit() or day >= cut:
            continue
        try:
            n = p.stat().st_size
        except OSError:
            continue
        files += 1
        size += n
        if not dry_run:
            try:
                p.unlink()
            except OSError:
                pass
    return {'files': files, 'bytes': size}


def prune(days=90, ip_days=7, dry_run=False, trace_days=30, trace_dir=None):
    """按天清理历史数据；conversations 按最后更新时间清理，并清掉孤儿消息。"""
    cut = _cutoff(days)
    ip_cut = _cutoff(ip_days)
    conn = db.connect()
    plan = [
        ('usage', 'usage WHERE day < ?', (cut,)),
        ('cache', 'cache WHERE day < ?', (cut,)),
        ('ip_usage', 'ip_usage WHERE day < ?', (ip_cut,)),
        ('conversations', 'conversations WHERE updated_at < ?',
         (f'{cut[:4]}-{cut[4:6]}-{cut[6:]} 00:00:00',)),
        ('messages', 'messages WHERE conversation_id NOT IN '
                     '(SELECT id FROM conversations)', ()),
    ]
    result = {}
    try:
        for name, clause, params in plan:
            if dry_run:
                row = db.fetchone(conn, f'SELECT COUNT(*) AS n FROM {clause}', params)
                result[name] = int(row['n'] if row else 0)
            else:
                cur = db.execute(conn, f'DELETE FROM {clause}', params)
                result[name] = cur.rowcount
        if not dry_run:
            conn.commit()
    finally:
        conn.close()
    result['cutoff_day'] = cut
    result['cutoff_ip_day'] = ip_cut
    result['traces'] = _prune_traces(trace_days, dry_run, trace_dir)
    result['dry_run'] = bool(dry_run)
    return result


def main():
    ap = argparse.ArgumentParser(description='清理历史数据')
    ap.add_argument('--days', type=int, default=90, help='业务数据保留天数')
    ap.add_argument('--ip-days', type=int, default=7, help='IP 计数的保留天数')
    ap.add_argument('--trace-days', type=int, default=30,
                    help='trace JSONL 文件的保留天数')
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()
    out = prune(args.days, args.ip_days, args.dry_run, args.trace_days)
    print(out)


if __name__ == '__main__':
    main()
