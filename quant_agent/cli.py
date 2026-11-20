import argparse
from .research import BacktestConfig, run_backtest, save_run
from .market import load_prices


def main():
    parser = argparse.ArgumentParser(description="Quant Research Agent MVP")
    parser.add_argument("--csv", required=True)
    parser.add_argument("--symbol", required=True)
    parser.add_argument("--fast", type=int, default=20)
    parser.add_argument("--slow", type=int, default=60)
    parser.add_argument("--start")
    parser.add_argument("--end")
    parser.add_argument("--cash", type=float, default=100000)
    parser.add_argument("--fee", type=float, default=0.0003)
    parser.add_argument("--slippage", type=float, default=0.0005)
    args = parser.parse_args()
    config = BacktestConfig(args.symbol, args.fast, args.slow, args.cash, args.fee, args.slippage, args.start, args.end)
    result = run_backtest(load_prices(args.csv, args.start, args.end), config)
    folder = save_run(result)
    print(f"完成: {result['run_id']}")
    print(f"报告: {folder / 'report.html'}")


if __name__ == "__main__":
    main()
