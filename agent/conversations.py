# -*- coding: utf-8 -*-
"""服务端会话：会话 ID + 消息列表，网页和小程序共用同一段对话。"""
import secrets
from datetime import datetime

from . import db


def _now():
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def create(user_id=None):
    cid = secrets.token_hex(16)
    ts = _now()
    conn = db.connect()
    try:
        db.execute(
            conn,
            'INSERT INTO conversations(id, user_id, title, day, created_at, '
            'updated_at) VALUES(?, ?, ?, ?, ?, ?)',
            (cid, user_id, '', '', ts, ts))
        conn.commit()
    finally:
        conn.close()
    return cid


def exists(cid):
    if not cid:
        return False
    conn = db.connect()
    try:
        return db.fetchone(
            conn, 'SELECT id FROM conversations WHERE id=?', (cid,)) is not None
    finally:
        conn.close()


def append(cid, role, content, user_id=None, day=''):
    text = (content or '').strip()
    if not text:
        return
    ts = _now()
    conn = db.connect()
    try:
        db.execute(
            conn,
            'INSERT INTO messages(conversation_id, role, content, created_at) '
            'VALUES(?, ?, ?, ?)', (cid, role, text, ts))
        row = db.fetchone(
            conn, 'SELECT title FROM conversations WHERE id=?', (cid,))
        if row is None:
            db.execute(
                conn,
                'INSERT INTO conversations(id, user_id, title, day, '
                'created_at, updated_at) VALUES(?, ?, ?, ?, ?, ?)',
                (cid, user_id, text[:40] if role == 'user' else '', day, ts, ts))
        else:
            db.execute(
                conn,
                'UPDATE conversations SET updated_at=?, user_id=COALESCE(?, user_id), '
                'title=CASE WHEN title=\'\' AND ?=\'user\' THEN ? ELSE title END, '
                'day=CASE WHEN ?<> \'\' THEN ? ELSE day END WHERE id=?',
                (ts, user_id, role, text[:40], day, day, cid))
        conn.commit()
    finally:
        conn.close()


def recent(cid, limit=8):
    """最近 N 轮（升序返回），用于拼多轮上下文。"""
    conn = db.connect()
    try:
        rows = db.fetchall(
            conn,
            'SELECT role, content FROM messages WHERE conversation_id=? '
            'ORDER BY id DESC LIMIT ?', (cid, int(limit)))
    finally:
        conn.close()
    return [{'role': r['role'], 'content': r['content']} for r in reversed(rows)]


def list_messages(cid, limit=100):
    conn = db.connect()
    try:
        rows = db.fetchall(
            conn,
            'SELECT id, role, content, created_at FROM messages '
            'WHERE conversation_id=? ORDER BY id ASC LIMIT ?', (cid, int(limit)))
    finally:
        conn.close()
    return rows


def list_for_user(user_id, limit=20):
    conn = db.connect()
    try:
        rows = db.fetchall(
            conn,
            'SELECT id, title, updated_at FROM conversations '
            'WHERE user_id=? ORDER BY updated_at DESC LIMIT ?',
            (user_id, int(limit)))
    finally:
        conn.close()
    return rows


def delete(cid):
    conn = db.connect()
    try:
        db.execute(conn, 'DELETE FROM messages WHERE conversation_id=?', (cid,))
        db.execute(conn, 'DELETE FROM conversations WHERE id=?', (cid,))
        conn.commit()
    finally:
        conn.close()
