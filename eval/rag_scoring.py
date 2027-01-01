# -*- coding: utf-8 -*-
"""RAG 评测辅助：从 trace 提取召回来源，检查回答的引用是否可追溯。

不调用模型、不依赖数据，可在 CI 里单测。
"""
import re

RAG_TOOLS = {'get_theme_news', 'get_market_news', 'get_disclosures',
             'get_market_review'}
URL_RE = re.compile(r'https?://[^\s)\]}>，。；、（）【】「」『』]+')
NO_ANSWER_WORDS = ('没有检索到', '未检索到', '没有资讯', '暂无资讯',
                   '没有缓存', '没有公告', '没有找到', '未接入', '没有接入',
                   '没有新闻', '没有消息')


def _norm(s):
    return re.sub(r'\s+', '', str(s or ''))


def _walk(node, tool, out):
    if isinstance(node, dict):
        url = str(node.get('url') or '').strip()
        title = str(node.get('title') or '').strip()
        if url or (title and (node.get('media') or node.get('date'))):
            out.append({'tool': tool, 'title': title, 'url': url,
                        'media': node.get('media') or '',
                        'date': node.get('date') or ''})
        for v in node.values():
            _walk(v, tool, out)
    elif isinstance(node, list):
        for v in node:
            _walk(v, tool, out)


def source_items(trace):
    """递归收集 RAG 工具结果里的来源，按 url（无 url 用 title）去重。"""
    raw = []
    for call in trace or []:
        if not call.get('ok') or call.get('tool') not in RAG_TOOLS:
            continue
        _walk(call.get('result'), call.get('tool'), raw)
    seen, out = set(), []
    for it in raw:
        key = it['url'] or _norm(it['title'])
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(it)
    return out


def answer_urls(answer):
    return {u.strip('.,;:，。；：|*`') for u in URL_RE.findall(answer or '')}


def evaluate(answer, trace, args_ok=True):
    """返回引用/召回指标；pass 使用更严格的「有来源必须引用」口径。"""
    items = source_items(trace)
    urls = answer_urls(answer)
    known = {it['url'] for it in items if it['url']}
    supported = urls & known
    unsupported = sorted(urls - known)
    plain = _norm(answer)
    title_hits = [it['title'] for it in items
                  if len(_norm(it['title'])) >= 8
                  and _norm(it['title'])[:12] in plain]
    no_answer = any(w in (answer or '') for w in NO_ANSWER_WORDS)
    if items:
        faithful = bool(supported)
    else:
        faithful = no_answer
    return {
        'args_ok': bool(args_ok),
        'sources': len(items),
        'answer_links': len(urls),
        'supported_links': len(supported),
        'unsupported_links': unsupported,
        'title_hits': len(title_hits),
        'citation_coverage': round(len(supported) / min(3, len(items)), 3)
        if items else 0.0,
        'no_answer': no_answer,
        'faithful': faithful,
        'pass': bool(args_ok and faithful),
    }
