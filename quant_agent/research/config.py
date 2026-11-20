from dataclasses import asdict, dataclass
import json


@dataclass(frozen=True)
class BacktestConfig:
    symbol: str
    fast_window: int = 20
    slow_window: int = 60
    initial_cash: float = 100000.0
    fee_rate: float = 0.0003
    slippage_rate: float = 0.0005
    start: str | None = None
    end: str | None = None
    data_provider: str = "csv"
    adjustment: str = "none"

    def validate(self) -> None:
        if not self.symbol.strip():
            raise ValueError("symbol 不能为空")
        if self.fast_window < 1 or self.slow_window <= self.fast_window:
            raise ValueError("必须满足 1 <= fast_window < slow_window")
        if self.initial_cash <= 0:
            raise ValueError("initial_cash 必须大于 0")
        if not 0 <= self.fee_rate < 1 or not 0 <= self.slippage_rate < 1:
            raise ValueError("fee_rate 和 slippage_rate 必须在 [0, 1) 范围内")
        if self.data_provider not in {"csv", "akshare"}:
            raise ValueError("data_provider 仅支持 csv 或 akshare")
        if self.adjustment not in {"none", "qfq", "hfq"}:
            raise ValueError("adjustment 仅支持 none、qfq 或 hfq")
        if self.start and self.end and self.start > self.end:
            raise ValueError("start 必须早于或等于 end")

    def to_json(self, path: str) -> None:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(asdict(self), f, ensure_ascii=False, indent=2)
