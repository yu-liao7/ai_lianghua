from dataclasses import dataclass, field
from datetime import datetime, timezone
from uuid import uuid4


@dataclass
class PaperOrder:
    symbol: str
    side: str
    quantity: int
    limit_price: float | None = None
    order_id: str = field(default_factory=lambda: uuid4().hex[:12])
    status: str = "PENDING"
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class PaperBroker:
    """A bounded paper broker with explicit state transitions for later adapter replacement."""

    def __init__(self, cash: float = 100000.0):
        self.cash = cash
        self.positions: dict[str, int] = {}
        self.orders: list[PaperOrder] = []

    def submit(self, order: PaperOrder) -> PaperOrder:
        if order.quantity <= 0 or order.side not in {"BUY", "SELL"}:
            raise ValueError("非法模拟订单")
        order.status = "ACCEPTED"
        self.orders.append(order)
        return order

    def fill(self, order_id: str, price: float) -> PaperOrder:
        order = next((x for x in self.orders if x.order_id == order_id), None)
        if not order or order.status != "ACCEPTED":
            raise ValueError("订单不存在或不可成交")
        value = price * order.quantity
        if order.side == "BUY":
            if value > self.cash:
                raise ValueError("现金不足")
            self.cash -= value
            self.positions[order.symbol] = self.positions.get(order.symbol, 0) + order.quantity
        else:
            if self.positions.get(order.symbol, 0) < order.quantity:
                raise ValueError("持仓不足")
            self.cash += value
            self.positions[order.symbol] -= order.quantity
        order.status = "FILLED"
        return order
