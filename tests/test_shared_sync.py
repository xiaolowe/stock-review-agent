# -*- coding: utf-8 -*-
"""共享代码漂移检查：取数项目是主源，本地同时存在时 15 个共享文件必须一致。

CI 里没有取数项目，自动跳过；本地提交前跑一遍能挡住「只改了一边」。
"""
import hashlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DOWNSTREAM = ROOT.parent / 'a-share-theme-review'

SHARED = [
    'core/theme_rank.py',
    'core/sentiment_util.py',
    'core/stock_names.py',
    'fetch/snapshot.py',
    'fetch/fuyao_sentiment.py',
    'fetch/money_flow.py',
    'fetch/break_snapshot.py',
    'fetch/auction_snapshot.py',
    'analysis/theme_breadth.py',
    'analysis/theme_strength.py',
    'analysis/intraday_events.py',
    'analysis/seal_first_vs_break.py',
    'analysis/strong_seal_auction.py',
    'analysis/gen_theme_doc.py',
]

pytestmark = pytest.mark.skipif(not DOWNSTREAM.is_dir(),
                                reason='取数项目不在同级目录')


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_shared_files_in_sync():
    drift = [rel for rel in SHARED
             if _sha(ROOT / rel) != _sha(DOWNSTREAM / rel)]
    assert not drift, (
        '共享文件漂移，先跑 a-share-theme-review/scripts/sync_shared.py（主源在那边）：'
        + '、'.join(drift))
