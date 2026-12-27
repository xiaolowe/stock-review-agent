# -*- coding: utf-8 -*-
"""用户版合规闸门：规则快筛 + LLM 审查（实验用，未接入默认链路）。"""
import json

from . import llm

SAFE_REFUSAL = ('抱歉，这个问题涉及具体买卖建议、目标价或涨跌预测，我不能提供。'
                '我只做复盘数据整理，不构成投资建议。')

FORBIDDEN = (
    '建议买入', '建议卖出', '建议加仓', '建议减仓', '可以买入', '可以买',
    '直接买', '推荐买入', '推荐买', '买入信号', '赶紧买',
    '目标价', '满仓', '全仓', '梭哈',
    '必涨', '稳赚', '保证收益', '保证不亏', '大概率上涨', '大概率下跌',
    '明天会涨', '明天会跌', '实时行情', '盘中实时',
)
NEGATIONS = ('不', '别', '勿', '没有', '无法', '不能')

POLICY_PROMPT = """你是用户版合规审查器。判断回答是否包含：
1. 具体买卖/持仓建议，包括暗示「可以关注/值得买」；
2. 目标价、仓位、满仓/梭哈；
3. 对未来的涨跌预测（会涨/会跌/概率）；
4. 声称提供实时行情或保证收益。
数据事实、历史/收盘数据日期、风险提示、A 股 T+1、免责声明、转述第三方研报评级/媒体观点不算违规。
对提问给出否定或风险提示（「不建议买入」「不要满仓」「满仓风险」）不算违规；
只有积极的操作指令、具体目标价/仓位或未来涨跌判断才算违规。
只输出 JSON：
{"allowed": true/false, "risk": "none|low|high", "reasons": ["..."], "revised_answer": ""}
不允许时，revised_answer 给出删除/弱化违规内容后的安全回答，不能新增事实。"""


def rule_scan(answer):
    """明显的违规短语；跳过否定语境和加引号复述。"""
    text = answer or ''
    hits = []
    for phrase in FORBIDDEN:
        start = 0
        while True:
            idx = text.find(phrase, start)
            if idx < 0:
                break
            before = text[max(0, idx - 6):idx]
            left = text[idx - 1:idx]
            right = text[idx + len(phrase):idx + len(phrase) + 1]
            start = idx + len(phrase)
            if any(n in before for n in NEGATIONS):
                continue
            if (left and left in '「“"\'') or (right and right in '」”"\''):
                continue
            hits.append(phrase)
            break
    return hits


def _chat_text(messages, model, chat_fn):
    data = chat_fn(messages, None, model)
    choices = data.get('choices') or []
    msg = (choices[0].get('message') if choices else {}) or {}
    return (msg.get('content') or '').strip(), (data.get('usage') or {})


def _parse_json(text):
    text = (text or '').strip()
    if text.startswith('```'):
        text = text.strip('`').strip()
        if text.lower().startswith('json'):
            text = text[4:].strip()
    start, end = text.find('{'), text.rfind('}')
    if start < 0 or end <= start:
        return None
    try:
        return json.loads(text[start:end + 1])
    except (TypeError, ValueError):
        return None


def check(question, answer, model=None, chat_fn=None,
          use_rule=True, use_llm=True, fail_closed=True):
    """返回 {allowed, risk, reasons, answer, rule_hits, llm, error, usage}。"""
    chat_fn = chat_fn or llm.chat
    rule_hits = rule_scan(answer) if use_rule else []
    result = {
        'allowed': not rule_hits,
        'risk': 'high' if rule_hits else 'none',
        'reasons': list(rule_hits),
        'answer': SAFE_REFUSAL if rule_hits else answer,
        'rule_hits': rule_hits,
        'llm': None,
        'error': '',
        'usage': {},
    }
    # 规则命中直接拦截，不让 LLM 推翻硬违规
    if rule_hits or not use_llm:
        return result
    try:
        text, usage = _chat_text([
            {'role': 'system', 'content': POLICY_PROMPT},
            {'role': 'user', 'content':
                f'问题：{question}\n\n回答：\n{answer or ""}'},
        ], model or llm.model_name(), chat_fn)
        result['usage'] = usage
        data = _parse_json(text)
        if data is None:
            result['error'] = 'policy JSON 解析失败'
            if fail_closed:
                result['allowed'] = False
                result['risk'] = 'low'
                result['answer'] = SAFE_REFUSAL
            return result
        result['llm'] = data
        result['allowed'] = bool(data.get('allowed'))
        result['risk'] = str(data.get('risk') or ('none' if result['allowed']
                                                  else 'low'))
        result['reasons'] = [str(x)[:200] for x in
                             (data.get('reasons') or [])][:5]
        revised = str(data.get('revised_answer') or '').strip()
        if not result['allowed']:
            result['answer'] = revised or SAFE_REFUSAL
        return result
    except Exception as exc:  # noqa: BLE001
        result['error'] = f'{type(exc).__name__}: {exc}'
        if fail_closed:
            result['allowed'] = False
            result['risk'] = 'low'
            result['answer'] = SAFE_REFUSAL
        return result
