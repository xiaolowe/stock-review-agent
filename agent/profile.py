# -*- coding: utf-8 -*-
"""部署 profile：自用版与用户版共用一套代码，差异集中在这里。

    PROFILE=self   自用版：全部工具（未来的实时工具也算）、默认显示 trace
    PROFILE=user   用户版：只开放复盘类工具、默认隐藏 trace、合规提示更严格

未设置时按 self 运行，保持现有 CLI/评测行为不变；线上给用户的服务应显式
设置 PROFILE=user。未知取值直接报错，避免拼错后退化成自用版。
"""
import os
from dataclasses import dataclass

# 实时/盘中工具只给自用版；加新工具时在这里登记一次。
# 目前还没有 live 工具，盘中数据版本落地后再往里加。
LIVE_TOOLS: set[str] = set()

SELF_SUFFIX = """

自用版补充：
- 可以直接引用工具结果里的事实，也可以指出数据之间的一致或矛盾；
- 仍不荐股、不预测；涉及交易时提示 A 股 T+1 和风险；
- 回答写清数据截止交易日，数据不是最新交易日时明确说明。"""

USER_SUFFIX = """

用户版补充（合规优先）：
- 只做复盘数据整理与解释，不出现「建议买入/卖出/持有/关注/目标价/仓位」等表述；
- 不预测涨跌，不用「会涨/会跌/大概率」描述未来，只描述当日与历史数据；
- 回答开头写清数据截止交易日；用户问盘中实时行情时，明确说明当前只提供收盘复盘数据；
- 涉及交易时提示 A 股 T+1 与风险，并可注明「AI 生成，仅供参考，不构成投资建议」。"""


@dataclass(frozen=True)
class Profile:
    name: str
    is_self: bool
    tools_cache_ttl: int
    trace_default: bool
    prompt_suffix: str


PROFILES = {
    'self': Profile('self', True, 300, True, SELF_SUFFIX),
    'user': Profile('user', False, 3600, False, USER_SUFFIX),
}


def current_name():
    name = (os.environ.get('PROFILE') or 'self').strip().lower()
    if name not in PROFILES:
        raise ValueError(f'PROFILE 只支持 self / user，收到 {name!r}')
    return name


def current():
    return PROFILES[current_name()]


def is_allowed(tool, name=None):
    """用户版不开放 LIVE_TOOLS；自用版全部开放。"""
    name = name or current_name()
    return name == 'self' or tool not in LIVE_TOOLS


def tools_cache_ttl(name=None):
    explicit = (os.environ.get('TOOLS_CACHE_TTL') or '').strip()
    if explicit:
        return float(explicit)
    return (PROFILES[name or current_name()].tools_cache_ttl)


def trace_visible(name=None):
    """SHOW_TRACE 显式设置优先，否则自用开、用户关。"""
    explicit = os.environ.get('SHOW_TRACE')
    if explicit is not None and explicit.strip():
        return explicit.strip().lower() in ('1', 'true', 'yes', 'on')
    return PROFILES[name or current_name()].trace_default


def prompt_suffix(name=None):
    return PROFILES[name or current_name()].prompt_suffix


def policy_gate_enabled():
    """用户版可选的合规闸门；默认关闭，验证后再在 app.env 打开。"""
    explicit = os.environ.get('POLICY_GATE')
    if explicit is not None and explicit.strip():
        return explicit.strip().lower() in ('1', 'true', 'yes', 'on')
    return False
