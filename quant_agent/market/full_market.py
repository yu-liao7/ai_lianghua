"""Serial, rate-limited A-share collection. CSV is the source of persistence."""
import copy
import csv
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from threading import RLock
from uuid import uuid4

import pandas as pd

from .data_provider import AkshareMarketDataProvider, normalize_daily_frame, normalize_symbol


def now():
    return datetime.now(timezone.utc).isoformat()


class FullMarketCollector:
    columns = ["symbol", "date", "open", "high", "low", "close", "volume", "amount", "turnover_rate"]

    def __init__(self, export_dir=None, provider=None, universe_loader=None, interval=1.0):
        root = Path(__file__).resolve().parents[2]
        self.root = Path(export_dir or os.getenv("QUANT_CSV_EXPORT_DIR", str(root / "data" / "market"))) / "full_market"
        self.root.mkdir(parents=True, exist_ok=True)
        self.provider = provider or AkshareMarketDataProvider()
        self.universe_loader = universe_loader or self._universe
        self.interval = interval
        self.lock = RLock()
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="full-market")
        self.jobs = {}
        for path in self.root.glob("*/job.json"):
            job = json.loads(path.read_text(encoding="utf-8"))
            if job["status"] in {"queued", "running"}:
                job["status"] = "interrupted"
                job["error"] = "服务重启中断任务；可调用 retry 接口继续未完成股票"
                self._save(job)
            self.jobs[job["job_id"]] = job

    @staticmethod
    def _universe():
        import akshare as ak
        frame = ak.stock_info_a_code_name()
        if frame is None or frame.empty or not {"code", "name"}.issubset(frame.columns):
            raise ValueError("全市场股票清单为空或字段发生变化")
        frame = frame[["code", "name"]].rename(columns={"code": "symbol"})
        frame["symbol"] = frame.symbol.astype(str).str.zfill(6).map(normalize_symbol)
        return frame.drop_duplicates("symbol").sort_values("symbol").to_dict("records")

    def _save(self, job):
        directory = self.root / job["job_id"]
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / "job.json"
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(path)

    def submit(self, start=None, end=None, adjustment="none"):
        end = end or date.today().isoformat()
        start = start or (date.today() - timedelta(days=365)).isoformat()
        start, end = date.fromisoformat(start).isoformat(), date.fromisoformat(end).isoformat()
        if start > end or end > date.today().isoformat():
            raise ValueError("日期要求 start <= end <= 今天")
        if adjustment not in {"none", "qfq", "hfq"}:
            raise ValueError("adjustment 必须是 none/qfq/hfq")
        with self.lock:
            if any(j["status"] in {"queued", "running"} for j in self.jobs.values()):
                raise ValueError("已有全市场任务正在执行，请等待其结束")
            job = {"job_id": uuid4().hex, "status": "queued", "start": start, "end": end,
                   "adjustment": adjustment, "created_at": now(), "provider": "akshare",
                   "total": 0, "completed": 0, "succeeded": 0, "failed": 0,
                   "universe": [], "results": {}, "error": None, "csv_path": None}
            self.jobs[job["job_id"]] = job
            self._save(job)
            self.pool.submit(self._run, job["job_id"])
            return copy.deepcopy(job)

    def retry(self, job_id):
        with self.lock:
            job = self.jobs[job_id]
            if job["status"] not in {"failed", "completed_with_errors", "interrupted"}:
                raise ValueError("只能重试失败、部分失败或中断的任务")
            if any(j["status"] in {"queued", "running"} for j in self.jobs.values()):
                raise ValueError("已有全市场任务正在执行")
            job.update(status="queued", error=None)
            self._save(job)
            self.pool.submit(self._run, job_id)
            return copy.deepcopy(job)

    def get(self, job_id):
        with self.lock:
            return copy.deepcopy(self.jobs.get(job_id))

    def summaries(self, page=1, page_size=20):
        fields = ("job_id", "status", "start", "end", "adjustment", "created_at", "total", "completed", "succeeded", "failed", "current_symbol", "error", "csv_download_url")
        with self.lock:
            all_jobs = sorted(self.jobs.values(), key=lambda j: j["created_at"], reverse=True)
            page = max(1, int(page)); page_size = min(100, max(1, int(page_size)))
            jobs = all_jobs[(page - 1) * page_size:page * page_size]
            return {"page": page, "page_size": page_size, "total": len(all_jobs), "pages": (len(all_jobs) + page_size - 1) // page_size,
                    "items": [{key: job.get(key) for key in fields} for job in jobs]}

    def _run(self, job_id):
        job = self.jobs[job_id]
        try:
            with self.lock:
                job.update(status="running", error=None)
                self._save(job)
            if not job["universe"]:
                universe = self.universe_loader()
                if not universe:
                    raise ValueError("全市场股票清单为空")
                with self.lock:
                    job["universe"] = universe
                    job["total"] = len(universe)
                    pd.DataFrame(universe).to_csv(self.root / job_id / "universe.csv", index=False, encoding="utf-8-sig")
                    self._save(job)
            for item in job["universe"]:
                symbol = item["symbol"]
                if job["results"].get(symbol, {}).get("status") == "completed":
                    continue
                with self.lock:
                    job["current_symbol"] = symbol
                result = None
                for attempt in range(3):
                    try:
                        raw = self.provider.daily(symbol, job["start"], job["end"], job["adjustment"])
                        frame, quality = normalize_daily_frame(raw)
                        frame = frame.loc[(frame.date >= pd.Timestamp(job["start"])) & (frame.date <= pd.Timestamp(job["end"]))].copy()
                        if frame.empty:
                            raise ValueError("所选日期范围内没有有效日线，可能为休市、停牌或上游尚未更新")
                        frame["symbol"] = symbol
                        frame["date"] = frame.date.dt.strftime("%Y-%m-%d")
                        path = self.root / job_id / f"{symbol}.csv"
                        temp = path.with_suffix(".tmp")
                        frame[self.columns].to_csv(temp, index=False, encoding="utf-8-sig")
                        temp.replace(path)
                        result = {"status": "completed", "rows": len(frame), "quality": quality}
                        break
                    except Exception as exc:
                        result = {"status": "failed", "error": str(exc), "attempts": attempt + 1}
                        if attempt < 2:
                            time.sleep(self.interval * (attempt + 1))
                with self.lock:
                    job["results"][symbol] = result
                    job["completed"] = len(job["results"])
                    job["succeeded"] = sum(r["status"] == "completed" for r in job["results"].values())
                    job["failed"] = job["completed"] - job["succeeded"]
                    self._save(job)
                time.sleep(self.interval)
            path = self._merge(job)
            with self.lock:
                job.update(status="completed_with_errors" if job["failed"] else "completed",
                           finished_at=now(), csv_path=str(path),
                           csv_download_url=f"/v1/data-collection/full-market/jobs/{job_id}/csv")
                self._save(job)
        except Exception as exc:
            with self.lock:
                job.update(status="failed", error=str(exc), finished_at=now())
                self._save(job)

    def _merge(self, job):
        directory = self.root / job["job_id"]
        path = directory / "all_daily.csv"
        temp = path.with_suffix(".tmp")
        # Stream through stock files instead of loading the full market into memory.
        with temp.open("w", encoding="utf-8-sig", newline="") as output:
            writer = csv.writer(output)
            writer.writerow(self.columns)
            for item in job["universe"]:
                if job["results"].get(item["symbol"], {}).get("status") != "completed":
                    continue
                with (directory / f"{item['symbol']}.csv").open(encoding="utf-8-sig", newline="") as source:
                    rows = csv.reader(source)
                    next(rows)
                    writer.writerows(rows)
        temp.replace(path)
        return path
