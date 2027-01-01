# -*- coding: utf-8 -*-
"""题材别名（同义词表 / 关键词表）匹配测试。"""
import pytest

from agent import tools

# 关键词表在私有数据文件里，公开仓库/CI 不带；缺失时跳过依赖词表的断言
HAS_KEYWORDS = len(tools.theme_aliases()) > 500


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


@pytest.mark.skipif(not HAS_KEYWORDS, reason='需要私有词表 theme_keywords.json')
def test_builtin_keyword_table_loaded():
    aliases = tools.theme_aliases()
    assert len(aliases) > 500
    assert aliases.get(tools._norm_theme('人形机器人')) == '机器人'
    assert aliases.get(tools._norm_theme('减速器')) == '机器人'
    assert aliases.get(tools._norm_theme('光模块')) == '光模块 / CPO'


@pytest.mark.skipif(not HAS_KEYWORDS, reason='需要私有词表 theme_keywords.json')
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


def test_learned_alias_with_unknown_target_is_dropped(monkeypatch):
    tools._CACHE.clear()
    real = tools._read_theme_file
    monkeypatch.setattr(tools, '_read_theme_file', lambda name: (
        {'坏标签': '不存在的题材'} if name == 'theme_synonyms.json'
        else {} if name == 'theme_dict.json' else real(name)))
    aliases = tools.theme_aliases()
    assert tools._norm_theme('坏标签') not in aliases
    # 内置关键词仍然生效
    if HAS_KEYWORDS:
        assert aliases.get(tools._norm_theme('人形机器人')) == '机器人'
    tools._CACHE.clear()


@pytest.mark.skipif(not HAS_KEYWORDS, reason='需要私有词表 theme_keywords.json')
def test_renamed_theme_target_is_aligned(monkeypatch):
    tools._CACHE.clear()
    real = tools._read_theme_file
    monkeypatch.setattr(tools, '_read_theme_file', lambda name: (
        {'老词': '百货 / 消费'} if name == 'theme_synonyms.json'
        else {} if name == 'theme_dict.json' else real(name)))
    aliases = tools.theme_aliases()
    assert aliases.get(tools._norm_theme('老词')) == '消费 / 百货'
    tools._CACHE.clear()


@pytest.mark.skipif(not HAS_KEYWORDS, reason='需要私有词表 theme_keywords.json')
def test_legacy_theme_name_maps_via_keyword(monkeypatch):
    tools._CACHE.clear()
    real = tools._read_theme_file
    monkeypatch.setattr(tools, '_read_theme_file', lambda name: (
        {'旧词': '人形机器人'} if name == 'theme_synonyms.json'
        else {} if name == 'theme_dict.json' else real(name)))
    aliases = tools.theme_aliases()
    assert aliases.get(tools._norm_theme('旧词')) == '机器人'
    tools._CACHE.clear()


@pytest.mark.skipif(not HAS_KEYWORDS, reason='需要私有词表 theme_keywords.json')
def test_pin_and_substring_matching():
    themes = {'光伏', '算力 / 数据中心', 'PCB / 电子硬件', '机器人'}
    assert tools._match_theme('光伏硅片', themes) == '光伏'
    assert tools._match_theme('算力PCB订单饱满', themes) == '算力 / 数据中心'
    assert tools._match_theme('人形机器人', themes) == '机器人'
    assert tools._match_theme('三季报预增', themes) is None
