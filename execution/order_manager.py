"""
Order Manager
Handles order creation, tracking, and state management.
"""

from enum import Enum
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional, Dict, List, Callable
from uuid import uuid4
from loguru import logger


class OrderStatus(Enum):
    """Order status states."""
    PENDING = "PENDING"
    OPEN = "OPEN"
    FILLED = "FILLED"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"
    TRIGGERED = "TRIGGERED"  # For SL orders


class OrderType(Enum):
    """Order types."""
    MARKET = "MARKET"
    LIMIT = "LIMIT"
    SL = "SL"  # Stop Loss
    SL_M = "SL-M"  # Stop Loss Market


class TransactionType(Enum):
    """Transaction types."""
    BUY = "BUY"
    SELL = "SELL"


class ProductType(Enum):
    """Product types."""
    INTRADAY = "INTRADAY"  # MIS
    DELIVERY = "DELIVERY"  # CNC
    CARRYFORWARD = "CARRYFORWARD"  # NRML


@dataclass
class Order:
    """Represents a trading order."""
    # Required fields
    symbol: str
    token: str
    exchange: str
    transaction_type: TransactionType
    quantity: int
    order_type: OrderType
    product_type: ProductType

    # Optional price fields
    price: float = 0.0
    trigger_price: float = 0.0

    # Auto-generated fields
    order_id: str = field(default_factory=lambda: str(uuid4())[:8].upper())
    status: OrderStatus = OrderStatus.PENDING
    filled_quantity: int = 0
    average_price: float = 0.0

    # Timestamps
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)
    filled_at: Optional[datetime] = None

    # Strategy reference
    strategy_name: str = ""
    tag: str = ""

    # Broker order ID (when submitted to real broker)
    broker_order_id: Optional[str] = None

    # Error message if rejected
    rejection_reason: str = ""

    def __post_init__(self):
        """Convert string enums to Enum types if needed."""
        if isinstance(self.transaction_type, str):
            self.transaction_type = TransactionType(self.transaction_type)
        if isinstance(self.order_type, str):
            self.order_type = OrderType(self.order_type)
        if isinstance(self.product_type, str):
            self.product_type = ProductType(self.product_type)
        if isinstance(self.status, str):
            self.status = OrderStatus(self.status)

    @property
    def is_buy(self) -> bool:
        return self.transaction_type == TransactionType.BUY

    @property
    def is_sell(self) -> bool:
        return self.transaction_type == TransactionType.SELL

    @property
    def is_complete(self) -> bool:
        return self.status in [OrderStatus.FILLED, OrderStatus.CANCELLED, OrderStatus.REJECTED]

    @property
    def is_active(self) -> bool:
        return self.status in [OrderStatus.PENDING, OrderStatus.OPEN, OrderStatus.PARTIALLY_FILLED, OrderStatus.TRIGGERED]

    @property
    def pending_quantity(self) -> int:
        return self.quantity - self.filled_quantity

    def to_dict(self) -> Dict:
        """Convert order to dictionary."""
        return {
            "order_id": self.order_id,
            "symbol": self.symbol,
            "token": self.token,
            "exchange": self.exchange,
            "transaction_type": self.transaction_type.value,
            "quantity": self.quantity,
            "order_type": self.order_type.value,
            "product_type": self.product_type.value,
            "price": self.price,
            "trigger_price": self.trigger_price,
            "status": self.status.value,
            "filled_quantity": self.filled_quantity,
            "average_price": self.average_price,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
            "filled_at": self.filled_at.isoformat() if self.filled_at else None,
            "strategy_name": self.strategy_name,
            "tag": self.tag,
            "broker_order_id": self.broker_order_id,
            "rejection_reason": self.rejection_reason,
        }


class OrderManager:
    """
    Manages order lifecycle and tracking.
    """

    def __init__(self):
        self.orders: Dict[str, Order] = {}
        self.order_callbacks: List[Callable[[Order], None]] = []

    def create_order(
        self,
        symbol: str,
        token: str,
        exchange: str,
        transaction_type: str,
        quantity: int,
        order_type: str = "MARKET",
        product_type: str = "INTRADAY",
        price: float = 0.0,
        trigger_price: float = 0.0,
        strategy_name: str = "",
        tag: str = ""
    ) -> Order:
        """
        Create a new order.

        Returns:
            Created Order object
        """
        order = Order(
            symbol=symbol,
            token=token,
            exchange=exchange,
            transaction_type=TransactionType(transaction_type),
            quantity=quantity,
            order_type=OrderType(order_type),
            product_type=ProductType(product_type),
            price=price,
            trigger_price=trigger_price,
            strategy_name=strategy_name,
            tag=tag,
        )

        self.orders[order.order_id] = order
        logger.info(f"Created order: {order.order_id} - {transaction_type} {quantity} {symbol}")

        return order

    def get_order(self, order_id: str) -> Optional[Order]:
        """Get order by ID."""
        return self.orders.get(order_id)

    def get_orders_by_status(self, status: OrderStatus) -> List[Order]:
        """Get all orders with a specific status."""
        return [o for o in self.orders.values() if o.status == status]

    def get_active_orders(self) -> List[Order]:
        """Get all active (not completed) orders."""
        return [o for o in self.orders.values() if o.is_active]

    def get_orders_by_symbol(self, symbol: str) -> List[Order]:
        """Get all orders for a symbol."""
        return [o for o in self.orders.values() if o.symbol == symbol]

    def get_orders_by_strategy(self, strategy_name: str) -> List[Order]:
        """Get all orders for a strategy."""
        return [o for o in self.orders.values() if o.strategy_name == strategy_name]

    def update_order_status(
        self,
        order_id: str,
        status: OrderStatus,
        filled_quantity: int = None,
        average_price: float = None,
        rejection_reason: str = ""
    ) -> Optional[Order]:
        """
        Update order status.

        Returns:
            Updated Order or None if not found
        """
        order = self.orders.get(order_id)
        if not order:
            logger.warning(f"Order not found: {order_id}")
            return None

        order.status = status
        order.updated_at = datetime.now()

        if filled_quantity is not None:
            order.filled_quantity = filled_quantity

        if average_price is not None:
            order.average_price = average_price

        if status == OrderStatus.FILLED:
            order.filled_at = datetime.now()

        if rejection_reason:
            order.rejection_reason = rejection_reason

        logger.info(f"Order {order_id} status updated: {status.value}")

        # Notify callbacks
        self._notify_callbacks(order)

        return order

    def cancel_order(self, order_id: str) -> bool:
        """
        Cancel an order.

        Returns:
            True if cancelled, False if not possible
        """
        order = self.orders.get(order_id)
        if not order:
            logger.warning(f"Order not found: {order_id}")
            return False

        if not order.is_active:
            logger.warning(f"Order {order_id} cannot be cancelled (status: {order.status})")
            return False

        order.status = OrderStatus.CANCELLED
        order.updated_at = datetime.now()

        logger.info(f"Order {order_id} cancelled")
        self._notify_callbacks(order)

        return True

    def fill_order(
        self,
        order_id: str,
        fill_price: float,
        fill_quantity: int = None
    ) -> Optional[Order]:
        """
        Fill an order (partially or fully).

        Args:
            order_id: Order ID to fill
            fill_price: Price at which filled
            fill_quantity: Quantity filled (default: full quantity)
        """
        order = self.orders.get(order_id)
        if not order:
            logger.warning(f"Order not found: {order_id}")
            return None

        if not order.is_active:
            logger.warning(f"Order {order_id} is not active")
            return None

        if fill_quantity is None:
            fill_quantity = order.pending_quantity

        # Calculate new average price
        total_value = (order.filled_quantity * order.average_price) + (fill_quantity * fill_price)
        new_filled_qty = order.filled_quantity + fill_quantity
        order.average_price = total_value / new_filled_qty if new_filled_qty > 0 else 0
        order.filled_quantity = new_filled_qty
        order.updated_at = datetime.now()

        if order.filled_quantity >= order.quantity:
            order.status = OrderStatus.FILLED
            order.filled_at = datetime.now()
        else:
            order.status = OrderStatus.PARTIALLY_FILLED

        logger.info(f"Order {order_id} filled: {fill_quantity} @ {fill_price}")
        self._notify_callbacks(order)

        return order

    def add_callback(self, callback: Callable[[Order], None]):
        """Add a callback for order updates."""
        self.order_callbacks.append(callback)

    def remove_callback(self, callback: Callable[[Order], None]):
        """Remove a callback."""
        self.order_callbacks = [cb for cb in self.order_callbacks if cb != callback]

    def _notify_callbacks(self, order: Order):
        """Notify all callbacks of order update."""
        for callback in self.order_callbacks:
            try:
                callback(order)
            except Exception as e:
                logger.error(f"Order callback error: {e}")

    def get_order_history(self, limit: int = 100) -> List[Dict]:
        """Get order history as list of dicts."""
        orders = sorted(
            self.orders.values(),
            key=lambda x: x.created_at,
            reverse=True
        )[:limit]
        return [o.to_dict() for o in orders]

    def clear_completed_orders(self):
        """Remove completed orders from memory."""
        completed_ids = [
            oid for oid, order in self.orders.items()
            if order.is_complete
        ]
        for oid in completed_ids:
            del self.orders[oid]
        logger.info(f"Cleared {len(completed_ids)} completed orders")
