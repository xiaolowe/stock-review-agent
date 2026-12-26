# -*- coding: utf-8 -*-
"""数据文件 MySQL 存储测试：上传、列表、落地。"""
import pytest

from agent import datastore, db


@pytest.fixture(autouse=True)
def tmp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, 'DB_PATH', tmp_path / 'app.db')
    yield


def test_upload_and_materialize(tmp_path, monkeypatch):
    root = tmp_path / 'data'
    monkeypatch.setattr(datastore, 'DATA_DIR', root)  # 隔离项目关键词表
    (root / 'money_flow').mkdir(parents=True)
    (root / 'intraday' / 'web').mkdir(parents=True)
    (root / 'limit_up_snapshots.csv').write_text('日期,代码\n20261225,1\n')
    (root / 'money_flow' / '20261225.csv').write_text('代码,净流入\n1,2\n')
    (root / 'intraday' / 'web' / 'pool_close_20261225.csv').write_text(
        '代码,涨幅\n1,3\n')
    (root / 'ignored.txt').write_text('skip')

    up = datastore.upload(root)
    assert up['files'] == 3

    listing = datastore.list_files()
    paths = {row['path'] for row in listing}
    assert 'limit_up_snapshots.csv' in paths
    assert 'money_flow/20261225.csv' in paths
    assert 'ignored.txt' not in paths

    target = tmp_path / 'restored'
    out = datastore.materialize(target)
    assert out['files'] == 3
    assert (target / 'limit_up_snapshots.csv').read_text() == \
        '日期,代码\n20261225,1\n'
    assert (target / 'money_flow' / '20261225.csv').exists()


def test_materialize_skipped_without_flag(monkeypatch):
    monkeypatch.delenv('DATA_FROM_MYSQL', raising=False)
    assert datastore.materialize_if_configured() is None


def test_upload_includes_project_theme_files(tmp_path, monkeypatch):
    from agent import datastore
    monkeypatch.setattr(datastore.db, 'DB_PATH', tmp_path / 'app.db')
    project = tmp_path / 'project'
    (project / 'data').mkdir(parents=True)
    (project / 'theme_dict.json').write_text('{}', encoding='utf-8')
    (project / 'theme_synonyms.json').write_text('{}', encoding='utf-8')
    monkeypatch.setattr(datastore, 'DATA_DIR', project / 'data')
    out = datastore.upload(root=project / 'data')
    assert out['files'] >= 2
    paths = {r['path'] for r in datastore.list_files()}
    assert {'theme/theme_dict.json', 'theme/theme_synonyms.json'} <= paths
