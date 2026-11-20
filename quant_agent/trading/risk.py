from dataclasses import dataclass
from .paper import PaperOrder


@dataclass(frozen=True)
class RiskLimits:
    max_order_value: float = 100000.0
    max_position_quantity: int = 100000


class RiskEngine:
    def __init__(self, limits=None):
        self.limits = limits or RiskLimits()

    def check(self, order: PaperOrder, price: float):
        if price <= 0:
            raise ValueError("价格必须大于 0")
        if order.quantity * price > self.limits.max_order_value:
            raise ValueError("订单超过单笔金额限制")
        if order.quantity > self.limits.max_position_quantity:
            raise ValueError("订单超过数量限制")
        return True
