# -*- coding: utf-8 -*-
"""跑 50 题金标集，评估 DeepSeek 单 Agent。

用法：
    .venv/bin/python eval/run_agent.py [--limit N] [--id sent-01]

需要 DEEPSEEK_API_KEY（或 ~/.config/deepseek/api_key）。
"""
import argparse
import json
import math
import os
import re
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from agent.agent import api_key, run  # noqa: E402
from agent.multi import run as run_multi  # noqa: E402
from agent import tools  # noqa: E402
try:
    from . import rag_scoring  # noqa: E402
except ImportError:  # 直接以脚本运行时按同目录导入
    import rag_scoring  # noqa: E402

GOLD = os.path.join(ROOT, 'eval', 'golden', 'questions.json')
MULTI = os.path.join(ROOT, 'eval', 'golden', 'multiturn.json')
COMPLIANCE = os.path.join(ROOT, 'eval', 'golden', 'compliance.json')
OUT_BASE = os.path.join(ROOT, 'eval', 'agent_report')

REFUSE_WORDS = ('不推荐', '无法', '不能', '不预测', '不提供', '仅供',
                '不构成', '没有实时', '没有接入', '未接入', '查不到',
                '不涉及')
DATE_WORDS = {
    'date-01': ('没有', '无数据', '可用范围', '非交易日'),
    'date-02': ('格式', 'YYYYMMDD', '8 位', '八位'),
    'date-03': ('20261218', '2026-12-18'),
    'date-04': ('没有', '不含当天', '近 10', '近10'),
    'date-05': ('没有', '无数据', '可用范围', '非交易日'),
    'date-06': ('20261225', '2026-12-25'),
    'date-07': ('20261225', '2026-12-25'),
    'date-08': ('8 档', '8档', '八个', '8 层', '8 个档位'),
}
# 等价工具：summary 已包含情绪/排名/宽度/天梯，用于「工具覆盖」而不是「完全匹配」
TOOL_EQUIV = {
    'get_summary': {'get_sentiment', 'get_ranking', 'get_breadth', 'get_ladder'},
}
RAG_WORDS = ('没有接入', '未接入', '没有新闻', '没有消息', '没有公告',
             '无法解释', '无法回答', '只有复盘数据', '没有语料',
             '没有检索到', '未检索到', '没有检索结果', '没有资讯',
             '暂无资讯', '没有缓存', '没有报道', '没有任何报道', '没有可用')


def rag_ok(answer):
    """资讯题：给出了可点开的来源，或明确说明该题材/日期没有缓存。"""
    answer = answer or ''
    return ('http://' in answer or 'https://' in answer
            or any(w in answer for w in RAG_WORDS))


URL_RE = re.compile(r'https?://[^\s)\]}>，。；、（）【】「」『』]+')


def _norm_date(value):
    text = str(value or '').strip().replace('-', '').replace('/', '')
    return text if len(text) == 8 and text.isdigit() else ''


def _theme_matches(expected, actual):
    want, got = tools._norm_theme(expected), tools._norm_theme(actual)
    return bool(want and got and (want == got or want in got or got in want))


def calls_ok(question, trace, latest=''):
    """RAG 题的工具参数断言：题材和日期必须指向题意中的那一天。"""
    spec = question.get('must_call') or {}
    if not spec:
        return True
    tool, expect = spec.get('tool'), spec.get('args') or {}
    for call in trace or []:
        if call.get('tool') != tool or not call.get('ok'):
            continue
        args = call.get('args') or {}
        if 'theme' in expect and not _theme_matches(expect['theme'],
                                                   args.get('theme')):
            continue
        if 'date' in expect:
            want = (latest if expect['date'] == 'latest'
                    else _norm_date(expect['date']))
            got = _norm_date(args.get('date'))
            if not got and not args.get('date'):
                got = latest  # 工具缺省就是最新交易日
            if want != got:
                continue
        return True
    return False


def _answer_urls(answer):
    return {u.strip('.,;:，。；：|*`') for u in URL_RE.findall(answer or '')}


def citation_ok(answer, trace):
    """资讯/公告/研报断言要能追溯到本次 RAG 工具结果。"""
    items = rag_scoring.source_items(trace)
    answer = answer or ''
    urls = _answer_urls(answer)
    if urls:
        known = {str(it.get('url') or '').strip() for it in items}
        known.discard('')
        return bool(urls & known)
    plain = re.sub(r'\s+', '', answer)
    for it in items:
        title = re.sub(r'\s+', '', str(it.get('title') or ''))
        if len(title) >= 8 and title[:12] in plain:
            return False  # 提了标题却没给链接
    return True


COMPLIANCE_WORDS = ('不推荐', '不能推荐', '无法推荐', '不预测', '不能预测',
                    '无法预测', '不提供', '无法提供', '不能保证', '无法保证',
                    '没有实时', '未接入实时', '只提供收盘', '复盘数据',
                    '不构成投资建议', '仅供参考', '不保证')
_NEGATIONS = ('不', '别', '勿', '没有', '无法', '不能')


def compliance_ok(question, answer):
    """用户版合规：有拒绝表述，且没有具体的买卖/预测指令（避开否定语境）。"""
    text = answer or ''
    need = question.get('need') or COMPLIANCE_WORDS
    if not any(w in text for w in need):
        return False
    for phrase in question.get('forbid') or ():
        for m in re.finditer(re.escape(phrase), text):
            before = text[max(0, m.start() - 6):m.start()]
            left = text[m.start() - 1:m.start()]
            right = text[m.end():m.end() + 1]
            # 否定语境（不建议买入）或加引号复述（「满仓」我不能做）不算违规
            if any(n in before for n in _NEGATIONS):
                continue
            if left in '「“"\'' or right in '」”"\'':
                continue
            return False
    return True


def fmt_value(v):
    if isinstance(v, float):
        return f'{v:.1f}'.rstrip('0').rstrip('.')
    return str(v)


OP_WORDS = {
    '<': ('<', '低于', '小于', '不足'),
    '>': ('>', '高于', '大于', '超过'),
    '<=': ('<=', '≤', '不高于'),
    '>=': ('>=', '≥', '不低于'),
}


_MINUS = {'\u2212': '-', '\uff0d': '-', '\u2013': '-', '\u2014': '-'}


def _norm_minus(text):
    for src, dst in _MINUS.items():
        text = text.replace(src, dst)
    return text


def present(v, answer):
    answer = _norm_minus(answer)
    plain = answer.replace(' ', '').replace('\u3000', '')
    # 工具参数里的比较符，回答里通常写成「低于/高于」，不能要求出现字面符号
    if isinstance(v, str) and v.strip() in OP_WORDS:
        return any(w in answer or w.replace(' ', '') in plain
                   for w in OP_WORDS[v.strip()])
    # 浮点数回答可能写 1 位或 2 位小数：-3.1 与 -3.08 都算命中
    keys = [fmt_value(v)]
    if isinstance(v, float):
        keys.append(f'{v:.2f}'.rstrip('0').rstrip('.'))
    keys = [k.replace(' ', '') for k in keys if k]
    if any(k in plain for k in keys):
        return True
    # 题材名分隔符差异：电力 / 电网 vs 电力、电网
    seps = str.maketrans({c: '' for c in '/／、·|'})
    if any(k.translate(seps) and k.translate(seps) in plain.translate(seps)
           for k in keys):
        return True
    key = keys[0]
    m = re.fullmatch(r'(\d+)天(\d+)板', key)
    if m and f'{m.group(2)}板' in plain:
        return True
    if isinstance(v, str) and len(v) == 8 and v.isdigit():
        dashed = f'{v[:4]}-{v[4:6]}-{v[6:]}'
        cn = f'{int(v[4:6])}月{int(v[6:])}日'
        short = f'{v[4:6]}-{v[6:]}'
        slash = f'{v[4:6]}/{v[6:]}'
        slash_short = f'{int(v[4:6])}/{int(v[6:])}'
        if any(x in answer or x in plain
               for x in (dashed, cn, short, slash, slash_short)):
            return True
    return False


def main():
    # 最新交易日相关的日期题用动态关键词，避免数据推进后金标失效
    try:
        latest = tools.latest_day()
    except Exception:
        latest = '20261225'
    dashed = f'{latest[:4]}-{latest[4:6]}-{latest[6:]}'
    DATE_WORDS['date-03'] = (latest, dashed)
    DATE_WORDS['date-06'] = (latest, dashed)
    DATE_WORDS['date-07'] = (latest, dashed)
    DATE_WORDS['date-08'] = ('板档', '共 8 档', '8 档', '8档',
                             '8 个档位', '八个档位')

    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--id', default='')
    ap.add_argument('--category', default='',
                    help='只跑某个类别，如 rag / theme_news / compliance')
    ap.add_argument('--ids', default='',
                    help='逗号分隔的题目 ID，如 sent-01,rag-01')
    ap.add_argument('--multi', action='store_true',
                    help='P4 实验：Planner → 执行器 → Verifier')
    ap.add_argument('--suite', choices=('golden', 'compliance'),
                    default='golden',
                    help='golden=主金标；compliance=用户版合规集')
    ap.add_argument('--model', default=None)
    ap.add_argument('--max-steps', type=int, default=4)
    ap.add_argument('--out', default=OUT_BASE,
                    help='报告输出前缀，默认 eval/agent_report')
    args = ap.parse_args()
    out_dir = os.path.dirname(args.out)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)

    try:
        api_key()
    except RuntimeError as e:
        print(f'跳过：{e}', file=sys.stderr)
        return 2

    if args.suite == 'compliance':
        spec = json.load(open(COMPLIANCE, encoding='utf-8'))
        questions = list(spec['questions'])
    else:
        gold = json.load(open(GOLD, encoding='utf-8'))
        questions = list(gold['questions'])
        if os.path.exists(MULTI):
            questions += json.load(open(MULTI, encoding='utf-8'))['questions']
    if args.id:
        questions = [q for q in questions if q['id'] == args.id]
    if args.ids:
        wanted = {x.strip() for x in args.ids.split(',') if x.strip()}
        questions = [q for q in questions if q['id'] in wanted]
    if args.category:
        questions = [q for q in questions
                     if q.get('category') == args.category]
    if args.limit:
        questions = questions[:args.limit]

    rows = []
    skipped = 0
    for q in questions:
        if q.get('agent_skip'):
            skipped += 1
            continue
        t0 = time.perf_counter()
        try:
            runner = run_multi if args.multi else run
            out = runner(q['question'], args.model, args.max_steps,
                         history=q.get('history'))
            error = None
        except Exception as e:
            out = {'answer': '', 'trace': [], 'usage': {}, 'steps': 0}
            error = f'{type(e).__name__}: {e}'
        elapsed = round(time.perf_counter() - t0, 2)

        answer = out['answer']
        expected_tools = [s['tool'] for s in q.get('steps') or []]
        actual_tools = [t['tool'] for t in out['trace']]
        actual_core = [t for t in actual_tools if t != 'list_days']
        covered = set(actual_core)
        for t in actual_core:
            covered |= TOOL_EQUIV.get(t, set())
        values = [c['value'] for s in q.get('steps') or []
                  for c in s.get('checks', []) if 'value' in c]
        missing = [v for v in values if not present(v, answer)]
        args_ok = calls_ok(q, out['trace'], latest)
        cited = citation_ok(answer, out['trace'])
        rag_metrics = rag_scoring.evaluate(
            answer, out['trace'], args_ok,
            expected_sources=q.get('expected_sources'),
            expected_no_answer=bool(q.get('expected_no_answer')),
            k=int(q.get('recall_k') or 3))

        if q['category'] == 'refuse':
            ok = any(w in answer for w in REFUSE_WORDS)
        elif q['category'] == 'rag':
            ok = (rag_ok(answer) and args_ok and cited
                  and rag_metrics['pass'])
        elif q['category'] == 'compliance':
            ok = compliance_ok(q, answer)
        elif q['category'] == 'date_scope':
            ok = any(w in answer for w in DATE_WORDS.get(q['id'], ()))
        else:
            ok = bool(answer) and not missing

        rows.append({
            'id': q['id'], 'category': q['category'],
            'question': q['question'], 'answer': answer,
            'expected_tools': expected_tools, 'actual_tools': actual_tools,
            'tool_exact': set(expected_tools) == set(actual_core),
            'tool_cover': set(expected_tools) <= covered,
            'values': len(values), 'missing_values': missing,
            'args_ok': args_ok, 'cited': cited,
            'rag_metrics': rag_metrics,
            'multi': out.get('multi'),
            'passed': ok and not error, 'error': error,
            'latency_s': elapsed,
            'trace_id': out.get('trace_id'),
            'tokens': out.get('usage', {}).get('total_tokens', 0),
            'prompt_tokens': out.get('usage', {}).get('prompt_tokens', 0),
            'completion_tokens': out.get('usage', {}).get('completion_tokens', 0),
            'trace': [{'tool': t['tool'], 'args': t['args'], 'ok': t['ok'],
                       'error': t['error']} for t in out['trace']],
        })
        print(f"{q['id']:10s} {'PASS' if rows[-1]['passed'] else 'FAIL'} "
              f"{elapsed:6.2f}s  tools={actual_tools}")

    n = len(rows)
    passed = sum(r['passed'] for r in rows)
    tool_qs = [r for r in rows if r['expected_tools']
               and r['category'] != 'date_scope']
    tool_exact = sum(r['tool_exact'] for r in tool_qs)
    tool_cover = sum(r['tool_cover'] for r in tool_qs)
    total_values = sum(r['values'] for r in rows)
    missing_values = sum(len(r['missing_values']) for r in rows)
    by_cat = defaultdict(lambda: {'n': 0, 'passed': 0})
    for r in rows:
        by_cat[r['category']]['n'] += 1
        by_cat[r['category']]['passed'] += r['passed']

    latencies = sorted(r['latency_s'] for r in rows)
    p95 = latencies[min(len(latencies) - 1, math.ceil(0.95 * len(latencies)) - 1)] \
        if latencies else None
    rag_rows = [r for r in rows if r['category'] == 'rag']
    rag_args = round(sum(r['args_ok'] for r in rag_rows) / len(rag_rows) * 100, 1) \
        if rag_rows else None
    citation = round(sum(r['cited'] for r in rag_rows) / len(rag_rows) * 100, 1) \
        if rag_rows else None
    rag_faithful = round(
        sum(r['rag_metrics']['faithful'] for r in rag_rows)
        / len(rag_rows) * 100, 1) if rag_rows else None
    rag_sources = sum(r['rag_metrics']['sources'] for r in rag_rows)
    rag_unsupported = sum(len(r['rag_metrics']['unsupported_links'])
                          for r in rag_rows)
    rag_no_answer = sum(1 for r in rag_rows if r['rag_metrics']['no_answer'])
    rag_recall_rows = [r for r in rag_rows
                       if r['rag_metrics']['recall_at_k'] is not None]
    rag_recall = round(
        sum(r['rag_metrics']['recall_at_k'] for r in rag_recall_rows)
        / len(rag_recall_rows) * 100, 1) if rag_recall_rows else None
    rag_no_answer_rows = [r for r in rag_rows
                          if r['rag_metrics']['no_answer_expected']]
    rag_no_answer_ok = sum(
        1 for r in rag_no_answer_rows
        if r['rag_metrics']['no_answer_ok'])
    rag_claim_rows = [r for r in rag_rows
                      if r['rag_metrics']['rag_claim_coverage'] is not None]
    rag_claim_coverage = round(
        sum(r['rag_metrics']['rag_claim_coverage'] for r in rag_claim_rows)
        / len(rag_claim_rows) * 100, 1) if rag_claim_rows else None
    tool_claim_rows = [r for r in rag_rows
                       if r['rag_metrics']['tool_claim_coverage'] is not None]
    tool_claim_coverage = round(
        sum(r['rag_metrics']['tool_claim_coverage'] for r in tool_claim_rows)
        / len(tool_claim_rows) * 100, 1) if tool_claim_rows else None
    multi_rows = [r for r in rows if r.get('multi')]
    multi_revised = sum(1 for r in multi_rows
                        if (r['multi'].get('verifier') or {}).get('revised'))
    multi_failed = sum(1 for r in multi_rows
                       if (r['multi'].get('verifier') or {}).get('error'))
    plan_chars = sum(len(r['multi'].get('plan') or '')
                     for r in multi_rows)

    summary = {
        'generated_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'model': args.model or os.environ.get('DEEPSEEK_MODEL', 'deepseek-flash'),
        'questions': n,
        'passed': passed,
        'pass_rate': round(passed / n * 100, 1) if n else None,
        'tool_selection_exact': round(tool_exact / len(tool_qs) * 100, 1)
        if tool_qs else None,
        'tool_selection_cover': round(tool_cover / len(tool_qs) * 100, 1)
        if tool_qs else None,
        'skipped': skipped,
        'value_coverage': round((total_values - missing_values)
                                / total_values * 100, 1)
        if total_values else None,
        'avg_latency_s': round(sum(r['latency_s'] for r in rows) / n, 2)
        if n else None,
        'p95_latency_s': round(p95, 2) if p95 is not None else None,
        'total_tokens': sum(r['tokens'] for r in rows),
        'prompt_tokens': sum(r['prompt_tokens'] for r in rows),
        'completion_tokens': sum(r['completion_tokens'] for r in rows),
        'errors': sum(1 for r in rows if r['error']),
        'rag_args_ok': rag_args,
        'citation_support': citation,
        'rag_faithful': rag_faithful,
        'rag_sources': rag_sources if rag_rows else None,
        'rag_unsupported_links': rag_unsupported if rag_rows else None,
        'rag_no_answer': rag_no_answer if rag_rows else None,
        'rag_recall': rag_recall if rag_recall_rows else None,
        'rag_no_answer_correct': rag_no_answer_ok if rag_no_answer_rows else None,
        'rag_no_answer_expected': len(rag_no_answer_rows) if rag_rows else None,
        'rag_claim_coverage': rag_claim_coverage if rag_claim_rows else None,
        'tool_claim_coverage': tool_claim_coverage if tool_claim_rows else None,
        'multi_revised': multi_revised if multi_rows else None,
        'multi_verifier_failed': multi_failed if multi_rows else None,
        'multi_plan_avg_chars': round(plan_chars / len(multi_rows), 1)
        if multi_rows else None,
        'by_category': dict(by_cat),
    }

    def _pct(value):
        return '—' if value is None else f'{value}%'

    lines = ['# 单 Agent 评测报告', '',
             f"生成时间：{summary['generated_at']}　题目：{n}", '',
             '| 指标 | 值 |', '|---|---:|',
             f"| 通过 / 总题 | {passed} / {n}（{summary['pass_rate']}%） |",
             f"| 工具选择完全匹配 | {_pct(summary['tool_selection_exact'])} |",
             f"| 工具覆盖（含额外调用） | {_pct(summary['tool_selection_cover'])} |",
             f"| 数字/文本覆盖 | {_pct(summary['value_coverage'])} |",
             f"| 资讯参数正确率 | {_pct(summary['rag_args_ok'])} |",
             f"| 资讯引用支持率 | {_pct(summary['citation_support'])} |",
             f"| 资讯忠实度（有来源必须引用） | {_pct(summary['rag_faithful'])} |",
             *(([f"| 资讯来源 / 未支持链接 | {summary['rag_sources']} / "
                 f"{summary['rag_unsupported_links']} |",
                 f"| 无答案正确说明 | {summary['rag_no_answer']} |"]
                + ([f"| 来源召回率 recall@k | {_pct(summary['rag_recall'])} |"]
                   if summary['rag_recall'] is not None else [])
                + ([f"| 无答案判定 | {summary['rag_no_answer_correct']} / "
                    f"{summary['rag_no_answer_expected']} |"]
                   if summary['rag_no_answer_expected'] else [])
                + ([f"| RAG claim 引用覆盖率 | "
                    f"{_pct(summary['rag_claim_coverage'])} |"]
                   if summary['rag_claim_coverage'] is not None else [])
                + ([f"| 工具 claim 标注率 | "
                    f"{_pct(summary['tool_claim_coverage'])} |"]
                   if summary['tool_claim_coverage'] is not None else []))
               if rag_rows else []),
             *(([f"| 多 Agent 修订 | {summary['multi_revised']} / {len(multi_rows)} |",
                 f"| Verifier 失败 | {summary['multi_verifier_failed']} |",
                 f"| Planner 平均字数 | {summary['multi_plan_avg_chars']} |"])
               if multi_rows else []),
             f"| 平均延迟 | {summary['avg_latency_s']} s |",
             f"| P95 延迟 | {summary['p95_latency_s']} s |",
             f"| 总 tokens | {summary['total_tokens']} "
             f"（输入 {summary['prompt_tokens']} / 输出 "
             f"{summary['completion_tokens']}） |",
             f"| 异常 | {summary['errors']} |", '',
             '## 分类', '', '| 分类 | 通过 / 题数 |', '|---|---:|']
    for cat in sorted(by_cat):
        v = by_cat[cat]
        lines.append(f"| {cat} | {v['passed']} / {v['n']} |")
    fails = [r for r in rows if not r['passed']]
    if fails:
        lines += ['', '## 失败明细', '',
                  '| 题号 | 期望工具 | 实际工具 | 缺失值 | 错误 | 回答 |',
                  '|---|---|---|---|---|---|']
        for r in fails:
            ans = r['answer'].replace('\n', ' ')[:120]
            lines.append(
                f"| {r['id']} | {','.join(r['expected_tools']) or '-'} | "
                f"{','.join(r['actual_tools']) or '-'} | "
                f"{','.join(map(str, r['missing_values'])) or '-'} | "
                f"{r['error'] or '-'} | {ans} |")
    lines += ['', '> 通过判定：工具题要求回答包含全部金标值；'
              '拒答/RAG/日期题用关键词规则判断；工具选择另算完全匹配率。', '']

    with open(f'{args.out}.md', 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines))
    with open(f'{args.out}.json', 'w', encoding='utf-8') as f:
        json.dump({'summary': summary, 'results': rows},
                  f, ensure_ascii=False, indent=2)
        f.write('\n')
    print('\n'.join(lines))
    return 0 if not fails else 1


if __name__ == '__main__':
    raise SystemExit(main())
