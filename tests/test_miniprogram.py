# -*- coding: utf-8 -*-
"""抖音小程序骨架的结构校验（不依赖开发者工具和本地数据）。"""
import json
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
    assert 'Authorization' in api
    chat = (MP / 'pages' / 'chat' / 'chat.js').read_text(encoding='utf-8')
    assert 'api.chat' in chat and 'fmt.clean' in chat
    me = (MP / 'pages' / 'me' / 'me.js').read_text(encoding='utf-8')
    assert 'api.me' in me and 'redeem' not in me
    assert (MP / 'utils' / 'format.js').exists()
    app = (MP / 'app.js').read_text(encoding='utf-8')
    assert 'apiBase' in app and '127.0.0.1' in app
    assert 'tt.login' in app
