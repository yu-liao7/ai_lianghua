from dataclasses import asdict
from uuid import uuid4
import pandas as pd
from .config import BacktestConfig


def _run(frame: pd.DataFrame, config: BacktestConfig, buy_and_hold: bool = False):
    data = frame.copy()
    data["fast"] = data.close.rolling(config.fast_window).mean()
    data["slow"] = data.close.rolling(config.slow_window).mean()
    data["signal"] = (data.fast > data.slow).astype(int) if not buy_and_hold else 1
    data["position"] = data.signal.shift(1).fillna(0)
    data["asset_return"] = data.close.pct_change().fillna(0)
    data["strategy_return"] = data.asset_return * data.position
    changes = data.position.diff().abs().fillna(data.position)
    data["strategy_return"] -= changes * (config.fee_rate + config.slippage_rate)
    data["equity"] = config.initial_cash * (1 + data.strategy_return).cumprod()
    trades = data.loc[changes > 0, ["date", "close", "position"]].copy()
    trades["action"] = trades.position.map({1.0: "BUY", 0.0: "SELL"})
    return data, trades


def _metrics(data: pd.DataFrame) -> dict:
    equity = data.equity
    drawdown = equity / equity.cummax() - 1
    returns = data.strategy_return.astype(float)
    periods = max(len(data) - 1, 1)
    annualized_return = float((equity.iloc[-1] / equity.iloc[0]) ** (252 / periods) - 1) if equity.iloc[-1] > 0 else -1.0
    annualized_volatility = float(returns.std(ddof=1) * (252 ** 0.5)) if len(returns) > 1 else 0.0
    sharpe = float(returns.mean() / returns.std(ddof=1) * (252 ** 0.5)) if len(returns) > 1 and returns.std(ddof=1) > 0 else 0.0
    max_drawdown = float(drawdown.min())
    return {
        "total_return": float(equity.iloc[-1] / equity.iloc[0] - 1),
        "annualized_return": annualized_return,
        "annualized_volatility": annualized_volatility,
        "sharpe_ratio": sharpe,
        "max_drawdown": max_drawdown,
        "calmar_ratio": float(annualized_return / abs(max_drawdown)) if max_drawdown < 0 else 0.0,
        "trade_count": int((data.position.diff().abs().fillna(data.position) > 0).sum()),
        "market_exposure": float(data.position.mean()),
        "ending_equity": float(equity.iloc[-1]),
    }


def run_backtest(frame: pd.DataFrame, config: BacktestConfig) -> dict:
    config.validate()
    strategy, trades = _run(frame, config)
    benchmark, _ = _run(frame, config, buy_and_hold=True)
    return {
        "run_id": uuid4().hex[:12],
        "config": asdict(config),
        "strategy": strategy,
        "benchmark": benchmark,
        "trades": trades,
        "metrics": {"strategy": _metrics(strategy), "benchmark": _metrics(benchmark)},
    }
