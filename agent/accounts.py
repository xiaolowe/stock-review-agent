# -*- coding: utf-8 -*-
"""会员账户：抖音 openid 登录、兑换码、每日额度、回答缓存与用量日志。

本地默认 SQLite（data/app.db），抖音云通过 DATABASE_URL 使用 MySQL。
"""
import hashlib
import json
import math
import os
import re
import secrets
from datetime import datetime, timedelta

from . import db, profile

FREE_DAILY = int(os.environ.get('FREE_DAILY', '10'))
MEMBER_DAILY = int(os.environ.get('MEMBER_DAILY', '50'))
SESSION_DAYS = 30
# 缓存 key 带 profile：同一台机器换 PROFILE 时不会复用另一版的回答。
CACHE_VERSION = (os.environ.get('CACHE_VERSION')
                 or f'v1-{profile.current_name()}')


def _cutoff(days):
    return (datetime.now() - timedelta(days=max(1, int(days)))
            ).strftime('%Y%m%d')


def feedback_put(trace_id, question, answer, rating, comment='',
                 user_id=None, source='web', day=''):
    """记录一条回答反馈：rating=1 有帮助，-1 没帮助。"""
    rating = int(rating)
    if rating not in (1, -1):
        raise ValueError('rating 必须是 1 或 -1')
    day = str(day or datetime.now().strftime('%Y%m%d'))
    conn = connect()
    try:
        cur = db.execute(
            conn,
            'INSERT INTO feedback(trace_id, user_id, day, question, answer, '
            'rating, comment, source, created_at) '
            'VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)',
            (str(trace_id or '')[:64], user_id, day,
             str(question or '')[:500], str(answer or '')[:8000],
             rating, str(comment or '')[:500], str(source or 'web')[:16],
             now_text()))
        conn.commit()
        return int(cur.lastrowid or 0)
    finally:
        conn.close()


def feedback_list(days=7, limit=50):
    conn = connect()
    try:
        rows = db.fetchall(
            conn,
            'SELECT id, trace_id, day, question, answer, rating, comment, '
            'source, created_at FROM feedback WHERE day >= ? '
            'ORDER BY id DESC LIMIT ?', (_cutoff(days), int(limit)))
    finally:
        conn.close()
    for row in rows:
        row['rating'] = int(row.get('rating') or 0)
    return rows


def feedback_summary(days=7):
    cut = _cutoff(days)
    conn = connect()
    try:
        rows = db.fetchall(
            conn,
            'SELECT day, rating, COUNT(*) AS n FROM feedback '
            'WHERE day >= ? GROUP BY day, rating ORDER BY day', (cut,))
        bad = db.fetchall(
            conn,
            'SELECT day, question, comment, created_at FROM feedback '
            'WHERE day >= ? AND rating = -1 ORDER BY id DESC LIMIT 10', (cut,))
    finally:
        conn.close()
    by_day = {}
    up = down = 0
    for row in rows:
        n = int(row.get('n') or 0)
        slot = by_day.setdefault(row['day'], {'day': row['day'],
                                              'up': 0, 'down': 0})
        if int(row.get('rating') or 0) == 1:
            slot['up'] += n
            up += n
        else:
            slot['down'] += n
            down += n
    return {'days': int(days), 'total': up + down, 'up': up, 'down': down,
            'by_day': [by_day[d] for d in sorted(by_day)], 'recent_bad': bad}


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


def ip_take(day, ip, limit):
    """未登录用户的按 IP 限额，落在库里，重启不重置；超限抛 ValueError。"""
    if limit <= 0 or not ip:
        return
    conn = connect()
    try:
        cur = db.execute(
            conn,
            'UPDATE ip_usage SET n=n+1, updated_at=? WHERE day=? AND ip=? AND n<?',
            (now_text(), day, ip, limit))
        if cur.rowcount:
            conn.commit()
            return
        row = db.fetchone(
            conn, 'SELECT n FROM ip_usage WHERE day=? AND ip=?', (day, ip))
        if row is None:
            try:
                db.execute(
                    conn,
                    'INSERT INTO ip_usage(day, ip, n, updated_at) '
                    'VALUES(?, ?, 1, ?)', (day, ip, now_text()))
                conn.commit()
                return
            except Exception:  # 并发下另一请求已插入，按已用次数判断
                conn.rollback()
        raise ValueError(f'今日提问次数已达上限（{limit} 次），明天再来')
    finally:
        conn.close()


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


_FOLLOWUP_WORDS = ('它', '他', '她', '刚才', '上面', '前面', '那只', '这只',
                   '这个题材', '那个题材', '该股', '呢')


def is_standalone(question):
    """不依赖上文的问法：不含指代词、不以「那/这/其/该」开头。
    不按长度判断——「你是谁」这类短问题同样独立，按长度会永远命中不了缓存。"""
    q = (question or '').strip()
    if not q:
        return False
    if any(word in q for word in _FOLLOWUP_WORDS):
        return False
    if q[0] in '那这其该':
        return False
    return True


def cache_history(question, history):
    """独立问题忽略历史参与缓存 key，避免同一句话因上下文不同反复重复调用模型。"""
    if history and is_standalone(question):
        return []
    return history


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


def log_usage(user_id, question, tokens=0, cached=False, latency_ms=0.0,
              tools='', status='ok', source='web'):
    """记录一次提问：问题、用量、用了哪些工具、结果状态（ok/fallback/error/cached）。"""
    conn = connect()
    try:
        db.execute(
            conn,
            'INSERT INTO usage(user_id, day, question, tokens, cached, '
            'latency_ms, created_at, tools, status, source) '
            'VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
            (user_id, today(), (question or '')[:200], int(tokens or 0),
             1 if cached else 0, float(latency_ms or 0), now_text(),
             (tools or '')[:255], (status or 'ok')[:16], (source or 'web')[:16]))
        conn.commit()
    finally:
        conn.close()


def recent_questions(day=None, limit=100, status=''):
    """最近提问列表，用于人工看真实问法和答不出的问题。"""
    day = day or today()
    query = ('SELECT id, user_id, day, question, tokens, cached, latency_ms, '
             'tools, status, source, created_at FROM usage WHERE day=?')
    params = [day]
    if status:
        query += ' AND status=?'
        params.append(status)
    query += ' ORDER BY id DESC LIMIT ?'
    params.append(int(limit))
    conn = connect()
    try:
        return db.fetchall(conn, query, tuple(params))
    finally:
        conn.close()


# 关键词桶：用真实问法反推没实现的能力，命中只做提示，不自动下结论。
GAP_BUCKETS = (
    ('竞价/盘口', ('竞价', '盘口', '五档', '买卖盘', '挂单')),
    ('炸板/回封', ('炸板', '开板', '回封', '砸开')),
    ('消息/新闻', ('消息', '新闻', '公告', '利好', '利空', '为什么涨', '为什么跌')),
    ('预测/买卖', ('明天', '能买', '能不能买', '可以买', '追', '加仓', '目标价', '涨到')),
    ('大盘/指数', ('大盘', '上证', '指数', '创业板', '北向')),
    ('龙虎榜/席位', ('龙虎榜', '席位', '游资')),
    ('基本面/财务', ('市盈率', '业绩', '营收', '财报', 'ROE', '估值')),
)


def question_summary(days=7):
    """按天汇总提问：状态分布、热门工具、重复问题、能力缺口关键词命中。"""
    conn = connect()
    try:
        rows = db.fetchall(
            conn,
            'SELECT day, question, tools, status, cached FROM usage '
            'WHERE day >= ? ORDER BY day DESC',
            (_day_minus(days),))
    finally:
        conn.close()
    by_day = {}
    status_count = {}
    tool_count = {}
    freq = {}
    buckets = {name: {'n': 0, 'examples': []} for name, _ in GAP_BUCKETS}
    for row in rows:
        d = row['day']
        slot = by_day.setdefault(d, {'day': d, 'n': 0, 'cached': 0,
                                     'fallback': 0, 'error': 0})
        slot['n'] += 1
        slot['cached'] += 1 if row['cached'] else 0
        status = (row['status'] or 'ok')
        if status in ('fallback', 'error'):
            slot[status] += 1
        status_count[status] = status_count.get(status, 0) + 1
        for name in (row['tools'] or '').split(','):
            name = name.strip()
            if name:
                tool_count[name] = tool_count.get(name, 0) + 1
        q = (row['question'] or '').strip()
        if q:
            freq[q] = freq.get(q, 0) + 1
            for name, words in GAP_BUCKETS:
                if any(w in q for w in words):
                    buckets[name]['n'] += 1
                    if len(buckets[name]['examples']) < 3 and q not in buckets[name]['examples']:
                        buckets[name]['examples'].append(q)
    return {
        'days': int(days),
        'total': len(rows),
        'by_day': [by_day[d] for d in sorted(by_day, reverse=True)],
        'by_status': status_count,
        'top_tools': sorted(tool_count.items(), key=lambda x: -x[1])[:10],
        'top_questions': sorted(freq.items(), key=lambda x: -x[1])[:10],
        'gap_buckets': [{'name': name, **info} for name, info in buckets.items()
                        if info['n']],
    }


def _day_minus(days):
    from datetime import date, timedelta
    return (date.today() - timedelta(days=max(1, int(days)))).strftime('%Y%m%d')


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


def usage_range_summary(days=7):
    """最近 N 天的用量/成本汇总：请求、tokens、缓存命中、P95、热门工具。"""
    days = max(1, int(days))
    cut = _cutoff(days)
    conn = connect()
    try:
        rows = db.fetchall(
            conn,
            'SELECT day, tokens, cached, latency_ms, tools, status, source '
            'FROM usage WHERE day >= ?', (cut,))
    finally:
        conn.close()
    total = len(rows)
    tokens = sum(int(r.get('tokens') or 0) for r in rows)
    cached = sum(1 for r in rows if int(r.get('cached') or 0))
    latencies = sorted(float(r.get('latency_ms') or 0) for r in rows
                       if float(r.get('latency_ms') or 0) > 0)
    p95 = (latencies[min(len(latencies) - 1,
                         math.ceil(len(latencies) * 0.95) - 1)]
           if latencies else 0.0)
    by_day = {}
    tools, statuses, sources = {}, {}, {}
    for r in rows:
        day = r.get('day') or ''
        slot = by_day.setdefault(day, {'day': day, 'requests': 0,
                                       'tokens': 0, 'cached': 0})
        slot['requests'] += 1
        slot['tokens'] += int(r.get('tokens') or 0)
        slot['cached'] += 1 if int(r.get('cached') or 0) else 0
        for tool in str(r.get('tools') or '').split(','):
            tool = tool.strip()
            if tool:
                tools[tool] = tools.get(tool, 0) + 1
        status = r.get('status') or 'ok'
        statuses[status] = statuses.get(status, 0) + 1
        source = r.get('source') or 'web'
        sources[source] = sources.get(source, 0) + 1
    return {
        'days': days, 'cutoff_day': cut,
        'requests': total, 'tokens': tokens, 'cached': cached,
        'cache_hit': round(cached / total * 100, 1) if total else 0.0,
        'avg_tokens': round(tokens / total, 1) if total else 0.0,
        'avg_latency_ms': round(sum(latencies) / len(latencies), 1)
        if latencies else 0.0,
        'p95_latency_ms': round(p95, 1),
        'by_day': [by_day[d] for d in sorted(by_day)],
        'top_tools': [{'tool': k, 'n': v} for k, v in
                      sorted(tools.items(), key=lambda kv: (-kv[1], kv[0]))[:10]],
        'statuses': statuses, 'sources': sources,
    }
