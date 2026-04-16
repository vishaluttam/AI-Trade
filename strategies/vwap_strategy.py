"""
VWAP Mean Reversion Strategy
Trades mean reversion to VWAP (Volume Weighted Average Price).
"""

from datetime import datetime, time
from typing import Optional, Dict
import pandas as pd
import numpy as np
from loguru import logger

from .base_strategy import BaseStrategy, Signal, SignalType
from config import StrategyConfig, MarketHours


class VWAPStrategy(BaseStrategy):
    """
    VWAP Mean Reversion Strategy for NIFTY/BANKNIFTY options.

    Logic:
    1. Calculate intraday VWAP
    2. When price deviates significantly from VWAP, expect reversion
    3. Enter when price is far from VWAP
    4. Exit when price returns to VWAP

    Best for: Range-bound days, low VIX environment
    """

    def __init__(self, config: Dict = None):
        default_config = {
            'deviation_entry_pct': StrategyConfig.VWAP_DEVIATION_ENTRY,  # 0.5%
            'deviation_exit_pct': StrategyConfig.VWAP_DEVIATION_EXIT,  # 0.1%
            'use_bands': True,  # Use VWAP bands (std dev)
            'band_multiplier': 2.0,  # 2 standard deviations
            'min_volume_ratio': 0.8,  # Volume should be at least 80% of average
            'max_trades_per_day': 4,
            'trade_start_time': '09:45',
            'trade_end_time': '14:30',
            'require_rsi_confirmation': True,
            'rsi_oversold': 30,
            'rsi_overbought': 70,
            'risk_reward': 1.5,
        }

        if config:
            default_config.update(config)

        super().__init__(name="VWAP", config=default_config)

        # Strategy state
        self.current_vwap: float = 0.0
        self.vwap_std: float = 0.0
        self.upper_band: float = 0.0
        self.lower_band: float = 0.0
        self.today_trades: int = 0
        self.last_trade_date: Optional[datetime] = None
        self.last_signal_direction: Optional[str] = None

    def reset_daily_state(self):
        """Reset state for new trading day."""
        today = datetime.now().date()

        if self.last_trade_date != today:
            self.current_vwap = 0.0
            self.vwap_std = 0.0
            self.upper_band = 0.0
            self.lower_band = 0.0
            self.today_trades = 0
            self.last_signal_direction = None
            self.last_trade_date = today
            logger.info(f"{self.name}: Daily state reset")

    def calculate_vwap(self, market_data: pd.DataFrame) -> bool:
        """
        Calculate VWAP and bands from market data.

        VWAP = Cumulative(Price * Volume) / Cumulative(Volume)
        """
        if market_data.empty:
            return False

        df = market_data.copy()

        # Ensure datetime column
        if 'datetime' in df.columns:
            df['datetime'] = pd.to_datetime(df['datetime'])
            # Handle timezone-aware datetimes
            if df['datetime'].dt.tz is not None:
                df['datetime'] = df['datetime'].dt.tz_localize(None)
            today = datetime.now().date()
            df = df[df['datetime'].dt.date == today]

        if df.empty or len(df) < 5:
            return False

        # Calculate typical price
        df['typical_price'] = (df['high'] + df['low'] + df['close']) / 3

        # Calculate VWAP
        df['tp_volume'] = df['typical_price'] * df['volume']
        df['cumulative_tp_volume'] = df['tp_volume'].cumsum()
        df['cumulative_volume'] = df['volume'].cumsum()

        df['vwap'] = df['cumulative_tp_volume'] / df['cumulative_volume']

        # Get latest VWAP
        self.current_vwap = df['vwap'].iloc[-1]

        # Calculate VWAP standard deviation for bands
        if self.config['use_bands']:
            # Standard deviation of price from VWAP
            df['vwap_diff_sq'] = (df['typical_price'] - df['vwap']) ** 2
            df['cum_diff_sq'] = df['vwap_diff_sq'].cumsum()
            df['count'] = range(1, len(df) + 1)
            df['vwap_std'] = np.sqrt(df['cum_diff_sq'] / df['count'])

            self.vwap_std = df['vwap_std'].iloc[-1]
            self.upper_band = self.current_vwap + (self.vwap_std * self.config['band_multiplier'])
            self.lower_band = self.current_vwap - (self.vwap_std * self.config['band_multiplier'])

        return True

    def calculate_rsi(self, prices: pd.Series, period: int = 14) -> float:
        """Calculate RSI."""
        if len(prices) < period + 1:
            return 50  # Default neutral

        delta = prices.diff()
        gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()

        rs = gain / loss
        rsi = 100 - (100 / (1 + rs))

        return rsi.iloc[-1]

    def generate_signal(
        self,
        market_data: pd.DataFrame,
        current_price: float,
        **kwargs
    ) -> Optional[Signal]:
        """
        Generate VWAP mean reversion signal.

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
        trade_start = datetime.strptime(self.config['trade_start_time'], '%H:%M').time()
        trade_end = datetime.strptime(self.config['trade_end_time'], '%H:%M').time()

        if now.time() < trade_start or now.time() > trade_end:
            return None

        # Calculate VWAP
        if not self.calculate_vwap(market_data):
            return None

        if self.current_vwap == 0:
            return None

        # Calculate deviation from VWAP
        deviation_pct = ((current_price - self.current_vwap) / self.current_vwap) * 100

        # Check RSI if required
        rsi = 50  # Default neutral
        if self.config['require_rsi_confirmation'] and 'close' in market_data.columns:
            rsi = self.calculate_rsi(market_data['close'])

        signal = None
        entry_threshold = self.config['deviation_entry_pct']

        # Check for mean reversion opportunities
        if self.config['use_bands']:
            # Use VWAP bands for entry
            if current_price <= self.lower_band:
                # Price at lower band - potential long
                if not self.config['require_rsi_confirmation'] or rsi <= self.config['rsi_oversold']:
                    if self.last_signal_direction != 'LONG':
                        stop_loss = current_price * 0.995  # 0.5% stop
                        target = self.current_vwap  # Target is VWAP

                        signal = Signal(
                            signal_type=SignalType.BUY,
                            symbol=kwargs.get('symbol', 'NIFTY'),
                            entry_price=current_price,
                            stop_loss=stop_loss,
                            target=target,
                            confidence=0.6 + (0.1 if rsi <= self.config['rsi_oversold'] else 0),
                            reason=f"VWAP mean reversion - price at lower band, RSI: {rsi:.1f}",
                            strategy_name=self.name,
                            option_type="CE",
                            metadata={
                                'vwap': self.current_vwap,
                                'deviation_pct': deviation_pct,
                                'rsi': rsi,
                                'lower_band': self.lower_band,
                                'upper_band': self.upper_band,
                            }
                        )
                        self.last_signal_direction = 'LONG'

            elif current_price >= self.upper_band:
                # Price at upper band - potential short
                if not self.config['require_rsi_confirmation'] or rsi >= self.config['rsi_overbought']:
                    if self.last_signal_direction != 'SHORT':
                        stop_loss = current_price * 1.005  # 0.5% stop
                        target = self.current_vwap  # Target is VWAP

                        signal = Signal(
                            signal_type=SignalType.SELL,
                            symbol=kwargs.get('symbol', 'NIFTY'),
                            entry_price=current_price,
                            stop_loss=stop_loss,
                            target=target,
                            confidence=0.6 + (0.1 if rsi >= self.config['rsi_overbought'] else 0),
                            reason=f"VWAP mean reversion - price at upper band, RSI: {rsi:.1f}",
                            strategy_name=self.name,
                            option_type="PE",
                            metadata={
                                'vwap': self.current_vwap,
                                'deviation_pct': deviation_pct,
                                'rsi': rsi,
                                'lower_band': self.lower_band,
                                'upper_band': self.upper_band,
                            }
                        )
                        self.last_signal_direction = 'SHORT'

        else:
            # Use simple percentage deviation
            if deviation_pct <= -entry_threshold:
                # Price below VWAP - potential long
                if self.last_signal_direction != 'LONG':
                    stop_loss = current_price * (1 - entry_threshold / 100)
                    target = self.current_vwap

                    signal = Signal(
                        signal_type=SignalType.BUY,
                        symbol=kwargs.get('symbol', 'NIFTY'),
                        entry_price=current_price,
                        stop_loss=stop_loss,
                        target=target,
                        confidence=0.6,
                        reason=f"VWAP mean reversion - {abs(deviation_pct):.2f}% below VWAP",
                        strategy_name=self.name,
                        option_type="CE",
                        metadata={
                            'vwap': self.current_vwap,
                            'deviation_pct': deviation_pct,
                        }
                    )
                    self.last_signal_direction = 'LONG'

            elif deviation_pct >= entry_threshold:
                # Price above VWAP - potential short
                if self.last_signal_direction != 'SHORT':
                    stop_loss = current_price * (1 + entry_threshold / 100)
                    target = self.current_vwap

                    signal = Signal(
                        signal_type=SignalType.SELL,
                        symbol=kwargs.get('symbol', 'NIFTY'),
                        entry_price=current_price,
                        stop_loss=stop_loss,
                        target=target,
                        confidence=0.6,
                        reason=f"VWAP mean reversion - {deviation_pct:.2f}% above VWAP",
                        strategy_name=self.name,
                        option_type="PE",
                        metadata={
                            'vwap': self.current_vwap,
                            'deviation_pct': deviation_pct,
                        }
                    )
                    self.last_signal_direction = 'SHORT'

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
        """Check exit conditions with VWAP-specific logic."""
        # First check standard SL/Target
        base_exit = super().should_exit(position, current_price, market_data)
        if base_exit:
            return base_exit

        # VWAP-specific: Exit when price reverts to VWAP
        if self.current_vwap > 0:
            is_long = position.get('quantity', 0) > 0
            symbol = position.get('symbol', '')

            deviation_pct = abs((current_price - self.current_vwap) / self.current_vwap) * 100

            if deviation_pct <= self.config['deviation_exit_pct']:
                # Price has reverted to VWAP
                return Signal(
                    signal_type=SignalType.EXIT_LONG if is_long else SignalType.EXIT_SHORT,
                    symbol=symbol,
                    entry_price=current_price,
                    reason=f"Price reverted to VWAP (deviation: {deviation_pct:.2f}%)",
                    strategy_name=self.name
                )

        # Time-based exit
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

    def get_vwap_data(self) -> Dict:
        """Get current VWAP data."""
        return {
            'vwap': self.current_vwap,
            'std': self.vwap_std,
            'upper_band': self.upper_band,
            'lower_band': self.lower_band,
            'today_trades': self.today_trades,
            'last_direction': self.last_signal_direction,
        }
