# -*- coding: utf-8 -*-
"""会员账户：抖音 openid 登录、兑换码、每日额度、回答缓存与用量日志。

本地默认 SQLite（data/app.db），抖音云通过 DATABASE_URL 使用 MySQL。
"""
import hashlib
import json
import os
import re
import secrets
from datetime import datetime, timedelta

from . import db

FREE_DAILY = int(os.environ.get('FREE_DAILY', '10'))
MEMBER_DAILY = int(os.environ.get('MEMBER_DAILY', '50'))
SESSION_DAYS = 30
CACHE_VERSION = os.environ.get('CACHE_VERSION', 'v1')


def now_text():
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def today():
    return datetime.now().strftime('%Y%m%d')


def connect():
    return db.connect()


def login(openid):
    """登录/注册并签发 30 天会话 token。"""
    conn = connect()
    try:
        row = db.fetchone(conn, 'SELECT * FROM users WHERE openid=?',
                          (openid,))
        if row:
            uid = row['id']
            db.execute(conn, 'UPDATE users SET last_login=? WHERE id=?',
                       (now_text(), uid))
        else:
            cur = db.execute(
                conn, 'INSERT INTO users(openid, created_at, last_login) '
                      'VALUES(?, ?, ?)', (openid, now_text(), now_text()))
            uid = cur.lastrowid
        token = secrets.token_hex(24)
        expires = (datetime.now() + timedelta(days=SESSION_DAYS)).strftime(
            '%Y-%m-%d %H:%M:%S')
        db.execute(conn,
                   'INSERT INTO sessions(token, user_id, expires_at) '
                   'VALUES(?, ?, ?)', (token, uid, expires))
        conn.commit()
    finally:
        conn.close()
    return token, user_by_id(uid)


def user_by_id(uid):
    conn = connect()
    try:
        return db.fetchone(conn, 'SELECT * FROM users WHERE id=?', (uid,))
    finally:
        conn.close()


def user_by_token(token):
    token = (token or '').strip()
    if not token:
        return None
    conn = connect()
    try:
        return db.fetchone(
            conn,
            'SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id '
            'WHERE s.token=? AND s.expires_at>?', (token, now_text()))
    finally:
        conn.close()


def is_member(user):
    if not user:
        return False
    until = (user.get('membership_until') or '').strip()
    return bool(until) and until > now_text()


def daily_limit(user):
    return MEMBER_DAILY if is_member(user) else FREE_DAILY


def used_today(uid):
    conn = connect()
    try:
        row = db.fetchone(
            conn,
            'SELECT COUNT(*) AS n FROM usage WHERE user_id=? AND day=? '
            'AND cached=0', (uid, today()))
        return int(row['n'] or 0)
    finally:
        conn.close()


def quota(user):
    if not user:
        return None
    limit = daily_limit(user)
    used = used_today(user['id'])
    return {'limit': limit, 'used': used,
            'remaining': max(0, limit - used),
            'member': is_member(user)}


def redeem(code, user):
    """兑换码激活/续期；一码一用，返回 (membership_until, error)。"""
    code = (code or '').strip().upper()
    if not code:
        return None, '兑换码不能为空'
    conn = connect()
    try:
        row = db.fetchone(conn, 'SELECT * FROM codes WHERE code=?', (code,))
        if not row:
            return None, '兑换码不存在'
        if row['used_by']:
            return None, '兑换码已被使用'
        base = user.get('membership_until') or ''
        start = datetime.now() if base <= now_text() else datetime.strptime(
            base, '%Y-%m-%d %H:%M:%S')
        until = (start + timedelta(days=int(row['days']))).strftime(
            '%Y-%m-%d %H:%M:%S')
        db.execute(conn,
                   'UPDATE codes SET used_by=?, used_at=? WHERE code=?',
                   (user['id'], now_text(), code))
        db.execute(conn, 'UPDATE users SET membership_until=? WHERE id=?',
                   (until, user['id']))
        conn.commit()
    finally:
        conn.close()
    return until, None


def create_codes(count, days, note=''):
    conn = connect()
    out = []
    try:
        for _ in range(int(count)):
            code = 'ZH' + secrets.token_hex(4).upper()
            db.execute(
                conn,
                'INSERT INTO codes(code, days, note, created_at) '
                'VALUES(?, ?, ?, ?)', (code, int(days), note, now_text()))
            out.append(code)
        conn.commit()
    finally:
        conn.close()
    return out


def list_codes(limit=100):
    conn = connect()
    try:
        return db.fetchall(
            conn,
            'SELECT * FROM codes ORDER BY created_at DESC LIMIT ?',
            (int(limit),))
    finally:
        conn.close()


def _normalize(question):
    return re.sub(r'\s+', '', (question or '').lower())


def _history_sig(history):
    return '|'.join(f"{t.get('role')}:{_normalize(t.get('content'))[:300]}"
                    for t in (history or []))


def cache_key(question, day, history=None):
    raw = f'{CACHE_VERSION}|{day}|{_normalize(question)}|{_history_sig(history)}'
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def cache_get(question, day, history=None):
    key = cache_key(question, day, history)
    conn = connect()
    try:
        row = db.fetchone(conn, 'SELECT * FROM cache WHERE `key`=?', (key,))
        if not row:
            return None
        return {'answer': row['answer'],
                'steps': json.loads(row['steps'] or '[]'),
                'usage': json.loads(row['usage'] or '{}'),
                'day': row['day']}
    finally:
        conn.close()


def cache_put(question, day, answer, steps, usage, history=None):
    key = cache_key(question, day, history)
    conn = connect()
    try:
        db.execute(
            conn,
            'REPLACE INTO cache(`key`, day, answer, steps, `usage`, '
            'created_at) VALUES(?, ?, ?, ?, ?, ?)',
            (key, day, answer, json.dumps(steps, ensure_ascii=False),
             json.dumps(usage, ensure_ascii=False), now_text()))
        conn.commit()
    finally:
        conn.close()


def log_usage(user_id, question, tokens=0, cached=False, latency_ms=0.0):
    conn = connect()
    try:
        db.execute(
            conn,
            'INSERT INTO usage(user_id, day, question, tokens, cached, '
            'latency_ms, created_at) VALUES(?, ?, ?, ?, ?, ?, ?)',
            (user_id, today(), (question or '')[:200], int(tokens or 0),
             1 if cached else 0, float(latency_ms or 0), now_text()))
        conn.commit()
    finally:
        conn.close()


def usage_summary(day=None):
    day = day or today()
    conn = connect()
    try:
        return db.fetchall(
            conn,
            'SELECT user_id, COUNT(*) AS n, SUM(tokens) AS tokens, '
            'SUM(cached) AS cached FROM usage WHERE day=? GROUP BY user_id',
            (day,))
    finally:
        conn.close()
