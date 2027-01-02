# -*- coding: utf-8 -*-
"""只读工具层的 HTTP 契约（P1）。

启动：
    .venv/bin/uvicorn agent.api:app --port 8010

OpenAPI：
    http://127.0.0.1:8010/openapi.json
    http://127.0.0.1:8010/docs

边界：所有端点只读本地快照，不联网、不修改数据、不涉及交易。
"""
import hmac
import json
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

import httpx
from anyio import to_thread
from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import (FileResponse, JSONResponse,
                               StreamingResponse)
from opentelemetry.trace import Status, StatusCode

from . import (accounts, chart, conversations, daily_report,
               feedback_candidates, feedback_export, knowledge, profile,
               suggestions, tools)
from .agent import api_key as agent_api_key
from .agent import run as agent_run
from .agent import run_stream as agent_run_stream
from . import tracing as tracing_store
from .tracing import span, trace_id
from .schemas import (
    AdminCodeListOut,
    AdminQuestionsOut,
    AdminCodesIn,
    AdminCodesOut,
    AdminUsageOut,
    AuctionOut,
    BreadthOut,
    BreaksOut,
    CapBreadthOut,
    ChatIn,
    ChatOut,
    ConditionalOut,
    ConversationOut,
    DaysOut,
    DisclosuresOut,
    ExtremesOut,
    FeedbackIn,
    FeedbackOut,
    HealthOut,
    KnowledgeOut,
    LadderOut,
    LoginIn,
    LoginOut,
    MarketNewsOut,
    MarketReviewOut,
    MeOut,
    MembersOut,
    MoneyOut,
    PersistenceOut,
    PremiumOut,
    RankingDiffOut,
    RankingOut,
    ReasonsOut,
    RedeemIn,
    RedeemOut,
    RunLengthOut,
    ScreenOut,
    SentimentOut,
    SeriesOut,
    StatsOut,
    StockProfileOut,
    SuggestionsOut,
    TraceOut,
    SummaryOut,
    ThemeCompareOut,
    ThemeNewsOut,
    ThemeProfileOut,
    ThemeStrengthOut,
    ThemeSeriesOut,
    UserOut,
    WeekReviewOut,
)


def _warm_caches():
    day = tools.latest_day()
    tools.summary(day)


@asynccontextmanager
async def lifespan(_app):
    # 同步端点默认只有 40 个线程；压测 100 并发时会排队。
    to_thread.current_default_thread_limiter().total_tokens = 200
    # 抖音云：数据文件存在 MySQL，启动时落地到本地 data/
    try:
        from . import datastore
        result = datastore.materialize_if_configured()
        if result:
            print(f"[data] materialized {result['files']} files "
                  f"({result['bytes']} bytes) -> {result['target']}",
                  flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f'[data] materialize failed: {exc}', flush=True)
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
DOUYIN_APPID = os.environ.get('DOUYIN_APPID', 'tt53ec2551cda4fb7701')
REQUIRE_AUTH = os.environ.get('REQUIRE_AUTH', '0') == '1'
# 未登录用户的兜底限额：公开部署时按 IP 限制每日未命中缓存的提问数，防止陌生 IP 刷模型额度。
# 计数落在库里（ip_usage 表），重启和多 worker 都共享。
IP_DAILY = int(os.environ.get('IP_DAILY', '30'))
# 白名单 IP 不受每日限额（自用/运维），逗号分隔
IP_ALLOW = {x.strip() for x in (os.environ.get('IP_ALLOW') or '').split(',')
            if x.strip()}
# 页面上是否显示 trace：显式 SHOW_TRACE 优先，未设置时自用开、用户关
SHOW_TRACE = profile.trace_visible()


def _ip_quota(request: Request):
    if IP_DAILY <= 0:
        return
    host = request.client.host if request.client else 'unknown'
    if host in IP_ALLOW:
        return
    try:
        accounts.ip_take(accounts.today(), host, IP_DAILY)
    except ValueError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc


def _douyin_secret():
    secret = (os.environ.get('DOUYIN_APP_SECRET') or '').strip()
    if secret:
        return secret
    path = Path(os.environ.get('DOUYIN_APP_SECRET_FILE',
                               '~/.config/douyin/app_secret')).expanduser()
    if path.exists():
        secret = path.read_text(encoding='utf-8').strip()
        if secret:
            return secret
    raise RuntimeError('未配置抖音 AppSecret：设置 DOUYIN_APP_SECRET '
                       '或写入 ~/.config/douyin/app_secret')


def _douyin_openid(code):
    secret = _douyin_secret()
    resp = httpx.post(
        'https://developer.toutiao.com/api/apps/v2/jscode2session',
        json={'appid': DOUYIN_APPID, 'secret': secret, 'code': code},
        timeout=10)
    data = resp.json()
    payload = data.get('data') or {}
    if data.get('err_no') not in (0, None) or not payload.get('openid'):
        raise RuntimeError(data.get('err_tips') or data.get('errmsg')
                           or '抖音登录失败')
    return payload['openid']


def _token(request):
    auth = request.headers.get('authorization') or ''
    if auth.lower().startswith('bearer '):
        return auth[7:].strip()
    return (request.headers.get('x-user-token') or '').strip()


def _user_out(user):
    return {'id': user['id'], 'openid': user['openid'],
            'membership_until': user.get('membership_until') or '',
            'member': accounts.is_member(user)}


def _require_user(request):
    user = accounts.user_by_token(_token(request))
    if not user:
        raise HTTPException(status_code=401, detail='请先登录')
    return user


def _require_admin(request):
    expected = (os.environ.get('ADMIN_TOKEN') or '').strip()
    if not expected:
        raise HTTPException(status_code=503, detail='未配置 ADMIN_TOKEN')
    given = (request.headers.get('x-admin-token') or '').strip()
    if not hmac.compare_digest(given, expected):
        raise HTTPException(status_code=401, detail='管理令牌错误')


NO_CACHE = {'Cache-Control': 'no-cache, must-revalidate'}


@app.get('/', include_in_schema=False)
def root():
    return FileResponse(STATIC_DIR / 'index.html', headers=NO_CACHE)


@app.get('/static/{path:path}', include_in_schema=False)
def static_files(path: str):
    """静态资源每次重新校验，避免改完前端后浏览器一直用旧缓存。"""
    target = (STATIC_DIR / path).resolve()
    if STATIC_DIR.resolve() not in target.parents or not target.is_file():
        raise HTTPException(status_code=404, detail='Not Found')
    return FileResponse(target, headers=NO_CACHE)


@app.get('/health', response_model=HealthOut, tags=['meta'])
def health():
    """服务和数据是否可用：快照落后交易日 4 天以上判为 stale。"""
    return tools.health()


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


@app.get('/tools/premium', response_model=PremiumOut,
         operation_id='get_premium', tags=['tools'])
def get_premium(
    date: DateQuery = '',
    theme: Annotated[str, Query(description='可选，限定题材')] = '',
    top: Annotated[int, Query(ge=1, le=5,
                              description='最好/最差各返回几只')] = 3,
):
    """涨停次日表现：次日涨跌幅、上涨占比、晋级率。"""
    try:
        return tools.premium(_resolve_day(date) if date else '', theme, top)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get('/tools/theme_profile', response_model=ThemeProfileOut,
         operation_id='get_theme_profile', tags=['tools'])
def get_theme_profile(
    theme: Annotated[str, Query(min_length=1, description='题材名')],
    days: Annotated[int, Query(ge=2, le=120,
                               description='区间天数')] = 10,
    end: DateQuery = '',
):
    """题材档案：今日排名、区间走势、成员规模、资金净流入。"""
    try:
        return tools.theme_profile(theme, days, _resolve_day(end) if end else '')
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get('/tools/theme_strength', response_model=ThemeStrengthOut,
         operation_id='get_theme_strength', tags=['tools'])
def get_theme_strength(
    date: DateQuery = '',
    top_n: Annotated[int, Query(ge=1, le=20,
                                description='评分前几名题材')] = 10,
):
    """题材强度：涨停家数前 N 题材的 7 维评分。"""
    try:
        return tools.theme_strength(_resolve_day(date), top_n)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get('/tools/money_flow', response_model=MoneyOut,
         operation_id='get_money_flow', tags=['tools'])
def get_money_flow(
    date: DateQuery = '',
    theme: Annotated[str, Query(description='可选，限定题材')] = '',
    top: Annotated[int, Query(ge=1, le=20,
                              description='题材/个股各返回几条')] = 5,
):
    """当日涨停股的资金流向。"""
    try:
        return tools.money_flow(_resolve_day(date), theme, top)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get('/tools/theme_news', response_model=ThemeNewsOut,
         operation_id='get_theme_news', tags=['tools'])
def get_theme_news(
    theme: Annotated[str, Query(min_length=1, description='题材名')],
    date: DateQuery = '',
    days: Annotated[int, Query(ge=1, le=14,
                               description='回看自然日数（含截止日）')] = 3,
    limit: Annotated[int, Query(ge=1, le=10,
                                description='返回条数')] = 5,
    snippets: Annotated[int, Query(ge=0, le=8,
                                   description='正文片段条数')] = 2,
):
    """题材资讯缓存：标题、日期、媒体、原文链接、正文片段。"""
    try:
        return tools.theme_news(theme, _resolve_day(date), days, limit,
                                snippets)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get('/tools/week_review', response_model=WeekReviewOut,
         operation_id='get_week_review', tags=['tools'])
def get_week_review(
    end: DateQuery = '',
    days: Annotated[int, Query(ge=2, le=20,
                               description='回看交易日数')] = 5,
):
    """一周复盘：情绪/涨停统计、题材累计、最高板。"""
    try:
        return tools.week_review(end, days)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get('/tools/market_review', response_model=MarketReviewOut,
         operation_id='get_market_review', tags=['tools'])
def get_market_review(
    date: DateQuery = '',
    days: Annotated[int, Query(ge=1, le=7,
                               description='资讯回看自然日数')] = 3,
    limit: Annotated[int, Query(ge=1, le=20,
                                description='资讯条数')] = 8,
):
    """大盘复盘：行情结构 + 市场资讯。"""
    return tools.market_review(_resolve_day(date), days, limit)


@app.get('/tools/stock_dossier', tags=['tools'],
         operation_id='get_stock_dossier')
def get_stock_dossier(
    query: Annotated[str, Query(min_length=1,
                                description='6 位代码或股票名称')],
    date: DateQuery = '',
    days: Annotated[int, Query(ge=1, le=90,
                               description='公告/研报回看自然日')] = 30,
    news_days: Annotated[int, Query(ge=1, le=30,
                                    description='个股资讯回看自然日')] = 7,
):
    """个股档案聚合。"""
    try:
        return tools.stock_dossier(query, date, days, news_days)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get('/tools/stock_news', tags=['tools'],
         operation_id='get_stock_news')
def get_stock_news(
    query: Annotated[str, Query(min_length=1,
                                description='6 位代码或股票名称')],
    date: DateQuery = '',
    days: Annotated[int, Query(ge=1, le=30,
                               description='回看自然日数')] = 7,
    limit: Annotated[int, Query(ge=1, le=20,
                                description='返回条数')] = 8,
    snippets: Annotated[int, Query(ge=0, le=8,
                                   description='正文片段条数')] = 2,
):
    """涨停池个股的媒体资讯缓存。"""
    try:
        return tools.stock_news(query, date, days, limit, snippets)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get('/tools/market_news', response_model=MarketNewsOut,
         operation_id='get_market_news', tags=['tools'])
def get_market_news(
    date: DateQuery = '',
    days: Annotated[int, Query(ge=1, le=30,
                               description='回看自然日数')] = 3,
    limit: Annotated[int, Query(ge=1, le=20,
                                description='返回条数')] = 8,
    snippets: Annotated[int, Query(ge=0, le=8,
                                   description='正文片段条数')] = 2,
):
    """市场级资讯（A 股/大盘）缓存。"""
    try:
        return tools.market_news(date, days, limit, snippets)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get('/tools/disclosures', response_model=DisclosuresOut,
         operation_id='get_disclosures', tags=['tools'])
def get_disclosures(
    query: Annotated[str, Query(min_length=1,
                                description='代码、股票名称或题材')],
    date: DateQuery = '',
    days: Annotated[int, Query(ge=1, le=90,
                               description='回看自然日数')] = 30,
    limit: Annotated[int, Query(ge=1, le=20,
                                description='每类返回条数')] = 8,
    snippets: Annotated[int, Query(ge=0, le=8,
                                   description='正文片段条数')] = 3,
    announcement_type: Annotated[str, Query(
        description='公告类型：调研/问询/增减持/回购/诉讼/业绩/解禁/重组/异常波动')] = '',
):
    """个股或题材的公告与研报缓存。"""
    try:
        return tools.disclosures(query, date, days, limit, snippets,
                                 announcement_type)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get('/tools/limitup_attribution', tags=['tools'],
         operation_id='get_limitup_attribution')
def get_limitup_attribution(
    date: DateQuery = '',
    stock: str = '',
    theme: str = '',
    top: Annotated[int, Query(ge=1, le=20,
                              description='最多返回几张卡')] = 10,
):
    """涨停归因卡：封板、公告、资讯时间线和同题材对照。"""
    try:
        return tools.limitup_attribution(date, stock, theme, top)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get('/tools/knowledge', response_model=KnowledgeOut,
         operation_id='get_knowledge', tags=['tools'])
def get_knowledge(
    query: Annotated[str, Query(min_length=1, description='口径或概念')],
):
    """口径知识库检索。"""
    hits = knowledge.search(query)
    if not hits:
        raise HTTPException(status_code=404, detail='知识库没有收录这个概念')
    return {'query': query, 'hits': hits}


@app.get('/tools/cap_breadth', response_model=CapBreadthOut,
         operation_id='get_cap_breadth', tags=['tools'])
def get_cap_breadth(date: DateQuery = ''):
    """按流通市值分档的涨停结构。"""
    try:
        return tools.cap_breadth(_resolve_day(date))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get('/tools/reasons', response_model=ReasonsOut,
         operation_id='get_reasons', tags=['tools'])
def get_reasons(
    date: DateQuery = '',
    top: Annotated[int, Query(ge=1, le=30,
                              description='返回前几个标签')] = 10,
    min_count: Annotated[int, Query(ge=1, le=50,
                                    description='最少出现次数')] = 1,
):
    """当日涨停原因词频。"""
    try:
        return tools.reasons(_resolve_day(date), top, min_count)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get('/tools/classification', operation_id='get_classification',
         tags=['tools'])
def get_classification(
    date: DateQuery = '',
    query: str = '',
    limit: Annotated[int, Query(ge=1, le=50,
                               description='返回个股数')] = 10,
):
    """归类依据：股票/题材为什么归到这个题材。"""
    try:
        return tools.classification(_resolve_day(date), query, limit)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get('/tools/theme_compare', response_model=ThemeCompareOut,
         operation_id='get_theme_compare', tags=['tools'])
def get_theme_compare(
    theme_a: Annotated[str, Query(min_length=1, description='第一个题材')],
    theme_b: Annotated[str, Query(min_length=1, description='第二个题材')],
    days: Annotated[int, Query(ge=2, le=120,
                               description='比较最近 N 个交易日')] = 10,
    end: DateQuery = '',
):
    """两个题材横向对比。"""
    try:
        return tools.compare_themes(theme_a, theme_b, days,
                                    _resolve_day(end) if end else '')
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get('/tools/conditional', response_model=ConditionalOut,
         operation_id='get_conditional', tags=['tools'])
def get_conditional(
    metric: Annotated[str, Query(description='条件指标：sentiment/limit_up_count')] = 'sentiment',
    op: Annotated[str, Query(pattern='^(<|>|<=|>=)$',
                             description='比较符')] = '<',
    value: Annotated[float, Query(description='比较的数值')] = 20,
    target: Annotated[str, Query(description='次日目标指标')] = 'limit_up_count',
    days: Annotated[int, Query(ge=20, le=500,
                               description='回看最近 N 个交易日')] = 250,
    end: DateQuery = '',
):
    """历史同条件统计：满足条件的日子，次日目标指标的分布。"""
    try:
        return tools.conditional(metric, op, value, target, days,
                                 _resolve_day(end) if end else '')
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get('/tools/breaks', response_model=BreaksOut,
         operation_id='get_breaks', tags=['tools'])
def get_breaks(
    date: DateQuery = '',
    theme: Annotated[str, Query(description='可选，限定题材')] = '',
    min_opens: Annotated[int, Query(ge=1, le=50,
                                    description='最少开板次数')] = 1,
):
    """当日炸板池与炸板率。"""
    try:
        return tools.breaks(_resolve_day(date), theme, min_opens)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get('/tools/auction', response_model=AuctionOut,
         operation_id='get_auction', tags=['tools'])
def get_auction(date: DateQuery = ''):
    """当日集合竞价概览。"""
    try:
        return tools.auction(_resolve_day(date))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.get('/tools/stock_profile', response_model=StockProfileOut,
         operation_id='get_stock_profile', tags=['tools'])
def get_stock_profile(
    query: Annotated[str, Query(min_length=1, description='6 位代码或股票名称')],
    n: Annotated[int, Query(ge=1, le=30,
                            description='返回最近几次涨停')] = 10,
):
    """个股涨停档案：涨停次数、最高板、最近涨停与次日表现。"""
    try:
        return tools.stock_profile(query, n)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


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


@app.post('/auth/douyin', response_model=LoginOut, tags=['auth'])
def auth_douyin(body: LoginIn):
    """小程序 tt.login 的 code 换 openid，签发会话 token。"""
    try:
        openid = _douyin_openid(body.code)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f'抖音登录失败：{exc}')
    token, user = accounts.login(openid)
    return {'token': token, 'user': _user_out(user),
            'quota': accounts.quota(user)}


@app.get('/auth/me', response_model=MeOut, tags=['auth'])
def auth_me(request: Request):
    user = _require_user(request)
    return {'user': _user_out(user), 'quota': accounts.quota(user)}


@app.post('/auth/redeem', response_model=RedeemOut, tags=['auth'])
def auth_redeem(body: RedeemIn, request: Request):
    user = _require_user(request)
    until, err = accounts.redeem(body.code, user)
    if err:
        raise HTTPException(status_code=400, detail=err)
    user = accounts.user_by_id(user['id'])
    return {'membership_until': until, 'member': True,
            'quota': accounts.quota(user), 'message': '兑换成功'}


@app.get('/admin/feedback/summary', tags=['admin'])
def admin_feedback_summary(request: Request,
                           days: Annotated[int, Query(ge=1, le=365)] = 7):
    _require_admin(request)
    return accounts.feedback_summary(days)


@app.get('/admin/feedback', tags=['admin'])
def admin_feedback(request: Request,
                   days: Annotated[int, Query(ge=1, le=365)] = 7,
                   limit: Annotated[int, Query(ge=1, le=500)] = 50):
    _require_admin(request)
    return {'items': accounts.feedback_list(days, limit)}


@app.get('/admin/feedback/export', tags=['admin'])
def admin_feedback_export(request: Request,
                          days: Annotated[int, Query(ge=1, le=365)] = 30,
                          limit: Annotated[int, Query(ge=1, le=500)] = 200):
    _require_admin(request)
    data = feedback_export.build(days, limit)
    day = (data.get('generated_at') or '')[:10]
    return Response(
        content=feedback_export.markdown(data),
        media_type='text/markdown; charset=utf-8',
        headers={'Content-Disposition':
                 f'attachment; filename="feedback-{day}.md"'})


@app.get('/admin/feedback/candidates', tags=['admin'])
def admin_feedback_candidates(
    request: Request,
    days: Annotated[int, Query(ge=1, le=365)] = 30,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
):
    _require_admin(request)
    data = feedback_candidates.build(days, limit)
    day = (data.get('generated_at') or '')[:10]
    return Response(
        content=feedback_candidates.markdown(data),
        media_type='text/markdown; charset=utf-8',
        headers={'Content-Disposition':
                 f'attachment; filename="feedback-candidates-{day}.md"'})


@app.get('/admin/questions', response_model=AdminQuestionsOut,
         tags=['admin'])
def admin_questions(
    request: Request,
    day: str = '',
    status: str = '',
    limit: Annotated[int, Query(ge=1, le=500,
                                description='返回条数')] = 100,
):
    """最近的真实提问，含用了哪些工具和结果状态。"""
    _require_admin(request)
    d = day or accounts.today()
    return {'day': d, 'rows': accounts.recent_questions(d, limit, status)}


@app.get('/admin/questions/summary', tags=['admin'])
def admin_question_summary(
    request: Request,
    days: Annotated[int, Query(ge=1, le=90,
                               description='统计最近 N 天')] = 7,
):
    """按天汇总提问：状态分布、热门工具、重复问题、能力缺口关键词。"""
    _require_admin(request)
    return accounts.question_summary(days)


@app.post('/admin/codes', response_model=AdminCodesOut, tags=['admin'])
def admin_create_codes(body: AdminCodesIn, request: Request):
    """批量生成兑换码（需要 X-Admin-Token）。"""
    _require_admin(request)
    return {'codes': accounts.create_codes(body.count, body.days, body.note)}


@app.get('/admin/codes', response_model=AdminCodeListOut, tags=['admin'])
def admin_list_codes(
    request: Request,
    limit: Annotated[int, Query(ge=1, le=500, description='返回条数')] = 100,
):
    """查看最近生成的兑换码与使用状态。"""
    _require_admin(request)
    return {'codes': accounts.list_codes(limit)}


@app.get('/admin/usage/summary', tags=['admin'])
def admin_usage_range_summary(
    request: Request,
    days: Annotated[int, Query(ge=1, le=90,
                               description='统计最近 N 天')] = 7,
):
    """最近 N 天用量汇总：请求、tokens、缓存命中、P95、热门工具。"""
    _require_admin(request)
    return accounts.usage_range_summary(days)


@app.get('/admin/usage', response_model=AdminUsageOut, tags=['admin'])
def admin_usage(request: Request, day: str = ''):
    """按用户汇总某日的请求、tokens 和缓存命中。"""
    _require_admin(request)
    d = day or accounts.today()
    rows = accounts.usage_summary(d)
    return {'day': d, 'rows': rows,
            'total_requests': sum(int(r['n'] or 0) for r in rows),
            'total_tokens': sum(int(r['tokens'] or 0) for r in rows),
            'cache_hits': sum(int(r['cached'] or 0) for r in rows)}


def _conversation(body, user):
    """用传入的会话 ID；不存在或没传就新建一个。"""
    cid = (body.conversation_id or '').strip()
    if cid and conversations.exists(cid):
        return cid
    return conversations.create(user['id'] if user else None)


def _history_for(cid, body):
    """优先用服务端会话历史；旧客户端只传 history 时兼容。"""
    rows = conversations.recent(cid, 8)
    if rows:
        return [{'role': r['role'], 'content': (r['content'] or '')[:2000]}
                for r in rows]
    return _history_of(body)


def _save_turn(cid, user, question, answer, day=''):
    uid = user['id'] if user else None
    conversations.append(cid, 'user', question, user_id=uid, day=day)
    conversations.append(cid, 'assistant', answer, day=day)


def _history_of(body):
    """追问历史：最多 8 轮，每轮截断到 2000 字，避免把长回答整段塞回模型。"""
    return [{'role': turn.role, 'content': turn.content[:2000]}
            for turn in body.history][-8:]


def _sse(event):
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


@app.post('/chat/stream', tags=['agent'])
def chat_stream(body: ChatIn, request: Request):
    """流式对话（SSE）：先推进度和片段，最后一条 done 带完整结果与图表。"""
    user = accounts.user_by_token(_token(request))
    if REQUIRE_AUTH and not user:
        raise HTTPException(status_code=401, detail='请先登录')
    try:
        day = tools.latest_day()
    except Exception:  # 无数据环境（CI）
        day = ''
    cid = _conversation(body, user)
    history = _history_for(cid, body)

    def gen():
        cache_history = accounts.cache_history(body.message, history)
        cached = accounts.cache_get(body.message, day, cache_history)
        if cached:
            accounts.log_usage(user['id'] if user else None, body.message,
                               0, True, 0, status='cached')
            _save_turn(cid, user, body.message, cached['answer'], day)
            yield _sse({'type': 'done', 'answer': cached['answer'],
                        'steps': cached['steps'], 'usage': cached['usage'],
                        'model': 'cache', 'trace_id': None, 'fallback': False,
                        'cached': True,
                        'quota': accounts.quota(user) if user else None,
                        'chart': None, 'conversation_id': cid})
            return
        if user:
            quota = accounts.quota(user)
            if quota['remaining'] <= 0:
                yield _sse({'type': 'error',
                            'detail': f'今日额度已用完（{quota["limit"]} 次），明天再来'})
                return
        else:
            try:
                _ip_quota(request)
            except HTTPException as exc:
                yield _sse({'type': 'error', 'detail': exc.detail})
                return
        try:
            agent_api_key()
        except RuntimeError as exc:
            yield _sse({'type': 'error', 'detail': str(exc)})
            return

        started = time.perf_counter()
        steps, done = [], None
        try:
            for event in agent_run_stream(body.message.strip(),
                                          max_steps=body.max_steps,
                                          history=history):
                if event['type'] == 'step':
                    steps.append({k: event.get(k) for k in
                                  ('step', 'tool', 'ok', 'latency_ms', 'error')})
                    yield _sse(event)
                elif event['type'] == 'delta':
                    yield _sse(event)
                elif event['type'] == 'done':
                    done = event
        except RuntimeError as exc:
            accounts.log_usage(user['id'] if user else None, body.message,
                               0, False, 0, status='error')
            yield _sse({'type': 'error', 'detail': str(exc)})
            return
        except Exception as exc:  # noqa: BLE001
            accounts.log_usage(user['id'] if user else None, body.message,
                               0, False, 0, status='error')
            yield _sse({'type': 'error', 'detail': f'Agent 调用失败：{exc}'})
            return
        if not done:
            accounts.log_usage(user['id'] if user else None, body.message,
                               0, False, 0, status='error')
            yield _sse({'type': 'error', 'detail': '没有拿到回答'})
            return

        answer = done.get('answer') or ''
        usage = done.get('usage') or {}
        elapsed = (time.perf_counter() - started) * 1000
        if not done.get('fallback'):
            accounts.cache_put(body.message, day, answer, steps, usage,
                               history=cache_history)
        accounts.log_usage(user['id'] if user else None, body.message,
                           usage.get('total_tokens', 0), False, elapsed,
                           tools=','.join(s['tool'] for s in steps),
                           status='fallback' if done.get('fallback') else 'ok')
        _save_turn(cid, user, body.message, answer, day)
        yield _sse({'type': 'done', 'answer': answer, 'steps': steps,
                    'usage': usage, 'model': done.get('model') or '',
                    'trace_id': done.get('trace_id') if SHOW_TRACE else None,
                    'fallback': bool(done.get('fallback')), 'cached': False,
                    'quota': accounts.quota(user) if user else None,
                    'chart': chart.build(done.get('trace')),
                    'conversation_id': cid})

    return StreamingResponse(
        gen(), media_type='text/event-stream',
        headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'})


@app.get('/conversations', tags=['agent'])
def list_conversations(
    request: Request,
    limit: Annotated[int, Query(ge=1, le=100, description='返回条数')] = 20,
):
    """登录用户的最近会话列表；未登录返回空（会话 ID 本身即凭证）。"""
    user = accounts.user_by_token(_token(request))
    if not user:
        return {'conversations': []}
    return {'conversations': conversations.list_for_user(user['id'], limit)}


@app.get('/conversations/{cid}', response_model=ConversationOut, tags=['agent'])
def get_conversation(cid: str):
    """按会话 ID 取消息列表（ID 不可猜，作为访问凭证）。"""
    if not conversations.exists(cid):
        raise HTTPException(status_code=404, detail='会话不存在')
    rows = conversations.list_messages(cid)
    title = rows[0]['content'][:40] if rows else ''
    return {'id': cid, 'title': title, 'messages': rows}


@app.delete('/conversations/{cid}', tags=['agent'])
def delete_conversation(cid: str):
    """删除会话及其消息（前端清空对话用）。"""
    conversations.delete(cid)
    return {'deleted': True, 'id': cid}


@app.get('/trace/{trace_id}', response_model=TraceOut, tags=['meta'])
def get_trace(trace_id: str):
    """按 trace_id 返回这次请求的全部 span（页面点 trace 时用）。"""
    if not SHOW_TRACE:
        raise HTTPException(status_code=404, detail='未开启 trace 查看')
    spans = tracing_store.load_trace(trace_id)
    if spans is None:
        raise HTTPException(status_code=400, detail='trace_id 格式不对')
    if not spans:
        raise HTTPException(status_code=404, detail='没有找到这条 trace')
    return {'trace_id': trace_id, 'spans': spans}


@app.get('/reports', tags=['agent'])
def list_reports(
    limit: Annotated[int, Query(ge=1, le=120, description='返回最近几份')] = 30,
):
    """历史复盘报告列表。"""
    return {'reports': daily_report.list_recent(limit)}


@app.get('/report/{name}', tags=['agent'])
def download_report(name: str):
    """下载某天的复盘报告（Markdown）。"""
    day = name[:-3] if name.endswith('.md') else name
    data = daily_report.get(day)
    if not data:
        raise HTTPException(status_code=404, detail='这一天的复盘还没生成')
    return Response(content=data['answer'],
                    media_type='text/markdown; charset=utf-8',
                    headers={'Content-Disposition':
                             f'attachment; filename="review-{day}.md"'})


@app.get('/report', tags=['agent'])
def get_daily_report(date: DateQuery = ''):
    """当日复盘报告（收盘后由定时任务生成）；没生成返回 404。"""
    day = _resolve_day(date)
    data = daily_report.get(day)
    if not data:
        raise HTTPException(status_code=404, detail='这一天的复盘还没生成')
    return data


@app.get('/chat/suggestions', response_model=SuggestionsOut, tags=['agent'])
def chat_suggestions():
    """按最新交易日数据生成首屏可问的问题。"""
    return suggestions.build()


@app.post('/feedback', response_model=FeedbackOut, tags=['agent'])
def post_feedback(body: FeedbackIn, request: Request):
    """回答反馈：匿名也可提交，有登录态时记到用户名下。"""
    if body.rating not in (1, -1):
        raise HTTPException(status_code=422, detail='rating 必须是 1 或 -1')
    user = accounts.user_by_token(_token(request))
    fid = accounts.feedback_put(
        body.trace_id, body.question, body.answer, body.rating,
        body.comment, user['id'] if user else None, body.source)
    return {'ok': True, 'id': fid}


@app.post('/chat', response_model=ChatOut, tags=['agent'])
def chat(body: ChatIn, request: Request):
    """单轮或追问：先查缓存与额度，再调用只读工具；数字全部来自工具结果。"""
    user = accounts.user_by_token(_token(request))
    if REQUIRE_AUTH and not user:
        raise HTTPException(status_code=401, detail='请先登录')
    try:
        day = tools.latest_day()
    except Exception:  # 无数据环境（CI）仍允许跑契约测试
        day = ''
    cid = _conversation(body, user)
    history = _history_for(cid, body)

    cache_history = accounts.cache_history(body.message, history)
    cached = accounts.cache_get(body.message, day, cache_history)
    if cached:
        accounts.log_usage(user['id'] if user else None, body.message,
                           0, True, 0, status='cached')
        _save_turn(cid, user, body.message, cached['answer'], day)
        return {'answer': cached['answer'], 'steps': cached['steps'],
                'usage': cached['usage'], 'model': 'cache',
                'trace_id': None, 'fallback': False, 'cached': True,
                'quota': accounts.quota(user) if user else None,
                'conversation_id': cid}

    if user:
        q = accounts.quota(user)
        if q['remaining'] <= 0:
            raise HTTPException(
                status_code=429,
                detail=f'今日额度已用完（{q["limit"]} 次），明天再来或升级会员')
    else:
        _ip_quota(request)

    try:
        agent_api_key()
    except RuntimeError as exc:
        accounts.log_usage(user['id'] if user else None, body.message,
                           0, False, 0, status='error')
        raise HTTPException(status_code=503, detail=str(exc))
    started = time.perf_counter()
    try:
        out = agent_run(body.message.strip(), max_steps=body.max_steps,
                        history=history)
    except RuntimeError as exc:
        accounts.log_usage(user['id'] if user else None, body.message,
                           0, False, 0, status='error')
        raise HTTPException(status_code=503, detail=str(exc))
    except Exception as exc:  # noqa: BLE001
        accounts.log_usage(user['id'] if user else None, body.message,
                           0, False, 0, status='error')
        raise HTTPException(status_code=502, detail=f'Agent 调用失败：{exc}')
    elapsed = (time.perf_counter() - started) * 1000
    steps = [{k: t.get(k) for k in
              ('step', 'tool', 'ok', 'latency_ms', 'error')}
             for t in out.get('trace') or []]
    answer = out.get('answer') or ''
    usage = out.get('usage') or {}
    if not out.get('fallback'):
        accounts.cache_put(body.message, day, answer, steps, usage,
                           history=cache_history)
    accounts.log_usage(user['id'] if user else None, body.message,
                       usage.get('total_tokens', 0), False, elapsed,
                       tools=','.join(s['tool'] for s in steps),
                       status='fallback' if out.get('fallback') else 'ok')
    _save_turn(cid, user, body.message, answer, day)
    return {'answer': answer, 'steps': steps, 'usage': usage,
            'model': out.get('model') or '',
            'trace_id': out.get('trace_id') if SHOW_TRACE else None,
            'fallback': bool(out.get('fallback')), 'cached': False,
            'quota': accounts.quota(user) if user else None,
            'chart': chart.build(out.get('trace')),
            'conversation_id': cid}


def _drop_disallowed_tool_routes():
    """PROFILE=user 时，未开放的工具连路由都不注册（404，而不是 403）。"""
    from .tool_specs import ALL_TOOLS
    allowed = {t['function']['name'] for t in ALL_TOOLS
               if profile.is_allowed(t['function']['name'])}
    app.router.routes = [
        r for r in app.router.routes
        if not (getattr(r, 'path', '').startswith('/tools/')
                and getattr(r, 'name', '') not in allowed)
    ]


_drop_disallowed_tool_routes()
