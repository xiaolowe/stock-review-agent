# -*- coding: utf-8 -*-
"""存储层：本地默认 SQLite，抖音云用 MySQL（DATABASE_URL）。

DATABASE_URL 示例：
    mysql://user:pass@host:3306/review_agent
不设置时使用 data/app.db（APP_DB 可改）。
"""
import os
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = Path(os.environ.get('APP_DB', str(ROOT / 'data' / 'app.db')))
_READY = set()


def database_url():
    return (os.environ.get('DATABASE_URL') or '').strip()


def is_mysql():
    return database_url().startswith(('mysql://', 'mysql+pymysql://'))


def _mysql_connect():
    import pymysql
    from urllib.parse import urlparse
    url = database_url().replace('mysql+pymysql://', 'mysql://')
    u = urlparse(url)
    return pymysql.connect(
        host=u.hostname, port=u.port or 3306,
        user=u.username or '', password=u.password or '',
        database=(u.path or '').lstrip('/'), charset='utf8mb4',
        cursorclass=pymysql.cursors.DictCursor, autocommit=False)


def connect():
    if is_mysql():
        conn = _mysql_connect()
    else:
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
    key = database_url() or str(DB_PATH)
    if key not in _READY:
        init(conn)
        _READY.add(key)
    return conn


def sql(query):
    return query.replace('?', '%s') if is_mysql() else query


def execute(conn, query, params=()):
    cur = conn.cursor()
    cur.execute(sql(query), params)
    return cur


def fetchone(conn, query, params=()):
    row = execute(conn, query, params).fetchone()
    if row is None or isinstance(row, dict):
        return row
    return dict(row)


def fetchall(conn, query, params=()):
    rows = execute(conn, query, params).fetchall()
    return [r if isinstance(r, dict) else dict(r) for r in rows]


SQLITE_SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  openid TEXT UNIQUE NOT NULL,
  phone TEXT DEFAULT '',
  membership_until TEXT DEFAULT '',
  created_at TEXT NOT NULL,
  last_login TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions(
  token TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL,
  expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS codes(
  code TEXT PRIMARY KEY,
  days INTEGER NOT NULL,
  note TEXT DEFAULT '',
  used_by INTEGER,
  used_at TEXT,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS usage(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER,
  day TEXT NOT NULL,
  question TEXT,
  tokens INTEGER DEFAULT 0,
  cached INTEGER DEFAULT 0,
  latency_ms REAL DEFAULT 0,
  created_at TEXT NOT NULL,
  tools TEXT DEFAULT '',
  status TEXT DEFAULT 'ok',
  source TEXT DEFAULT 'web'
);
CREATE TABLE IF NOT EXISTS cache(
  key TEXT PRIMARY KEY,
  day TEXT NOT NULL,
  answer TEXT NOT NULL,
  steps TEXT DEFAULT '[]',
  usage TEXT DEFAULT '{}',
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS data_files(
  path TEXT PRIMARY KEY,
  content BLOB NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_usage_day_user ON usage(day, user_id);
CREATE TABLE IF NOT EXISTS ip_usage(
  day TEXT NOT NULL,
  ip TEXT NOT NULL,
  n INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL,
  PRIMARY KEY(day, ip)
);
CREATE TABLE IF NOT EXISTS conversations(
  id TEXT PRIMARY KEY,
  user_id INTEGER,
  title TEXT DEFAULT '',
  day TEXT DEFAULT '',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  conversation_id TEXT NOT NULL,
  role TEXT NOT NULL,
  content TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_conv ON messages(conversation_id, id);
CREATE INDEX IF NOT EXISTS idx_conversations_updated ON conversations(updated_at);
CREATE TABLE IF NOT EXISTS reports(
  day TEXT PRIMARY KEY,
  answer TEXT NOT NULL,
  usage TEXT DEFAULT '{}',
  steps TEXT DEFAULT '[]',
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS feedback(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  trace_id TEXT DEFAULT '',
  user_id INTEGER,
  day TEXT NOT NULL,
  question TEXT,
  answer TEXT,
  rating INTEGER NOT NULL,
  comment TEXT DEFAULT '',
  source TEXT DEFAULT 'web',
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_feedback_day ON feedback(day, rating);
"""

MYSQL_SCHEMA = [
    """CREATE TABLE IF NOT EXISTS users(
      id BIGINT PRIMARY KEY AUTO_INCREMENT,
      openid VARCHAR(128) UNIQUE NOT NULL,
      phone VARCHAR(32) DEFAULT '',
      membership_until VARCHAR(32) DEFAULT '',
      created_at VARCHAR(32) NOT NULL,
      last_login VARCHAR(32) NOT NULL
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    """CREATE TABLE IF NOT EXISTS sessions(
      token VARCHAR(64) PRIMARY KEY,
      user_id BIGINT NOT NULL,
      expires_at VARCHAR(32) NOT NULL,
      KEY idx_sessions_user(user_id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    """CREATE TABLE IF NOT EXISTS codes(
      code VARCHAR(32) PRIMARY KEY,
      days INT NOT NULL,
      note VARCHAR(128) DEFAULT '',
      used_by BIGINT,
      used_at VARCHAR(32),
      created_at VARCHAR(32) NOT NULL
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    """CREATE TABLE IF NOT EXISTS usage(
      id BIGINT PRIMARY KEY AUTO_INCREMENT,
      user_id BIGINT,
      day VARCHAR(16) NOT NULL,
      question VARCHAR(255),
      tokens INT DEFAULT 0,
      cached TINYINT DEFAULT 0,
      latency_ms DOUBLE DEFAULT 0,
      created_at VARCHAR(32) NOT NULL,
      tools VARCHAR(255) DEFAULT '',
      status VARCHAR(16) DEFAULT 'ok',
      source VARCHAR(16) DEFAULT 'web',
      KEY idx_usage_day_user(day, user_id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    """CREATE TABLE IF NOT EXISTS cache(
      `key` CHAR(64) PRIMARY KEY,
      day VARCHAR(16) NOT NULL,
      answer MEDIUMTEXT NOT NULL,
      steps MEDIUMTEXT,
      `usage` MEDIUMTEXT,
      created_at VARCHAR(32) NOT NULL
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    """CREATE TABLE IF NOT EXISTS data_files(
      path VARCHAR(255) PRIMARY KEY,
      content LONGBLOB NOT NULL,
      updated_at VARCHAR(32) NOT NULL
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    """CREATE TABLE IF NOT EXISTS ip_usage(
      day VARCHAR(16) NOT NULL,
      ip VARCHAR(64) NOT NULL,
      n INT NOT NULL DEFAULT 0,
      updated_at VARCHAR(32) NOT NULL,
      PRIMARY KEY(day, ip)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    """CREATE TABLE IF NOT EXISTS conversations(
      id VARCHAR(64) PRIMARY KEY,
      user_id BIGINT,
      title VARCHAR(255) DEFAULT '',
      day VARCHAR(16) DEFAULT '',
      created_at VARCHAR(32) NOT NULL,
      updated_at VARCHAR(32) NOT NULL,
      KEY idx_conversations_user(user_id),
      KEY idx_conversations_updated(updated_at)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    """CREATE TABLE IF NOT EXISTS messages(
      id BIGINT PRIMARY KEY AUTO_INCREMENT,
      conversation_id VARCHAR(64) NOT NULL,
      role VARCHAR(16) NOT NULL,
      content MEDIUMTEXT NOT NULL,
      created_at VARCHAR(32) NOT NULL,
      KEY idx_messages_conv(conversation_id, id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    """CREATE TABLE IF NOT EXISTS reports(
      day VARCHAR(16) PRIMARY KEY,
      answer MEDIUMTEXT NOT NULL,
      `usage` MEDIUMTEXT,
      steps MEDIUMTEXT,
      created_at VARCHAR(32) NOT NULL
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
    """CREATE TABLE IF NOT EXISTS feedback(
      id BIGINT PRIMARY KEY AUTO_INCREMENT,
      trace_id VARCHAR(64) DEFAULT '',
      user_id BIGINT,
      day VARCHAR(16) NOT NULL,
      question TEXT,
      answer MEDIUMTEXT,
      rating INT NOT NULL,
      comment VARCHAR(500) DEFAULT '',
      source VARCHAR(16) DEFAULT 'web',
      created_at VARCHAR(32) NOT NULL,
      KEY idx_feedback_day(day, rating)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""",
]


USAGE_EXTRA = (
    ('tools', "TEXT DEFAULT ''"),
    ('status', "TEXT DEFAULT 'ok'"),
    ('source', "TEXT DEFAULT 'web'"),
)


def _migrate(conn):
    """老库补列：usage 表增加 tools/status/source。"""
    if is_mysql():
        cur = conn.cursor()
        cur.execute('SHOW COLUMNS FROM usage')
        have = {r['Field'] for r in cur.fetchall()}
        for name, _ in USAGE_EXTRA:
            if name not in have:
                cur.execute(f'ALTER TABLE usage ADD COLUMN {name} VARCHAR(255)')
        conn.commit()
        return
    cols = {r['name'] for r in conn.execute('PRAGMA table_info(usage)')}
    for name, ddl in USAGE_EXTRA:
        if name not in cols:
            conn.execute(f'ALTER TABLE usage ADD COLUMN {name} {ddl}')
    conn.commit()


def init(conn):
    if is_mysql():
        cur = conn.cursor()
        for stmt in MYSQL_SCHEMA:
            cur.execute(stmt)
        conn.commit()
        _migrate(conn)
    else:
        conn.executescript(SQLITE_SCHEMA)
        conn.commit()
        _migrate(conn)
