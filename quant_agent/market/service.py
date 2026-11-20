"""Market data facade: provider selection, normalized bars, quality, cache and version hash."""
from collections import OrderedDict
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
from threading import RLock
import time
import pandas as pd

from .data_provider import AkshareMarketDataProvider, CsvMarketDataProvider, normalize_daily_frame, normalize_symbol


class MarketDataService:
    def __init__(self, csv_path=None, csv_symbol=None, cache_ttl_seconds=300, cache_size=128):
        project_root = Path(__file__).resolve().parents[2]
        self.example_path = project_root / "examples" / "spy.csv"
        self.csv_path = Path(csv_path or os.getenv("QUANT_DATA_CSV") or self.example_path)
        self.csv_symbol = csv_symbol or os.getenv("QUANT_DATA_SYMBOL")
        if not self.csv_symbol and self.csv_path.resolve() == self.example_path.resolve():
            self.csv_symbol = "SPY"
        self.default_provider = os.getenv("QUANT_DATA_PROVIDER", "csv")
        self.cache_ttl_seconds = cache_ttl_seconds
        self.cache_size = cache_size
        self._cache = OrderedDict()
        self._lock = RLock()

    def sources(self):
        return {
            "default_provider": self.default_provider,
            "providers": [
                {"name": "akshare", "market": "CN", "available": self._akshare_available(), "adjustments": ["none", "qfq", "hfq"]},
                {"name": "csv", "market": "configured", "available": self.csv_path.is_file(), "adjustments": ["none"]},
            ],
        }

    @staticmethod
    def _akshare_available():
        try:
            import akshare  # noqa: F401
            return True
        except ImportError:
            return False

    def _provider(self, provider_name):
        name = provider_name or self.default_provider
        if name == "akshare":
            return AkshareMarketDataProvider()
        if name == "csv":
            return CsvMarketDataProvider(self.csv_path, self.csv_symbol)
        raise ValueError("provider 仅支持 csv 或 akshare")

    def daily_snapshot(self, symbol, start=None, end=None, adjustment="none", provider=None):
        normalized_symbol = normalize_symbol(symbol)
        start = self._normalize_date(start, "start") if start else None
        end = self._normalize_date(end, "end") if end else None
        if start and end and start > end:
            raise ValueError("start 必须早于或等于 end")
        if adjustment not in {"none", "qfq", "hfq"}:
            raise ValueError("adjustment 仅支持 none、qfq 或 hfq")
        selected = provider or self.default_provider
        cache_key = (selected, normalized_symbol, start, end, adjustment)
        now = time.monotonic()
        with self._lock:
            entry = self._cache.get(cache_key)
            if entry and now - entry["cached_at"] < self.cache_ttl_seconds:
                self._cache.move_to_end(cache_key)
                return self._snapshot(entry["frame"].copy(), entry["quality"], selected, normalized_symbol, adjustment, True)

        market_provider = self._provider(selected)
        raw = market_provider.daily(normalized_symbol, start, end, adjustment)
        frame, quality = normalize_daily_frame(raw)
        if start:
            frame = frame[frame.date >= pd.Timestamp(start)]
        if end:
            frame = frame[frame.date <= pd.Timestamp(end)]
        frame = frame.reset_index(drop=True)
        if frame.empty:
            raise ValueError("所选日期范围内没有有效行情")
        with self._lock:
            self._cache[cache_key] = {"frame": frame.copy(), "quality": quality, "cached_at": now}
            self._cache.move_to_end(cache_key)
            while len(self._cache) > self.cache_size:
                self._cache.popitem(last=False)
        return self._snapshot(frame, quality, selected, normalized_symbol, adjustment, False)

    @staticmethod
    def _normalize_date(value, field):
        try:
            return datetime.strptime(value, "%Y-%m-%d").date().isoformat()
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{field} 日期必须采用 YYYY-MM-DD 格式") from exc

    @staticmethod
    def _snapshot(frame, quality, provider, symbol, adjustment, cached):
        material = frame.copy()
        material["date"] = material.date.dt.strftime("%Y-%m-%d")
        data_version = hashlib.sha256((provider + "|" + symbol + "|" + adjustment + "|" + material.to_csv(index=False)).encode()).hexdigest()
        bars = []
        for row in material.to_dict("records"):
            bars.append({key: (None if value is None or (isinstance(value, float) and value != value) else value) for key, value in row.items()})
        return {
            "symbol": symbol,
            "market": "US" if symbol == "SPY" else "CN",
            "frequency": "1d",
            "provider": provider,
            "adjustment": adjustment,
            "count": len(bars),
            "date_range": {"start": bars[0]["date"], "end": bars[-1]["date"]},
            "data_version": data_version,
            "cached": cached,
            "fetched_at": datetime.now(timezone.utc).isoformat(),
            "quality": quality,
            "bars": bars,
        }
