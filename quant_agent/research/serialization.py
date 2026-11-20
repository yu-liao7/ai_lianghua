"""Convert pandas backtest results into JSON-safe dashboard data."""


def dashboard_data(result: dict) -> dict:
    strategy = result["strategy"]
    benchmark = result["benchmark"]
    curve = []
    peak = float("-inf")
    for index, (_, row) in enumerate(strategy.iterrows()):
        value = float(row.equity)
        peak = max(peak, value)
        bench_row = benchmark.iloc[index]
        date = row.date.strftime("%Y-%m-%d") if hasattr(row.date, "strftime") else str(row.date)
        curve.append({
            "date": date,
            "strategy_equity": value,
            "benchmark_equity": float(bench_row.equity),
            "drawdown": float(value / peak - 1) if peak else 0.0,
        })

    trades = []
    for _, row in result["trades"].iterrows():
        date = row.date.strftime("%Y-%m-%d") if hasattr(row.date, "strftime") else str(row.date)
        trades.append({"date": date, "price": float(row.close), "action": str(row.action)})
    return {"equity_curve": curve, "trades": trades}
