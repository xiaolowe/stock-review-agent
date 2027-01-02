# -*- coding: utf-8 -*-
"""LLM function-calling 工具 schema 与进程内调度。

schema 与 agent/api.py 的 HTTP 契约保持同名同参；调度直接调用 agent.tools，
避免 Agent 依赖一个正在运行的 HTTP 服务。
"""
import json

from . import knowledge, profile, tools


class ToolError(Exception):
    """工具参数或数据问题；错误文本会原样交给模型，让它解释而不是编造。"""


ALL_TOOLS = [
    {
        'type': 'function',
        'function': {
            'name': 'list_days',
            'description': '列出有涨停快照的交易日，按日期升序。',
            'parameters': {'type': 'object', 'properties': {}},
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_sentiment',
            'description': '查某个交易日的情绪温度、档位和近一年分位。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'date': {'type': 'string',
                             'description': '交易日 YYYYMMDD；缺省为最新交易日'},
                },
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_ranking',
            'description': '查某个交易日的题材排名：涨停家数和题材内最高板。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'date': {'type': 'string',
                             'description': '交易日 YYYYMMDD；缺省为最新交易日'},
                },
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_breadth',
            'description': '查某个交易日各题材近 10 日成员的涨>5%、跌<-5% 家数和净差。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'date': {'type': 'string',
                             'description': '交易日 YYYYMMDD；缺省为最新交易日'},
                },
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_ladder',
            'description': '查连板天梯：前 top_n 个题材中两板以上的票，按板数分层。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'date': {'type': 'string',
                             'description': '交易日 YYYYMMDD；缺省为最新交易日'},
                    'top_n': {'type': 'integer', 'minimum': 1, 'maximum': 20,
                              'description': '只看排名前 N 的题材，默认 10'},
                },
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_members',
            'description': '查某题材近 window 个交易日（不含当天）的涨停成员。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'theme': {'type': 'string', 'description': '题材名，如 机器人'},
                    'date': {'type': 'string',
                             'description': '交易日 YYYYMMDD；缺省为最新交易日'},
                    'window': {'type': 'integer', 'minimum': 1, 'maximum': 40,
                               'description': '回看交易日数，默认 10'},
                },
                'required': ['theme'],
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_summary',
            'description': '一次返回情绪、题材排名、天梯和 10 日涨跌，适合整体复盘。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'date': {'type': 'string',
                             'description': '交易日 YYYYMMDD；缺省为最新交易日'},
                },
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_series',
            'description': '查区间序列（时间趋势）：逐交易日的情绪温度或涨停家数，'
                           '附均值、中位数、最小/最大和首尾变化。'
                           '用于趋势、走势、逐日变化类问题。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'metric': {'type': 'string',
                               'enum': ['sentiment', 'limit_up_count'],
                               'description': 'sentiment=情绪温度；limit_up_count=涨停家数'},
                    'start': {'type': 'string',
                              'description': '起始交易日 YYYYMMDD，可省略'},
                    'end': {'type': 'string',
                            'description': '结束交易日 YYYYMMDD，可省略'},
                    'days': {'type': 'integer', 'minimum': 0, 'maximum': 250,
                             'description': '取区间内最后 N 个交易日；与 start/end 可组合'},
                },
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_extremes',
            'description': '查区间极值：最热（top）或最冷（bottom）的 N 个交易日。'
                           '用于「最冷/最热的几天」「哪天最高」类问题。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'metric': {'type': 'string',
                               'enum': ['sentiment', 'limit_up_count'],
                               'description': 'sentiment=情绪温度；limit_up_count=涨停家数'},
                    'n': {'type': 'integer', 'minimum': 1, 'maximum': 50,
                          'description': '返回几条，默认 5'},
                    'order': {'type': 'string', 'enum': ['top', 'bottom'],
                              'description': 'top=最热/最多；bottom=最冷/最少'},
                    'start': {'type': 'string',
                              'description': '起始交易日 YYYYMMDD，可省略'},
                    'end': {'type': 'string',
                            'description': '结束交易日 YYYYMMDD，可省略'},
                    'days': {'type': 'integer', 'minimum': 0, 'maximum': 250,
                             'description': '取区间内最后 N 个交易日；与 start/end 可组合'},
                },
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_stats',
            'description': '查区间统计：均值、中位数、最小/最大和首尾变化。'
                           '用于「平均多少」「1 月比 2 月好吗」类问题（分两次调用再比较）。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'metric': {'type': 'string',
                               'enum': ['sentiment', 'limit_up_count'],
                               'description': 'sentiment=情绪温度；limit_up_count=涨停家数'},
                    'start': {'type': 'string',
                              'description': '起始交易日 YYYYMMDD，可省略'},
                    'end': {'type': 'string',
                            'description': '结束交易日 YYYYMMDD，可省略'},
                    'days': {'type': 'integer', 'minimum': 0, 'maximum': 250,
                             'description': '取区间内最后 N 个交易日；与 start/end 可组合'},
                },
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_theme_series',
            'description': '查某个题材在区间内的每日涨停家数和最高板，附统计和最热几天。'
                           '用于「某题材走势」「今年哪几天最强」类问题。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'theme': {'type': 'string', 'description': '题材名，如 机器人'},
                    'start': {'type': 'string', 'description': '起始交易日 YYYYMMDD'},
                    'end': {'type': 'string', 'description': '结束交易日 YYYYMMDD'},
                    'days': {'type': 'integer', 'minimum': 0, 'maximum': 250,
                             'description': '取区间内最后 N 个交易日'},
                },
                'required': ['theme'],
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_screen',
            'description': '按板数和封单金额筛选某日涨停股（已剔除 ST/退市）。'
                           '用于「两连板且封单超过 1 亿」这类条件筛选。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'date': {'type': 'string', 'description': '交易日 YYYYMMDD'},
                    'boards_min': {'type': 'integer', 'minimum': 1, 'maximum': 20,
                                   'description': '最低板数，默认 1'},
                    'seal_amount_min': {'type': 'number', 'minimum': 0,
                                        'description': '最低封单金额（元），默认 0'},
                    'theme': {'type': 'string', 'description': '可选，限定题材'},
                },
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_theme_profile',
            'description': '题材档案：一次返回某题材的今日家数与排名、最高板、区间涨停总和/日均/'
                           '最强一天、10 日成员规模、连续进前五天数、当日资金净流入。'
                           '问「机器人最近怎么样」「某题材整体情况」时用，避免连调多个工具。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'theme': {'type': 'string', 'description': '题材名，支持别名'},
                    'days': {'type': 'integer', 'minimum': 2, 'maximum': 120,
                             'description': '区间天数，默认 10'},
                    'end': {'type': 'string',
                            'description': '截止日 YYYYMMDD，默认最新'},
                },
                'required': ['theme'],
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_theme_strength',
            'description': '查某交易日涨停家数前 N 题材的强度评分：涨停家数、最高板、'
                           '2板+梯队、10日宽度、近5日进前10、资金净流入、封板质量，'
                           '输出 0–100 得分、强/中/弱和分项。问「哪些题材强」时用。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'date': {'type': 'string',
                             'description': '交易日 YYYYMMDD；缺省为最新交易日'},
                    'top_n': {'type': 'integer', 'minimum': 1, 'maximum': 20,
                              'description': '评分前几名题材，默认 10'},
                },
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_money_flow',
            'description': '当日涨停股的资金流向：按题材汇总主力净流入，以及净流入最多/'
                           '最少的个股（单位：元）。覆盖 40 日池内有资金流数据的涨停股。'
                           '问「资金流入哪个题材」「谁吸金最多」时用。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'date': {'type': 'string', 'description': '交易日 YYYYMMDD'},
                    'theme': {'type': 'string', 'description': '可选，限定题材'},
                    'top': {'type': 'integer', 'minimum': 1, 'maximum': 20,
                            'description': '题材和个股各返回几条，默认 5'},
                },
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_theme_news',
            'description': '查某题材近几日的资讯缓存：标题、日期、媒体、原文链接，'
                           '并摘录正文里与题材最相关的段落（snippets，带原文链接）。'
                           '用于「为什么涨」「有什么消息/催化」「这条新闻说了什么」类问题。'
                           '资讯来自东方财富搜索并已剔除行情播报模板稿；覆盖收盘后预热的'
                           '近期热门题材（前 10 + 出片前 5），冷门题材或更早日期可能没有，'
                           '没有缓存就直说未检索到，不要猜测原因；回答正文时必须引用对应链接。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'theme': {'type': 'string', 'description': '题材名，支持别名'},
                    'date': {'type': 'string',
                             'description': '截止交易日 YYYYMMDD，默认最新'},
                    'days': {'type': 'integer', 'minimum': 1, 'maximum': 14,
                             'description': '回看自然日数（含截止日），默认 3'},
                    'limit': {'type': 'integer', 'minimum': 1, 'maximum': 10,
                              'description': '返回几条，默认 5'},
                    'snippets': {'type': 'integer', 'minimum': 0, 'maximum': 8,
                                 'description': '返回几条正文片段，默认 2；0 只看标题'},
                },
                'required': ['theme'],
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_week_review',
            'description': '一周复盘：区间情绪均值/极值/变化、涨停总数与日均、题材累计前 5'
                           '（总和、在榜天数、最高板）、最高板、最强/最弱一天。'
                           '用于「本周复盘怎么样」「最近一周行情」。只回顾已发生的数据，不预测下周。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'end': {'type': 'string',
                            'description': '截止交易日 YYYYMMDD，默认最新'},
                    'days': {'type': 'integer', 'minimum': 2, 'maximum': 20,
                             'description': '回看交易日数，默认 5'},
                },
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_market_review',
            'description': '大盘复盘：一次返回情绪、题材排名、连板天梯、10 日宽度和近几日市场资讯。'
                           '用于「今天大盘怎么样」「为什么跌/涨」「市场有什么消息」。'
                           '资讯只是报道线索，不能确认涨跌原因；没有资讯时只讲数据。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'date': {'type': 'string',
                             'description': '交易日 YYYYMMDD，默认最新'},
                    'days': {'type': 'integer', 'minimum': 1, 'maximum': 7,
                             'description': '市场资讯回看自然日数，默认 3'},
                    'limit': {'type': 'integer', 'minimum': 1, 'maximum': 20,
                              'description': '资讯条数，默认 8'},
                },
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_stock_dossier',
            'description': '个股档案：一次返回基本信息、涨停历史、题材位置、资金流、'
                           '个股资讯、公告/研报和涨停归因卡。用于「给我看看这只股票」'
                           '「这只票最近怎么样」。只覆盖涨停池个股；missing 里的区块是'
                           '当前缓存没有，不代表没有发生。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'query': {'type': 'string',
                              'description': '6 位代码或股票名称'},
                    'date': {'type': 'string',
                             'description': '截止日期 YYYYMMDD，默认最新交易日'},
                    'days': {'type': 'integer', 'minimum': 1, 'maximum': 90,
                             'description': '公告/研报回看自然日，默认 30'},
                    'news_days': {'type': 'integer', 'minimum': 1, 'maximum': 30,
                                  'description': '个股资讯回看自然日，默认 7'},
                },
                'required': ['query'],
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_stock_news',
            'description': '查某只涨停池个股近几日的媒体资讯：标题、日期、媒体、'
                           '原文链接和正文片段。用于「这只票最近有什么新闻」。'
                           '只覆盖最近 5 个交易日涨停股、近 7 天；没有缓存就直说未检索到，'
                           '不要把题材资讯当成个股新闻。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'query': {'type': 'string',
                              'description': '6 位代码或股票名称'},
                    'date': {'type': 'string',
                             'description': '截止日期 YYYYMMDD，默认缓存日期'},
                    'days': {'type': 'integer', 'minimum': 1, 'maximum': 30,
                             'description': '回看自然日数，默认 7'},
                    'limit': {'type': 'integer', 'minimum': 1, 'maximum': 20,
                              'description': '返回条数，默认 8'},
                    'snippets': {'type': 'integer', 'minimum': 0, 'maximum': 8,
                                 'description': '正文片段条数，默认 2'},
                },
                'required': ['query'],
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_market_news',
            'description': '查最近的市场级资讯（A 股/大盘）：标题、日期、媒体、原文链接，'
                           '并摘录正文里与大盘/政策最相关的段落（snippets，带原文链接）。'
                           '用于「大盘今天有什么消息」「市场有什么政策」「这条新闻说了什么」类问题。'
                           '只覆盖收盘后缓存的近几日 A 股报道，不含海外股市与实时行情；'
                           '资讯只是线索，不能据此断言涨跌原因，预测性标题只作为媒体观点；'
                           '回答正文时必须引用对应链接。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'date': {'type': 'string',
                             'description': '截止日期 YYYYMMDD，默认缓存生成日'},
                    'days': {'type': 'integer', 'minimum': 1, 'maximum': 30,
                             'description': '回看自然日数，默认 3'},
                    'limit': {'type': 'integer', 'minimum': 1, 'maximum': 20,
                              'description': '返回几条，默认 8'},
                    'snippets': {'type': 'integer', 'minimum': 0, 'maximum': 8,
                                 'description': '返回几条正文片段，默认 2；0 只看标题'},
                },
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_disclosures',
            'description': '查个股或题材近期的公告与券商研报：标题、日期、媒体/机构和原文链接，'
                           '并摘录正文里与个股/题材最相关的段落（snippets，带原文链接）。'
                           '个股传代码或名称，题材传题材名。覆盖最近 5 个交易日涨停过的股票'
                           '（公告近 7 天、个股研报近 30 天）以及全市场行业研报近 30 天，'
                           '不是全市场、也不是全部历史；回答正文内容时必须引用对应链接，'
                           '没有就直说未检索到。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'query': {'type': 'string',
                              'description': '6 位代码、股票名称或题材名'},
                    'date': {'type': 'string',
                             'description': '截止日期 YYYYMMDD，默认缓存生成日'},
                    'days': {'type': 'integer', 'minimum': 1, 'maximum': 90,
                             'description': '回看自然日数，默认 30'},
                    'limit': {'type': 'integer', 'minimum': 1, 'maximum': 20,
                              'description': '公告/研报/行业研报各返回几条，默认 8'},
                    'snippets': {'type': 'integer', 'minimum': 0, 'maximum': 8,
                                 'description': '返回几条正文片段，默认 3；0 表示只看标题'},
                    'announcement_type': {'type': 'string',
                                          'description': '只返回某类公告：调研/问询/增减持/回购/诉讼/业绩/解禁/重组/异常波动'},
                },
                'required': ['query'],
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_limitup_attribution',
            'description': '查某日某只股票或题材的涨停归因卡：封板时间、公告、'
                           '题材资讯时间线、同题材涨停/未涨停对照和启发式分类。'
                           '用于「它为什么涨停/这个题材为什么强」；只能作为线索，'
                           '不确认因果、不预测次日。没有归因缓存就直说未生成。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'date': {'type': 'string',
                             'description': '交易日 YYYYMMDD，默认最新归因缓存'},
                    'stock': {'type': 'string',
                              'description': '股票代码或名称，可选'},
                    'theme': {'type': 'string',
                              'description': '题材名，可选；和 stock 二选一'},
                    'top': {'type': 'integer', 'minimum': 1, 'maximum': 20,
                            'description': '最多返回几张卡，默认 10'},
                },
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_knowledge',
            'description': '口径知识库：查指标定义、计算方式、数据范围与使用边界'
                           '（情绪温度怎么算、炸板率口径、数据是否实时等）。'
                           '问「怎么算」「什么口径」「数据从哪来」时用，不要凭记忆答。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'query': {'type': 'string',
                              'description': '要查的口径或概念，如「情绪温度」「炸板率」'},
                },
                'required': ['query'],
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_cap_breadth',
            'description': '按流通市值分档看当日涨停结构：小盘（<50 亿）、中盘（50-200 亿）、'
                           '大盘（≥200 亿）各几家、最高几板。问「小盘股强不强」「大盘股有没有涨停」时用；'
                           '市值来自竞价快照，只有近期交易日有。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'date': {'type': 'string', 'description': '交易日 YYYYMMDD'},
                },
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_reasons',
            'description': '当日涨停原因词频：把涨停原因拆成标签统计，附前几只代表个股。'
                           '问「今天涨停都因为什么」「哪个概念涨停最多」时用。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'date': {'type': 'string', 'description': '交易日 YYYYMMDD'},
                    'top': {'type': 'integer', 'minimum': 1, 'maximum': 30,
                            'description': '返回前几个标签，默认 10'},
                    'min_count': {'type': 'integer', 'minimum': 1,
                                  'maximum': 50,
                                  'description': '最少出现次数，默认 1；'
                                                 '传 2 可过滤个股专属的一次性标签'},
                },
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_classification',
            'description': '查某只涨停股/某题材为什么这样归类：首标签、命中标签、'
                           '是否由后续标签兜底、全部题材和原始涨停原因。'
                           '问「为什么归到这个题材」时用；query 留空返回当日概览。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'date': {'type': 'string',
                             'description': '交易日 YYYYMMDD；缺省为最新交易日'},
                    'query': {'type': 'string',
                              'description': '股票代码/名称/题材；留空看当日概览'},
                    'limit': {'type': 'integer', 'minimum': 1, 'maximum': 50,
                              'description': '返回个股数，默认 10'},
                },
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_theme_compare',
            'description': '两个题材横向对比：区间内涨停家数总和、日均、最高板、最强的一天。'
                           '问「A 和 B 谁更强」时用。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'theme_a': {'type': 'string', 'description': '第一个题材'},
                    'theme_b': {'type': 'string', 'description': '第二个题材'},
                    'days': {'type': 'integer', 'minimum': 2, 'maximum': 120,
                             'description': '比较最近 N 个交易日，默认 10'},
                    'end': {'type': 'string',
                            'description': '截止日 YYYYMMDD，默认最新'},
                },
                'required': ['theme_a', 'theme_b'],
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_conditional',
            'description': '历史同条件统计：在最近 N 个交易日里找出满足「指标 比较符 数值」的日子，'
                           '统计这些日子的下一个交易日目标指标的平均值、中位数和变化方向。'
                           '用于「情绪冰点之后一般怎么走」「涨停家数创新低后次日如何」这类问题，'
                           '只描述历史分布，不是预测。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'metric': {'type': 'string',
                               'description': '条件指标：sentiment 或 limit_up_count'},
                    'op': {'type': 'string', 'enum': ['<', '>', '<=', '>='],
                           'description': '比较符'},
                    'value': {'type': 'number', 'description': '比较的数值'},
                    'target': {'type': 'string',
                               'description': '次日要看的指标，默认 limit_up_count'},
                    'days': {'type': 'integer', 'minimum': 20, 'maximum': 500,
                             'description': '回看最近 N 个交易日，默认 250'},
                    'end': {'type': 'string',
                            'description': '回看截止日 YYYYMMDD，默认最新'},
                },
                'required': ['metric', 'op', 'value'],
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_breaks',
            'description': '当日炸板池：开板（炸板）家数、炸板率、按开板次数排序的个股，'
                           '可按题材筛选。问「哪些票被砸开过」「炸板多不多」时用。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'date': {'type': 'string', 'description': '交易日 YYYYMMDD'},
                    'theme': {'type': 'string', 'description': '可选，限定题材'},
                    'min_opens': {'type': 'integer', 'minimum': 1, 'maximum': 50,
                                  'description': '最少开板次数，默认 1'},
                },
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_auction',
            'description': '当日集合竞价概览：高开/低开家数、上涨占比、平均竞价涨幅、'
                           '竞价涨停家数、竞价成交额前列。问「今天竞价强不强」时用。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'date': {'type': 'string',
                             'description': '交易日 YYYYMMDD，默认最新'},
                },
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_stock_profile',
            'description': '个股涨停档案：历史涨停次数、最高板、所属题材、最近几次涨停'
                           '（日期/板数/封板时间/封单）以及涨停后的次日涨跌和是否晋级。'
                           '问某只股票或某个代码「最近怎么样」时用。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'query': {'type': 'string',
                              'description': '6 位代码或股票名称（支持简称）'},
                    'n': {'type': 'integer', 'minimum': 1, 'maximum': 30,
                          'description': '返回最近几次涨停，默认 10'},
                },
                'required': ['query'],
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_premium',
            'description': '涨停次日表现：某个交易日的涨停股在下一交易日的平均涨跌幅、'
                           '上涨占比、继续涨停（晋级）数，以及最好和最差个股。'
                           '可传题材；问「昨天涨停今天怎么样」「打板溢价」时用。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'date': {'type': 'string',
                             'description': '涨停日 YYYYMMDD，默认最新有次日数据的交易日'},
                    'theme': {'type': 'string', 'description': '可选，限定题材'},
                    'top': {'type': 'integer', 'minimum': 1, 'maximum': 5,
                            'description': '返回最好/最差各几只，默认 3'},
                },
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_ranking_diff',
            'description': '查最近 N 个交易日题材排名变化：升降幅、新进和掉出。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'days': {'type': 'integer', 'minimum': 2, 'maximum': 60,
                             'description': '比较最近 N 个交易日，默认 3'},
                },
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_run_length',
            'description': '查指标从最新交易日往前连续满足条件的天数。'
                           '用于「涨停家数连续多少天低于 50」类问题。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'metric': {'type': 'string',
                               'enum': ['sentiment', 'limit_up_count']},
                    'op': {'type': 'string',
                           'enum': ['<', '<=', '>', '>=', '==', '!=']},
                    'value': {'type': 'number', 'description': '比较阈值'},
                    'end': {'type': 'string', 'description': '截止交易日，默认最新'},
                },
                'required': ['value'],
            },
        },
    },
    {
        'type': 'function',
        'function': {
            'name': 'get_persistence',
            'description': '查最近 N 个交易日里连续至少 K 天进入前 top 名的题材。',
            'parameters': {
                'type': 'object',
                'properties': {
                    'days': {'type': 'integer', 'minimum': 2, 'maximum': 120,
                             'description': '回看交易日数，默认 20'},
                    'top': {'type': 'integer', 'minimum': 1, 'maximum': 20,
                            'description': '前几名，默认 5'},
                    'streak': {'type': 'integer', 'minimum': 2, 'maximum': 20,
                               'description': '最少连续天数，默认 3'},
                },
            },
        },
    },
]


def tools_for(name=None):
    """按 profile 过滤后的工具 schema；用户版不拿到 LIVE_TOOLS。"""
    return [t for t in ALL_TOOLS
            if profile.is_allowed(t['function']['name'], name)]


# 进程启动时裁剪一次；用户版部署不会把自用/实时工具交给模型。
TOOLS = tools_for()


def _day(date):
    day = str(date or '').strip()
    if not day:
        return ''
    # 模型常把问题里的 2026-12-18 原样传进来；调度层吃掉分隔符，
    # HTTP 契约仍然保持严格 YYYYMMDD。
    day = day.replace('-', '').replace('/', '')
    if len(day) != 8 or not day.isdigit():
        raise ToolError('日期必须是 YYYYMMDD')
    days = tools.available_days()
    if day not in days:
        raise ToolError(f'{day} 没有涨停快照；可用范围 {days[0]}~{days[-1]}')
    return day


def _int(args, key, default, low, high):
    v = args.get(key, default)
    try:
        v = int(v)
    except (TypeError, ValueError):
        raise ToolError(f'{key} 必须是整数')
    if not low <= v <= high:
        raise ToolError(f'{key} 必须在 {low}~{high} 之间')
    return v


def _num(args, key, default, low, high):
    v = args.get(key, default)
    try:
        v = float(v)
    except (TypeError, ValueError):
        raise ToolError(f'{key} 必须是数字')
    if not low <= v <= high:
        raise ToolError(f'{key} 必须在 {low}~{high} 之间')
    return v


def _range(args):
    """区间参数：允许空、吃掉 - 和 /；只校验格式和先后，不要求是交易日。"""
    out = []
    for key in ('start', 'end'):
        v = str(args.get(key) or '').strip().replace('-', '').replace('/', '')
        if v and (len(v) != 8 or not v.isdigit()):
            raise ToolError(f'{key} 必须是 YYYYMMDD')
        out.append(v)
    start, end = out
    if start and end and start > end:
        raise ToolError('start 不能晚于 end')
    return start, end


def _metric(args):
    try:
        return tools.metric_name(args.get('metric'))
    except ValueError as e:
        raise ToolError(str(e))


def dispatch(name, args):
    args = args or {}
    if not profile.is_allowed(name):
        raise ToolError(f'当前版本不提供工具：{name}')
    if name == 'list_days':
        return {'days': tools.available_days()}
    if name == 'get_sentiment':
        out = tools.sentiment(_day(args.get('date')))
        if out is None:
            raise ToolError('该交易日没有情绪温度数据')
        return out
    if name == 'get_ranking':
        return tools.ranking(_day(args.get('date')))
    if name == 'get_breadth':
        out = tools.breadth(_day(args.get('date')))
        if out is None:
            raise ToolError('该交易日的 10 日成员涨幅数据不足')
        return out
    if name == 'get_ladder':
        return tools.ladder(_day(args.get('date')),
                            _int(args, 'top_n', 10, 1, 20))
    if name == 'get_members':
        theme = str(args.get('theme') or '').strip()
        if not theme:
            raise ToolError('theme 不能为空')
        out = tools.members(theme, _day(args.get('date')),
                            _int(args, 'window', 10, 1, 40))
        if not out['members']:
            raise ToolError(f'近 {args.get("window", 10)} 个交易日没有'
                            f'「{theme}」的涨停成员')
        return out
    if name == 'get_summary':
        return tools.summary(_day(args.get('date')))
    if name == 'get_series':
        start, end = _range(args)
        try:
            out = tools.series(_metric(args), start, end,
                               _int(args, 'days', 0, 0, 250))
        except ValueError as e:
            raise ToolError(str(e))
        if out is None:
            raise ToolError('该区间没有可用数据')
        return out
    if name == 'get_extremes':
        start, end = _range(args)
        try:
            out = tools.extremes(_metric(args), _int(args, 'n', 5, 1, 50),
                                 args.get('order') or 'bottom', start, end,
                                 _int(args, 'days', 0, 0, 250))
        except ValueError as e:
            raise ToolError(str(e))
        if out is None:
            raise ToolError('该区间没有可用数据')
        return out
    if name == 'get_stats':
        start, end = _range(args)
        try:
            out = tools.stats(_metric(args), start, end,
                              _int(args, 'days', 0, 0, 250))
        except ValueError as e:
            raise ToolError(str(e))
        if out is None:
            raise ToolError('该区间没有可用数据')
        return out
    if name == 'get_theme_series':
        theme = str(args.get('theme') or '').strip()
        if not theme:
            raise ToolError('theme 不能为空')
        start, end = _range(args)
        try:
            out = tools.theme_series(theme, start, end,
                                     _int(args, 'days', 0, 0, 250))
        except ValueError as e:
            raise ToolError(str(e))
        if out is None:
            raise ToolError(f'「{theme}」在区间内没有数据')
        return out
    if name == 'get_screen':
        return tools.screen(_day(args.get('date')),
                            _int(args, 'boards_min', 1, 1, 20),
                            _num(args, 'seal_amount_min', 0, 0, 1e12),
                            str(args.get('theme') or '').strip())
    if name == 'get_theme_profile':
        try:
            return tools.theme_profile(str(args.get('theme') or '').strip(),
                                       _int(args, 'days', 10, 2, 120),
                                       str(args.get('end') or '').strip())
        except ValueError as e:
            raise ToolError(str(e))
    if name == 'get_theme_strength':
        try:
            return tools.theme_strength(_day(args.get('date')),
                                        _int(args, 'top_n', 10, 1, 20))
        except ValueError as e:
            raise ToolError(str(e))
    if name == 'get_money_flow':
        try:
            return tools.money_flow(_day(args.get('date')),
                                    str(args.get('theme') or '').strip(),
                                    _int(args, 'top', 5, 1, 20))
        except ValueError as e:
            raise ToolError(str(e))
    if name == 'get_theme_news':
        theme = str(args.get('theme') or '').strip()
        if not theme:
            raise ToolError('theme 不能为空')
        try:
            return tools.theme_news(theme, _day(args.get('date')),
                                    _int(args, 'days', 3, 1, 14),
                                    _int(args, 'limit', 5, 1, 10),
                                    _int(args, 'snippets', 2, 0, 8))
        except ValueError as e:
            raise ToolError(str(e))
    if name == 'get_week_review':
        try:
            end = str(args.get('end') or '').strip()
            return tools.week_review(_day(end) if end else '',
                                     _int(args, 'days', 5, 2, 20))
        except ValueError as e:
            raise ToolError(str(e))
    if name == 'get_market_review':
        try:
            return tools.market_review(_day(args.get('date')),
                                       _int(args, 'days', 3, 1, 7),
                                       _int(args, 'limit', 8, 1, 20))
        except ValueError as e:
            raise ToolError(str(e))
    if name == 'get_stock_dossier':
        try:
            return tools.stock_dossier(
                str(args.get('query') or ''),
                str(args.get('date') or ''),
                _int(args, 'days', 30, 1, 90),
                _int(args, 'news_days', 7, 1, 30))
        except ValueError as e:
            raise ToolError(str(e))
    if name == 'get_stock_news':
        try:
            return tools.stock_news(
                str(args.get('query') or ''),
                str(args.get('date') or ''),
                _int(args, 'days', 7, 1, 30),
                _int(args, 'limit', 8, 1, 20),
                _int(args, 'snippets', 2, 0, 8))
        except ValueError as e:
            raise ToolError(str(e))
    if name == 'get_market_news':
        try:
            return tools.market_news(str(args.get('date') or ''),
                                     _int(args, 'days', 3, 1, 30),
                                     _int(args, 'limit', 8, 1, 20),
                                     _int(args, 'snippets', 2, 0, 8))
        except ValueError as e:
            raise ToolError(str(e))
    if name == 'get_limitup_attribution':
        try:
            return tools.limitup_attribution(
                str(args.get('date') or ''),
                str(args.get('stock') or ''),
                str(args.get('theme') or ''),
                _int(args, 'top', 10, 1, 20))
        except ValueError as e:
            raise ToolError(str(e))
    if name == 'get_disclosures':
        query = str(args.get('query') or '').strip()
        if not query:
            raise ToolError('query 不能为空')
        try:
            return tools.disclosures(query, str(args.get('date') or ''),
                                     _int(args, 'days', 30, 1, 90),
                                     _int(args, 'limit', 8, 1, 20),
                                     _int(args, 'snippets', 3, 0, 8),
                                     str(args.get('announcement_type') or ''))
        except ValueError as e:
            raise ToolError(str(e))
    if name == 'get_knowledge':
        hits = knowledge.search(str(args.get('query') or ''))
        if not hits:
            raise ToolError('知识库没有收录这个概念；请说明未收录，不要编造口径')
        return {'query': str(args.get('query') or ''), 'hits': hits}
    if name == 'get_cap_breadth':
        try:
            return tools.cap_breadth(_day(args.get('date')))
        except ValueError as e:
            raise ToolError(str(e))
    if name == 'get_reasons':
        try:
            return tools.reasons(_day(args.get('date')),
                                 _int(args, 'top', 10, 1, 30),
                                 _int(args, 'min_count', 1, 1, 50))
        except ValueError as e:
            raise ToolError(str(e))
    if name == 'get_classification':
        try:
            return tools.classification(_day(args.get('date')),
                                        str(args.get('query') or '').strip(),
                                        _int(args, 'limit', 10, 1, 50))
        except ValueError as e:
            raise ToolError(str(e))
    if name == 'get_theme_compare':
        try:
            return tools.compare_themes(
                str(args.get('theme_a') or '').strip(),
                str(args.get('theme_b') or '').strip(),
                _int(args, 'days', 10, 2, 120),
                str(args.get('end') or '').strip())
        except ValueError as e:
            raise ToolError(str(e))
    if name == 'get_conditional':
        try:
            target = tools.metric_name(str(args.get('target') or 'limit_up_count'))
            return tools.conditional(_metric(args), str(args.get('op') or '<'),
                                     _num(args, 'value', 0, -1e9, 1e9), target,
                                     _int(args, 'days', 250, 20, 500),
                                     str(args.get('end') or '').strip())
        except ValueError as e:
            raise ToolError(str(e))
    if name == 'get_breaks':
        try:
            return tools.breaks(_day(args.get('date')),
                                str(args.get('theme') or '').strip(),
                                _int(args, 'min_opens', 1, 1, 50))
        except ValueError as e:
            raise ToolError(str(e))
    if name == 'get_auction':
        try:
            return tools.auction(_day(args.get('date')))
        except ValueError as e:
            raise ToolError(str(e))
    if name == 'get_stock_profile':
        try:
            return tools.stock_profile(str(args.get('query') or ''),
                                       _int(args, 'n', 10, 1, 30))
        except ValueError as e:
            raise ToolError(str(e))
    if name == 'get_premium':
        try:
            return tools.premium(_day(args.get('date')),
                                 str(args.get('theme') or '').strip(),
                                 _int(args, 'top', 3, 1, 5))
        except ValueError as e:
            raise ToolError(str(e))
    if name == 'get_ranking_diff':
        out = tools.ranking_diff(_int(args, 'days', 3, 2, 60))
        if out is None:
            raise ToolError('可用交易日不足')
        return out
    if name == 'get_run_length':
        end = str(args.get('end') or '').strip()
        end = _day(end) if end else ''
        try:
            out = tools.run_length(_metric(args), args.get('op') or '<',
                                   _num(args, 'value', 0, -1e9, 1e9), end)
        except ValueError as e:
            raise ToolError(str(e))
        if out is None:
            raise ToolError('该区间没有可用数据')
        return out
    if name == 'get_persistence':
        out = tools.persistence(_int(args, 'days', 20, 2, 120),
                                _int(args, 'top', 5, 1, 20),
                                _int(args, 'streak', 3, 2, 20))
        if out is None:
            raise ToolError('可用交易日不足')
        return out
    raise ToolError(f'未知工具：{name}')


def tool_result_content(payload):
    return json.dumps(payload, ensure_ascii=False, separators=(',', ':'))
