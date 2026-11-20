import json
from pathlib import Path


def save_run(result: dict, root: str = "runs") -> Path:
    folder = Path(root) / result["run_id"]
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "config.json").write_text(json.dumps(result["config"], ensure_ascii=False, indent=2), encoding="utf-8")
    result["trades"].to_csv(folder / "trades.csv", index=False)
    strategy = result["strategy"][["date", "close", "fast", "slow", "position", "equity"]].copy()
    strategy["date"] = strategy.date.astype(str)
    rows = strategy.to_dict("records")
    metrics = result["metrics"]
    points = ",".join(f"{i},{r['equity']:.2f}" for i, r in enumerate(rows))
    html = f"""<!doctype html><meta charset='utf-8'><title>回测报告 {result['run_id']}</title>
<style>body{{font-family:Arial;max-width:1000px;margin:40px auto;color:#222}} .metric{{display:inline-block;margin:8px 24px 8px 0}} table{{border-collapse:collapse}}td,th{{padding:6px 12px;border-bottom:1px solid #ddd}}</style>
<h1>量化回测报告</h1><p>运行 ID: <code>{result['run_id']}</code></p><h2>指标</h2>
<div class='metric'>策略收益率: <b>{metrics['strategy']['total_return']:.2%}</b></div><div class='metric'>策略最大回撤: <b>{metrics['strategy']['max_drawdown']:.2%}</b></div><div class='metric'>交易次数: <b>{metrics['strategy']['trade_count']}</b></div>
<div class='metric'>基准收益率: <b>{metrics['benchmark']['total_return']:.2%}</b></div><h2>净值</h2><svg viewBox='0 0 900 220' width='100%' preserveAspectRatio='none'><polyline fill='none' stroke='#1464f4' stroke-width='2' points='{points}'/></svg>
<h2>配置</h2><pre>{json.dumps(result['config'], ensure_ascii=False, indent=2)}</pre><p>研究结果不代表未来收益，报告仅用于回测研究。</p>"""
    (folder / "report.html").write_text(html, encoding="utf-8")
    return folder
