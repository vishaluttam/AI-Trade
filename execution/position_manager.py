"""
Position Manager
Tracks open positions and calculates P&L.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional
from loguru import logger


@dataclass
class Position:
    """Represents an open trading position."""
    symbol: str
    token: str
    exchange: str
    quantity: int  # Positive for long, negative for short
    average_price: float
    product_type: str = "INTRADAY"

    # Current market data
    ltp: float = 0.0
    last_updated: datetime = field(default_factory=datetime.now)

    # Tracking
    strategy_name: str = ""
    trade_id: str = ""
    entry_time: datetime = field(default_factory=datetime.now)

    # P&L tracking
    realized_pnl: float = 0.0

    @property
    def is_long(self) -> bool:
        return self.quantity > 0

    @property
    def is_short(self) -> bool:
        return self.quantity < 0

    @property
    def abs_quantity(self) -> int:
        return abs(self.quantity)

    @property
    def value(self) -> float:
        """Position value at entry price."""
        return self.abs_quantity * self.average_price

    @property
    def current_value(self) -> float:
        """Position value at current price."""
        return self.abs_quantity * self.ltp if self.ltp > 0 else self.value

    @property
    def unrealized_pnl(self) -> float:
        """Calculate unrealized P&L."""
        if self.ltp <= 0:
            return 0.0

        if self.is_long:
            return (self.ltp - self.average_price) * self.abs_quantity
        else:
            return (self.average_price - self.ltp) * self.abs_quantity

    @property
    def unrealized_pnl_percent(self) -> float:
        """Calculate unrealized P&L percentage."""
        if self.value == 0:
            return 0.0
        return (self.unrealized_pnl / self.value) * 100

    @property
    def total_pnl(self) -> float:
        """Total P&L (realized + unrealized)."""
        return self.realized_pnl + self.unrealized_pnl

    def to_dict(self) -> Dict:
        """Convert position to dictionary."""
        return {
            "symbol": self.symbol,
            "token": self.token,
            "exchange": self.exchange,
            "quantity": self.quantity,
            "average_price": self.average_price,
            "ltp": self.ltp,
            "product_type": self.product_type,
            "strategy_name": self.strategy_name,
            "trade_id": self.trade_id,
            "entry_time": self.entry_time.isoformat(),
            "unrealized_pnl": self.unrealized_pnl,
            "realized_pnl": self.realized_pnl,
            "total_pnl": self.total_pnl,
            "pnl_percent": self.unrealized_pnl_percent,
        }


class PositionManager:
    """
    Manages all trading positions.
    """

    def __init__(self):
        self.positions: Dict[str, Position] = {}  # symbol -> Position
        self.closed_positions: List[Dict] = []  # History of closed positions
        self.total_realized_pnl: float = 0.0

    def get_position(self, symbol: str) -> Optional[Position]:
        """Get position for a symbol."""
        return self.positions.get(symbol)

    def get_all_positions(self) -> List[Position]:
        """Get all open positions."""
        return list(self.positions.values())

    def get_positions_by_strategy(self, strategy_name: str) -> List[Position]:
        """Get positions for a specific strategy."""
        return [p for p in self.positions.values() if p.strategy_name == strategy_name]

    def has_position(self, symbol: str) -> bool:
        """Check if we have an open position for symbol."""
        return symbol in self.positions and self.positions[symbol].quantity != 0

    def add_position(
        self,
        symbol: str,
        token: str,
        exchange: str,
        quantity: int,
        price: float,
        product_type: str = "INTRADAY",
        strategy_name: str = "",
        trade_id: str = ""
    ) -> Position:
        """
        Add or update a position.

        If position exists, averages the price.
        If direction opposite, reduces/closes position.
        """
        existing = self.positions.get(symbol)

        if existing is None:
            # New position
            position = Position(
                symbol=symbol,
                token=token,
                exchange=exchange,
                quantity=quantity,
                average_price=price,
                product_type=product_type,
                strategy_name=strategy_name,
                trade_id=trade_id,
            )
            self.positions[symbol] = position
            logger.info(f"Opened position: {quantity} {symbol} @ {price}")
            return position

        # Existing position
        if (existing.quantity > 0 and quantity > 0) or (existing.quantity < 0 and quantity < 0):
            # Same direction - average up/down
            total_qty = existing.quantity + quantity
            total_value = (existing.average_price * abs(existing.quantity)) + (price * abs(quantity))
            existing.average_price = total_value / abs(total_qty)
            existing.quantity = total_qty
            existing.last_updated = datetime.now()
            logger.info(f"Averaged position: {symbol} now {total_qty} @ {existing.average_price:.2f}")

        else:
            # Opposite direction - reduce or close
            realized = self._calculate_realized_pnl(existing, price, abs(quantity))
            existing.realized_pnl += realized
            self.total_realized_pnl += realized

            new_qty = existing.quantity + quantity

            if new_qty == 0:
                # Position closed
                self._close_position(symbol, price)
                logger.info(f"Closed position: {symbol}, Realized P&L: {realized:.2f}")
                return existing

            elif (existing.quantity > 0 and new_qty < 0) or (existing.quantity < 0 and new_qty > 0):
                # Position reversed
                existing.quantity = new_qty
                existing.average_price = price  # Reset avg for reversed position
                existing.entry_time = datetime.now()
                logger.info(f"Reversed position: {symbol} now {new_qty} @ {price}")

            else:
                # Partially closed
                existing.quantity = new_qty
                logger.info(f"Reduced position: {symbol} now {new_qty}, Realized P&L: {realized:.2f}")

            existing.last_updated = datetime.now()

        return existing

    def _calculate_realized_pnl(
        self,
        position: Position,
        exit_price: float,
        exit_quantity: int
    ) -> float:
        """Calculate realized P&L for a trade."""
        if position.is_long:
            return (exit_price - position.average_price) * exit_quantity
        else:
            return (position.average_price - exit_price) * exit_quantity

    def _close_position(self, symbol: str, exit_price: float):
        """Close a position and move to history."""
        if symbol not in self.positions:
            return

        position = self.positions[symbol]

        # Record closed position
        closed_record = position.to_dict()
        closed_record["exit_price"] = exit_price
        closed_record["exit_time"] = datetime.now().isoformat()
        closed_record["holding_time_minutes"] = (
            datetime.now() - position.entry_time
        ).total_seconds() / 60

        self.closed_positions.append(closed_record)

        # Remove from active positions
        del self.positions[symbol]

    def update_ltp(self, symbol: str, ltp: float):
        """Update LTP for a position."""
        if symbol in self.positions:
            self.positions[symbol].ltp = ltp
            self.positions[symbol].last_updated = datetime.now()

    def update_all_ltp(self, ltp_data: Dict[str, float]):
        """Update LTP for multiple symbols."""
        for symbol, ltp in ltp_data.items():
            self.update_ltp(symbol, ltp)

    def get_total_unrealized_pnl(self) -> float:
        """Get total unrealized P&L across all positions."""
        return sum(p.unrealized_pnl for p in self.positions.values())

    def get_total_pnl(self) -> float:
        """Get total P&L (realized + unrealized)."""
        return self.total_realized_pnl + self.get_total_unrealized_pnl()

    def get_position_count(self) -> int:
        """Get number of open positions."""
        return len(self.positions)

    def get_total_exposure(self) -> float:
        """Get total position exposure (sum of absolute values)."""
        return sum(p.current_value for p in self.positions.values())

    def get_net_exposure(self) -> float:
        """Get net exposure (long - short)."""
        long_exposure = sum(
            p.current_value for p in self.positions.values() if p.is_long
        )
        short_exposure = sum(
            p.current_value for p in self.positions.values() if p.is_short
        )
        return long_exposure - short_exposure

    def close_all_positions(self, current_prices: Dict[str, float]) -> float:
        """
        Close all positions at current prices.

        Returns:
            Total realized P&L from closing
        """
        total_pnl = 0.0

        for symbol in list(self.positions.keys()):
            price = current_prices.get(symbol, self.positions[symbol].ltp)
            if price > 0:
                position = self.positions[symbol]
                pnl = self._calculate_realized_pnl(
                    position, price, position.abs_quantity
                )
                total_pnl += pnl
                self.total_realized_pnl += pnl
                self._close_position(symbol, price)

        logger.info(f"Closed all positions. Total realized P&L: {total_pnl:.2f}")
        return total_pnl

    def get_positions_summary(self) -> Dict:
        """Get summary of all positions."""
        return {
            "open_positions": len(self.positions),
            "total_exposure": self.get_total_exposure(),
            "net_exposure": self.get_net_exposure(),
            "unrealized_pnl": self.get_total_unrealized_pnl(),
            "realized_pnl": self.total_realized_pnl,
            "total_pnl": self.get_total_pnl(),
            "positions": [p.to_dict() for p in self.positions.values()]
        }

    def get_trade_history(self, limit: int = 100) -> List[Dict]:
        """Get history of closed positions."""
        return self.closed_positions[-limit:]
