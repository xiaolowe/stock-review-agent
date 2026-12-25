# -*- coding: utf-8 -*-
"""只读工具层的 HTTP 契约（P1）。

启动：
    .venv/bin/uvicorn agent.api:app --port 8010

OpenAPI：
    http://127.0.0.1:8010/openapi.json
    http://127.0.0.1:8010/docs

边界：所有端点只读本地快照，不联网、不修改数据、不涉及交易。
"""
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from anyio import to_thread
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from opentelemetry.trace import Status, StatusCode

from . import tools
from .agent import api_key as agent_api_key
from .agent import run as agent_run
from .tracing import span, trace_id
from .schemas import (
    BreadthOut,
    ChatIn,
    ChatOut,
    DaysOut,
    ExtremesOut,
    HealthOut,
    LadderOut,
    MembersOut,
    PersistenceOut,
    RankingDiffOut,
    RankingOut,
    RunLengthOut,
    ScreenOut,
    SentimentOut,
    SeriesOut,
    StatsOut,
    SuggestionsOut,
    SummaryOut,
    ThemeSeriesOut,
)


def _warm_caches():
    day = tools.latest_day()
    tools.summary(day)


@asynccontextmanager
async def lifespan(_app):
    # 同步端点默认只有 40 个线程；压测 100 并发时会排队。
    to_thread.current_default_thread_limiter().total_tokens = 200
    # 多 worker 时每个进程都要建自己的缓存，否则首轮请求会重复算。
    try:
        await to_thread.run_sync(_warm_caches)
    except Exception:
        pass
    yield


app = FastAPI(
    title='A股复盘 Agent 工具层',
    version='0.1.0',
    description='只读、可复现的复盘数据工具。所有数字来自本地快照，不预测、不荐股。',
    lifespan=lifespan,
)

DateQuery = Annotated[
    str,
    Query(pattern=r'^$|^\d{8}$', description='交易日 YYYYMMDD；缺省为最新交易日'),
]

RangeQuery = Annotated[
    str,
    Query(pattern=r'^$|^\d{8}$', description='区间端点 YYYYMMDD，可省略'),
]
MetricQuery = Annotated[
    str,
    Query(description='sentiment=情绪温度；limit_up_count=涨停家数'),
]


@app.middleware('http')
async def trace_request(request, call_next):
    t0 = time.perf_counter()
    with span('http.request', **{'http.method': request.method,
                                 'http.path': request.url.path}) as current:
        response = await call_next(request)
        current.set_attribute('http.status_code', response.status_code)
        current.set_attribute('http.latency_ms',
                              round((time.perf_counter() - t0) * 1000, 1))
        current.set_status(Status(
            StatusCode.ERROR if response.status_code >= 500 else StatusCode.OK))
        tid = trace_id()
        if tid:
            response.headers['X-Trace-Id'] = tid
        return response


@app.exception_handler(FileNotFoundError)
def _missing_data(_request, exc):
    return JSONResponse(status_code=503, content={'detail': str(exc)})


def _resolve_day(date: str) -> str:
    days = tools.available_days()
    if not days:
        raise HTTPException(status_code=503, detail='涨停快照为空')
    if not date:
        return days[-1]
    if date not in days:
        raise HTTPException(
            status_code=404,
            detail=f'{date} 没有涨停快照；可用范围 {days[0]}~{days[-1]}')
    return date


STATIC_DIR = Path(__file__).resolve().parent / 'static'


@app.get('/', include_in_schema=False)
def root():
    return FileResponse(STATIC_DIR / 'index.html')


app.mount('/static', StaticFiles(directory=STATIC_DIR), name='static')


@app.get('/health', response_model=HealthOut, tags=['meta'])
def health():
    """服务和数据是否可用。"""
    return {'status': 'ok', 'latest_day': tools.latest_day()}


@app.get('/days', response_model=DaysOut, tags=['meta'])
def days():
    """列出有涨停快照的交易日。"""
    return {'days': tools.available_days()}


@app.get('/tools/sentiment', response_model=SentimentOut,
         operation_id='get_sentiment', tags=['tools'])
def get_sentiment(date: DateQuery = ''):
    """情绪温度：分数、档位、近一年分位。"""
    day = _resolve_day(date)
    out = tools.sentiment(day)
    if out is None:
        raise HTTPException(status_code=404, detail=f'{day} 没有情绪温度数据')
    return out


@app.get('/tools/ranking', response_model=RankingOut,
         operation_id='get_ranking', tags=['tools'])
def get_ranking(date: DateQuery = ''):
    """当日题材排名：涨停家数、题材内最高板。"""
    return tools.ranking(_resolve_day(date))


@app.get('/tools/breadth', response_model=BreadthOut,
         operation_id='get_breadth', tags=['tools'])
def get_breadth(date: DateQuery = ''):
    """题材 10 日成员涨跌：涨>5% / 跌>5% 家数与净差。"""
    day = _resolve_day(date)
    out = tools.breadth(day)
    if out is None:
        raise HTTPException(status_code=404,
                            detail=f'{day} 的 10 日成员涨幅数据不足')
    return out


@app.get('/tools/ladder', response_model=LadderOut,
         operation_id='get_ladder', tags=['tools'])
def get_ladder(
    date: DateQuery = '',
    top_n: Annotated[int, Query(ge=1, le=20,
                                description='只看排名前 N 的题材')] = 10,
):
    """连板天梯：前 top_n 题材中 ≥2 板的票，按板数分层。"""
    return tools.ladder(_resolve_day(date), top_n)


@app.get('/tools/members', response_model=MembersOut,
         operation_id='get_members', tags=['tools'])
def get_members(
    theme: Annotated[str, Query(min_length=1, description='题材名，如 机器人')],
    date: DateQuery = '',
    window: Annotated[int, Query(ge=1, le=40,
                                 description='回看交易日数')] = 10,
):
    """某题材近 window 个交易日的涨停成员，按代码去重。"""
    day = _resolve_day(date)
    out = tools.members(theme, day, window)
    if not out['members']:
        raise HTTPException(
            status_code=404,
            detail=f'近 {window} 个交易日没有「{theme}」的涨停成员')
    return out


@app.get('/tools/summary', response_model=SummaryOut,
         operation_id='get_summary', tags=['tools'])
def get_summary(date: DateQuery = ''):
    """一次返回情绪、排名、天梯和 10 日涨跌，作为单次复盘的最小上下文。"""
    return tools.summary(_resolve_day(date))


def _range_call(fn, metric, start, end, days, *extra):
    try:
        out = fn(metric, *extra, start, end, days)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    if out is None:
        raise HTTPException(status_code=404, detail='该区间没有可用数据')
    return out


@app.get('/tools/series', response_model=SeriesOut,
         operation_id='get_series', tags=['tools'])
def get_series(
    metric: MetricQuery = 'sentiment',
    start: RangeQuery = '',
    end: RangeQuery = '',
    days: Annotated[int, Query(ge=0, le=250,
                               description='取区间内最后 N 个交易日')] = 0,
):
    """区间序列：逐交易日的情绪温度或涨停家数，附均值/极值/首尾变化。"""
    return _range_call(tools.series, metric, start, end, days)


@app.get('/tools/extremes', response_model=ExtremesOut,
         operation_id='get_extremes', tags=['tools'])
def get_extremes(
    metric: MetricQuery = 'sentiment',
    n: Annotated[int, Query(ge=1, le=50, description='返回几条')] = 5,
    order: Annotated[str, Query(pattern='^(top|bottom)$',
                                description='top=最热/最多；bottom=最冷/最少')] = 'bottom',
    start: RangeQuery = '',
    end: RangeQuery = '',
    days: Annotated[int, Query(ge=0, le=250,
                               description='取区间内最后 N 个交易日')] = 0,
):
    """区间极值：最热或最冷的 N 个交易日。"""
    return _range_call(tools.extremes, metric, start, end, days, n, order)


@app.get('/tools/stats', response_model=StatsOut,
         operation_id='get_stats', tags=['tools'])
def get_stats(
    metric: MetricQuery = 'sentiment',
    start: RangeQuery = '',
    end: RangeQuery = '',
    days: Annotated[int, Query(ge=0, le=250,
                               description='取区间内最后 N 个交易日')] = 0,
):
    """区间统计：均值、中位数、最小/最大和首尾变化。"""
    return _range_call(tools.stats, metric, start, end, days)


@app.get('/tools/theme_series', response_model=ThemeSeriesOut,
         operation_id='get_theme_series', tags=['tools'])
def get_theme_series(
    theme: Annotated[str, Query(min_length=1, description='题材名，如 机器人')],
    start: RangeQuery = '',
    end: RangeQuery = '',
    days: Annotated[int, Query(ge=0, le=250,
                               description='取区间内最后 N 个交易日')] = 0,
):
    """某题材区间内的每日涨停家数和最高板。"""
    try:
        out = tools.theme_series(theme, start, end, days)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    if out is None:
        raise HTTPException(status_code=404,
                            detail=f'「{theme}」在区间内没有数据')
    return out


@app.get('/tools/screen', response_model=ScreenOut,
         operation_id='get_screen', tags=['tools'])
def get_screen(
    date: DateQuery = '',
    boards_min: Annotated[int, Query(ge=1, le=20,
                                     description='最低板数')] = 1,
    seal_amount_min: Annotated[float, Query(ge=0,
                                            description='最低封单金额（元）')] = 0,
    theme: Annotated[str, Query(description='可选，限定题材')] = '',
):
    """按板数和封单金额筛选当日涨停股。"""
    return tools.screen(_resolve_day(date), boards_min, seal_amount_min, theme)


@app.get('/tools/ranking_diff', response_model=RankingDiffOut,
         operation_id='get_ranking_diff', tags=['tools'])
def get_ranking_diff(
    days: Annotated[int, Query(ge=2, le=60,
                               description='比较最近 N 个交易日')] = 3,
):
    """最近 N 个交易日题材排名变化。"""
    out = tools.ranking_diff(days)
    if out is None:
        raise HTTPException(status_code=404, detail='可用交易日不足')
    return out


@app.get('/tools/run_length', response_model=RunLengthOut,
         operation_id='get_run_length', tags=['tools'])
def get_run_length(
    metric: MetricQuery = 'sentiment',
    op: Annotated[str, Query(pattern='^(<|<=|>|>=|==|!=)$')] = '<',
    value: Annotated[float, Query(description='比较阈值')] = 50,
    end: DateQuery = '',
):
    """指标从最新交易日往前连续满足条件的天数。"""
    try:
        out = tools.run_length(metric, op, value,
                               _resolve_day(end) if end else '')
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    if out is None:
        raise HTTPException(status_code=404, detail='该区间没有可用数据')
    return out


@app.get('/tools/persistence', response_model=PersistenceOut,
         operation_id='get_persistence', tags=['tools'])
def get_persistence(
    days: Annotated[int, Query(ge=2, le=120, description='回看交易日数')] = 20,
    top: Annotated[int, Query(ge=1, le=20, description='前几名')] = 5,
    streak: Annotated[int, Query(ge=2, le=20, description='最少连续天数')] = 3,
):
    """连续至少 K 天进入前 top 名的题材。"""
    out = tools.persistence(days, top, streak)
    if out is None:
        raise HTTPException(status_code=404, detail='可用交易日不足')
    return out


@app.get('/chat/suggestions', response_model=SuggestionsOut, tags=['agent'])
def chat_suggestions():
    """按最新交易日数据生成首屏可问的问题。"""
    day = tools.latest_day()
    human = f'{day[:4]}-{day[4:6]}-{day[6:]}'
    s = tools.sentiment(day)
    r = tools.ranking(day)
    l = tools.ladder(day)
    questions = []
    if s:
        questions.append(f'{human} 的情绪温度是多少，处于什么档位？')
    if r.get('themes'):
        questions.append(f'{human} 涨停最多的题材是哪个？')
    if l.get('levels'):
        questions.append(f'{human} 连板天梯最高几板，是谁？')
    questions += [
        '最近 5 个交易日的情绪趋势如何？',
        '这两个月最冷的 5 天是哪几天？',
        f'近 20 日「机器人」涨停家数走势如何？',
    ]
    return {'latest_day': day, 'questions': questions[:6]}


@app.post('/chat', response_model=ChatOut, tags=['agent'])
def chat(body: ChatIn):
    """单轮对话：模型只调用只读工具，数字全部来自工具结果。"""
    try:
        agent_api_key()
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    try:
        out = agent_run(body.message.strip(), max_steps=body.max_steps)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f'Agent 调用失败：{exc}')
    steps = [{k: t.get(k) for k in
              ('step', 'tool', 'ok', 'latency_ms', 'error')}
             for t in out.get('trace') or []]
    return {'answer': out.get('answer') or '', 'steps': steps,
            'usage': out.get('usage') or {}, 'model': out.get('model') or '',
            'trace_id': out.get('trace_id'),
            'fallback': bool(out.get('fallback'))}
