"""HTTP layer: request/response handling and error mapping only. Business logic lives in services."""
from dataclasses import asdict
import re
from uuid import uuid4
from ..research.serialization import dashboard_data


def _backtest_response(result, service):
    return {"run_id": result["run_id"], "config": result["config"], "metrics": result["metrics"], **dashboard_data(result),
            "explanation": service.agent.explain(result["metrics"])}


def create_app():
    from fastapi import FastAPI, HTTPException, Query, Request
    from fastapi.middleware.cors import CORSMiddleware
    from ..agent.research_agent import ClarificationRequired
    from ..services.research import ResearchService

    app = FastAPI(title="A-share Quant Research Agent", version="0.1.0")
    origins = [origin.strip() for origin in __import__("os").getenv("QUANT_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8080").split(",") if origin.strip()]
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_credentials=True, allow_methods=["GET", "POST"], allow_headers=["Content-Type", "Authorization", "X-Request-ID"])
    service = ResearchService()

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        supplied = request.headers.get("X-Request-ID", "")
        request_id = supplied if re.fullmatch(r"[A-Za-z0-9._:-]{1,80}", supplied) else uuid4().hex
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response

    @app.post("/v1/research/parse")
    def parse(payload: dict):
        try:
            config, request_id = service.parse(payload)
        except ClarificationRequired as exc:
            raise HTTPException(status_code=409, detail={"message": str(exc), "questions": exc.questions}) from exc
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"config": asdict(config), "request_id": request_id}

    @app.post("/v1/research/backtest")
    def backtest(payload: dict):
        try:
            config, _ = service.parse(payload)
            result = service.backtest(config)
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return _backtest_response(result, service)

    @app.post("/v1/research/backtest/config")
    def backtest_config(payload: dict):
        try:
            config = service.parse_config(payload)
            result = service.backtest(config)
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return _backtest_response(result, service)

    @app.get("/v1/research/runs")
    def list_research_runs(page: int = Query(default=1, ge=1), page_size: int = Query(default=10, ge=1, le=100)):
        return service.store.list_runs(page, page_size)

    @app.get("/v1/research/runs/{run_id}")
    def get_run(run_id: str):
        result = service.store.get_run(run_id)
        if not result:
            raise HTTPException(status_code=404, detail="run not found")
        return result

    @app.post("/v1/paper/orders")
    def paper_order(payload: dict):
        order = service.submit_paper_order(payload["symbol"], payload["side"], int(payload["quantity"]), float(payload["price"]))
        return order.__dict__

    @app.post("/v1/paper/orders/{order_id}/fill")
    def paper_fill(order_id: str, payload: dict):
        return service.fill_paper_order(order_id, float(payload["price"])).__dict__

    @app.get("/v1/paper/account")
    def paper_account():
        return {"cash": service.paper.cash, "positions": service.paper.positions,
                "orders": [order.__dict__ for order in service.paper.orders]}

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/v1/market-data/providers")
    def market_data_providers():
        return {"api_version": "v1", **service.market_data.sources()}

    @app.get("/v1/market-data/{symbol}/daily")
    def daily_market_data(
        symbol: str,
        request: Request,
        start: str | None = Query(default=None, description="开始日期，YYYY-MM-DD"),
        end: str | None = Query(default=None, description="结束日期，YYYY-MM-DD"),
        adjustment: str = Query(default="none", pattern="^(none|qfq|hfq)$"),
        provider: str | None = Query(default=None, pattern="^(csv|akshare)$"),
    ):
        try:
            data = service.market_data.daily_snapshot(symbol, start, end, adjustment, provider)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail={"code": "INVALID_MARKET_DATA_REQUEST", "message": str(exc)}) from exc
        except Exception as exc:
            raise HTTPException(status_code=502, detail={"code": "MARKET_DATA_PROVIDER_ERROR", "message": str(exc)}) from exc
        return {"api_version": "v1", "request_id": request.state.request_id, "data": data}

    @app.post("/v1/data-collection/jobs", status_code=202)
    def create_collection_job(payload: dict):
        try:
            if payload.get("provider", "akshare") != "akshare":
                raise ValueError("采集任务当前要求 provider=akshare")
            job = service.collector.submit(payload.get("symbols", []), payload.get("provider", "akshare"),
                                           payload.get("adjustment", "none"), payload.get("start"))
            return {"api_version": "v1", "job": job}
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/v1/data-collection/jobs/{job_id}")
    def get_collection_job(job_id: str):
        job = service.collector.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="collection job not found")
        return {"api_version": "v1", "job": job}

    @app.get("/v1/data-collection/csv/{symbol}")
    def download_market_csv(symbol: str, adjustment: str = Query(default="none", pattern="^(none|qfq|hfq)$")):
        from fastapi.responses import FileResponse
        from ..market.data_provider import normalize_symbol
        try:
            code = normalize_symbol(symbol)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        path = service.collector.csv_path(code, adjustment)
        if not path.is_file():
            raise HTTPException(status_code=404, detail="CSV 尚未生成，请先完成该标的的采集任务")
        return FileResponse(path, media_type="text/csv; charset=utf-8", filename=path.name)

    @app.get("/v1/market-data/{symbol}/stored-daily")
    def stored_daily(symbol: str, start: str | None = None, end: str | None = None,
                     adjustment: str = Query(default="none", pattern="^(none|qfq|hfq)$"), limit: int = Query(default=5000, ge=1, le=20000)):
        from ..market.data_provider import normalize_symbol
        try:
            code = normalize_symbol(symbol)
            bars = service.store.get_market_bars(code, start, end, adjustment, limit)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"api_version": "v1", "symbol": code, "frequency": "1d", "adjustment": adjustment,
                "count": len(bars), "bars": bars}

    from ..market.hot_ranking import HotRankingService
    hot_ranking = HotRankingService()
    from ..market.full_market import FullMarketCollector
    full_market = FullMarketCollector()

    @app.get("/v1/dashboard/overview")
    def dashboard_overview(page: int = Query(default=1, ge=1), page_size: int = Query(default=10, ge=1, le=100)):
        from datetime import datetime, timezone
        return {"api_version": "v1", "generated_at": datetime.now(timezone.utc).isoformat(),
                **service.store.dashboard_overview(), "runs_page": service.store.list_runs(page, page_size),
                "collection_jobs": full_market.summaries(page, page_size)}

    @app.post("/v1/data-collection/full-market/jobs", status_code=202)
    def create_full_market_job(payload: dict):
        try:
            job = full_market.submit(payload.get("start"), payload.get("end"), payload.get("adjustment", "none"))
            return {"api_version": "v1", "job": job}
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/v1/data-collection/full-market/jobs/{job_id}")
    def get_full_market_job(job_id: str):
        job = full_market.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="full-market collection job not found")
        return {"api_version": "v1", "job": job}

    @app.post("/v1/data-collection/full-market/jobs/{job_id}/retry", status_code=202)
    def retry_full_market_job(job_id: str):
        try:
            return {"api_version": "v1", "job": full_market.retry(job_id)}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="full-market collection job not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.get("/v1/data-collection/full-market/jobs/{job_id}/csv")
    def download_full_market_csv(job_id: str):
        from fastapi.responses import FileResponse
        job = full_market.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="full-market collection job not found")
        path = full_market.root / job_id / "all_daily.csv"
        if not path.is_file():
            raise HTTPException(status_code=409, detail="合并 CSV 尚未生成；可先下载任务目录中的逐股 CSV")
        return FileResponse(path, media_type="text/csv; charset=utf-8", filename=f"a_share_daily_{job_id}.csv")

    @app.get("/v1/market-data/hot-ranking/today")
    def today_hot_ranking():
        try:
            return {"api_version": "v1", "data": hot_ranking.collect_today()}
        except Exception as exc:
            raise HTTPException(status_code=502, detail={"code": "HOT_RANKING_PROVIDER_ERROR", "message": str(exc)}) from exc

    @app.get("/v1/market-data/hot-ranking/csv")
    def hot_ranking_csv(day: str = Query(..., pattern=r"^\d{4}-\d{2}-\d{2}$")):
        from fastapi.responses import FileResponse
        path = hot_ranking.csv_path(day)
        if not path.is_file():
            raise HTTPException(status_code=404, detail="当日热榜 CSV 不存在，请先获取热榜数据")
        return FileResponse(path, media_type="text/csv; charset=utf-8", filename=path.name)

    return app
