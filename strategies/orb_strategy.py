"""
Opening Range Breakout (ORB) Strategy
Trades breakouts from the opening range (first 15-30 minutes).
"""

from datetime import datetime, time, timedelta
from typing import Optional, Dict
import pandas as pd
from loguru import logger

from .base_strategy import BaseStrategy, Signal, SignalType
from config import StrategyConfig, MarketHours


class ORBStrategy(BaseStrategy):
    """
    Opening Range Breakout Strategy for NIFTY/BANKNIFTY options.

    Logic:
    1. Calculate high/low of the first N minutes (opening range)
    2. Wait for breakout above/below the range
    3. Enter on breakout with volume confirmation
    4. Stop loss at opposite end of range
    5. Target based on risk-reward ratio

    Best for: Trending days, Monday, expiry days
    """

    def __init__(self, config: Dict = None):
        default_config = {
            'orb_minutes': StrategyConfig.ORB_RANGE_MINUTES,  # First 15 mins
            'breakout_buffer_pct': StrategyConfig.ORB_BREAKOUT_BUFFER,  # 0.1%
            'risk_reward': StrategyConfig.ORB_TARGET_RR,  # 2:1
            'max_trades_per_day': StrategyConfig.ORB_MAX_TRADES_PER_DAY,
            'volume_confirmation': True,
            'volume_multiplier': 1.5,  # Volume should be 1.5x average
            'trade_after_time': '09:45',  # Don't trade before this
            'stop_trading_time': '14:30',  # Stop new trades after this
            'use_atr_stop': False,
            'atr_multiplier': 1.5,
        }

        if config:
            default_config.update(config)

        super().__init__(name="ORB", config=default_config)

        # Strategy state
        self.opening_range_high: float = 0.0
        self.opening_range_low: float = 0.0
        self.range_calculated: bool = False
        self.today_trades: int = 0
        self.last_trade_date: Optional[datetime] = None
        self.breakout_direction: Optional[str] = None  # 'UP' or 'DOWN'

    def reset_daily_state(self):
        """Reset state for new trading day."""
        today = datetime.now().date()

        if self.last_trade_date != today:
            self.opening_range_high = 0.0
            self.opening_range_low = 0.0
            self.range_calculated = False
            self.today_trades = 0
            self.breakout_direction = None
            self.last_trade_date = today
            logger.info(f"{self.name}: Daily state reset")

    def calculate_opening_range(self, market_data: pd.DataFrame) -> bool:
        """
        Calculate opening range from market data.

        Args:
            market_data: DataFrame with datetime, open, high, low, close columns
        """
        if self.range_calculated:
            return True

        if market_data.empty:
            return False

        # Ensure datetime column
        if 'datetime' not in market_data.columns:
            return False

        df = market_data.copy()
        df['datetime'] = pd.to_datetime(df['datetime'])

        # Get today's data
        today = datetime.now().date()

        # Handle timezone-aware datetimes
        if df['datetime'].dt.tz is not None:
            df['datetime'] = df['datetime'].dt.tz_localize(None)

        df = df[df['datetime'].dt.date == today]

        if df.empty:
            return False

        # Get market open time
        market_open = datetime.combine(today, time(9, 15))
        orb_end = market_open + timedelta(minutes=self.config['orb_minutes'])

        # Filter for opening range period
        orb_data = df[(df['datetime'] >= market_open) & (df['datetime'] <= orb_end)]

        if orb_data.empty:
            return False

        # Check if we have enough data
        current_time = datetime.now()
        if current_time < orb_end:
            return False  # Range period not complete

        self.opening_range_high = orb_data['high'].max()
        self.opening_range_low = orb_data['low'].min()
        self.range_calculated = True

        logger.info(f"{self.name}: Opening range calculated - "
                   f"High: {self.opening_range_high:.2f}, Low: {self.opening_range_low:.2f}")

        return True

    def generate_signal(
        self,
        market_data: pd.DataFrame,
        current_price: float,
        **kwargs
    ) -> Optional[Signal]:
        """
        Generate ORB signal.

        Args:
            market_data: OHLCV DataFrame
            current_price: Current spot price
            **kwargs: option_chain, volume, vix, etc.
        """
        self.reset_daily_state()

        if not self.is_active:
            return None

        # Check max trades
        if self.today_trades >= self.config['max_trades_per_day']:
            return None

        # Check trading time window
        now = datetime.now()
        trade_start = datetime.strptime(self.config['trade_after_time'], '%H:%M').time()
        trade_end = datetime.strptime(self.config['stop_trading_time'], '%H:%M').time()

        if now.time() < trade_start or now.time() > trade_end:
            return None

        # Calculate opening range if not done
        if not self.calculate_opening_range(market_data):
            return None

        # Calculate breakout levels with buffer
        buffer = current_price * (self.config['breakout_buffer_pct'] / 100)
        breakout_up = self.opening_range_high + buffer
        breakout_down = self.opening_range_low - buffer

        # Already traded this direction today - don't repeat it
        if self.breakout_direction == 'UP' and current_price > breakout_up:
            return None
        if self.breakout_direction == 'DOWN' and current_price < breakout_down:
            return None

        # Volume confirmation
        current_volume = kwargs.get('volume', 0)
        avg_volume = kwargs.get('avg_volume', current_volume)

        if self.config['volume_confirmation'] and avg_volume > 0:
            volume_ratio = current_volume / avg_volume
            if volume_ratio < self.config['volume_multiplier']:
                return None  # Volume not confirming

        # Check for breakout
        signal = None

        if current_price > breakout_up:
            # Bullish breakout
            stop_loss = self.opening_range_low
            target = self.calculate_target(current_price, stop_loss, is_long=True)

            signal = Signal(
                signal_type=SignalType.BUY,
                symbol=kwargs.get('symbol', 'NIFTY'),
                entry_price=current_price,
                stop_loss=stop_loss,
                target=target,
                confidence=0.7,
                reason=f"ORB Bullish breakout above {self.opening_range_high:.2f}",
                strategy_name=self.name,
                option_type="CE",
                metadata={
                    'orb_high': self.opening_range_high,
                    'orb_low': self.opening_range_low,
                    'breakout_level': breakout_up,
                }
            )
            self.breakout_direction = 'UP'

        elif current_price < breakout_down:
            # Bearish breakout
            stop_loss = self.opening_range_high
            target = self.calculate_target(current_price, stop_loss, is_long=False)

            signal = Signal(
                signal_type=SignalType.SELL,
                symbol=kwargs.get('symbol', 'NIFTY'),
                entry_price=current_price,
                stop_loss=stop_loss,
                target=target,
                confidence=0.7,
                reason=f"ORB Bearish breakout below {self.opening_range_low:.2f}",
                strategy_name=self.name,
                option_type="PE",
                metadata={
                    'orb_high': self.opening_range_high,
                    'orb_low': self.opening_range_low,
                    'breakout_level': breakout_down,
                }
            )
            self.breakout_direction = 'DOWN'

        if signal:
            self.signals_generated += 1
            self.today_trades += 1
            self.last_signal_time = now
            logger.info(f"{self.name}: Generated signal - {signal.signal_type.value} @ {current_price}")

        return signal

    def should_exit(
        self,
        position: Dict,
        current_price: float,
        market_data: pd.DataFrame = None
    ) -> Optional[Signal]:
        """Check exit conditions with ORB-specific logic."""
        # First check standard SL/Target
        base_exit = super().should_exit(position, current_price, market_data)
        if base_exit:
            return base_exit

        # ORB-specific: Exit if price returns inside range (failed breakout)
        if self.range_calculated:
            is_long = position.get('quantity', 0) > 0
            symbol = position.get('symbol', '')

            if is_long and current_price < self.opening_range_high:
                # Price fell back into range - failed breakout
                return Signal(
                    signal_type=SignalType.EXIT_LONG,
                    symbol=symbol,
                    entry_price=current_price,
                    reason="Failed breakout - price returned to range",
                    strategy_name=self.name
                )
            elif not is_long and current_price > self.opening_range_low:
                # Price rose back into range - failed breakout
                return Signal(
                    signal_type=SignalType.EXIT_SHORT,
                    symbol=symbol,
                    entry_price=current_price,
                    reason="Failed breakout - price returned to range",
                    strategy_name=self.name
                )

        # Time-based exit: Close before market close
        now = datetime.now()
        square_off_time = datetime.strptime(MarketHours.INTRADAY_SQUARE_OFF, '%H:%M').time()

        if now.time() >= square_off_time:
            is_long = position.get('quantity', 0) > 0
            return Signal(
                signal_type=SignalType.EXIT_LONG if is_long else SignalType.EXIT_SHORT,
                symbol=position.get('symbol', ''),
                entry_price=current_price,
                reason="End of day square off",
                strategy_name=self.name
            )

        return None

    def get_opening_range(self) -> Dict:
        """Get current opening range values."""
        return {
            'high': self.opening_range_high,
            'low': self.opening_range_low,
            'range': self.opening_range_high - self.opening_range_low,
            'range_pct': ((self.opening_range_high - self.opening_range_low) / self.opening_range_low * 100)
                        if self.opening_range_low > 0 else 0,
            'calculated': self.range_calculated,
            'breakout_direction': self.breakout_direction,
            'today_trades': self.today_trades,
        }
