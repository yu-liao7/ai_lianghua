"""Application service: orchestrates agent, market data, backtest, persistence and paper trading."""
from dataclasses import asdict

from ..agent import ResearchAgent
from ..domain import AuditEvent, ResearchRequest
from ..market.service import MarketDataService
from ..market.collector import MarketDataCollector
from ..research.backtest import run_backtest
from ..research.config import BacktestConfig
from ..research.report import save_run
from ..research.serialization import dashboard_data
from ..trading.paper import PaperBroker, PaperOrder
from ..trading.risk import RiskEngine
from ..storage import Store


class ResearchService:
    def __init__(self, data_path=None, db_path="quant_agent.db"):
        self.agent = ResearchAgent()
        self.market_data = MarketDataService(csv_path=data_path)
        self.store = Store(db_path)
        self.collector = MarketDataCollector(self.market_data, self.store)
        self.paper = PaperBroker()
        self.risk = RiskEngine()

    def parse(self, payload):
        payload = dict(payload)
        request = ResearchRequest(**payload)
        config = self.agent.parse_request(request)
        return self._audit_parse(request, config)

    def parse_config(self, payload):
        config = BacktestConfig(**payload)
        config.validate()
        return config

    def _audit_parse(self, request, config):
        event = AuditEvent("parse_research_request", "system", metadata=asdict(request))
        self.store.add_audit(event)
        return config, event.request_id

    def backtest(self, config):
        snapshot = self.market_data.daily_snapshot(config.symbol, config.start, config.end,
                                                   adjustment=config.adjustment, provider=config.data_provider)
        import pandas as pd
        frame = pd.DataFrame(snapshot["bars"])
        frame["date"] = pd.to_datetime(frame["date"])
        if len(frame) <= config.slow_window:
            raise ValueError(f"可用行情只有 {len(frame)} 条，回测至少需要 {config.slow_window + 1} 条")
        result = run_backtest(frame, config)
        result["config"]["data_version"] = snapshot["data_version"]
        self.store.create_run(result["run_id"], result["config"])
        self.store.finish_run(result["run_id"], result["metrics"], dashboard_data(result))
        save_run(result)
        self.store.add_audit(AuditEvent("run_backtest", "system", metadata={"run_id": result["run_id"], "data_version": snapshot["data_version"], "provider": snapshot["provider"]}))
        return result

    def submit_paper_order(self, symbol, side, quantity, price):
        order = PaperOrder(symbol, side, quantity)
        self.risk.check(order, price)
        accepted = self.paper.submit(order)
        self.store.add_audit(AuditEvent("paper_submit", "system", metadata={"order_id": accepted.order_id}))
        return accepted

    def fill_paper_order(self, order_id, price):
        filled = self.paper.fill(order_id, price)
        self.store.add_audit(AuditEvent("paper_fill", "system", metadata={"order_id": order_id, "price": price}))
        return filled
