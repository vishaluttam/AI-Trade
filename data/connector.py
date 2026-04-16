"""
Angel One SmartAPI Connector
Handles authentication, session management, and API calls.
"""

import time
import calendar
from datetime import datetime, timedelta
from typing import Optional, Dict, Any, List
import pyotp
from loguru import logger

try:
    from SmartApi import SmartConnect
    from SmartApi.smartExceptions import DataException
except ImportError:
    logger.warning("SmartApi not installed. Run: pip install smartapi-python")
    SmartConnect = None
    DataException = Exception

from config import (
    ANGEL_API_KEY,
    ANGEL_CLIENT_ID,
    ANGEL_PIN,
    ANGEL_TOTP_SECRET,
    TradingConfig,
    Instruments,
)


class AngelOneConnector:
    """
    Wrapper for Angel One SmartAPI with automatic session management.
    """

    def __init__(
        self,
        api_key: str = None,
        client_id: str = None,
        pin: str = None,
        totp_secret: str = None,
    ):
        self.api_key = api_key or ANGEL_API_KEY
        self.client_id = client_id or ANGEL_CLIENT_ID
        self.pin = pin or ANGEL_PIN
        self.totp_secret = totp_secret or ANGEL_TOTP_SECRET

        self.smart_api: Optional[SmartConnect] = None
        self.auth_token: Optional[str] = None
        self.refresh_token: Optional[str] = None
        self.feed_token: Optional[str] = None
        self.session_expiry: Optional[datetime] = None
        self.is_connected: bool = False

        # Validate credentials
        self._validate_credentials()

    def _validate_credentials(self):
        """Validate that all required credentials are present."""
        missing = []
        if not self.api_key:
            missing.append("ANGEL_API_KEY")
        if not self.client_id:
            missing.append("ANGEL_CLIENT_ID")
        if not self.pin:
            missing.append("ANGEL_PIN")
        if not self.totp_secret:
            missing.append("ANGEL_TOTP_SECRET")

        if missing:
            logger.warning(f"Missing credentials: {', '.join(missing)}")
            logger.info("Please set credentials in .env file")

    def _generate_totp(self) -> str:
        """Generate TOTP for authentication."""
        if not self.totp_secret:
            # Prompt user for manual TOTP entry
            return input("Enter TOTP code from authenticator app: ").strip()

        # Check if it's a 6-digit code (manual entry in .env) or base32 secret
        if self.totp_secret.isdigit() and len(self.totp_secret) == 6:
            return self.totp_secret

        # Generate TOTP from secret
        try:
            totp = pyotp.TOTP(self.totp_secret)
            return totp.now()
        except Exception:
            # If secret is invalid, prompt for manual entry
            return input("Enter TOTP code from authenticator app: ").strip()

    def connect(self) -> bool:
        """
        Establish connection to Angel One SmartAPI.
        Returns True if successful, False otherwise.
        """
        if SmartConnect is None:
            logger.error("SmartApi library not installed")
            return False

        try:
            self.smart_api = SmartConnect(api_key=self.api_key)

            # Generate TOTP
            totp = self._generate_totp()

            # Generate session
            session_data = self.smart_api.generateSession(
                clientCode=self.client_id,
                password=self.pin,
                totp=totp
            )

            if session_data.get("status"):
                data = session_data.get("data", {})
                self.auth_token = data.get("jwtToken")
                self.refresh_token = data.get("refreshToken")
                self.feed_token = data.get("feedToken")
                self.session_expiry = datetime.now() + timedelta(hours=6)
                self.is_connected = True

                logger.info(f"Connected to Angel One as {self.client_id}")
                return True
            else:
                logger.error(f"Login failed: {session_data.get('message')}")
                return False

        except Exception as e:
            logger.error(f"Connection error: {e}")
            return False

    def disconnect(self):
        """Logout and cleanup session."""
        if self.smart_api and self.is_connected:
            try:
                self.smart_api.terminateSession(self.client_id)
                logger.info("Session terminated successfully")
            except Exception as e:
                logger.warning(f"Error terminating session: {e}")
            finally:
                self.is_connected = False
                self.auth_token = None
                self.feed_token = None

    def refresh_session(self) -> bool:
        """Refresh the session if it's about to expire."""
        if not self.refresh_token:
            return self.connect()

        try:
            session_data = self.smart_api.generateToken(self.refresh_token)
            if session_data.get("status"):
                data = session_data.get("data", {})
                self.auth_token = data.get("jwtToken")
                self.feed_token = data.get("feedToken")
                self.session_expiry = datetime.now() + timedelta(hours=6)
                logger.info("Session refreshed successfully")
                return True
        except Exception as e:
            logger.warning(f"Session refresh failed: {e}")

        return self.connect()

    def ensure_connected(self):
        """Ensure we have a valid connection before making API calls."""
        if not self.is_connected:
            if not self.connect():
                raise ConnectionError("Unable to connect to Angel One")

        # Refresh session if expiring soon (within 30 minutes)
        if self.session_expiry and datetime.now() > self.session_expiry - timedelta(minutes=30):
            self.refresh_session()

    # =========================================================================
    # PROFILE & ACCOUNT METHODS
    # =========================================================================

    def get_profile(self) -> Dict[str, Any]:
        """Get user profile information."""
        self.ensure_connected()
        try:
            response = self.smart_api.getProfile(self.refresh_token)
            return response.get("data", {})
        except Exception as e:
            logger.error(f"Error fetching profile: {e}")
            return {}

    def get_funds(self) -> Dict[str, Any]:
        """Get account funds and margins."""
        self.ensure_connected()
        try:
            response = self.smart_api.rmsLimit()
            return response.get("data", {})
        except Exception as e:
            logger.error(f"Error fetching funds: {e}")
            return {}

    # =========================================================================
    # MARKET DATA METHODS
    # =========================================================================

    def get_ltp(self, exchange: str, symbol: str, token: str) -> Optional[float]:
        """Get Last Traded Price for a symbol."""
        self.ensure_connected()
        try:
            data = self.smart_api.ltpData(exchange, symbol, token)
            if data.get("status"):
                return data.get("data", {}).get("ltp")
        except Exception as e:
            logger.error(f"Error fetching LTP for {symbol}: {e}")
        return None

    def get_quote(self, exchange: str, symbol: str, token: str) -> Dict[str, Any]:
        """Get detailed quote for a symbol."""
        self.ensure_connected()
        try:
            data = self.smart_api.getQuote(exchange, symbol, token)
            if data.get("status"):
                return data.get("data", {})
        except Exception as e:
            logger.error(f"Error fetching quote for {symbol}: {e}")
        return {}

    def get_candle_data(
        self,
        exchange: str,
        token: str,
        interval: str,
        from_date: str,
        to_date: str
    ) -> List[Dict]:
        """
        Get historical candle data.

        Args:
            exchange: NSE, NFO, etc.
            token: Symbol token
            interval: ONE_MINUTE, FIVE_MINUTE, FIFTEEN_MINUTE, THIRTY_MINUTE,
                      ONE_HOUR, ONE_DAY
            from_date: Start date (YYYY-MM-DD HH:MM)
            to_date: End date (YYYY-MM-DD HH:MM)

        Returns:
            List of candle data dictionaries
        """
        self.ensure_connected()
        try:
            params = {
                "exchange": exchange,
                "symboltoken": token,
                "interval": interval,
                "fromdate": from_date,
                "todate": to_date
            }
            response = self.smart_api.getCandleData(params)
            if response.get("status"):
                return response.get("data", [])
            else:
                logger.error(f"Candle data API error: {response.get('message', 'Unknown error')} | params: {params}")
        except Exception as e:
            logger.error(f"Error fetching candle data: {e}")
        return []

    # =========================================================================
    # ORDER METHODS
    # =========================================================================

    def place_order(
        self,
        symbol: str,
        token: str,
        exchange: str,
        transaction_type: str,  # BUY or SELL
        quantity: int,
        order_type: str,  # MARKET, LIMIT, SL, SL-M
        product_type: str,  # INTRADAY, DELIVERY, CARRYFORWARD
        price: float = 0,
        trigger_price: float = 0,
        variety: str = "NORMAL"  # NORMAL, STOPLOSS, AMO, ROBO
    ) -> Optional[str]:
        """
        Place an order.

        Returns:
            Order ID if successful, None otherwise
        """
        self.ensure_connected()

        order_params = {
            "variety": variety,
            "tradingsymbol": symbol,
            "symboltoken": token,
            "transactiontype": transaction_type,
            "exchange": exchange,
            "ordertype": order_type,
            "producttype": product_type,
            "duration": "DAY",
            "quantity": quantity,
            "price": price,
            "triggerprice": trigger_price,
        }

        try:
            response = self.smart_api.placeOrder(order_params)
            if response.get("status"):
                order_id = response.get("data", {}).get("orderid")
                logger.info(f"Order placed successfully: {order_id}")
                return order_id
            else:
                logger.error(f"Order failed: {response.get('message')}")
        except Exception as e:
            logger.error(f"Error placing order: {e}")

        return None

    def modify_order(
        self,
        order_id: str,
        variety: str,
        new_quantity: int = None,
        new_price: float = None,
        new_trigger_price: float = None,
        order_type: str = None
    ) -> bool:
        """Modify an existing order."""
        self.ensure_connected()

        modify_params = {
            "variety": variety,
            "orderid": order_id,
        }

        if new_quantity:
            modify_params["quantity"] = new_quantity
        if new_price:
            modify_params["price"] = new_price
        if new_trigger_price:
            modify_params["triggerprice"] = new_trigger_price
        if order_type:
            modify_params["ordertype"] = order_type

        try:
            response = self.smart_api.modifyOrder(modify_params)
            if response.get("status"):
                logger.info(f"Order {order_id} modified successfully")
                return True
            else:
                logger.error(f"Order modify failed: {response.get('message')}")
        except Exception as e:
            logger.error(f"Error modifying order: {e}")

        return False

    def cancel_order(self, order_id: str, variety: str = "NORMAL") -> bool:
        """Cancel an existing order."""
        self.ensure_connected()

        try:
            response = self.smart_api.cancelOrder(order_id, variety)
            if response.get("status"):
                logger.info(f"Order {order_id} cancelled successfully")
                return True
            else:
                logger.error(f"Order cancel failed: {response.get('message')}")
        except Exception as e:
            logger.error(f"Error cancelling order: {e}")

        return False

    # =========================================================================
    # POSITION & HOLDINGS METHODS
    # =========================================================================

    def get_positions(self) -> List[Dict]:
        """Get all positions."""
        self.ensure_connected()
        try:
            response = self.smart_api.position()
            if response.get("status"):
                return response.get("data", [])
        except Exception as e:
            logger.error(f"Error fetching positions: {e}")
        return []

    def get_holdings(self) -> List[Dict]:
        """Get all holdings."""
        self.ensure_connected()
        try:
            response = self.smart_api.holding()
            if response.get("status"):
                return response.get("data", [])
        except Exception as e:
            logger.error(f"Error fetching holdings: {e}")
        return []

    def get_order_book(self) -> List[Dict]:
        """Get all orders for the day."""
        self.ensure_connected()
        try:
            response = self.smart_api.orderBook()
            if response.get("status"):
                return response.get("data", [])
        except Exception as e:
            logger.error(f"Error fetching order book: {e}")
        return []

    def get_trade_book(self) -> List[Dict]:
        """Get all trades for the day."""
        self.ensure_connected()
        try:
            response = self.smart_api.tradeBook()
            if response.get("status"):
                return response.get("data", [])
        except Exception as e:
            logger.error(f"Error fetching trade book: {e}")
        return []

    # =========================================================================
    # UTILITY METHODS
    # =========================================================================

    def search_symbol(self, query: str, exchange: str = "NFO") -> List[Dict]:
        """Search for symbols."""
        self.ensure_connected()
        try:
            response = self.smart_api.searchScrip(exchange, query)
            if response.get("status"):
                return response.get("data", [])
        except Exception as e:
            logger.error(f"Error searching symbol: {e}")
        return []

    def get_option_chain(
        self,
        underlying: str = "NIFTY",
        expiry_date: str = None,
        spot_price: float = 0
    ) -> Dict[str, Any]:
        """
        Get option chain by searching for option symbols.
        Returns dict with 'options' list containing available contracts.
        """
        import re
        from datetime import datetime, timedelta

        self.ensure_connected()
        try:
            # Search for options of this underlying
            search_results = self.search_symbol(underlying, exchange="NFO")

            if not search_results:
                logger.warning(f"No options found for {underlying}")
                return {}

            # Determine current weekly expiry
            # NIFTY expires on Thursday, BANKNIFTY on Wednesday
            today = datetime.now()

            if underlying == "BANKNIFTY":
                # Wednesday expiry (weekday 2)
                days_until_expiry = (2 - today.weekday()) % 7
            else:
                # Thursday expiry (weekday 3) for NIFTY
                days_until_expiry = (3 - today.weekday()) % 7

            if days_until_expiry == 0 and today.hour >= 15:  # Past expiry time
                days_until_expiry = 7

            next_expiry = today + timedelta(days=days_until_expiry)
            expiry_pattern = next_expiry.strftime("%d%b%y").upper()  # e.g., "17APR26"

            # Also get next week's expiry as backup
            next_week_expiry = next_expiry + timedelta(days=7)
            next_week_pattern = next_week_expiry.strftime("%d%b%y").upper()

            # Also check month-end expiry (last Thursday of month)
            # Find last Thursday of current month
            year, month = today.year, today.month
            last_day = calendar.monthrange(year, month)[1]
            last_date = datetime(year, month, last_day)
            # Go back to find last Thursday
            days_back = (last_date.weekday() - 3) % 7
            monthly_expiry = last_date - timedelta(days=days_back)
            monthly_pattern = monthly_expiry.strftime("%d%b%y").upper()

            logger.info(f"Looking for expiries: {expiry_pattern}, {next_week_pattern}, or {monthly_pattern} (monthly)")

            # First pass: collect all valid expiry dates from search results
            all_expiries = set()
            valid_symbols = []

            for result in search_results:
                symbol = result.get("tradingsymbol", "")
                token = result.get("symboltoken", "")

                # STRICT FILTER: Only exact NIFTY or BANKNIFTY options
                if underlying == "NIFTY":
                    match = re.match(r'^NIFTY(\d{2}[A-Z]{3}\d{2})(\d+)(CE|PE)$', symbol)
                elif underlying == "BANKNIFTY":
                    match = re.match(r'^BANKNIFTY(\d{2}[A-Z]{3}\d{2})(\d+)(CE|PE)$', symbol)
                else:
                    continue

                if match:
                    expiry_str = match.group(1)
                    all_expiries.add(expiry_str)
                    valid_symbols.append((symbol, token, expiry_str, match.group(2), match.group(3)))

            # Log available expiries for debugging
            logger.info(f"Available expiries in search results: {sorted(all_expiries)[:10]}")

            # Find nearest expiry from available ones
            selected_expiry = None

            # First try exact matches
            for exp in [expiry_pattern, next_week_pattern, monthly_pattern]:
                if exp in all_expiries:
                    selected_expiry = exp
                    break

            # If no exact match, find the nearest future expiry
            if not selected_expiry and all_expiries:
                def parse_expiry(exp_str):
                    try:
                        return datetime.strptime(exp_str, "%d%b%y")
                    except:
                        return None

                future_expiries = []
                for exp in all_expiries:
                    exp_date = parse_expiry(exp)
                    if exp_date and exp_date >= today:
                        future_expiries.append((exp, exp_date))

                if future_expiries:
                    future_expiries.sort(key=lambda x: x[1])
                    selected_expiry = future_expiries[0][0]
                    logger.info(f"Using nearest available expiry: {selected_expiry}")

            if not selected_expiry:
                logger.warning(f"No suitable expiry found for {underlying}")
                return {"options": []}

            # Collect all options for the selected expiry first
            all_options = []
            for symbol, token, expiry_str, strike_str, option_type in valid_symbols:
                if expiry_str != selected_expiry:
                    continue
                try:
                    strike = float(strike_str)
                except:
                    continue
                all_options.append({
                    "tradingSymbol": symbol,
                    "symbolToken": token,
                    "strikePrice": strike,
                    "optionType": option_type,
                    "ltp": 0,
                    "openInterest": 0,
                    "volume": 0,
                })

            # Sort by proximity to spot price so ATM strikes are selected first.
            # Without this, alphabetical ordering would return the lowest strikes
            # instead of the ATM range (e.g., 38700 instead of 56500 for BANKNIFTY).
            if spot_price > 0:
                all_options.sort(key=lambda o: abs(o["strikePrice"] - spot_price))
                options = all_options[:100]
                logger.info(
                    f"Filtered to 100 nearest strikes around spot {spot_price:.0f} "
                    f"(range {options[0]['strikePrice']:.0f}–{options[-1]['strikePrice']:.0f}) "
                    f"for {underlying} expiry {selected_expiry}"
                )
            else:
                options = all_options[:100]

            logger.info(f"Found {len(options)} valid {underlying} options for expiry {selected_expiry}")
            return {"options": options}

        except Exception as e:
            logger.error(f"Error fetching option chain: {e}")
        return {}


# Singleton instance for easy access
_connector_instance: Optional[AngelOneConnector] = None


def get_connector() -> AngelOneConnector:
    """Get or create the singleton connector instance."""
    global _connector_instance
    if _connector_instance is None:
        _connector_instance = AngelOneConnector()
    return _connector_instance


if __name__ == "__main__":
    # Test connection
    from loguru import logger
    import sys

    logger.remove()
    logger.add(sys.stderr, level="DEBUG")

    connector = AngelOneConnector()

    if connector.connect():
        print("Connection successful!")

        # Test profile
        profile = connector.get_profile()
        print(f"Profile: {profile}")

        # Test funds
        funds = connector.get_funds()
        print(f"Funds: {funds}")

        # Test symbol search
        results = connector.search_symbol("NIFTY")
        print(f"Found {len(results)} symbols for NIFTY")

        connector.disconnect()
    else:
        print("Connection failed. Check your credentials in .env file")
