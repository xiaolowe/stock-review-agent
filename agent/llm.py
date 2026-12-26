# -*- coding: utf-8 -*-
"""模型适配层：DeepSeek（本地开发）与 doubao（抖音云）都走 OpenAI 兼容接口。

环境变量：
    LLM_PROVIDER=deepseek|doubao
    DeepSeek: DEEPSEEK_API_KEY / DEEPSEEK_BASE_URL / DEEPSEEK_MODEL
    doubao:   DOUBAO_BASE_URL / DOUBAO_API_KEY / DOUBAO_MODEL
"""
import os
from pathlib import Path

import httpx

DEFAULT_DEEPSEEK_BASE = 'https://api.deepseek.com/v1'
DEFAULT_DEEPSEEK_MODEL = 'deepseek-flash'
DEFAULT_DOUBAO_MODEL = 'doubao-lite-32k'


def provider():
    return (os.environ.get('LLM_PROVIDER') or 'deepseek').strip().lower()


def _deepseek_key():
    key = (os.environ.get('DEEPSEEK_API_KEY')
           or os.environ.get('DEEPSEEK_KEY') or '').strip()
    if key:
        return key
    path = Path(os.environ.get('DEEPSEEK_KEY_FILE',
                               '~/.config/deepseek/api_key')).expanduser()
    if path.exists():
        key = path.read_text(encoding='utf-8').strip()
        if key:
            return key
    raise RuntimeError(
        '未配置 DeepSeek API key：设置 DEEPSEEK_API_KEY，'
        f'或写入 {path}（chmod 600）')


def _doubao_key():
    key = (os.environ.get('DOUBAO_API_KEY') or '').strip()
    if key:
        return key
    path = Path(os.environ.get('DOUBAO_KEY_FILE',
                               '~/.config/doubao/api_key')).expanduser()
    if path.exists():
        key = path.read_text(encoding='utf-8').strip()
        if key:
            return key
    raise RuntimeError(
        '未配置 doubao API key：设置 DOUBAO_API_KEY，'
        f'或写入 {path}（chmod 600）')


def config():
    p = provider()
    if p == 'doubao':
        base = (os.environ.get('DOUBAO_BASE_URL') or '').strip().rstrip('/')
        if not base:
            raise RuntimeError('未配置 DOUBAO_BASE_URL（抖音云模型调用地址）')
        return {'provider': 'doubao', 'base': base,
                'model': (os.environ.get('DOUBAO_MODEL')
                          or DEFAULT_DOUBAO_MODEL).strip(),
                'key': _doubao_key()}
    base = (os.environ.get('DEEPSEEK_BASE_URL')
            or DEFAULT_DEEPSEEK_BASE).rstrip('/')
    return {'provider': 'deepseek', 'base': base,
            'model': (os.environ.get('DEEPSEEK_MODEL')
                      or DEFAULT_DEEPSEEK_MODEL).strip(),
            'key': _deepseek_key()}


def api_key():
    return config()['key']


def model_name(model=None):
    if model:
        return model
    if provider() == 'doubao':
        return (os.environ.get('DOUBAO_MODEL')
                or DEFAULT_DOUBAO_MODEL).strip()
    return (os.environ.get('DEEPSEEK_MODEL')
            or DEFAULT_DEEPSEEK_MODEL).strip()


def chat(messages, tools, model=None):
    cfg = config()
    payload = {'model': model_name(model), 'messages': messages,
               'temperature': 0}
    if tools:
        payload['tools'] = tools
        payload['tool_choice'] = 'auto'
    label = 'doubao' if cfg['provider'] == 'doubao' else 'DeepSeek'
    try:
        r = httpx.post(f"{cfg['base']}/chat/completions", json=payload,
                       headers={'Authorization': f"Bearer {cfg['key']}",
                                'Content-Type': 'application/json'},
                       timeout=120)
    except httpx.HTTPError as e:
        raise RuntimeError(f'{label} 请求失败：{e}') from e
    if r.status_code >= 400:
        raise RuntimeError(f'{label} {r.status_code}: {r.text[:300]}')
    return r.json()


def list_models():
    cfg = config()
    label = 'doubao' if cfg['provider'] == 'doubao' else 'DeepSeek'
    r = httpx.get(f"{cfg['base']}/models",
                  headers={'Authorization': f"Bearer {cfg['key']}"},
                  timeout=20)
    if r.status_code >= 400:
        raise RuntimeError(f'{label} {r.status_code}: {r.text[:300]}')
    return [m.get('id') for m in r.json().get('data', [])]
