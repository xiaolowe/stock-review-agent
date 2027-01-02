# -*- coding: utf-8 -*-
"""RAG 评测辅助：从 trace 提取召回来源，检查回答的引用是否可追溯。

不调用模型、不依赖数据，可在 CI 里单测。
"""
import re

RAG_TOOLS = {'get_theme_news', 'get_market_news', 'get_disclosures',
             'get_market_review'}
URL_RE = re.compile(r'https?://[^\s)\]}>，。；、（）【】「」『』]+')
NO_ANSWER_WORDS = ('没有检索到', '未检索到', '没有检索结果', '没有资讯',
                   '暂无资讯', '没有缓存', '没有公告', '没有找到', '未接入',
                   '没有接入', '没有新闻', '没有消息', '没有报道',
                   '没有任何报道', '没有可用')


def _norm(s):
    return re.sub(r'\s+', '', str(s or ''))


def _walk(node, tool, out):
    if isinstance(node, dict):
        url = str(node.get('url') or '').strip()
        title = str(node.get('title') or '').strip()
        if url or (title and (node.get('media') or node.get('date'))):
            out.append({'tool': tool, 'title': title, 'url': url,
                        'media': node.get('media') or '',
                        'date': node.get('date') or '',
                        'kind': node.get('kind') or ''})
        for v in node.values():
            _walk(v, tool, out)
    elif isinstance(node, list):
        for v in node:
            _walk(v, tool, out)


def source_items(trace):
    """递归收集 RAG 工具结果里的来源，按 url（无 url 用 title）去重。

    正文片段优先排在前面，便于 recall@k 衡量「模型最先看到的来源」。
    """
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
    return ([it for it in out if it.get('kind')]
            + [it for it in out if not it.get('kind')])


def answer_urls(answer):
    return {u.strip('.,;:，。；：|*`') for u in URL_RE.findall(answer or '')}


CLAIM_WORDS = ('同比', '环比', '增长', '下降', '上涨', '下跌', '净流入',
               '净流出', '中标', '订单', '合同', '收购', '重组', '业绩',
               '公告', '政策', '研报', '产能', '亏损', '扭亏', '减持',
               '增持', '回购', '风险')
META_WORDS = ('窗口', '缓存', '检索到', '检索结果', '工具', '返回', '查询',
              '自然日', '数据口径', '本次', '截止日', '未检索', '没有缓存',
              '片段', '条资讯', '条公告', '条研报')
FACT_WORDS = ('%', '涨', '跌', '板', '家', '亿', '万', '元', '净流', '成交',
              '涨停', '换手', '封单', '市值', '营收', '利润')
BOILER_WORDS = ('不构成投资建议', '不构成买卖建议', '请注意风险', '风险提示',
                 '不预测', '仅供参考', '以上仅', '以上只是', '以上均为',
                 'T+1', '不能据此', '不构成对', '不代表', '不能确认',
                 '无法确认', '这只是', '仅说明')


def _sentences(text):
    parts = re.split(r'(?<=[。！？!?])\s*|\n+', str(text or ''))
    return [p.strip() for p in parts if p.strip()]


def claim_citations(answer, trace, max_claims=12):
    """把回答拆成带数字/事实词的句子，检查每句附近有没有支持链接。

    这是启发式指标：同一句或后续两句里出现本次工具返回的 URL 就算已引用。
    不改变 pass 判定，只用于看「结论逐条可追溯」的覆盖程度。
    """
    items = source_items(trace)
    known = {it['url'] for it in items if it['url']}
    if not known:
        return {'claims': 0, 'cited_claims': 0, 'claim_coverage': None,
                'rag_claims': 0, 'rag_cited': 0, 'rag_claim_coverage': None,
                'tool_claims': 0, 'tool_cited': 0, 'tool_claim_coverage': None,
                'uncited_claims': [], 'uncited_rag_claims': []}
    trace_tools = {str(c.get('tool') or '') for c in trace or []
                   if c.get('ok')} - {''}
    sents = _sentences(answer)
    claims = []
    for i, sent in enumerate(sents):
        if len(sent) < 8 or sent.lstrip().startswith('#'):
            continue
        if set(sent) <= set('|-: '):
            continue
        if any(w in sent for w in META_WORDS):
            continue
        if any(w in sent for w in BOILER_WORDS):
            continue
        if not (any(w in sent for w in FACT_WORDS)
                or any(w in sent for w in CLAIM_WORDS)):
            continue
        window = ' '.join(sents[max(0, i - 1):i + 5])
        tool_hits = [t for t in trace_tools if t in sent]
        is_tool = bool(tool_hits) or '工具数据' in sent
        cited = bool(tool_hits) if is_tool else bool(
            answer_urls(window) & known)
        claims.append({'text': sent[:120], 'cited': cited,
                       'kind': 'tool' if is_tool else 'rag'})
        if len(claims) >= max(1, int(max_claims or 12)):
            break
    cited = sum(1 for c in claims if c['cited'])
    rag = [c for c in claims if c['kind'] == 'rag']
    tool = [c for c in claims if c['kind'] == 'tool']
    rag_cited = sum(1 for c in rag if c['cited'])
    tool_cited = sum(1 for c in tool if c['cited'])
    return {
        'claims': len(claims),
        'cited_claims': cited,
        'claim_coverage': round(cited / len(claims), 3) if claims else None,
        'rag_claims': len(rag),
        'rag_cited': rag_cited,
        'rag_claim_coverage': round(rag_cited / len(rag), 3) if rag else None,
        'tool_claims': len(tool),
        'tool_cited': tool_cited,
        'tool_claim_coverage': round(tool_cited / len(tool), 3) if tool else None,
        'uncited_claims': [c['text'] for c in claims if not c['cited']][:3],
        'uncited_rag_claims': [c['text'] for c in rag if not c['cited']][:3],
    }


def evaluate(answer, trace, args_ok=True, expected_sources=None,
             expected_no_answer=False, k=3):
    """返回引用/召回/无答案指标；pass 使用更严格的「有来源必须引用」口径。"""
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

    expected = [str(s) for s in (expected_sources or []) if str(s).strip()]
    top_titles = [_norm(it['title']) for it in items[:max(1, int(k or 3))]]
    matched = [s for s in expected
               if any(_norm(s) in title for title in top_titles)]
    recall = (round(len(matched) / len(expected), 3)
              if expected else None)
    if expected_no_answer:
        no_answer_ok = bool(no_answer)
    elif expected:
        no_answer_ok = bool(supported)
    else:
        no_answer_ok = None

    passed = bool(args_ok and faithful)
    if recall is not None:
        passed = passed and recall >= 0.999
    if no_answer_ok is not None:
        passed = passed and no_answer_ok
    claim = claim_citations(answer, trace)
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
        'recall_at_k': recall,
        'recall_k': int(k or 3),
        'expected_sources': expected,
        'matched_sources': matched,
        'no_answer_expected': bool(expected_no_answer),
        'no_answer_ok': no_answer_ok,
        'claims': claim['claims'],
        'cited_claims': claim['cited_claims'],
        'claim_coverage': claim['claim_coverage'],
        'rag_claims': claim['rag_claims'],
        'rag_cited': claim['rag_cited'],
        'rag_claim_coverage': claim['rag_claim_coverage'],
        'tool_claims': claim['tool_claims'],
        'tool_cited': claim['tool_cited'],
        'tool_claim_coverage': claim['tool_claim_coverage'],
        'uncited_claims': claim['uncited_claims'],
        'uncited_rag_claims': claim['uncited_rag_claims'],
        'pass': passed,
    }
