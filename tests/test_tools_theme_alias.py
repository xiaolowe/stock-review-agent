# -*- coding: utf-8 -*-
"""题材别名（同义词表 / 关键词表）匹配测试。"""
from agent import tools


def test_alias_maps_synonym(monkeypatch):
    monkeypatch.setattr(tools, 'theme_aliases',
                        lambda: {'aiagent': 'AI 眼镜 / 消费电子'})
    themes = {'AI 眼镜 / 消费电子', '机器人'}
    assert tools._match_theme('AI Agent', themes) == 'AI 眼镜 / 消费电子'


def test_alias_maps_keyword(monkeypatch):
    monkeypatch.setattr(tools, 'theme_aliases',
                        lambda: {'人形机器人': '机器人'})
    assert tools._match_theme('人形机器人', {'机器人'}) == '机器人'


def test_alias_falls_back_to_contains(monkeypatch):
    monkeypatch.setattr(tools, 'theme_aliases', lambda: {})
    assert tools._match_theme('储能', {'储能 / 新能源'}) == '储能 / 新能源'


def test_alias_unknown_returns_none(monkeypatch):
    monkeypatch.setattr(tools, 'theme_aliases', lambda: {})
    assert tools._match_theme('不存在的题材', {'机器人'}) is None


def test_builtin_keyword_table_loaded():
    aliases = tools.theme_aliases()
    assert len(aliases) > 500
    assert aliases.get(tools._norm_theme('人形机器人')) == '机器人'
    assert aliases.get(tools._norm_theme('减速器')) == '机器人'
    assert aliases.get(tools._norm_theme('光模块')) == '光模块 / CPO'


def test_theme_file_search_order(monkeypatch, tmp_path):
    theme_dir = tmp_path / 'data' / 'theme'
    theme_dir.mkdir(parents=True)
    (theme_dir / 'theme_synonyms.json').write_text(
        '{"数据包标签": "机器人"}', encoding='utf-8')
    monkeypatch.setattr(tools, 'DATA', str(tmp_path / 'data'))
    monkeypatch.setattr(tools, 'THEME_BASE', str(tmp_path))
    tools._CACHE.clear()
    aliases = tools.theme_aliases()
    assert aliases.get(tools._norm_theme('数据包标签')) == '机器人'
    tools._CACHE.clear()
