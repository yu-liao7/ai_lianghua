from abc import ABC, abstractmethod
from datetime import date
import re
import pandas as pd


class MarketDataProvider(ABC):
    name = "base"

    @abstractmethod
    def daily(self, symbol: str, start=None, end=None, adjustment="none") -> pd.DataFrame: ...


def normalize_symbol(symbol: str) -> str:
    value = symbol.strip().upper()
    value = re.sub(r"\.(SH|SZ|SS)$", "", value)
    value = re.sub(r"^(SH|SZ|SS)", "", value)
    if value != "SPY" and not re.fullmatch(r"\d{6}", value):
        raise ValueError("标的代码格式无效；A 股请使用 6 位代码，例如 600000")
    return value


def normalize_daily_frame(frame: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    if frame is None or frame.empty:
        raise ValueError("数据源没有返回行情数据")
    data = frame.copy()
    data.columns = [str(column).strip().lower() for column in data.columns]
    if not {"date", "close"}.issubset(data.columns):
        raise ValueError("行情必须包含 date 和 close 字段")

    original_count = len(data)
    data["date"] = pd.to_datetime(data["date"], errors="coerce").dt.normalize()
    for column in ("open", "high", "low", "close", "volume", "amount", "turnover_rate"):
        if column in data:
            data[column] = pd.to_numeric(data[column], errors="coerce")
    valid = data["date"].notna() & data["close"].notna() & (data["close"] > 0)
    ohlc = [name for name in ("open", "high", "low", "close") if name in data]
    if len(ohlc) == 4:
        complete = data[ohlc].notna().all(axis=1)
        invalid_ohlc = complete & (
            (data[ohlc] <= 0).any(axis=1)
            | (data["high"] < data[["open", "close", "low"]].max(axis=1))
            | (data["low"] > data[["open", "close", "high"]].min(axis=1))
        )
        valid &= ~invalid_ohlc
    removed_invalid = int((~valid).sum())
    data = data.loc[valid].copy()
    duplicate_count = int(data.duplicated("date").sum())
    data = data.drop_duplicates("date", keep="last").sort_values("date").reset_index(drop=True)
    if data.empty:
        raise ValueError("清洗后没有有效行情记录")

    columns = ["date", "open", "high", "low", "close", "volume", "amount", "turnover_rate"]
    for column in columns:
        if column not in data:
            data[column] = float("nan")
    data = data[columns]
    warnings = []
    if removed_invalid:
        warnings.append(f"已剔除 {removed_invalid} 条日期、价格或 K 线关系无效的数据")
    if duplicate_count:
        warnings.append(f"发现并去重 {duplicate_count} 个重复交易日")
    if data["open"].isna().all():
        warnings.append("数据源未提供开盘价")
    quality = {
        "is_valid": True,
        "source_rows": original_count,
        "valid_rows": len(data),
        "removed_invalid_rows": removed_invalid,
        "removed_duplicate_dates": duplicate_count,
        "warnings": warnings,
    }
    return data, quality


class CsvMarketDataProvider(MarketDataProvider):
    name = "csv"

    def __init__(self, path, symbol=None):
        self.path = str(path)
        self.symbol = normalize_symbol(symbol) if symbol else None

    def daily(self, symbol, start=None, end=None, adjustment="none"):
        symbol = normalize_symbol(symbol)
        if not self.symbol:
            raise ValueError("自定义 CSV 必须设置 QUANT_DATA_SYMBOL")
        if symbol != self.symbol:
            raise ValueError(f"当前 CSV 仅包含 {self.symbol}；请使用对应标的或切换行情源")
        if adjustment != "none":
            raise ValueError("当前 CSV 未标明复权口径，仅支持 adjustment=none")
        from .prices import load_prices
        return load_prices(self.path, start, end)


class AkshareMarketDataProvider(MarketDataProvider):
    name = "akshare"

    def daily(self, symbol, start=None, end=None, adjustment="none"):
        try:
            import akshare as ak
        except ImportError as exc:
            raise RuntimeError("AkShare 未安装，请安装项目依赖后重试") from exc
        code = normalize_symbol(symbol)
        if code == "SPY":
            raise ValueError("AkShare A 股数据源不支持 SPY")
        start_date = pd.Timestamp(start).strftime("%Y%m%d") if start else "19900101"
        end_date = pd.Timestamp(end).strftime("%Y%m%d") if end else date.today().strftime("%Y%m%d")
        adjust_value = "" if adjustment == "none" else adjustment
        # AkShare renamed this interface in 1.20.46. Prefer the current API,
        # retaining the old name as a compatibility fallback for older installs.
        fetch = getattr(ak, "stock_zh_a_hist_em", None)
        if fetch is not None:
            raw = fetch(symbol=code, period="daily", start_date=start_date, end_date=end_date, adjust=adjust_value)
        else:
            fetch = getattr(ak, "stock_zh_a_hist", None)
            if fetch is None:
                raise RuntimeError("当前 AkShare 版本缺少 A 股历史行情接口，请升级：pip install -U akshare")
            raw = fetch(symbol=code, period="daily", start=start_date, end=end_date, adjust=adjust_value)
        names = {"日期": "date", "开盘": "open", "最高": "high", "最低": "low", "收盘": "close",
                 "成交量": "volume", "成交额": "amount", "换手率": "turnover_rate"}
        return raw.rename(columns=names)
