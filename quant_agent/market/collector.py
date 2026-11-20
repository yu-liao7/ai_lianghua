"""Background daily-bar collection with SQLite persistence and incremental refresh."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta, datetime, timezone
from threading import RLock
from uuid import uuid4
import os
from pathlib import Path
import pandas as pd


class MarketDataCollector:
    def __init__(self, market_data, store):
        self.market_data, self.store = market_data, store
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="market-collector")
        self._lock = RLock()
        self._jobs = {}
        project_root = Path(__file__).resolve().parents[2]
        self.export_dir = Path(os.getenv("QUANT_CSV_EXPORT_DIR", str(project_root / "data" / "market"))).resolve()

    def submit(self, symbols, provider="akshare", adjustment="none", start=None):
        if not symbols or len(symbols) > 500:
            raise ValueError("symbols 必须包含 1 至 500 个 A 股代码")
        symbols = list(dict.fromkeys(symbol.strip() for symbol in symbols))
        with self._lock:
            if any(job["status"] == "running" for job in self._jobs.values()):
                raise ValueError("已有采集任务正在运行")
            job_id = uuid4().hex
            job = {"job_id": job_id, "status": "queued", "symbols": symbols, "provider": provider,
                   "adjustment": adjustment, "created_at": datetime.now(timezone.utc).isoformat(),
                   "completed": 0, "total": len(symbols), "results": [], "error": None}
            self._jobs[job_id] = job
            self._executor.submit(self._run, job_id, start)
        return dict(job)

    def _run(self, job_id, start):
        with self._lock: self._jobs[job_id]["status"] = "running"
        for symbol in self._jobs[job_id]["symbols"]:
            try:
                saved = self.store.get_market_bars(symbol, adjustment=self._jobs[job_id]["adjustment"], limit=1)
                # Re-fetch a small overlap to capture corrections and the latest completed trading day.
                since = start or ((date.fromisoformat(saved[-1]["date"]) - timedelta(days=7)).isoformat() if saved else "1990-01-01")
                snapshot = self.market_data.daily_snapshot(symbol, since, date.today().isoformat(), self._jobs[job_id]["adjustment"], self._jobs[job_id]["provider"])
                count = self.store.upsert_market_bars(symbol, self._jobs[job_id]["adjustment"], snapshot["provider"], snapshot["bars"])
                all_bars = self.store.get_market_bars(symbol, adjustment=self._jobs[job_id]["adjustment"], limit=20000)
                self.export_dir.mkdir(parents=True, exist_ok=True)
                path = self.export_dir / f"{symbol}_{self._jobs[job_id]['adjustment']}_daily.csv"
                temp_path = path.with_suffix(".csv.tmp")
                pd.DataFrame(all_bars).drop(columns=["provider", "collected_at"], errors="ignore").to_csv(temp_path, index=False, encoding="utf-8-sig")
                temp_path.replace(path)
                result = {"symbol": symbol, "status": "completed", "rows_upserted": count,
                          "csv_path": str(path), "csv_download_url": f"/v1/data-collection/csv/{symbol}?adjustment={self._jobs[job_id]['adjustment']}",
                          "data_version": snapshot["data_version"], "quality": snapshot["quality"]}
            except Exception as exc:
                result = {"symbol": symbol, "status": "failed", "error": str(exc)}
            with self._lock:
                job = self._jobs[job_id]
                job["results"].append(result)
                job["completed"] += 1
        with self._lock:
            job = self._jobs[job_id]
            job["status"] = "completed" if all(r["status"] == "completed" for r in job["results"]) else "completed_with_errors"
            job["finished_at"] = datetime.now(timezone.utc).isoformat()

    def get(self, job_id):
        with self._lock:
            job = self._jobs.get(job_id)
            return dict(job) if job else None

    def csv_path(self, symbol, adjustment):
        return self.export_dir / f"{symbol}_{adjustment}_daily.csv"
