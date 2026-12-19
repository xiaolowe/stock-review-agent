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
from typing import Annotated

from anyio import to_thread
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse, RedirectResponse
from opentelemetry.trace import Status, StatusCode

from . import tools
from .tracing import span, trace_id
from .schemas import (
    BreadthOut,
    DaysOut,
    HealthOut,
    LadderOut,
    MembersOut,
    RankingOut,
    SentimentOut,
    SummaryOut,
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


@app.get('/', include_in_schema=False)
def root():
    return RedirectResponse('/docs')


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
