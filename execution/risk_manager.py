"""
Risk Manager
Handles position sizing, risk limits, and trade validation.
"""

from dataclasses import dataclass
from datetime import datetime, date
from typing import Dict, Optional, Tuple
from loguru import logger

from config import TradingConfig


@dataclass
class RiskLimits:
    """Risk limit configuration."""
    max_risk_per_trade: float = 0.02  # 2% of capital
    max_daily_loss: float = 0.05  # 5% of capital
    max_positions: int = 3
    max_exposure_percent: float = 0.5  # 50% of capital
    max_single_stock_exposure: float = 0.2  # 20% of capital per symbol


class RiskManager:
    """
    Manages trading risk and position sizing.
    """

    def __init__(
        self,
        initial_capital: float = None,
        limits: RiskLimits = None
    ):
        self.initial_capital = initial_capital or TradingConfig.INITIAL_CAPITAL
        self.current_capital = self.initial_capital
        self.limits = limits or RiskLimits(
            max_risk_per_trade=TradingConfig.MAX_RISK_PER_TRADE,
            max_daily_loss=TradingConfig.MAX_DAILY_LOSS,
            max_positions=TradingConfig.MAX_POSITIONS,
        )

        # Daily tracking
        self.daily_pnl: float = 0.0
        self.daily_trades: int = 0
        self.last_reset_date: date = date.today()

        # Risk tracking
        self.peak_capital: float = self.initial_capital
        self.max_drawdown: float = 0.0
        self.is_daily_limit_hit: bool = False

    def reset_daily_stats(self):
        """Reset daily statistics (call at start of each trading day)."""
        today = date.today()
        if today != self.last_reset_date:
            self.daily_pnl = 0.0
            self.daily_trades = 0
            self.is_daily_limit_hit = False
            self.last_reset_date = today
            logger.info("Daily risk stats reset")

    def update_capital(self, pnl: float):
        """Update capital and tracking after a trade."""
        self.current_capital += pnl
        self.daily_pnl += pnl
        self.daily_trades += 1

        # Update peak and drawdown
        if self.current_capital > self.peak_capital:
            self.peak_capital = self.current_capital

        current_drawdown = (self.peak_capital - self.current_capital) / self.peak_capital
        if current_drawdown > self.max_drawdown:
            self.max_drawdown = current_drawdown

        # Check daily limit
        daily_loss_percent = abs(self.daily_pnl) / self.initial_capital if self.daily_pnl < 0 else 0
        if daily_loss_percent >= self.limits.max_daily_loss:
            self.is_daily_limit_hit = True
            logger.warning(f"Daily loss limit hit: {daily_loss_percent:.1%}")

    def calculate_position_size(
        self,
        entry_price: float,
        stop_loss: float,
        lot_size: int = 1
    ) -> int:
        """
        Calculate position size based on risk per trade.

        Args:
            entry_price: Entry price
            stop_loss: Stop loss price
            lot_size: Minimum lot size (for F&O)

        Returns:
            Number of lots to trade
        """
        if entry_price <= 0 or stop_loss <= 0:
            return 0

        # Calculate risk per unit
        risk_per_unit = abs(entry_price - stop_loss)

        if risk_per_unit == 0:
            logger.warning("Stop loss equals entry price, cannot calculate position size")
            return 0

        # Maximum risk amount
        max_risk_amount = self.current_capital * self.limits.max_risk_per_trade

        # Calculate quantity
        quantity = max_risk_amount / risk_per_unit

        # Round down to lot size
        lots = int(quantity // lot_size)

        # Ensure at least 1 lot if risk is acceptable
        if lots == 0 and quantity > 0:
            actual_risk = risk_per_unit * lot_size
            if actual_risk <= max_risk_amount * 1.5:  # Allow 50% buffer for minimum lot
                lots = 1

        return max(0, lots)

    def validate_order(
        self,
        symbol: str,
        quantity: int,
        price: float,
        current_positions: int,
        current_exposure: float
    ) -> Tuple[bool, str]:
        """
        Validate if an order should be allowed.

        Args:
            symbol: Symbol to trade
            quantity: Quantity to trade
            price: Order price
            current_positions: Number of current open positions
            current_exposure: Total current exposure

        Returns:
            (is_valid, reason)
        """
        self.reset_daily_stats()

        # Check daily loss limit
        if self.is_daily_limit_hit:
            return False, "Daily loss limit reached. Trading suspended."

        # Check max positions
        if current_positions >= self.limits.max_positions:
            return False, f"Max positions ({self.limits.max_positions}) reached."

        # Calculate new exposure
        new_exposure = quantity * price
        total_exposure = current_exposure + new_exposure

        # Check total exposure
        max_exposure = self.current_capital * self.limits.max_exposure_percent
        if total_exposure > max_exposure:
            return False, f"Total exposure would exceed limit ({max_exposure:.0f})"

        # Check single stock exposure
        max_single = self.current_capital * self.limits.max_single_stock_exposure
        if new_exposure > max_single:
            return False, f"Single position exposure would exceed limit ({max_single:.0f})"

        return True, "Order validated"

    def get_max_position_value(self) -> float:
        """Get maximum value for a single position."""
        return self.current_capital * self.limits.max_single_stock_exposure

    def get_risk_per_trade_amount(self) -> float:
        """Get maximum risk amount per trade."""
        return self.current_capital * self.limits.max_risk_per_trade

    def can_trade(self) -> Tuple[bool, str]:
        """Check if trading is allowed."""
        self.reset_daily_stats()

        if self.is_daily_limit_hit:
            return False, "Daily loss limit reached"

        if self.current_capital <= self.initial_capital * 0.5:
            return False, "Capital below 50% of initial - trading suspended"

        return True, "Trading allowed"

    def calculate_stop_loss(
        self,
        entry_price: float,
        is_long: bool,
        atr: float = None,
        risk_percent: float = 0.01
    ) -> float:
        """
        Calculate stop loss price.

        Args:
            entry_price: Entry price
            is_long: True for long positions
            atr: Average True Range (optional)
            risk_percent: Risk as percentage of entry price

        Returns:
            Stop loss price
        """
        if atr and atr > 0:
            # ATR-based stop
            stop_distance = atr * 1.5
        else:
            # Percentage-based stop
            stop_distance = entry_price * risk_percent

        if is_long:
            return entry_price - stop_distance
        else:
            return entry_price + stop_distance

    def calculate_target(
        self,
        entry_price: float,
        stop_loss: float,
        is_long: bool,
        risk_reward: float = 2.0
    ) -> float:
        """
        Calculate target price based on risk-reward ratio.

        Args:
            entry_price: Entry price
            stop_loss: Stop loss price
            is_long: True for long positions
            risk_reward: Risk-reward ratio (default 2:1)

        Returns:
            Target price
        """
        risk = abs(entry_price - stop_loss)
        reward = risk * risk_reward

        if is_long:
            return entry_price + reward
        else:
            return entry_price - reward

    def get_risk_metrics(self) -> Dict:
        """Get current risk metrics."""
        return {
            "initial_capital": self.initial_capital,
            "current_capital": self.current_capital,
            "daily_pnl": self.daily_pnl,
            "daily_pnl_percent": (self.daily_pnl / self.initial_capital) * 100,
            "daily_trades": self.daily_trades,
            "max_drawdown": self.max_drawdown * 100,
            "is_daily_limit_hit": self.is_daily_limit_hit,
            "risk_per_trade": self.get_risk_per_trade_amount(),
            "max_position_value": self.get_max_position_value(),
        }

    def log_risk_status(self):
        """Log current risk status."""
        metrics = self.get_risk_metrics()
        logger.info(f"Risk Status - Capital: ₹{metrics['current_capital']:,.0f}, "
                   f"Daily P&L: ₹{metrics['daily_pnl']:,.0f} ({metrics['daily_pnl_percent']:.2f}%), "
                   f"Max DD: {metrics['max_drawdown']:.2f}%")
