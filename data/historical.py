"""
Historical Data Fetcher
Fetches and caches historical OHLCV data for backtesting and analysis.
"""

import pandas as pd
import numpy as np
from datetime import datetime, timedelta, date
from typing import Optional, List, Dict
from pathlib import Path
import json
from loguru import logger

from config import DATA_DIR


class HistoricalDataFetcher:
    """
    Fetches historical candle data from Angel One API.
    Includes caching to avoid repeated API calls.
    """

    VALID_INTERVALS = [
        "ONE_MINUTE",
        "THREE_MINUTE",
        "FIVE_MINUTE",
        "TEN_MINUTE",
        "FIFTEEN_MINUTE",
        "THIRTY_MINUTE",
        "ONE_HOUR",
        "ONE_DAY",
    ]

    def __init__(self, connector, cache_dir: Path = None):
        """
        Initialize with connector.

        Args:
            connector: AngelOneConnector instance
            cache_dir: Directory for caching data
        """
        self.connector = connector
        self.cache_dir = cache_dir or DATA_DIR / "cache"
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def get_historical_data(
        self,
        symbol: str,
        token: str,
        exchange: str,
        interval: str,
        from_date: datetime,
        to_date: datetime = None,
        use_cache: bool = True
    ) -> pd.DataFrame:
        """
        Fetch historical OHLCV data.

        Args:
            symbol: Trading symbol
            token: Symbol token
            exchange: NSE, NFO, etc.
            interval: Candle interval (e.g., FIVE_MINUTE, ONE_HOUR)
            from_date: Start date
            to_date: End date (default: now)
            use_cache: Whether to use cached data

        Returns:
            DataFrame with columns: datetime, open, high, low, close, volume
        """
        if to_date is None:
            to_date = datetime.now()

        # Validate interval
        if interval not in self.VALID_INTERVALS:
            logger.error(f"Invalid interval: {interval}. Must be one of {self.VALID_INTERVALS}")
            return pd.DataFrame()

        # Check cache first
        if use_cache:
            cached_data = self._load_from_cache(symbol, interval, from_date, to_date)
            if cached_data is not None and len(cached_data) > 0:
                logger.debug(f"Loaded {len(cached_data)} candles from cache for {symbol}")
                return cached_data

        # Fetch from API
        all_data = []

        # API has a limit on date range, so we need to chunk requests
        current_from = from_date
        max_days_per_request = self._get_max_days_for_interval(interval)

        while current_from < to_date:
            current_to = min(current_from + timedelta(days=max_days_per_request), to_date)

            data = self.connector.get_candle_data(
                exchange=exchange,
                token=token,
                interval=interval,
                from_date=current_from.strftime("%Y-%m-%d %H:%M"),
                to_date=current_to.strftime("%Y-%m-%d %H:%M")
            )

            if data:
                all_data.extend(data)

            current_from = current_to + timedelta(minutes=1)

        if not all_data:
            logger.warning(f"No data received for {symbol}")
            return pd.DataFrame()

        # Convert to DataFrame
        df = self._process_candle_data(all_data)

        # Save to cache
        if use_cache and len(df) > 0:
            self._save_to_cache(df, symbol, interval)

        return df

    def _get_max_days_for_interval(self, interval: str) -> int:
        """Get maximum days allowed per API request based on interval."""
        interval_limits = {
            "ONE_MINUTE": 7,
            "THREE_MINUTE": 15,
            "FIVE_MINUTE": 30,
            "TEN_MINUTE": 30,
            "FIFTEEN_MINUTE": 60,
            "THIRTY_MINUTE": 90,
            "ONE_HOUR": 180,
            "ONE_DAY": 365,
        }
        return interval_limits.get(interval, 30)

    def _process_candle_data(self, data: List) -> pd.DataFrame:
        """Process raw candle data into DataFrame."""
        rows = []

        for candle in data:
            if isinstance(candle, list) and len(candle) >= 6:
                # Format: [datetime, open, high, low, close, volume]
                rows.append({
                    "datetime": pd.to_datetime(candle[0]),
                    "open": float(candle[1]),
                    "high": float(candle[2]),
                    "low": float(candle[3]),
                    "close": float(candle[4]),
                    "volume": int(candle[5])
                })
            elif isinstance(candle, dict):
                rows.append({
                    "datetime": pd.to_datetime(candle.get("datetime", candle.get("date"))),
                    "open": float(candle.get("open", 0)),
                    "high": float(candle.get("high", 0)),
                    "low": float(candle.get("low", 0)),
                    "close": float(candle.get("close", 0)),
                    "volume": int(candle.get("volume", 0))
                })

        if not rows:
            return pd.DataFrame()

        df = pd.DataFrame(rows)
        df = df.sort_values("datetime").reset_index(drop=True)
        df = df.drop_duplicates(subset=["datetime"])

        return df

    def _get_cache_path(self, symbol: str, interval: str) -> Path:
        """Get cache file path for a symbol."""
        safe_symbol = symbol.replace("/", "_").replace("\\", "_")
        return self.cache_dir / f"{safe_symbol}_{interval}.parquet"

    def _load_from_cache(
        self,
        symbol: str,
        interval: str,
        from_date: datetime,
        to_date: datetime
    ) -> Optional[pd.DataFrame]:
        """Load data from cache if available."""
        cache_path = self._get_cache_path(symbol, interval)

        if not cache_path.exists():
            return None

        try:
            df = pd.read_parquet(cache_path)

            # Handle timezone-aware datetimes - convert to naive
            if df["datetime"].dt.tz is not None:
                df["datetime"] = df["datetime"].dt.tz_localize(None)

            # Ensure from_date and to_date are naive
            if hasattr(from_date, 'tzinfo') and from_date.tzinfo is not None:
                from_date = from_date.replace(tzinfo=None)
            if hasattr(to_date, 'tzinfo') and to_date.tzinfo is not None:
                to_date = to_date.replace(tzinfo=None)

            # Filter to requested date range
            mask = (df["datetime"] >= from_date) & (df["datetime"] <= to_date)
            filtered_df = df[mask].copy()

            # Check if we have sufficient data
            if len(filtered_df) == 0:
                return None

            return filtered_df

        except Exception as e:
            logger.warning(f"Error loading cache for {symbol}: {e}")
            return None

    def _save_to_cache(self, df: pd.DataFrame, symbol: str, interval: str):
        """Save data to cache, merging with existing data."""
        cache_path = self._get_cache_path(symbol, interval)

        try:
            # Load existing cache
            if cache_path.exists():
                existing_df = pd.read_parquet(cache_path)
                # Merge and deduplicate
                df = pd.concat([existing_df, df]).drop_duplicates(subset=["datetime"])
                df = df.sort_values("datetime").reset_index(drop=True)

            df.to_parquet(cache_path, index=False)
            logger.debug(f"Cached {len(df)} candles for {symbol}")

        except Exception as e:
            logger.warning(f"Error saving cache for {symbol}: {e}")

    def get_nifty_data(
        self,
        interval: str = "FIVE_MINUTE",
        days: int = 30
    ) -> pd.DataFrame:
        """Convenience method to get NIFTY index data."""
        from_date = datetime.now() - timedelta(days=days)
        return self.get_historical_data(
            symbol="NIFTY 50",
            token="99926000",
            exchange="NSE",
            interval=interval,
            from_date=from_date
        )

    def get_banknifty_data(
        self,
        interval: str = "FIVE_MINUTE",
        days: int = 30
    ) -> pd.DataFrame:
        """Convenience method to get BANKNIFTY index data."""
        from_date = datetime.now() - timedelta(days=days)
        return self.get_historical_data(
            symbol="NIFTY BANK",
            token="99926009",
            exchange="NSE",
            interval=interval,
            from_date=from_date
        )

    def add_technical_indicators(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Add common technical indicators to OHLCV data.

        Adds: SMA, EMA, RSI, MACD, Bollinger Bands, ATR, VWAP
        """
        if df.empty:
            return df

        df = df.copy()

        # Simple Moving Averages
        df["sma_20"] = df["close"].rolling(window=20).mean()
        df["sma_50"] = df["close"].rolling(window=50).mean()

        # Exponential Moving Averages
        df["ema_9"] = df["close"].ewm(span=9, adjust=False).mean()
        df["ema_21"] = df["close"].ewm(span=21, adjust=False).mean()

        # RSI
        delta = df["close"].diff()
        gain = (delta.where(delta > 0, 0)).rolling(window=14).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
        rs = gain / loss
        df["rsi"] = 100 - (100 / (1 + rs))

        # MACD
        ema_12 = df["close"].ewm(span=12, adjust=False).mean()
        ema_26 = df["close"].ewm(span=26, adjust=False).mean()
        df["macd"] = ema_12 - ema_26
        df["macd_signal"] = df["macd"].ewm(span=9, adjust=False).mean()
        df["macd_hist"] = df["macd"] - df["macd_signal"]

        # Bollinger Bands
        df["bb_middle"] = df["close"].rolling(window=20).mean()
        bb_std = df["close"].rolling(window=20).std()
        df["bb_upper"] = df["bb_middle"] + (bb_std * 2)
        df["bb_lower"] = df["bb_middle"] - (bb_std * 2)

        # ATR (Average True Range)
        high_low = df["high"] - df["low"]
        high_close = np.abs(df["high"] - df["close"].shift())
        low_close = np.abs(df["low"] - df["close"].shift())
        tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
        df["atr"] = tr.rolling(window=14).mean()

        # VWAP (for intraday)
        df["vwap"] = (df["volume"] * (df["high"] + df["low"] + df["close"]) / 3).cumsum() / df["volume"].cumsum()

        return df

    def resample_data(
        self,
        df: pd.DataFrame,
        target_interval: str
    ) -> pd.DataFrame:
        """
        Resample data to a larger timeframe.

        Args:
            df: Source DataFrame with datetime index
            target_interval: Target interval (e.g., '15T' for 15 min, '1H' for 1 hour)
        """
        if df.empty:
            return df

        df = df.set_index("datetime")

        resampled = df.resample(target_interval).agg({
            "open": "first",
            "high": "max",
            "low": "min",
            "close": "last",
            "volume": "sum"
        }).dropna()

        return resampled.reset_index()
