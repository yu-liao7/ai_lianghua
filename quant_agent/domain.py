"""Stable domain contracts shared by API, agent, backtest and paper trading."""
from dataclasses import dataclass, asdict
from datetime import datetime
from enum import Enum
from uuid import uuid4


class RunType(str, Enum):
    BACKTEST = "backtest"
    PAPER = "paper"


@dataclass(frozen=True)
class ResearchRequest:
    user_text: str
    market: str = "CN"
    symbol: str | None = None
    fast_window: int | None = None
    slow_window: int | None = None
    start: str | None = None
    end: str | None = None
    data_provider: str | None = None
    adjustment: str | None = None


@dataclass
class AuditEvent:
    action: str
    actor_id: str
    request_id: str = ""
    metadata: dict | None = None
    created_at: str = ""

    def __post_init__(self):
        self.request_id = self.request_id or uuid4().hex
        self.created_at = self.created_at or datetime.utcnow().isoformat()

    def as_dict(self):
        return asdict(self)

