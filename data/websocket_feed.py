"""
WebSocket Feed for Real-time Market Data
Streams live tick data from Angel One SmartAPI.
"""

import json
import threading
import time
from datetime import datetime
from typing import Dict, List, Callable, Optional, Any
from collections import defaultdict
from loguru import logger

try:
    from SmartApi.smartWebSocketV2 import SmartWebSocketV2
except ImportError:
    logger.warning("SmartApi not installed. Run: pip install smartapi-python")
    SmartWebSocketV2 = None

from config import WebSocketConfig


class MarketDataFeed:
    """
    Real-time market data feed using Angel One WebSocket.

    Subscription modes:
        1 = LTP (Last Traded Price only)
        2 = Quote (LTP + OHLC + Volume)
        3 = SnapQuote (Full market depth)
    """

    def __init__(
        self,
        auth_token: str,
        api_key: str,
        client_code: str,
        feed_token: str
    ):
        self.auth_token = auth_token
        self.api_key = api_key
        self.client_code = client_code
        self.feed_token = feed_token

        self.ws: Optional[SmartWebSocketV2] = None
        self.is_connected = False
        self.reconnect_count = 0

        # Data storage
        self.tick_data: Dict[str, Dict[str, Any]] = {}  # token -> latest tick
        self.subscribers: Dict[str, List[Callable]] = defaultdict(list)  # token -> callbacks

        # Thread safety
        self._lock = threading.Lock()

    def connect(self) -> bool:
        """Initialize and connect the WebSocket."""
        if SmartWebSocketV2 is None:
            logger.error("SmartApi library not installed")
            return False

        try:
            self.ws = SmartWebSocketV2(
                self.auth_token,
                self.api_key,
                self.client_code,
                self.feed_token
            )

            # Set up callbacks
            self.ws.on_open = self._on_open
            self.ws.on_data = self._on_data
            self.ws.on_error = self._on_error
            self.ws.on_close = self._on_close

            # Connect in a separate thread
            self.ws.connect()
            return True

        except Exception as e:
            logger.error(f"WebSocket connection error: {e}")
            return False

    def disconnect(self):
        """Disconnect the WebSocket."""
        if self.ws:
            try:
                self.ws.close_connection()
            except Exception as e:
                logger.warning(f"Error closing WebSocket: {e}")
            finally:
                self.is_connected = False

    def _on_open(self, wsapp):
        """Called when WebSocket connection is established."""
        logger.info("WebSocket connected")
        self.is_connected = True
        self.reconnect_count = 0

    def _on_data(self, wsapp, message):
        """Called when data is received from WebSocket."""
        try:
            # Parse the message
            if isinstance(message, str):
                data = json.loads(message)
            else:
                data = message

            # Extract token
            token = str(data.get("token", data.get("symbolToken", "")))
            if not token:
                return

            # Parse tick data
            tick = self._parse_tick(data)

            # Store the tick
            with self._lock:
                self.tick_data[token] = tick

            # Notify subscribers
            self._notify_subscribers(token, tick)

        except Exception as e:
            logger.error(f"Error processing WebSocket data: {e}")

    def _on_error(self, wsapp, error):
        """Called when WebSocket error occurs."""
        logger.error(f"WebSocket error: {error}")
        self.is_connected = False

    def _on_close(self, wsapp, close_status_code, close_msg):
        """Called when WebSocket is closed."""
        logger.warning(f"WebSocket closed: {close_status_code} - {close_msg}")
        self.is_connected = False

        # Attempt reconnection
        if self.reconnect_count < WebSocketConfig.MAX_RECONNECT_ATTEMPTS:
            self.reconnect_count += 1
            logger.info(f"Attempting reconnection ({self.reconnect_count}/{WebSocketConfig.MAX_RECONNECT_ATTEMPTS})")
            time.sleep(WebSocketConfig.RECONNECT_DELAY)
            self.connect()

    def _parse_tick(self, data: Dict) -> Dict[str, Any]:
        """Parse raw WebSocket data into standardized tick format."""
        return {
            "token": str(data.get("token", data.get("symbolToken", ""))),
            "symbol": data.get("symbol", ""),
            "ltp": float(data.get("last_traded_price", data.get("ltp", 0)) or 0) / 100,
            "open": float(data.get("open_price_of_the_day", data.get("open", 0)) or 0) / 100,
            "high": float(data.get("high_price_of_the_day", data.get("high", 0)) or 0) / 100,
            "low": float(data.get("low_price_of_the_day", data.get("low", 0)) or 0) / 100,
            "close": float(data.get("closed_price", data.get("close", 0)) or 0) / 100,
            "volume": int(data.get("volume_trade_for_the_day", data.get("volume", 0)) or 0),
            "oi": int(data.get("open_interest", data.get("oi", 0)) or 0),
            "bid_price": float(data.get("best_bid_price", data.get("bidPrice", 0)) or 0) / 100,
            "ask_price": float(data.get("best_ask_price", data.get("askPrice", 0)) or 0) / 100,
            "bid_qty": int(data.get("best_bid_quantity", data.get("bidQty", 0)) or 0),
            "ask_qty": int(data.get("best_ask_quantity", data.get("askQty", 0)) or 0),
            "timestamp": datetime.now(),
            "exchange_timestamp": data.get("exchange_timestamp", ""),
        }

    def subscribe(
        self,
        tokens: List[Dict[str, str]],
        mode: int = WebSocketConfig.SUBSCRIPTION_MODE
    ):
        """
        Subscribe to market data for given tokens.

        Args:
            tokens: List of {"exchange": "NFO", "token": "12345"}
            mode: 1=LTP, 2=Quote, 3=SnapQuote
        """
        if not self.is_connected or not self.ws:
            logger.warning("WebSocket not connected. Call connect() first.")
            return

        try:
            # Format tokens for subscription
            token_list = []
            for t in tokens:
                exchange_type = self._get_exchange_type(t.get("exchange", "NFO"))
                token_list.append({
                    "exchangeType": exchange_type,
                    "tokens": [t.get("token")]
                })

            self.ws.subscribe("correlation_id", mode, token_list)
            logger.info(f"Subscribed to {len(tokens)} tokens")

        except Exception as e:
            logger.error(f"Subscription error: {e}")

    def unsubscribe(self, tokens: List[Dict[str, str]], mode: int = 3):
        """Unsubscribe from market data."""
        if not self.is_connected or not self.ws:
            return

        try:
            token_list = []
            for t in tokens:
                exchange_type = self._get_exchange_type(t.get("exchange", "NFO"))
                token_list.append({
                    "exchangeType": exchange_type,
                    "tokens": [t.get("token")]
                })

            self.ws.unsubscribe("correlation_id", mode, token_list)
            logger.info(f"Unsubscribed from {len(tokens)} tokens")

        except Exception as e:
            logger.error(f"Unsubscription error: {e}")

    def _get_exchange_type(self, exchange: str) -> int:
        """Convert exchange string to exchange type number."""
        exchange_map = {
            "NSE": 1,
            "NFO": 2,
            "BSE": 3,
            "BFO": 4,
            "MCX": 5,
            "CDS": 7,
        }
        return exchange_map.get(exchange.upper(), 2)

    def add_callback(self, token: str, callback: Callable[[Dict], None]):
        """
        Register a callback for tick updates on a specific token.

        Args:
            token: Symbol token to watch
            callback: Function to call with tick data
        """
        with self._lock:
            self.subscribers[token].append(callback)

    def remove_callback(self, token: str, callback: Callable):
        """Remove a callback for a token."""
        with self._lock:
            if token in self.subscribers:
                self.subscribers[token] = [
                    cb for cb in self.subscribers[token] if cb != callback
                ]

    def _notify_subscribers(self, token: str, tick: Dict):
        """Notify all subscribers of a tick update."""
        with self._lock:
            callbacks = self.subscribers.get(token, []).copy()

        for callback in callbacks:
            try:
                callback(tick)
            except Exception as e:
                logger.error(f"Callback error for token {token}: {e}")

    def get_ltp(self, token: str) -> Optional[float]:
        """Get the latest LTP for a token."""
        with self._lock:
            tick = self.tick_data.get(token)
            return tick.get("ltp") if tick else None

    def get_tick(self, token: str) -> Optional[Dict]:
        """Get the full tick data for a token."""
        with self._lock:
            return self.tick_data.get(token, {}).copy()

    def get_all_ticks(self) -> Dict[str, Dict]:
        """Get all stored tick data."""
        with self._lock:
            return {k: v.copy() for k, v in self.tick_data.items()}


class TickAggregator:
    """
    Aggregates tick data into OHLCV candles.
    """

    def __init__(self, interval_seconds: int = 60):
        self.interval = interval_seconds
        self.candles: Dict[str, List[Dict]] = defaultdict(list)
        self.current_candle: Dict[str, Dict] = {}
        self._lock = threading.Lock()

    def process_tick(self, token: str, tick: Dict):
        """Process a tick and update candle data."""
        with self._lock:
            ltp = tick.get("ltp", 0)
            volume = tick.get("volume", 0)
            timestamp = tick.get("timestamp", datetime.now())

            # Calculate candle period
            period_start = timestamp.replace(
                second=0, microsecond=0
            ) - timedelta(seconds=timestamp.minute % (self.interval // 60) * 60)

            if token not in self.current_candle:
                # Start new candle
                self.current_candle[token] = {
                    "timestamp": period_start,
                    "open": ltp,
                    "high": ltp,
                    "low": ltp,
                    "close": ltp,
                    "volume": volume,
                }
            else:
                candle = self.current_candle[token]

                # Check if we need to start a new candle
                if period_start > candle["timestamp"]:
                    # Save completed candle
                    self.candles[token].append(candle.copy())

                    # Start new candle
                    self.current_candle[token] = {
                        "timestamp": period_start,
                        "open": ltp,
                        "high": ltp,
                        "low": ltp,
                        "close": ltp,
                        "volume": volume,
                    }
                else:
                    # Update current candle
                    candle["high"] = max(candle["high"], ltp)
                    candle["low"] = min(candle["low"], ltp)
                    candle["close"] = ltp
                    candle["volume"] = volume  # Latest cumulative volume

    def get_candles(self, token: str, limit: int = None) -> List[Dict]:
        """Get completed candles for a token."""
        with self._lock:
            candles = self.candles.get(token, [])
            if limit:
                return candles[-limit:]
            return candles.copy()

    def get_current_candle(self, token: str) -> Optional[Dict]:
        """Get the current incomplete candle."""
        with self._lock:
            return self.current_candle.get(token, {}).copy()


# Helper function to create feed from connector
def create_feed_from_connector(connector) -> Optional[MarketDataFeed]:
    """Create a MarketDataFeed instance from an AngelOneConnector."""
    if not connector.is_connected:
        logger.warning("Connector not connected")
        return None

    return MarketDataFeed(
        auth_token=connector.auth_token,
        api_key=connector.api_key,
        client_code=connector.client_id,
        feed_token=connector.feed_token
    )
