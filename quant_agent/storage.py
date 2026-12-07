"""SQLite persistence for local deployment; replace repository with PostgreSQL in production."""
import json, sqlite3
from contextlib import contextmanager, closing
from datetime import datetime
from threading import Lock

class Store:
    def __init__(self, path="quant_agent.db"):
        self.path = str(path)
        self._lock = Lock()
        self._memory = sqlite3.connect(self.path, check_same_thread=False) if self.path == ":memory:" else None
        with self._connection() as db:
            db.execute("CREATE TABLE IF NOT EXISTS runs (run_id TEXT PRIMARY KEY, status TEXT, config TEXT, metrics TEXT, created_at TEXT, result_data TEXT NOT NULL DEFAULT '{}')")
            columns = {row[1] for row in db.execute("PRAGMA table_info(runs)")}
            if "result_data" not in columns:
                db.execute("ALTER TABLE runs ADD COLUMN result_data TEXT NOT NULL DEFAULT '{}'")
            db.execute("CREATE TABLE IF NOT EXISTS audit (id INTEGER PRIMARY KEY AUTOINCREMENT, action TEXT, actor_id TEXT, request_id TEXT, metadata TEXT, created_at TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS market_bars (symbol TEXT NOT NULL, frequency TEXT NOT NULL, adjustment TEXT NOT NULL, trade_date TEXT NOT NULL, open REAL, high REAL, low REAL, close REAL, volume REAL, amount REAL, turnover_rate REAL, provider TEXT NOT NULL, collected_at TEXT NOT NULL, PRIMARY KEY(symbol, frequency, adjustment, trade_date))")
            db.execute("CREATE INDEX IF NOT EXISTS idx_market_bars_lookup ON market_bars(symbol, frequency, adjustment, trade_date)")

    @contextmanager
    def _connection(self):
        if self._memory is not None:
            with self._lock, self._memory:
                yield self._memory
        else:
            with closing(sqlite3.connect(self.path)) as db, db:
                yield db

    def create_run(self, run_id, config):
        with self._connection() as db:
            db.execute("INSERT INTO runs (run_id,status,config,metrics,created_at,result_data) VALUES (?, ?, ?, ?, ?, ?)", (run_id, "created", json.dumps(config, ensure_ascii=False), "{}", datetime.utcnow().isoformat(), "{}"))

    def finish_run(self, run_id, metrics, result_data=None):
        with self._connection() as db:
            db.execute("UPDATE runs SET status=?, metrics=?, result_data=? WHERE run_id=?", ("completed", json.dumps(metrics), json.dumps(result_data or {}, ensure_ascii=False), run_id))

    def add_audit(self, event):
        with self._connection() as db:
            db.execute("INSERT INTO audit(action,actor_id,request_id,metadata,created_at) VALUES(?,?,?,?,?)", (event.action, event.actor_id, event.request_id, json.dumps(event.metadata or {}, ensure_ascii=False), event.created_at))

    def get_run(self, run_id):
        with self._connection() as db:
            row = db.execute("SELECT run_id,status,config,metrics,created_at,result_data FROM runs WHERE run_id=?", (run_id,)).fetchone()
        if not row: return None
        return {"run_id": row[0], "status": row[1], "config": json.loads(row[2]), "metrics": json.loads(row[3]), "created_at": row[4], **json.loads(row[5])}

    def dashboard_overview(self):
        with self._connection() as db:
            market = db.execute("SELECT COUNT(DISTINCT symbol), COUNT(*), MAX(trade_date), MAX(collected_at) FROM market_bars WHERE frequency='1d' AND adjustment='none'").fetchone()
            count = db.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
            rows = db.execute("SELECT run_id,status,config,metrics,created_at FROM runs ORDER BY created_at DESC, run_id DESC LIMIT 20").fetchall()
        return {"market": dict(zip(("symbols", "bars", "latest_trade_date", "collected_at"), market)),
                "run_count": count, "runs": [{"run_id": r[0], "status": r[1], "config": json.loads(r[2]), "metrics": json.loads(r[3]), "created_at": r[4]} for r in rows]}

    def list_runs(self, page=1, page_size=10):
        page = max(1, int(page)); page_size = min(100, max(1, int(page_size))); offset = (page - 1) * page_size
        with self._connection() as db:
            total = db.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
            rows = db.execute("SELECT run_id,status,config,metrics,created_at FROM runs ORDER BY created_at DESC, run_id DESC LIMIT ? OFFSET ?", (page_size, offset)).fetchall()
        return {"page": page, "page_size": page_size, "total": total, "pages": (total + page_size - 1) // page_size,
                "items": [{"run_id": r[0], "status": r[1], "config": json.loads(r[2]), "metrics": json.loads(r[3]), "created_at": r[4]} for r in rows]}

    def upsert_market_bars(self, symbol, adjustment, provider, bars):
        now = datetime.utcnow().isoformat()
        rows = [(symbol, "1d", adjustment, str(bar["date"])[:10], bar.get("open"), bar.get("high"), bar.get("low"), bar.get("close"), bar.get("volume"), bar.get("amount"), bar.get("turnover_rate"), provider, now) for bar in bars]
        with self._connection() as db:
            db.executemany("INSERT INTO market_bars(symbol,frequency,adjustment,trade_date,open,high,low,close,volume,amount,turnover_rate,provider,collected_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(symbol,frequency,adjustment,trade_date) DO UPDATE SET open=excluded.open,high=excluded.high,low=excluded.low,close=excluded.close,volume=excluded.volume,amount=excluded.amount,turnover_rate=excluded.turnover_rate,provider=excluded.provider,collected_at=excluded.collected_at", rows)
        return len(rows)

    def get_market_bars(self, symbol, start=None, end=None, adjustment="none", limit=5000):
        sql = "SELECT trade_date,open,high,low,close,volume,amount,turnover_rate,provider,collected_at FROM market_bars WHERE symbol=? AND frequency='1d' AND adjustment=?"
        params = [symbol, adjustment]
        if start: sql += " AND trade_date>=?"; params.append(start)
        if end: sql += " AND trade_date<=?"; params.append(end)
        sql += " ORDER BY trade_date DESC LIMIT ?"; params.append(limit)
        with self._connection() as db:
            rows = db.execute(sql, params).fetchall()
        keys = ("date","open","high","low","close","volume","amount","turnover_rate","provider","collected_at")
        return [dict(zip(keys, row)) for row in reversed(rows)]
