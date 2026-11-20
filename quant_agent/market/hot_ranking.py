"""Fetch and export Eastmoney's current A-share popularity ranking."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import pandas as pd


class HotRankingService:
    def __init__(self):
        root = Path(__file__).resolve().parents[2]
        self.export_dir = Path(os.getenv("QUANT_CSV_EXPORT_DIR", str(root / "data" / "market"))).resolve()

    def collect_today(self):
        try:
            import akshare as ak
            frame = ak.stock_hot_rank_em()
        except ImportError as exc:
            raise RuntimeError("AkShare 未安装，无法获取东方财富人气榜") from exc
        if frame is None or frame.empty:
            raise ValueError("人气榜数据为空，请稍后重试")
        frame = frame.copy()
        frame.columns = [str(c).strip() for c in frame.columns]
        rename = {"当前排名": "rank", "代码": "symbol", "股票名称": "name", "最新价": "price", "涨跌额": "change", "涨跌幅": "change_percent"}
        frame = frame.rename(columns=rename)
        required = {"rank", "symbol", "name"}
        if not required.issubset(frame.columns):
            raise ValueError(f"人气榜字段不完整：{','.join(frame.columns)}")
        frame["rank_date"] = datetime.now().astimezone().date().isoformat()
        frame["source"] = "eastmoney_popularity_rank_via_akshare"
        frame = frame[["rank_date", "rank", "symbol", "name", "price", "change", "change_percent", "source"]]
        self.export_dir.mkdir(parents=True, exist_ok=True)
        path = self.export_dir / f"hot_rank_{frame.iloc[0]['rank_date']}.csv"
        temp = path.with_suffix(".csv.tmp")
        frame.to_csv(temp, index=False, encoding="utf-8-sig")
        temp.replace(path)
        return {"date": frame.iloc[0]["rank_date"], "source": "东方财富个股人气榜（AkShare）",
                "fetched_at": datetime.now(timezone.utc).isoformat(), "count": len(frame),
                "csv_path": str(path), "csv_download_url": f"/v1/market-data/hot-ranking/csv?date={frame.iloc[0]['rank_date']}",
                "rows": json.loads(frame.to_json(orient="records", force_ascii=False))}

    def csv_path(self, day):
        return self.export_dir / f"hot_rank_{day}.csv"
