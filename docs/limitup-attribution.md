# 涨停归因卡

更新：2027-01-02。脚本在取数项目：`analysis/limitup_attribution.py`。

## 解决什么

涨停后每只票都能找到“消息”，很容易先射箭再画靶。归因卡不判断因果，只把四类证据放在一起：

- 封板时间、连板、封单
- 公告（日期级）
- 题材资讯（带发布时间，区分封板前/后）
- 同题材涨停家数 + 未涨停对照组表现

## 输出

```bash
cd a-share-theme-review
python3 analysis/limitup_attribution.py --date 20261231 --top 10
python3 analysis/limitup_attribution.py --date 20261231 --stock 000017
python3 analysis/limitup_attribution.py --date 20261231 --theme 机器人 --top 5
```

生成 `data/replay/attribution-YYYYMMDD.md` 和 `.json`（生成物不入库）。

归类在 Markdown 里显示中文，JSON 保留内部代码：

- **公司公告催化**（`company_event`）：封板前后有公告，含订单/业绩/重组等催化词
- **个股新闻催化**（`company_news`）：封板前有提及该股的资讯
- **题材事件驱动**（`theme_event`）：封板前有题材资讯，且同题材多只涨停
- **情绪/资金驱动**（`sentiment`）：没有封板前明确消息，但同题材多只涨停
- **封板后报道**（`post_commentary`）：只有封板后报道，不能当催化
- **无法归因**（`unknown`）：找不到封板前可核对线索

## 局限

- 公告只有日期，没有精确发布时间；不能严格判断“公告在封板前”
- 新闻时间来自媒体页面，可能晚于实际事件
- 同题材对照是“近 10 日曾涨停的同题材成员”，不是全市场同题材
- 归类是启发式，只用于复盘和线索整理，不证明因果、不预测次日

## 下一步

- 已接成 Agent 只读工具 `get_limitup_attribution`，可在聊天里问“它为什么涨停”
- 增加盘中事件表，把封板/炸板/回封和新闻时间对齐
- 公告补精确发布时间，判断是否真的在封板前
- 同题材未涨停对照加竞价、资金流、封单、流通市值，回答“为什么是它”
- 历史同条件统计：同类事件 + 题材强度下的涨停/次日分布
- 前端归因卡：时间线、封板前后资讯、同题材对照，不只输出 Markdown
