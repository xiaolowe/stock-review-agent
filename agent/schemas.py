# -*- coding: utf-8 -*-
"""Pydantic 契约：FastAPI 的响应模型，也是后续 LLM 工具 schema 的来源。"""
from pydantic import BaseModel, Field


class FeedbackIn(BaseModel):
    rating: int = Field(ge=-1, le=1, description='1 有帮助，-1 没帮助')
    question: str = Field(default='', max_length=500)
    answer: str = Field(default='', max_length=8000)
    comment: str = Field(default='', max_length=500)
    trace_id: str = Field(default='', max_length=64)
    source: str = Field(default='web', max_length=16)


class FeedbackOut(BaseModel):
    ok: bool
    id: int


class DaysOut(BaseModel):
    days: list[str] = Field(description='有涨停快照的交易日，YYYYMMDD 升序')


class SentimentOut(BaseModel):
    date: str = Field(description='交易日 YYYYMMDD')
    score: float = Field(description='情绪温度 0-100')
    label: str = Field(description='档位：冰点/低迷/温和/活跃/亢奋')
    percentile: float = Field(description='近一年分位 0-100')


class RankTheme(BaseModel):
    theme: str
    count: int = Field(description='当日该题材涨停家数')
    max_board: int = Field(description='题材内最高板数')


class RankingOut(BaseModel):
    date: str
    total_limit_up: int = Field(description='当日涨停总数，含未归类')
    themes: list[RankTheme] = Field(description='按家数、最高板、名称排序')


class BreadthTheme(BaseModel):
    theme: str
    n: int = Field(description='近 10 日成员数')
    up: int = Field(description='当日涨幅 >5% 家数')
    down: int = Field(description='当日涨幅 <-5% 家数')
    net: int = Field(description='up - down')
    avg: float | None = Field(description='成员平均涨幅，无覆盖时为 null')
    covered: int = Field(description='有涨幅数据的成员数')


class BreadthOut(BaseModel):
    date: str
    window: list[str] = Field(description='统计窗口，近 10 个交易日，不含当天')
    members: int = Field(description='窗口内成员总数')
    covered: int = Field(description='有涨幅数据的成员数')
    up5: int
    down5: int
    themes: list[BreadthTheme]


class LadderStock(BaseModel):
    code: str
    name: str
    theme: str
    boards: int = Field(description='N天M板中的 M；断板反包也按 M 计')
    first_time: str = Field(description='首次封板时间 HH:MM:SS')


class LadderLevel(BaseModel):
    label: str = Field(description='原始涨停高度，如 9天5板、3天3板')
    boards: int
    stocks: list[LadderStock]


class LadderOut(BaseModel):
    date: str
    levels: list[LadderLevel] = Field(description='只含前 top_n 题材中 ≥2 板的票')


class MemberStock(BaseModel):
    code: str
    name: str
    last_date: str = Field(description='窗口内最后一次涨停日期')
    high_days: str = Field(description='当时涨停高度，如 首板、5天3板')


class MembersOut(BaseModel):
    date: str
    theme: str
    window: list[str]
    members: list[MemberStock] = Field(description='按代码升序、已去重')


class SeriesPoint(BaseModel):
    date: str
    value: float = Field(description='情绪温度分数或涨停家数')
    label: str | None = Field(default=None, description='情绪档位；涨停家数时为 null')
    percentile: float | None = Field(default=None, description='近一年分位；涨停家数时为 null')


class SeriesStats(BaseModel):
    mean: float
    median: float
    min: float
    max: float
    change: float = Field(description='最后一个点减第一个点')


class SeriesOut(BaseModel):
    metric: str
    name: str = Field(description='指标中文名')
    unit: str
    start: str
    end: str
    n: int = Field(description='有效点数（无数据的交易日会被跳过）')
    points: list[SeriesPoint]
    stats: SeriesStats


class ExtremesOut(BaseModel):
    metric: str
    name: str
    unit: str
    order: str = Field(description='top=最热/最多；bottom=最冷/最少')
    n: int
    start: str = Field(description='查询区间的第一个交易日')
    end: str = Field(description='查询区间的最后一个交易日')
    points: list[SeriesPoint]


class StatsOut(BaseModel):
    metric: str
    name: str
    unit: str
    start: str
    end: str
    n: int
    mean: float
    median: float
    min: float
    max: float
    change: float


class ThemePoint(BaseModel):
    date: str
    value: int = Field(description='当日该题材涨停家数')
    max_board: int = Field(description='当日该题材最高板数')


class ThemeSeriesOut(BaseModel):
    theme: str
    query: str
    start: str
    end: str
    n: int
    points: list[ThemePoint]
    stats: SeriesStats
    top_days: list[ThemePoint] = Field(description='涨停家数最高的几天')


class ScreenStock(BaseModel):
    code: str
    name: str
    theme: str
    boards: int
    streak: str = Field(description='原始涨停高度，如 4天3板')
    seal_amount: int = Field(description='封单金额（元）')
    first_time: str


class ScreenOut(BaseModel):
    date: str
    filters: dict
    n: int
    stocks: list[ScreenStock]


class ThemeProfileOut(BaseModel):
    date: str
    theme: str
    query: str
    today: dict = Field(description='count/rank/max_boards')
    window: dict = Field(description='start/end/days')
    total: int
    avg: float
    max_day: dict = Field(description='date/count')
    member_count: int = Field(description='近 10 日成员数')
    top5_streak: int = Field(description='连续进前五的天数')
    money: dict | None = Field(default=None, description='total_net/covered')
    points: list[dict]


class ThemeStrengthItem(BaseModel):
    theme: str
    rank: int
    count_rank: int
    score: float
    score_int: int
    level: str = Field(description='强/中/弱')
    count: int
    max_board: int
    ladder2: int = Field(description='2 板及以上家数')
    breadth: dict | None = Field(default=None, description='up5/down5/covered')
    persist_days: int
    persist_window: int
    net: int | None = Field(default=None, description='当日涨停股净流入（元）')
    breaks: int
    parts: dict = Field(description='7 项得分')
    missing: list[str] = Field(default_factory=list)


class ThemeStrengthOut(BaseModel):
    date: str
    weights: dict
    themes: list[ThemeStrengthItem]


class MoneyStock(BaseModel):
    code: str
    name: str
    theme: str
    net: int = Field(description='主力净流入（元）')
    rate: float = Field(description='净流入率（%）')
    change: float = Field(description='当日涨跌幅（%）')


class MoneyTheme(BaseModel):
    theme: str
    net: int
    n: int


class MoneyOut(BaseModel):
    date: str
    theme: str = ''
    n: int = Field(description='当日涨停家数')
    covered: int = Field(description='其中有资金流数据的家数')
    total_net: int
    themes: list[MoneyTheme]
    best: list[MoneyStock]
    worst: list[MoneyStock]


class KnowledgeHit(BaseModel):
    id: str
    title: str
    text: str


class KnowledgeOut(BaseModel):
    query: str
    hits: list[KnowledgeHit]


class NewsItem(BaseModel):
    date: str
    title: str
    media: str = ''
    url: str
    digest: str = ''


class ThemeNewsOut(BaseModel):
    theme: str = Field(description='匹配到的正式题材名；没匹配到为空')
    keyword: str = Field(description='资讯缓存里的关键词')
    query: str
    date: str
    days: int
    window: dict = Field(description='start/end')
    count: int = Field(description='窗口内去噪去重后的条数')
    items: list[NewsItem]
    available: list[str] = Field(description='窗口内有资讯的题材关键词')
    snippets: list[dict] = Field(default_factory=list,
                                description='新闻正文相关片段')
    snippet_count: int = 0


class MarketNewsOut(BaseModel):
    date: str
    days: int
    window: dict = Field(description='start/end')
    count: int
    items: list[NewsItem]
    snippets: list[dict] = Field(default_factory=list,
                                description='新闻正文相关片段')
    snippet_count: int = 0


class DisclosuresOut(BaseModel):
    query: str
    type: str = Field(description='stock 或 theme')
    theme: str = ''
    stock: str = ''
    date: str
    days: int
    window: dict = Field(description='start/end')
    stocks: int = Field(description='涉及的缓存股票数')
    count: int = Field(description='窗口内公告+研报总条数')
    announcement_type: str = ''
    announcement_types: dict = Field(default_factory=dict,
                                     description='公告类型计数')
    announcement_count: int = 0
    announcements: list[dict]
    reports: list[dict]
    industry_reports: list[dict]
    snippets: list[dict] = Field(default_factory=list,
                                description='正文相关片段，带原文链接')
    snippet_count: int = 0


class CapBucket(BaseModel):
    label: str
    n: int
    max_boards: int
    stocks: list[str]


class CapBreadthOut(BaseModel):
    date: str
    total: int
    covered: int
    unknown: list[str]
    buckets: list[CapBucket]


class ReasonTag(BaseModel):
    tag: str
    count: int
    stocks: list[str]


class ReasonsOut(BaseModel):
    date: str
    n: int = Field(description='当日涨停家数')
    tag_total: int = Field(description='标签出现总次数')
    tag_unique: int = Field(default=0, description='去重后的标签数')
    min_count: int = Field(default=1, description='过滤阈值')
    tags: list[ReasonTag]


class ThemeCompareItem(BaseModel):
    theme: str
    total: int = Field(description='区间涨停家数总和')
    avg: float
    max_boards: int
    best_day: str
    best_count: int
    counts: list[int]


class ThemeCompareOut(BaseModel):
    start: str
    end: str
    days: int
    themes: list[ThemeCompareItem]


class ConditionalExample(BaseModel):
    date: str = Field(description='满足条件的交易日')
    value: float = Field(description='条件指标当日值')
    next_date: str
    next_value: float = Field(description='次日目标指标值')
    next_change: float


class ConditionalOut(BaseModel):
    metric: str
    metric_name: str
    op: str
    value: float
    target: str
    target_name: str
    unit: str
    window: dict
    n: int = Field(description='满足条件的交易日数（样本量）')
    next_mean: float
    next_median: float
    next_min: float
    next_max: float
    change_mean: float = Field(description='次日目标指标相对当日的平均变化')
    up_ratio: float = Field(description='次日目标指标上升的占比（%）')
    examples: list[ConditionalExample]


class BreakStock(BaseModel):
    code: str
    name: str
    theme: str
    opens: int = Field(description='开板次数')
    first_seal: str
    last_seal: str
    change: float | None = None


class BreaksOut(BaseModel):
    date: str
    theme: str = ''
    n: int = Field(description='炸板股数')
    limit_up: int = Field(description='当日涨停股数')
    break_ratio: float | None = Field(description='炸板率（%）= 炸板/(炸板+涨停)')
    by_theme: list[tuple[str, int]]
    stocks: list[BreakStock]


class AuctionTop(BaseModel):
    code: str
    name: str
    change: float
    amount_wan: float


class AuctionOut(BaseModel):
    date: str
    n: int = Field(description='参与竞价统计的股票数（剔除新股）')
    up: int
    down: int
    up_ratio: float = Field(description='高开占比（%）')
    avg_change: float = Field(description='平均竞价涨幅（%）')
    limit_up_at_auction: int = Field(description='竞价即涨停家数')
    top_amount: list[AuctionTop]


class StockEvent(BaseModel):
    date: str
    boards: int
    streak: str = Field(description='原始涨停高度，如 3天3板')
    theme: str
    seal_time: str
    seal_amount: int = Field(description='封单金额（元）')
    next_change: float | None = Field(description='次日涨跌幅（%），无数据为 null')
    next_again: bool = Field(description='次日是否继续涨停')


class StockProfileOut(BaseModel):
    code: str
    name: str
    limit_up_count: int = Field(description='历史涨停次数')
    max_boards: int
    themes: list[str]
    last_date: str
    recent: list[StockEvent]
    next_avg_change: float | None = Field(description='近几次涨停的次日平均涨跌幅（%）')
    next_up_ratio: float | None = Field(description='次日上涨占比（%）')


class PremiumStock(BaseModel):
    code: str
    name: str
    theme: str
    boards: int
    change: float | None = Field(description='次日涨跌幅（%），无数据为 null')
    again: bool = Field(description='次日是否继续涨停')


class PremiumOut(BaseModel):
    date: str = Field(description='涨停日')
    next_date: str = Field(description='次日（资金流数据日）')
    theme: str = Field(description='限定题材；空表示全市场')
    n: int = Field(description='涨停股数')
    covered: int = Field(description='有次日涨跌幅数据的只数')
    avg_change: float | None = Field(description='次日平均涨跌幅（%）')
    median_change: float | None
    up: int
    down: int
    up_ratio: float | None = Field(description='上涨占比（%）')
    again: int = Field(description='次日继续涨停只数')
    again_ratio: float = Field(description='晋级率（%）')
    best: list[PremiumStock]
    worst: list[PremiumStock]


class RankingMover(BaseModel):
    theme: str
    rank_start: int | None = Field(description='区间首日排名；首日未上榜为 null')
    rank_end: int | None = Field(description='区间末日排名；末日未上榜为 null')
    change: int = Field(description='排名变化，正数=上升')
    counts: list[int] = Field(description='区间内每日涨停家数')


class RankingDiffOut(BaseModel):
    days: list[str]
    start: str
    end: str
    new_themes: list[str]
    dropped: list[str]
    movers: list[RankingMover]


class RunLengthOut(BaseModel):
    metric: str
    name: str
    unit: str
    op: str
    value: float
    streak: int = Field(description='从最新日期往前连续满足条件的天数')
    start: str
    end: str
    last_value: float
    checked: int


class StreakRun(BaseModel):
    theme: str
    start: str
    end: str
    days: int


class PersistenceOut(BaseModel):
    days: list[str]
    top: int
    min_streak: int
    streaks: list[StreakRun]


class QuotaOut(BaseModel):
    limit: int
    used: int
    remaining: int
    member: bool


class UserOut(BaseModel):
    id: int
    openid: str
    membership_until: str = ''
    member: bool


class LoginIn(BaseModel):
    code: str = Field(min_length=1, max_length=200, description='tt.login 返回的 code')


class LoginOut(BaseModel):
    token: str
    user: UserOut
    quota: QuotaOut


class RedeemIn(BaseModel):
    code: str = Field(min_length=1, max_length=40)


class RedeemOut(BaseModel):
    membership_until: str
    member: bool
    quota: QuotaOut
    message: str


class MeOut(BaseModel):
    user: UserOut
    quota: QuotaOut


class ChatTurn(BaseModel):
    role: str = Field(pattern='^(user|assistant)$', description='user 或 assistant')
    content: str = Field(min_length=1, max_length=8000,
                         description='这一轮的内容（服务端会截断到 2000 字）')


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=500, description='用户问题')
    conversation_id: str = Field(default='', max_length=64,
                                 description='服务端会话 ID；不传则自动新建')
    history: list[ChatTurn] = Field(
        default_factory=list, max_length=8,
        description='最近几轮对话，用于理解「那它呢」这类追问')
    max_steps: int = Field(default=4, ge=1, le=8)


class ConversationMessage(BaseModel):
    id: int | None = None
    role: str
    content: str
    created_at: str | None = None


class ConversationOut(BaseModel):
    id: str
    title: str = ''
    updated_at: str | None = None
    messages: list[ConversationMessage] = []


class ChatStep(BaseModel):
    step: int
    tool: str
    ok: bool
    latency_ms: float
    error: str | None = None


class TraceSpan(BaseModel):
    name: str
    span_id: str
    parent_span_id: str = ''
    duration_ms: float = 0
    status: str = 'UNSET'
    start_unix_nano: int = 0
    attributes: dict = {}


class TraceOut(BaseModel):
    trace_id: str
    spans: list[TraceSpan]


class ChartData(BaseModel):
    type: str = Field(description='line 或 bar')
    title: str
    labels: list[str]
    values: list[float]
    unit: str = ''


class ChatOut(BaseModel):
    answer: str
    steps: list[ChatStep]
    usage: dict
    model: str
    trace_id: str | None = None
    fallback: bool = False
    cached: bool = False
    quota: QuotaOut | None = None
    chart: ChartData | None = None
    conversation_id: str | None = None


class AdminQuestionRow(BaseModel):
    id: int
    user_id: int | None = None
    day: str
    question: str
    tokens: int = 0
    cached: int = 0
    latency_ms: float = 0
    tools: str = ''
    status: str = 'ok'
    source: str = 'web'
    created_at: str


class AdminQuestionsOut(BaseModel):
    day: str
    rows: list[AdminQuestionRow]


class AdminCodesIn(BaseModel):
    count: int = Field(default=10, ge=1, le=500)
    days: int = Field(default=30, ge=1, le=365)
    note: str = Field(default='', max_length=100)


class AdminCodesOut(BaseModel):
    codes: list[str]


class CodeRow(BaseModel):
    code: str
    days: int
    note: str = ''
    used_by: int | None = None
    used_at: str | None = None
    created_at: str


class AdminCodeListOut(BaseModel):
    codes: list[CodeRow]


class UsageRow(BaseModel):
    user_id: int | None = None
    n: int = 0
    tokens: int = 0
    cached: int = 0


class AdminUsageOut(BaseModel):
    day: str
    rows: list[UsageRow]
    total_requests: int
    total_tokens: int
    cache_hits: int


class SuggestionsOut(BaseModel):
    latest_day: str
    questions: list[str]


class SummaryOut(BaseModel):
    date: str
    sentiment: SentimentOut | None
    ranking: RankingOut
    ladder: LadderOut
    breadth: BreadthOut | None


class WeekReviewOut(BaseModel):
    end: str
    window: dict = Field(description='start/end/days')
    sentiment: dict = Field(description='metric/series + stats')
    limit_up: dict = Field(description='metric/series + stats + total')
    top_themes: list[dict]
    max_board: int
    best_day: dict
    worst_day: dict


class MarketReviewOut(SummaryOut):
    market_news: dict = Field(description='date/days/window/count/items')
    note: str


class HealthOut(BaseModel):
    status: str = Field(description='ok / stale / no_data')
    latest_day: str
    lag_days: int | None = Field(description='最新快照距今天数')
    files: dict = Field(default_factory=dict,
                        description='关键数据文件状态与最新日期')
