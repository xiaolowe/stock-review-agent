# -*- coding: utf-8 -*-
"""把 CSV 数据文件存进 MySQL，容器启动时落地到本地目录。

抖音云不允许外部存储，所以数据文件随镜像/数据库走：
    python -m agent.datastore upload      # 本地上传 data/ 下需要的文件
    python -m agent.datastore materialize # 落盘（启动时自动执行）
    python -m agent.datastore list
"""
import argparse
import os
import sys
from datetime import datetime
from pathlib import Path

from . import db

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = Path(os.environ.get('DATA_DIR', str(ROOT / 'data')))

PATTERNS = [
    'limit_up_snapshots.csv',
    'limit_break_snapshots.csv',
    'sentiment.csv',
    'breadth5.csv',
    'money_flow/*.csv',
    'intraday/web/pool_close_*.csv',
    'theme/*.json',
]


def _now():
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def candidates(root=None):
    root = Path(root or DATA_DIR)
    files = []
    for pattern in PATTERNS:
        files.extend(sorted(root.glob(pattern)))
    return [p for p in files if p.is_file()]


def upload(root=None):
    root = Path(root or DATA_DIR)
    conn = db.connect()
    count = total = 0
    try:
        for path in candidates(root):
            rel = path.relative_to(root).as_posix()
            content = path.read_bytes()
            db.execute(
                conn,
                'REPLACE INTO data_files(path, content, updated_at) '
                'VALUES(?, ?, ?)', (rel, content, _now()))
            count += 1
            total += len(content)
        conn.commit()
    finally:
        conn.close()
    return {'files': count, 'bytes': total}


def materialize(target=None):
    target = Path(target or DATA_DIR)
    conn = db.connect()
    try:
        rows = db.fetchall(conn, 'SELECT path, content FROM data_files')
    finally:
        conn.close()
    count = total = 0
    for row in rows:
        path = target / row['path']
        path.parent.mkdir(parents=True, exist_ok=True)
        content = row['content']
        if isinstance(content, str):
            content = content.encode('utf-8')
        path.write_bytes(content)
        count += 1
        total += len(content)
    return {'files': count, 'bytes': total, 'target': str(target)}


def materialize_if_configured():
    if (os.environ.get('DATA_FROM_MYSQL') or '0') == '1':
        return materialize()
    return None


def list_files():
    conn = db.connect()
    try:
        return db.fetchall(
            conn,
            'SELECT path, length(content) AS size, updated_at '
            'FROM data_files ORDER BY path')
    finally:
        conn.close()


def main():
    ap = argparse.ArgumentParser(prog='review-agent-datastore')
    ap.add_argument('action', choices=['upload', 'materialize', 'list'])
    ap.add_argument('--root', default='')
    ap.add_argument('--target', default='')
    args = ap.parse_args()
    if args.action == 'upload':
        print(upload(args.root or None))
    elif args.action == 'materialize':
        print(materialize(args.target or None))
    else:
        for row in list_files():
            print(f"{row['path']}\t{row['size']}\t{row['updated_at']}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
