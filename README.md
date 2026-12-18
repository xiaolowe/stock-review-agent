# A股复盘 Agent（stock-review-agent）

把每日 A 股题材复盘的数据能力整理成一组**只读工具**，作为后续对话式复盘 agent 的底座。仓库只提交代码，不包含任何行情数据。

当前版本是确定性 CLI：所有数字来自本地快照和缓存，不联网取实时行情，也不做交易。

## 快速开始

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

数据不随仓库提供，按下面的结构放到 `data/`（也可以软链到已有的数据目录）：

```text
data/
  limit_up_snapshots.csv     # 每日涨停快照（日期/代码/名称/涨停高度/主题材/封板时间…）
  sentiment.csv              # 每日情绪温度
  intraday/web/              # 盘中 60 秒快照（可选，用于事件表）
  auction_full/              # 9:25 全市场竞价快照（可选）
  money_flow/                # 每日资金流（可选）
```

```bash
# 数据目录不在项目内时，可建软链（不会进 git）
ln -s /path/to/your/data data
```

## 命令行

```bash
python -m agent.cli days                       # 有数据的交易日
python -m agent.cli summary --date 20261216    # 情绪 + 排名 + 天梯 + 10日涨跌
python -m agent.cli sentiment --date 20261216
python -m agent.cli ranking --date 20261216
python -m agent.cli breadth --date 20261216
python -m agent.cli ladder --date 20261216
python -m agent.cli members --theme 机器人 --date 20261216
```

输出为 JSON，字段直接可被后续 LLM 工具层消费。

## 目录

```text
core/
  theme_rank_v1.py      题材归类（关键词表 + 自动学习）
  sentiment_util.py     情绪温度
  stock_names.py        最新名称缓存（剔除 ST/退市用）
fetch/
  snapshot.py           每日涨停快照
  fuyao_sentiment.py    情绪温度数据
  money_flow.py         新浪日资金流
  break_snapshot.py     炸板池快照
  auction_snapshot.py   9:25 竞价快照
analysis/
  theme_breadth.py      题材 10 日成员涨/跌 >5% 家数
  intraday_events.py    分钟级封板/炸板事件
  seal_first_vs_break.py 首封封流 vs 炸板
  strong_seal_auction.py 强封票的竞价额/昨日成交额
agent/
  tools.py              只读查询工具
  cli.py                命令行入口
  prompts.py            agent 系统提示（后续接 LLM 用）
theme_dict.json         自动学到的题材
theme_synonyms.json     自动归并的同义词
```

## 共享代码主源

本仓库是**共享代码主源**。下面这些两边都要用的确定性模块只在这里改：

```text
core/      theme_rank_v1.py · sentiment_util.py · stock_names.py
fetch/     snapshot.py · fuyao_sentiment.py · money_flow.py ·
           break_snapshot.py · auction_snapshot.py
analysis/  theme_breadth.py · intraday_events.py ·
           seal_first_vs_break.py · strong_seal_auction.py · gen_theme_doc.py
```

下游 video 用 `scripts/sync_shared.py` 逐字节校验并拉平，`daily_run.sh` 每天
开跑前自动同步，随后再把同一套文件 rsync 到腾讯云 `/opt/stock-video/`。
所以 **video 仓库和云端目录里的这些文件不要手改**，否则下次日更会被覆盖。

`theme_dict.json` / `theme_synonyms.json` 是运行时自动学习的数据，不参与同步；
渲染、看板、选股策略和私有脚本只存在于 video，不在共享清单里。

改完共享代码后：

```bash
cd ../stock-assistant/video
python3 scripts/sync_shared.py --check   # 先看两端是否一致
python3 scripts/sync_shared.py           # 一致后手动拉平
```

## 文档

- [面试素材与决策记录](docs/interview-notes.md)
- [指标日志](docs/metrics.md)
- [失败案例集](docs/failure-cases.md)

## 口径

- 连板：只有「N天N板」（N≥2）算纯连板；「N天M板」且 N≠M 是断板反包。
- 情绪温度：涨停家数、封板率、跌停家数、二板晋级率四项分位平均。
- 题材 10 日成员：近 10 个交易日（不含当天）涨停过、归入该题材的票，按代码去重。

## 边界

- **只读**：agent 只查询和解释数据，不修改快照、不发布内容、不接交易接口。
- **不预测、不荐股**：输出是复盘数据，不构成投资建议。
- **T+1**：任何涉及交易的讨论都必须考虑 A 股 T+1。
- API key放在本机 `~/.config/` 或环境变量，不写进仓库。

## 后续

- 接入 LLM 工具调用：`tools.py` 的函数作为 tool schema，`prompts.py` 作为系统提示。
- 增加自然语言问答和每日复盘摘要。
- 在固定数据口径上做回测与评估，避免让模型自己算数。
