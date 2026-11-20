"""One-shot daily CSV collection, suitable for Windows Task Scheduler."""
import argparse
import json
from datetime import datetime, timedelta, timezone, date
from pathlib import Path
import shutil
import time

from .full_market import FullMarketCollector


def china_today():
    return datetime.now(timezone(timedelta(hours=8))).date()


def collect(day, output, adjustment="none", collector_factory=FullMarketCollector):
    output = Path(output).resolve()
    if day.weekday() >= 5:
        print(f"{day}: weekend, skipped", flush=True)
        return 0
    output.mkdir(parents=True, exist_ok=True)
    collector = collector_factory(export_dir=output / "tasks")
    try:
        matching = [j for j in collector.jobs.values() if j["start"] == day.isoformat()
                    and j["end"] == day.isoformat() and j["adjustment"] == adjustment]
        latest = sorted(matching, key=lambda j: j["created_at"])[-1] if matching else None
        if latest and latest["status"] in {"failed", "interrupted", "completed_with_errors"}:
            job = collector.retry(latest["job_id"])
        elif latest and latest["status"] == "completed":
            job = latest
        else:
            job = collector.submit(day.isoformat(), day.isoformat(), adjustment)
        while True:
            job = collector.get(job["job_id"])
            print(f"{day}: {job['status']} {job['completed']}/{job['total']} succeeded={job['succeeded']} failed={job['failed']}", flush=True)
            if job["status"] not in {"running", "queued"}:
                break
            time.sleep(30)
        # Never label a partial or empty result as a complete daily file.
        suffix = "" if job["status"] == "completed" else ".partial"
        path = output / f"a_share_{day}_{adjustment}{suffix}.csv"
        if job.get("csv_path") and Path(job["csv_path"]).is_file():
            temp = path.with_suffix(".tmp")
            shutil.copyfile(job["csv_path"], temp)
            temp.replace(path)
        summary = {key: job.get(key) for key in ("job_id", "status", "total", "succeeded", "failed", "error")}
        summary.update(date=day.isoformat(), adjustment=adjustment, csv_path=str(path) if path.exists() else None,
                       job_path=str(collector.root / job["job_id"] / "job.json"))
        manifest = output / f"a_share_{day}_{adjustment}.json"
        temp = manifest.with_suffix(".tmp")
        temp.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(manifest)
        print(json.dumps(summary, ensure_ascii=False), flush=True)
        return 0 if job["status"] == "completed" else 1
    finally:
        collector.pool.shutdown(wait=True)


def main():
    parser = argparse.ArgumentParser(description="Collect today's A-share daily bars as CSV (China time)")
    parser.add_argument("--date", type=date.fromisoformat, default=None, help="YYYY-MM-DD; defaults to today in UTC+8")
    parser.add_argument("--output", default=str(Path(__file__).resolve().parents[2] / "data" / "daily"))
    parser.add_argument("--adjustment", choices=["none", "qfq", "hfq"], default="none")
    args = parser.parse_args()
    raise SystemExit(collect(args.date or china_today(), args.output, args.adjustment))


if __name__ == "__main__":
    main()
