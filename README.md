# Quant Agent MVP

一个可复跑的量化研究 Agent 初始骨架。当前版本支持 CSV 日线行情、均线交叉策略、买入持有基准、手续费与滑点、HTML 报告和运行记录。

## 快速开始

```powershell
python -m quant_agent.cli --csv examples/spy.csv --symbol SPY --fast 20 --slow 60 --start 2020-01-01 --end 2024-12-31
```

CSV 至少需要 `date,close` 两列，日期格式使用 `YYYY-MM-DD`。可选列：`open`。未提供 `open` 时，成交价使用下一交易日收盘价。

运行后报告写入 `runs/<run_id>/report.html`，配置写入 `config.json`，交易记录写入 `trades.csv`。

## 目录

* `quant_agent/api/`：FastAPI 接口层，只处理 HTTP 与错误映射
* `quant_agent/services/`：应用服务层，编排 Agent、行情、回测、持久化和模拟盘
* `quant_agent/agent/`：策略解析 Agent 与可切换 LLM Provider
* `quant_agent/market/`：行情读取与数据源适配器（CSV / AkShare）
* `quant_agent/research/`：回测配置、回测引擎和研究报告
* `quant_agent/trading/`：模拟盘订单、成交与风控
* `quant_agent/domain.py` / `storage.py` / `tools.py`：领域模型、持久化与工具白名单
* `examples/`：可运行的示例行情
* `runs/`：每次实验的可复现输出

这是研究 MVP，不连接券商，不执行实盘订单。

## 前后端分离开发

后端与 Vue 3 前端分别启动，各自拥有终端：

```powershell
# 终端一：后端 API
pip install -r requirements.txt
uvicorn quant_agent.api:create_app --factory --reload --port 8000

# 终端二：Vue 3 + Vite 前端
cd frontend
npm install
npm run dev
```

开发时访问 `http://localhost:5173`，Vite 会把 `/api/*` 代理到 `http://127.0.0.1:8000/*`。API 文档在 `http://127.0.0.1:8000/docs`。前后端代码、运行进程和端口相互独立。首次开发需在 `frontend/` 执行 `npm install`。

## 可视化大屏

按上方前后端分离方式启动后，访问 `http://localhost:5173` 即为量化观测台。支持全屏、响应式布局、日线查询、净值/回撤图表缩放、结构化均线回测、最近 20 次研究记录和最近 100 条交易明细。默认使用项目 SPY 示例 CSV（MA2 / MA3）；使用自己的 CSV 时请按下文配置代码与文件，A 股可切换 AkShare。已入库日线可查询，但回测目前仍需使用配置 CSV 或 AkShare。

大屏每 15 秒请求 `GET /v1/dashboard/overview`，读取数据库日线统计、最近研究记录和 API 全市场采集任务摘要。股票数和日线数仅统计数据库中的不复权数据，不代表 CSV 采集覆盖数；全市场任务直接写 CSV，单独显示采集成功/失败数。独立 Windows 每日采集脚本的任务暂不在该列表中。行情图展示实际交易日期，非盘中实时行情。

热榜按需获取；点击股票可查询对应 AkShare 日线。新建采集使用左侧日期与复权参数，日期为空默认最近一年；支持失败重试和 CSV 下载，部分失败时下载入口明确标注部分结果。尚未接入真实账户持仓或实盘交易。

### Docker 启动

复制 `.env.example` 为项目根目录的 `.env`，再执行 `docker compose up --build`。Vue 静态站点通过 Nginx 在 8080 端口提供，FastAPI 在 8000 端口提供 JSON API，Nginx 将 `/api/` 代理到后端。

前端结构：`frontend/src/views/` 页面、`frontend/src/api/` API 客户端、`frontend/src/styles/` 样式、`frontend/src/App.vue` 应用框架和路由入口。后端 API 仅提供 JSON 接口，不再托管前端文件。开发态 Vite 代理和生产态 Nginx 代理统一把 `/api/` 转给 FastAPI。

Java ERP 的服务端集成方式、行情接口契约、请求追踪和 Java 21 调用示例见 [docs/ERP_API_CONTRACT.md](docs/ERP_API_CONTRACT.md)。

服务接口：`POST /v1/research/backtest` 执行研究并返回 `run_id`、净值曲线、回撤序列和交易明细；`GET /v1/research/runs/{run_id}` 查询已持久化的配置、指标、曲线和交易记录；`POST /v1/paper/orders` 创建模拟订单；`POST /v1/paper/orders/{order_id}/fill` 模拟成交。

## 接入真实 AI 和 A 股数据

复制 `.env.example` 为 `.env`（或在系统环境变量中设置）：

```powershell
$env:QUANT_LLM_PROVIDER="openai"
$env:QUANT_LLM_API_KEY="你的 API Key"
$env:QUANT_LLM_MODEL="gpt-4o-mini"
$env:QUANT_DATA_PROVIDER="akshare"
```

模型接口使用 OpenAI Chat Completions 协议，也兼容大多数国内 OpenAI-compatible 网关；切换网关时设置 `QUANT_LLM_BASE_URL`。数据源切换为 `akshare` 后，服务会按 A 股代码读取日线数据。API 密钥只放环境变量或密钥管理服务，不要写入代码和 Git。
默认 API 示例行情只有 10 根日线，请用 `MA2 MA3 SPY` 并留空日期验证回测。自定义 CSV 需同时设置 `QUANT_DATA_CSV` 和 `QUANT_DATA_SYMBOL`；研究 A 股请配置对应 CSV 或 AkShare。

## A 股日线数据采集

后端提供后台采集任务：从 AkShare 获取历史/最新日线，复用行情标准化和质量检查，按股票、交易日、复权口径更新本地数据，并输出 CSV。增量任务从库中最后一个交易日向前重叠 7 天，便于修正近期数据；首次采集默认从 1990 年开始。默认 CSV 路径为 `data/market/{股票代码}_{复权方式}_daily.csv`，可通过环境变量 `QUANT_CSV_EXPORT_DIR` 改为 ERP 可读取的共享目录。CSV 为 UTF-8 BOM 编码，字段包含日期、OHLC、成交量、成交额和换手率。任务结果会返回文件路径和下载 URL。AkShare 属于第三方数据适配源，生产/ERP 上线应替换为有授权和 SLA 的供应商。

```powershell
$body = @{ symbols = @("600000", "000001"); adjustment = "qfq" } | ConvertTo-Json
$job = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/v1/data-collection/jobs -ContentType 'application/json' -Body $body
# 查看任务状态和逐只股票结果
Invoke-RestMethod "http://127.0.0.1:8000/v1/data-collection/jobs/$($job.job.job_id)"
# 查询已经落库的行情
Invoke-RestMethod "http://127.0.0.1:8000/v1/market-data/600000/stored-daily?adjustment=qfq&limit=100"
```

任务在当前 API 进程内后台执行，进程重启后任务状态不保留；采集成功的 CSV 文件会保留。可由 Windows 任务计划程序定时调用提交接口，完成时更新 CSV。当前是日线采集；分钟线或逐笔数据需另接具备授权的供应商行情流。

### 获取当日 A 股热榜

Swagger 调用 `GET /v1/market-data/hot-ranking/today` 会从 AkShare 获取东方财富“个股人气榜”，返回榜单并保存为 `data/market/hot_rank_YYYY-MM-DD.csv`；也可从响应的 `csv_download_url` 下载。这里的热度是平台人气排名，非交易所官方排行，也不是全市场实时成交量榜；数据可用性和刷新时间由上游决定。

### 全市场 A 股日线 CSV

重启后端，在 Swagger 调用 `POST /v1/data-collection/full-market/jobs`，例如：

```json
{
  "start": "2025-01-01",
  "end": "2026-11-19",
  "adjustment": "none"
}
```

无需传股票列表。任务后台通过 `stock_info_a_code_name` 获取当前沪、深、北交易所 A 股清单，再串行读取各股票指定日期范围内的日线。默认日期范围为最近一年；可以显式指定更早日期拉取历史。当前清单不含已退市股票，不能作为无幸存者偏差历史回测股票池。交易中当天 K 线可能还未定稿，建议收盘后抓取，或将 end 设置为已结束的交易日。

使用返回的 job_id 调用：

- `GET /v1/data-collection/full-market/jobs/{job_id}`：进度、当前股票、成功/失败数、每股质量报告。
- `POST /v1/data-collection/full-market/jobs/{job_id}/retry`：重试失败或重启中断任务，跳过成功的股票。
- `GET /v1/data-collection/full-market/jobs/{job_id}/csv`：下载任务结束后生成的合并 CSV。部分失败时合并文件只含成功股票，必须检查 failed 为 0 后再当作完整结果。

文件默认位于项目 `data/market/full_market/{job_id}/`：

- `universe.csv`：股票代码和名称清单。
- `000001.csv` 等：各股指定日期范围的日线。
- `all_daily.csv`：所有成功股票的合并日线。
- `job.json`：持久化进度和错误原因，服务重启后可查询和继续重试。

全市场采集直接写 CSV，不要求行情写入数据库。每次新任务生成独立目录，不覆盖旧任务文件。CSV 使用 UTF-8 BOM，字段为 `symbol,date,open,high,low,close,volume,amount,turnover_rate`；代码应按字符串读取以保留前导零，日期为 YYYY-MM-DD，价格为元，成交量沿用东方财富日线口径（手），成交额为元、换手率为百分数值。`none/qfq/hfq` 表示不复权/前复权/后复权，每个任务只采用一种口径。

默认股票请求之间间隔 1 秒，失败最多尝试 3 次并退避；5,000 多只股票仅等待间隔就需约 1.5 小时，总耗时还取决于网络、历史范围、限流和失败重试。任务按股票独立原子写文件，最终合并采用流式处理，避免将全市场数据一次性载入内存。请保持后端运行，使用单个 Uvicorn worker；生产运行不带 `--reload`，以免代码变化中断采集。该接口不会自动定时运行，实际获取能力依赖 AkShare 上游可用性。

### 每日定时更新 CSV（Windows）

新增独立每日采集入口，无需启动 API。在已成功抓取行情的 Python 环境中先查询解释器路径：

```powershell
python -c "import sys; print(sys.executable)"
```

在项目根目录用该完整路径安装定时任务（只需一次）：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\install_daily_collection.ps1 -PythonPath "你的环境的完整python.exe路径" -At "18:00"
```

默认北京时间每天 18:00 执行，Windows 系统时区需为 UTC+8；电脑须开机且当前用户保持登录。任务名 `QuantAgent-Daily-Ashare-CSV`，重复执行安装命令会更新此任务的时间及参数。可在 Windows 任务计划程序中查看、禁用或删除。它不依赖 Codex 或后端 API，但需要指定 Python 环境已安装项目依赖。错过的触发不会自动补历史，请手动用 --date 补采。

也可以先手动运行一次：

```powershell
python -m quant_agent.market.daily_collection
# 补指定交易日
python -m quant_agent.market.daily_collection --date 2026-11-19
```

每天仅请求当天日线（start=end=北京时间当天），周末跳过；节假日、停牌或上游没有当日数据时会保留错误，不会伪造行情。暂未接入完整交易日历，因此节假日仍会尝试请求。停牌股票无当日日线时会计入失败，需由使用方结合业务判断；不能仅依赖 HTTP 200 判定覆盖率。同一日再次运行会复用已完成结果，重试未成功股票。

默认输出到 `data/daily/`：`a_share_YYYY-MM-DD_none.csv` 为完整结果，`a_share_YYYY-MM-DD_none.partial.csv` 为部分结果，`a_share_YYYY-MM-DD_none.json` 记录覆盖率、状态及任务详细路径。ERP 应先读取 JSON 确认状态和缺失情况再导入 CSV，代码字段按字符串读取。原始任务文件在 `data/daily/tasks/full_market/`，不会干扰 API 全市场任务；定时任务日志在 `data/logs/`。可用安装脚本的 `-OutputDirectory` 和 `-Adjustment` 修改目录及复权方式。定时任务无重叠运行，单次最多运行 20 小时；中断或失败可按日期手动重跑。
