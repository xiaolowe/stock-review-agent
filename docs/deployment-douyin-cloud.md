# 抖音云部署迁移说明（草稿）

平台工单确认的硬约束：

- AI 功能只能调用抖音云提供的 **doubao 系列模型**，不能调外部大模型 API；
- AI 服务必须部署在 **抖音云容器**；
- 存储只能用抖音云内置的 **MySQL / MongoDB / Redis**，不支持外部存储；
- 支持 Python 容器、外部 HTTP 出网、定时触发器。

## 目标架构

```
抖音小程序
   │ HTTPS
   ▼
抖音云容器（FastAPI）
   ├── agent/（工具 + Agent，模型走 doubao）
   ├── 抖音云 MySQL（快照/情绪/账户/缓存/用量）
   └── 触发器（每日收盘后：拉数据 + 预生成）
          │ 外部 HTTP
          ▼
   Mac / 腾讯云数据管线（现有 daily_run.sh 产出 CSV）
```

## 迁移步骤

### 1. 模型（已完成适配层）

```bash
LLM_PROVIDER=doubao
DOUBAO_BASE_URL=<抖音云模型调用地址>
DOUBAO_API_KEY=<抖音云模型凭证>
DOUBAO_MODEL=doubao-lite-32k   # 或 doubao-pro-32k
```

本地继续用 `LLM_PROVIDER=deepseek` 调试。切换后必须用 101 题金标重跑评测：
`python eval/run_agent.py`。

### 2. 数据层（待做）

- 新建 MySQL：快照、情绪、题材宽度、竞价、资金流等表；
- `tools.py` 增加 MySQL 后端（本地仍用 CSV）；
- 历史数据一次性导入，之后每日增量同步。

### 3. 账户与缓存（待做）

- `agent/accounts.py` 的 SQLite 换成 MySQL 适配（本地保留 SQLite）；
- 表：users / sessions / codes / usage / cache。

### 4. 容器（已完成基础镜像）

抖音云镜像**在私有取数项目里构建**，脚本会把私有题材词表注入镜像：

```bash
# 在 a-share-theme-review 根目录执行
IMAGE=review-agent:douyin PLATFORM=linux/amd64 ./scripts/build_agent_image.sh

docker run -p 8012:8012 \
  -e LLM_PROVIDER=doubao -e DOUBAO_BASE_URL=... -e DOUBAO_API_KEY=... \
  review-agent:douyin
```

直接从公开 agent 仓库 `docker build` 也能起服务，但不含题材词表，别名匹配会降级。
镜像不包含 `data/`；抖音云部署必须先把数据导入 MySQL。

### 5. 抖音云配置

1. 创建容器服务，填镜像与端口 8012；
2. 设 `PROFILE=user`（只开放复盘工具、隐藏 trace、提示词带合规段；自用测试才用 `self`）；
3. 开通 MySQL 组件，配置连接环境变量；
4. 配置触发器：每日 16:05 后执行数据同步与 `python -m agent.precompute`；
5. 开启外网访问，允许容器访问腾讯云数据接口；在访问控制里限制来源；
6. 小程序后台配置 request 合法域名（抖音云分配的域名）。

### 5.5 题材关键词表

- 663 个关键词 / 36 组 / 10 个歧义钉住保存在私有取数项目 `core/theme_keywords.json`，
  **不进入公开 agent 仓库和公开镜像**；
- 抖音云镜像用私有取数项目的 `scripts/build_agent_image.sh` 构建：脚本把 `core/` 下
  `theme_keywords.json` / `theme_dict.json` / `theme_synonyms.json` 复制到构建上下文，
  Dockerfile 的 `COPY core` 会一并打进镜像；学习表只是兜底，datastore 落盘的 `data/theme/` 优先；
- 管线学习到的 `theme_dict.json` / `theme_synonyms.json` 仍由 `agent.datastore upload`
  按 `theme/…` 虚拟路径存进 MySQL，容器启动时落盘到 `data/theme/`；
- 关键词加载顺序：`core/` 同目录 → 数据项目 `core/theme_keywords.json` → 项目根 → `data/`；
  学习表读取顺序：`data/` → `data/theme/` → 数据项目 `core/` → 项目根。公开构建缺词表时
  别名匹配降级为空（标准题材名仍可用），不影响服务启动。

### 6. 观测

- 容器日志输出到 stdout（云日志采集）；
- trace 默认写本地文件，云端需改为 OTLP 上报或关闭落盘（`TRACE_ENABLED=0`）。

## 待确认

- doubao 调用的具体 endpoint / 鉴权方式（开通后从控制台获取）；
- MySQL 组件规格与 875MB 数据的导入方式；
- 容器冷启动对 6 秒级问答延迟的影响。
