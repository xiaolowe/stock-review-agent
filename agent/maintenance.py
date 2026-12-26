# -*- coding: utf-8 -*-
"""保留期清理：usage / cache / ip_usage / conversations / messages。

用法：
    python -m agent.maintenance --days 90           # 真删
    python -m agent.maintenance --days 90 --dry-run # 只统计
"""
import argparse
from datetime import date, timedelta

from . import db


def _cutoff(days):
    return (date.today() - timedelta(days=max(1, int(days)))).strftime('%Y%m%d')


def prune(days=90, ip_days=7, dry_run=False):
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
    result['dry_run'] = bool(dry_run)
    return result


def main():
    ap = argparse.ArgumentParser(description='清理历史数据')
    ap.add_argument('--days', type=int, default=90, help='业务数据保留天数')
    ap.add_argument('--ip-days', type=int, default=7, help='IP 计数的保留天数')
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()
    out = prune(args.days, args.ip_days, args.dry_run)
    print(out)


if __name__ == '__main__':
    main()
