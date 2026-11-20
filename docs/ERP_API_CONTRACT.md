# Java ERP 集成接口契约 v1

## 集成方式

ERP 后端通过 HTTP 调用量化服务，Vue/JavaScript 前端不直接访问行情服务或模型。建议将量化服务部署在 ERP 所在私有网络，由 ERP 服务端保存调用地址和凭据。当前接口没有内置身份认证，生产部署前必须在 API Gateway、反向代理或应用层配置服务间认证与网络访问控制。

所有 JSON 接口使用 UTF-8。响应包含 `X-Request-ID`；调用方可以提供合法的 `X-Request-ID`（1–80 个英数字、点、下划线、冒号或短横线），用于全链路日志关联。业务接口保持 `/v1` 版本前缀。

## 行情接口

### 查询数据源

```http
GET /v1/market-data/providers
```

返回默认数据源、可用数据源、市场以及各数据源支持的复权方式。`available` 表示后端配置/依赖可用，不代表远程行情服务当下可达。

### 查询日线

```http
GET /v1/market-data/{symbol}/daily?start=2024-01-01&end=2024-12-31&adjustment=qfq&provider=akshare
```

参数：

| 字段 | 说明 |
|---|---|
| `symbol` | A 股六位代码；也接受 `SH600000`、`600000.SH` 等形式，响应统一为六位代码 |
| `start` / `end` | 可选，`YYYY-MM-DD`，含首尾日期 |
| `adjustment` | `none` 不复权、`qfq` 前复权、`hfq` 后复权；默认 `none` |
| `provider` | `akshare` 或 `csv`；省略时使用服务端 `QUANT_DATA_PROVIDER` |

响应示例：

```json
{
  "api_version": "v1",
  "request_id": "a1b2c3d4",
  "data": {
    "symbol": "600000",
    "market": "CN",
    "frequency": "1d",
    "provider": "akshare",
    "adjustment": "qfq",
    "count": 1,
    "date_range": {"start": "2024-01-02", "end": "2024-01-02"},
    "data_version": "SHA-256...",
    "cached": false,
    "fetched_at": "2026-11-20T00:00:00+00:00",
    "quality": {"is_valid": true, "source_rows": 2, "valid_rows": 2, "removed_invalid_rows": 0, "removed_duplicate_dates": 0, "warnings": []},
    "bars": [
      {"date":"2024-01-02","open":10.0,"high":10.2,"low":9.9,"close":10.1,"volume":1000.0,"amount":10100.0,"turnover_rate":null}
    ]
  }
}
```

### 错误处理

| HTTP 状态 | 含义 | 处理建议 |
|---|---|---|
| `422` | 代码、日期、复权或行情参数无效 | 展示 `detail.message`，修正输入后重试 |
| `502` | 上游行情源错误、超时或返回异常 | 记录 `X-Request-ID`，采用退避重试；不要把空数据当作成功 |
| `404` | 运行记录不存在 | 检查 run_id 或记录是否过期 |
| `409` | AI 策略解析需要补充信息 | 读取 `detail.questions`，让用户补充后重试 |

`data_version` 对规范化后的标的、复权口径和行情序列生成，可写入 ERP 的研究记录，以便事后说明使用了哪个行情版本。缓存目前是单进程内存 TTL（默认 300 秒）；多实例生产部署应换 Redis/数据库缓存，并管理数据源限流和熔断。

## 回测接口

1. `POST /v1/research/parse`：传入 `user_text`、日期、`data_provider`、`adjustment`，返回待确认 `config`。
2. ERP 展示并让用户确认参数。
3. `POST /v1/research/backtest/config`：提交确认后的 config，返回 `run_id`、含 `data_version` 的最终 config、metrics、净值曲线、交易明细和摘要。
4. `GET /v1/research/runs/{run_id}`：查询已持久化结果。

回测配置返回数据源与复权口径；完成回测后配置中附带 `data_version`。ERP 建议保存 `run_id`、`data_version`、策略参数和请求 ID。

## Java 21 调用示例

示例使用 Jackson (`com.fasterxml.jackson.databind.ObjectMapper`) 将 JSON 转为 DTO；ERP 项目可把下列字段建成自己的 Java record。

```java
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.UUID;

String baseUrl = "http://quant-service.internal:8000";
String query = "start=2024-01-01&end=2024-12-31&adjustment=qfq&provider=akshare";
String symbol = URLEncoder.encode("600000", StandardCharsets.UTF_8);
HttpClient client = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(5)).build();
HttpRequest request = HttpRequest.newBuilder()
    .uri(URI.create(baseUrl + "/v1/market-data/" + symbol + "/daily?" + query))
    .timeout(Duration.ofSeconds(30))
    .header("Accept", "application/json")
    .header("X-Request-ID", "erp-" + UUID.randomUUID())
    .GET().build();
HttpResponse<String> response = client.send(request, HttpResponse.BodyHandlers.ofString());
if (response.statusCode() / 100 != 2) {
    throw new IllegalStateException("Quant API failed, requestId="
        + response.headers().firstValue("X-Request-ID").orElse("unknown")
        + ", status=" + response.statusCode() + ", body=" + response.body());
}
// ObjectMapper mapper = new ObjectMapper();
// MarketDataEnvelope envelope = mapper.readValue(response.body(), MarketDataEnvelope.class);
```

## 数据源配置

- A 股：`QUANT_DATA_PROVIDER=akshare`，调整 `none/qfq/hfq`。
- CSV：设置 `QUANT_DATA_PROVIDER=csv`、`QUANT_DATA_CSV` 和 `QUANT_DATA_SYMBOL`。CSV 至少需要 `date,close`；可选 `open,high,low,volume,amount,turnover_rate`。CSV 未声明复权口径，只允许 `adjustment=none`。
- AkShare 属于外部数据适配器，适合开发和验证；正式 ERP 生产前应确认供应商授权、数据 SLA、限流、复权定义与行情可用性，并可替换为有正式 SLA 的数据服务商。不要让 ERP 将本地示例 SPY 数据当成 A 股行情。
