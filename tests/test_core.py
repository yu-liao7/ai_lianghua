import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import pytest
from quant_agent.agent import ResearchAgent
from quant_agent.domain import ResearchRequest
from quant_agent.trading import PaperBroker, PaperOrder, RiskEngine
from quant_agent.storage import Store
from quant_agent.services import ResearchService
from quant_agent.research.config import BacktestConfig
from quant_agent.research.backtest import run_backtest
from quant_agent.research.serialization import dashboard_data
from quant_agent.market.service import MarketDataService
from quant_agent.market.data_provider import normalize_daily_frame, normalize_symbol
import pandas as pd

def test_parse_and_risk():
    config = ResearchAgent().parse_request(ResearchRequest("MA20 MA60 600000"))
    assert (config.symbol, config.fast_window, config.slow_window) == ("600000", 20, 60)
    RiskEngine().check(PaperOrder("600000", "BUY", 10), 10)

def test_paper_ledger():
    broker = PaperBroker(1000); order = broker.submit(PaperOrder("600000", "BUY", 10)); broker.fill(order.order_id, 10)
    assert broker.cash == 900 and broker.positions["600000"] == 10

def test_store():
    with tempfile.TemporaryDirectory() as folder:
        store = Store(Path(folder) / "test.db"); store.create_run("r1", {"symbol":"600000"}); store.finish_run("r1", {"ok":1}, {"equity_curve":[{"date":"2024-01-01"}], "trades":[]})
        assert store.get_run("r1")["status"] == "completed"
        assert store.get_run("r1")["equity_curve"][0]["date"] == "2024-01-01"


def test_research_worker_with_sample_data(tmp_path, monkeypatch):
    monkeypatch.setenv("QUANT_DATA_PROVIDER", "csv")
    monkeypatch.setenv("QUANT_LLM_PROVIDER", "deterministic")
    monkeypatch.delenv("QUANT_DATA_CSV", raising=False)
    monkeypatch.chdir(tmp_path)
    service = ResearchService(db_path=tmp_path / "runs.db")

    def research():
        config, request_id = service.parse({"user_text": "MA2 MA3 SPY"})
        result = service.backtest(config)
        return request_id, service.store.get_run(result["run_id"])

    with ThreadPoolExecutor() as pool:
        request_id, run = pool.submit(research).result()
    assert request_id
    assert run["status"] == "completed"
    assert run["config"]["symbol"] == "SPY"
    assert len(run["config"]["data_version"]) == 64
    assert len(run["equity_curve"]) == 10
    config, _ = service.parse({"user_text": "MA2 MA3 600000"})
    with pytest.raises(ValueError, match="SPY"):
        service.backtest(config)
    config, _ = service.parse({"user_text": "MA20 MA60 SPY"})
    with pytest.raises(ValueError, match="61"):
        service.backtest(config)


def test_dashboard_backtest_metrics_and_curve_source():
    frame = pd.DataFrame({"date": pd.date_range("2024-01-01", periods=8), "close": [10, 9, 8, 9, 10, 11, 12, 13]})
    result = run_backtest(frame, BacktestConfig("TEST", fast_window=2, slow_window=3))
    metrics = result["metrics"]["strategy"]
    assert metrics["annualized_volatility"] >= 0
    assert metrics["sharpe_ratio"] > 0
    assert -1 <= metrics["market_exposure"] <= 1
    assert len(result["strategy"]) == len(result["benchmark"]) == 8
    assert {"date", "close", "position", "action"}.issubset(result["trades"].columns)
    dashboard = dashboard_data(result)
    assert len(dashboard["equity_curve"]) == 8
    assert dashboard["equity_curve"][-1]["date"] == "2024-01-08"


def test_llm_provider_structured_strategy_and_clarification():
    class FakeProvider:
        name = "fake"
        def __init__(self, response): self.response = response
        def complete(self, system, user): return self.response

    from quant_agent.agent import ResearchAgent
    from quant_agent.agent.research_agent import ClarificationRequired
    from quant_agent.domain import ResearchRequest
    ready = ResearchAgent(FakeProvider('{"status":"ready","symbol":"600000","fast_window":5,"slow_window":20}'))
    config = ready.parse_request(ResearchRequest("测试趋势策略"))
    assert (config.symbol, config.fast_window, config.slow_window) == ("600000", 5, 20)

    clarify = ResearchAgent(FakeProvider('{"status":"clarification","questions":["请给出标的代码"]}'))
    with pytest.raises(ClarificationRequired, match="信息不完整"):
        clarify.parse_request(ResearchRequest("做趋势回测"))


def test_market_data_contract_normalization_cache_and_version():
    market = MarketDataService(cache_ttl_seconds=60)
    first = market.daily_snapshot("SPY", provider="csv")
    second = market.daily_snapshot("SPY", provider="csv")
    assert first["count"] == 10
    assert first["bars"][0]["date"] == "2024-01-01"
    assert len(first["data_version"]) == 64
    assert second["cached"] is True
    assert second["data_version"] == first["data_version"]
    assert normalize_symbol("sh600000") == "600000"
    with pytest.raises(ValueError, match="复权"):
        market.daily_snapshot("SPY", provider="csv", adjustment="qfq")


def test_market_quality_drops_invalid_and_duplicate_bars():
    frame = pd.DataFrame({"date": ["2024-01-02", "2024-01-02", "bad"], "close": [10, 11, 12]})
    cleaned, quality = normalize_daily_frame(frame)
    assert len(cleaned) == 1
    assert cleaned.iloc[0].close == 11
    assert quality["removed_duplicate_dates"] == 1
    assert quality["removed_invalid_rows"] == 1


def test_akshare_uses_renamed_history_interface(monkeypatch):
    import sys, types
    calls = {}
    def renamed(**kwargs):
        calls.update(kwargs)
        return pd.DataFrame({"日期": ["2024-01-02"], "收盘": [10]})
    monkeypatch.setitem(sys.modules, "akshare", types.SimpleNamespace(stock_zh_a_hist_em=renamed))
    from quant_agent.market.data_provider import AkshareMarketDataProvider
    result = AkshareMarketDataProvider().daily("600000", "2024-01-01", "2024-01-31", "qfq")
    assert calls == {"symbol": "600000", "period": "daily", "start_date": "20240101", "end_date": "20240131", "adjust": "qfq"}
    assert result.iloc[0]["close"] == 10


def test_full_market_csv_and_failed_stock_retry(tmp_path):
    import csv
    from concurrent.futures import ThreadPoolExecutor
    from quant_agent.market.full_market import FullMarketCollector

    class Provider:
        fail = True
        calls = []
        def daily(self, symbol, *args):
            self.calls.append(symbol)
            if symbol == "600000" and self.fail:
                raise RuntimeError("test upstream outage")
            return pd.DataFrame({"date": ["2024-01-02", "2024-01-02", "bad"], "close": [10, 11, 12]})

    provider = Provider()
    collector = FullMarketCollector(tmp_path, provider, lambda: [
        {"symbol": "000001", "name": "测试一"}, {"symbol": "600000", "name": "测试二"}], interval=0)
    job = collector.submit("2024-01-01", "2024-01-31")
    collector.pool.shutdown(wait=True)
    result = collector.get(job["job_id"])
    assert result["status"] == "completed_with_errors"
    assert result["succeeded"] == 1 and result["failed"] == 1
    with open(result["csv_path"], encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 1 and rows[0]["symbol"] == "000001" and float(rows[0]["close"]) == 11
    provider.fail = False
    # A new service instance loads persisted progress, without re-fetching success.
    restored = FullMarketCollector(tmp_path, provider, interval=0)
    restored.retry(job["job_id"])
    restored.pool.shutdown(wait=True)
    result = restored.get(job["job_id"])
    assert result["status"] == "completed" and result["succeeded"] == 2
    assert provider.calls.count("000001") == 1
    with open(result["csv_path"], encoding="utf-8-sig", newline="") as f:
        assert len(list(csv.DictReader(f))) == 2


def test_full_market_rejects_invalid_range_and_adjustment(tmp_path):
    from quant_agent.market.full_market import FullMarketCollector
    collector = FullMarketCollector(tmp_path)
    with pytest.raises(ValueError):
        collector.submit("2024-02-01", "2024-01-01")
    with pytest.raises(ValueError):
        collector.submit("2024-01-01", "2024-01-31", "bad")
    collector.pool.shutdown(wait=True)


def test_daily_collection_weekend_skip_and_date_file(tmp_path):
    from datetime import date
    from quant_agent.market.daily_collection import collect
    from quant_agent.market.full_market import FullMarketCollector
    import json

    def no_weekend_calls(**kwargs):
        raise AssertionError("weekend must not fetch data")
    assert collect(date(2024, 1, 6), tmp_path, collector_factory=no_weekend_calls) == 0

    class Provider:
        def daily(self, *args):
            return pd.DataFrame({"date": ["2024-01-02"], "close": [10]})
    class SynchronousCollector(FullMarketCollector):
        def submit(self, *args, **kwargs):
            job = super().submit(*args, **kwargs)
            self.pool.shutdown(wait=True)
            return job
    def factory(**kwargs):
        return SynchronousCollector(provider=Provider(), universe_loader=lambda: [{"symbol": "000001", "name": "测试"}], interval=0, **kwargs)
    assert collect(date(2024, 1, 2), tmp_path, collector_factory=factory) == 0
    assert (tmp_path / "a_share_2024-01-02_none.csv").exists()
    manifest = json.loads((tmp_path / "a_share_2024-01-02_none.json").read_text(encoding="utf-8"))
    assert manifest["succeeded"] == 1 and manifest["failed"] == 0
