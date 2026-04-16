"""
Paper Trader
Simulates order execution for paper trading with realistic fills.
"""

import random
from datetime import datetime
from typing import Dict, List, Optional, Callable
from loguru import logger

from config import TradingConfig
from .order_manager import OrderManager, Order, OrderStatus, OrderType, TransactionType
from .position_manager import PositionManager
from .risk_manager import RiskManager


class PaperTrader:
    """
    Paper trading engine that simulates real trading without actual execution.

    Features:
    - Realistic order filling with slippage
    - Position tracking with real-time P&L
    - Risk management integration
    - Trade logging for analysis
    """

    def __init__(
        self,
        initial_capital: float = None,
        slippage_percent: float = None,
        connector=None  # Optional real connector for live prices
    ):
        self.initial_capital = initial_capital or TradingConfig.INITIAL_CAPITAL
        self.slippage_percent = slippage_percent or TradingConfig.SLIPPAGE_PERCENT

        # Core components
        self.order_manager = OrderManager()
        self.position_manager = PositionManager()
        self.risk_manager = RiskManager(initial_capital=self.initial_capital)

        # Market data
        self.connector = connector
        self.market_prices: Dict[str, float] = {}  # symbol -> LTP

        # Trade log callbacks
        self.trade_callbacks: List[Callable[[Dict], None]] = []

        # Statistics
        self.total_trades = 0
        self.winning_trades = 0
        self.losing_trades = 0

        logger.info(f"Paper Trader initialized with capital: ₹{self.initial_capital:,.0f}")

    def update_market_price(self, symbol: str, price: float):
        """Update market price for a symbol."""
        self.market_prices[symbol] = price
        self.position_manager.update_ltp(symbol, price)

    def update_market_prices(self, prices: Dict[str, float]):
        """Update multiple market prices."""
        for symbol, price in prices.items():
            self.update_market_price(symbol, price)

    def get_market_price(self, symbol: str, token: str = None) -> Optional[float]:
        """Get current market price for a symbol."""
        # First check local cache
        if symbol in self.market_prices:
            return self.market_prices[symbol]

        # Try to fetch from connector
        if self.connector and token:
            try:
                price = self.connector.get_ltp("NFO", symbol, token)
                if price:
                    self.market_prices[symbol] = price
                    return price
            except Exception as e:
                logger.warning(f"Could not fetch price for {symbol}: {e}")

        return None

    def place_order(
        self,
        symbol: str,
        token: str,
        exchange: str,
        transaction_type: str,  # BUY or SELL
        quantity: int,
        order_type: str = "MARKET",
        price: float = 0.0,
        trigger_price: float = 0.0,
        product_type: str = "INTRADAY",
        strategy_name: str = "",
        tag: str = ""
    ) -> Optional[Order]:
        """
        Place a paper trading order.

        Returns:
            Order object if created, None if rejected
        """
        # Get current market price
        market_price = self.get_market_price(symbol, token)

        if market_price is None and order_type == "MARKET":
            logger.error(f"No market price available for {symbol}")
            return None

        # Validate with risk manager
        is_valid, reason = self.risk_manager.validate_order(
            symbol=symbol,
            quantity=quantity,
            price=market_price or price,
            current_positions=self.position_manager.get_position_count(),
            current_exposure=self.position_manager.get_total_exposure()
        )

        if not is_valid:
            logger.warning(f"Order rejected: {reason}")
            return None

        # Create order
        order = self.order_manager.create_order(
            symbol=symbol,
            token=token,
            exchange=exchange,
            transaction_type=transaction_type,
            quantity=quantity,
            order_type=order_type,
            product_type=product_type,
            price=price,
            trigger_price=trigger_price,
            strategy_name=strategy_name,
            tag=tag
        )

        # For market orders, fill immediately
        if order_type == "MARKET":
            self._execute_market_order(order, market_price)

        # For limit orders, set to OPEN
        elif order_type == "LIMIT":
            self.order_manager.update_order_status(order.order_id, OrderStatus.OPEN)

        # For SL orders, set to TRIGGERED (waiting)
        elif order_type in ["SL", "SL-M"]:
            self.order_manager.update_order_status(order.order_id, OrderStatus.TRIGGERED)

        return order

    def _execute_market_order(self, order: Order, market_price: float):
        """Execute a market order with simulated slippage."""
        # Calculate fill price with slippage
        slippage = market_price * (self.slippage_percent / 100)

        if order.transaction_type == TransactionType.BUY:
            fill_price = market_price + slippage  # Buy at slightly higher
        else:
            fill_price = market_price - slippage  # Sell at slightly lower

        fill_price = round(fill_price, 2)

        # Fill the order
        self.order_manager.fill_order(order.order_id, fill_price, order.quantity)

        # Update position
        position_qty = order.quantity if order.is_buy else -order.quantity

        self.position_manager.add_position(
            symbol=order.symbol,
            token=order.token,
            exchange=order.exchange,
            quantity=position_qty,
            price=fill_price,
            product_type=order.product_type.value,
            strategy_name=order.strategy_name,
            trade_id=order.order_id
        )

        # Log trade
        self._log_trade(order, fill_price)

        logger.info(f"Executed: {order.transaction_type.value} {order.quantity} {order.symbol} @ {fill_price}")

    def _execute_limit_order(self, order: Order, fill_price: float):
        """Execute a limit order."""
        self.order_manager.fill_order(order.order_id, fill_price, order.quantity)

        position_qty = order.quantity if order.is_buy else -order.quantity

        self.position_manager.add_position(
            symbol=order.symbol,
            token=order.token,
            exchange=order.exchange,
            quantity=position_qty,
            price=fill_price,
            product_type=order.product_type.value,
            strategy_name=order.strategy_name
        )

        self._log_trade(order, fill_price)

    def check_pending_orders(self):
        """
        Check and execute pending limit/SL orders based on current prices.
        Call this regularly during market hours.
        """
        for order in self.order_manager.get_active_orders():
            market_price = self.market_prices.get(order.symbol)

            if not market_price:
                continue

            if order.order_type == OrderType.LIMIT:
                # Buy limit: fill if price drops to or below limit
                # Sell limit: fill if price rises to or above limit
                if order.is_buy and market_price <= order.price:
                    self._execute_limit_order(order, order.price)
                elif order.is_sell and market_price >= order.price:
                    self._execute_limit_order(order, order.price)

            elif order.order_type in [OrderType.SL, OrderType.SL_M]:
                # SL Buy: trigger if price rises above trigger
                # SL Sell: trigger if price falls below trigger
                if order.is_buy and market_price >= order.trigger_price:
                    fill_price = market_price if order.order_type == OrderType.SL_M else order.price
                    self._execute_limit_order(order, fill_price)
                elif order.is_sell and market_price <= order.trigger_price:
                    fill_price = market_price if order.order_type == OrderType.SL_M else order.price
                    self._execute_limit_order(order, fill_price)

    def cancel_order(self, order_id: str) -> bool:
        """Cancel a pending order."""
        return self.order_manager.cancel_order(order_id)

    def close_position(
        self,
        symbol: str,
        price: float = None
    ) -> Optional[float]:
        """
        Close an existing position.

        Returns:
            Realized P&L from closing
        """
        position = self.position_manager.get_position(symbol)

        if not position:
            logger.warning(f"No position to close for {symbol}")
            return None

        # Get price
        if price is None:
            price = self.market_prices.get(symbol)
            if not price:
                logger.error(f"No price available to close {symbol}")
                return None

        # Calculate P&L before closing
        pnl = position.unrealized_pnl

        # Create closing order
        transaction_type = "SELL" if position.is_long else "BUY"

        order = self.place_order(
            symbol=symbol,
            token=position.token,
            exchange=position.exchange,
            transaction_type=transaction_type,
            quantity=position.abs_quantity,
            order_type="MARKET",
            strategy_name=position.strategy_name,
            tag="CLOSE"
        )

        if order and order.status == OrderStatus.FILLED:
            # Update risk manager
            self.risk_manager.update_capital(pnl)

            # Update stats
            self.total_trades += 1
            if pnl > 0:
                self.winning_trades += 1
            else:
                self.losing_trades += 1

            return pnl

        return None

    def close_all_positions(self) -> float:
        """Close all open positions."""
        total_pnl = 0.0

        for position in list(self.position_manager.get_all_positions()):
            pnl = self.close_position(position.symbol)
            if pnl is not None:
                total_pnl += pnl

        return total_pnl

    def _log_trade(self, order: Order, fill_price: float):
        """Log trade for analysis."""
        trade_record = {
            "timestamp": datetime.now().isoformat(),
            "order_id": order.order_id,
            "symbol": order.symbol,
            "transaction_type": order.transaction_type.value,
            "quantity": order.quantity,
            "price": fill_price,
            "order_type": order.order_type.value,
            "strategy": order.strategy_name,
            "tag": order.tag,
        }

        # Notify callbacks
        for callback in self.trade_callbacks:
            try:
                callback(trade_record)
            except Exception as e:
                logger.error(f"Trade callback error: {e}")

    def add_trade_callback(self, callback: Callable[[Dict], None]):
        """Add callback for trade notifications."""
        self.trade_callbacks.append(callback)

    def get_portfolio_summary(self) -> Dict:
        """Get complete portfolio summary."""
        positions = self.position_manager.get_positions_summary()
        risk = self.risk_manager.get_risk_metrics()

        return {
            "capital": {
                "initial": self.initial_capital,
                "current": self.risk_manager.current_capital,
                "available": self.risk_manager.current_capital - positions["total_exposure"],
            },
            "positions": positions,
            "risk": risk,
            "statistics": {
                "total_trades": self.total_trades,
                "winning_trades": self.winning_trades,
                "losing_trades": self.losing_trades,
                "win_rate": (self.winning_trades / self.total_trades * 100) if self.total_trades > 0 else 0,
            },
            "active_orders": len(self.order_manager.get_active_orders()),
        }

    def get_positions(self) -> List[Dict]:
        """Get all open positions as dictionaries."""
        return [p.to_dict() for p in self.position_manager.get_all_positions()]

    def get_orders(self) -> List[Dict]:
        """Get all orders as dictionaries."""
        return self.order_manager.get_order_history()

    def get_pnl(self) -> Dict:
        """Get P&L summary."""
        return {
            "unrealized_pnl": self.position_manager.get_total_unrealized_pnl(),
            "realized_pnl": self.position_manager.total_realized_pnl,
            "total_pnl": self.position_manager.get_total_pnl(),
            "daily_pnl": self.risk_manager.daily_pnl,
        }

    def can_trade(self) -> tuple:
        """Check if trading is allowed."""
        return self.risk_manager.can_trade()


# Example usage and testing
if __name__ == "__main__":
    import sys
    logger.remove()
    logger.add(sys.stderr, level="INFO")

    # Create paper trader
    trader = PaperTrader(initial_capital=100000)

    # Simulate market prices
    trader.update_market_price("NIFTY24APR24500CE", 150.0)
    trader.update_market_price("NIFTY24APR24500PE", 120.0)

    # Place a buy order
    order = trader.place_order(
        symbol="NIFTY24APR24500CE",
        token="12345",
        exchange="NFO",
        transaction_type="BUY",
        quantity=50,
        order_type="MARKET",
        strategy_name="ORB"
    )

    print(f"Order placed: {order.order_id if order else 'Failed'}")
    print(f"Positions: {trader.get_positions()}")
    print(f"P&L: {trader.get_pnl()}")

    # Simulate price movement
    trader.update_market_price("NIFTY24APR24500CE", 165.0)
    print(f"P&L after price move: {trader.get_pnl()}")

    # Close position
    pnl = trader.close_position("NIFTY24APR24500CE")
    print(f"Closed with P&L: {pnl}")
    print(f"Final summary: {trader.get_portfolio_summary()}")
