# -*- coding: utf-8 -*-
"""抖音小程序骨架的结构校验（不依赖开发者工具和本地数据）。"""
import json
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MP = ROOT / 'miniprogram'


def test_pages_declared_and_present():
    app = json.loads((MP / 'app.json').read_text(encoding='utf-8'))
    assert app['pages']
    for page in app['pages']:
        for ext in ('js', 'ttml', 'ttss'):
            assert (MP / f'{page}.{ext}').exists(), f'{page}.{ext} 缺失'


def test_project_config_uses_appid_and_dev_mode():
    cfg = json.loads((MP / 'project.config.json').read_text(encoding='utf-8'))
    assert cfg['appid'].startswith('tt')
    assert cfg['setting']['urlCheck'] is False


def test_brand_icon_assets():
    assert (MP / 'assets' / 'icon_symbol_512.png').exists()
    assert (MP / 'assets' / 'icon_symbol_144.png').exists()
    index = (MP / 'pages' / 'index' / 'index.ttml').read_text(encoding='utf-8')
    chat = (MP / 'pages' / 'chat' / 'chat.ttml').read_text(encoding='utf-8')
    assert '/assets/icon_symbol_144.png' in index
    assert '/assets/icon_symbol_144.png' in chat


def test_api_layer_and_chat_page_wiring():
    api = (MP / 'utils' / 'api.js').read_text(encoding='utf-8')
    assert "'/chat'" in api and '/chat/suggestions' in api
    assert '/auth/douyin' in api and '/auth/me' in api
    assert '/auth/redeem' not in api
    assert "'/report'" in api
    assert 'Authorization' in api
    chat = (MP / 'pages' / 'chat' / 'chat.js').read_text(encoding='utf-8')
    assert 'api.chat' in chat and 'fmt.clean' in chat and 'md.parse' in chat
    me = (MP / 'pages' / 'me' / 'me.js').read_text(encoding='utf-8')
    assert 'api.me' in me and 'redeem' not in me
    assert (MP / 'utils' / 'format.js').exists()
    app = (MP / 'app.js').read_text(encoding='utf-8')
    assert 'apiBase' in app and '127.0.0.1' in app
    assert 'tt.login' in app


def test_markdown_parser_blocks():
    node = shutil.which('node')
    if not node:
        import pytest
        pytest.skip('需要 node')
    script = ("const md=require('./miniprogram/utils/markdown');"
              "const b=md.parse('# 标题\\n\\n|a|b|\\n|---|---|\\n|1|2|\\n\\n- x');"
              "console.log(JSON.stringify(b));")
    out = subprocess.run([node, '-e', script], cwd=ROOT,
                         capture_output=True, text=True, check=True).stdout
    blocks = json.loads(out)
    types = [b['type'] for b in blocks]
    assert 'heading' in types and 'table' in types and 'list' in types
    table = next(b for b in blocks if b['type'] == 'table')
    assert table['headers'] == ['a', 'b'] and table['rows'] == [['1', '2']]


def test_report_card_wired():
    index = (MP / 'pages' / 'index' / 'index.ttml').read_text(encoding='utf-8')
    js = (MP / 'pages' / 'index' / 'index.js').read_text(encoding='utf-8')
    assert '今日复盘' in index and 'md-table' in index
    assert 'api.report' in js and 'md.parse' in js


def test_legal_pages_and_links():
    app = json.loads((MP / 'app.json').read_text(encoding='utf-8'))
    assert 'pages/legal/legal' in app['pages']
    me = (MP / 'pages' / 'me' / 'me.ttml').read_text(encoding='utf-8')
    assert '隐私保护指引' in me and '用户协议' in me and 'openLegal' in me
    legal = (MP / 'pages' / 'legal' / 'legal.js').read_text(encoding='utf-8')
    assert 'privacy' in legal and 'terms' in legal
    assert (ROOT / 'agent' / 'static' / 'privacy.html').exists()
    assert (ROOT / 'agent' / 'static' / 'terms.html').exists()
    index = (ROOT / 'agent' / 'static' / 'index.html').read_text(encoding='utf-8')
    assert 'privacy.html' in index and 'terms.html' in index
