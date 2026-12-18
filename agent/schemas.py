# -*- coding: utf-8 -*-
"""Pydantic 契约：FastAPI 的响应模型，也是后续 LLM 工具 schema 的来源。"""
from pydantic import BaseModel, Field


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


class SummaryOut(BaseModel):
    date: str
    sentiment: SentimentOut | None
    ranking: RankingOut
    ladder: LadderOut
    breadth: BreadthOut | None


class HealthOut(BaseModel):
    status: str
    latest_day: str
