import pandas as pd


def load_prices(path: str, start: str | None = None, end: str | None = None) -> pd.DataFrame:
    frame = pd.read_csv(path)
    required = {"date", "close"}
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"CSV 缺少字段: {', '.join(sorted(missing))}")
    frame["date"] = pd.to_datetime(frame["date"], errors="coerce").dt.normalize()
    frame["close"] = pd.to_numeric(frame["close"], errors="coerce")
    if start:
        frame = frame[frame["date"] >= pd.Timestamp(start)]
    if end:
        frame = frame[frame["date"] <= pd.Timestamp(end)]
    if frame.empty:
        raise ValueError("筛选后没有可用行情")
    return frame.reset_index(drop=True)
