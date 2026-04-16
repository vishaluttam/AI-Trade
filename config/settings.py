"""
Configuration settings for the AI Trading System.
Store sensitive credentials in .env file, not here.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# ============================================================================
# PROJECT PATHS
# ============================================================================
PROJECT_ROOT = Path(__file__).parent.parent
DATA_DIR = PROJECT_ROOT / "data"
LOGS_DIR = PROJECT_ROOT / "logs"
DATABASE_DIR = PROJECT_ROOT / "database"
MODELS_DIR = PROJECT_ROOT / "strategies" / "ml_models" / "saved"

# Create directories if they don't exist
for dir_path in [DATA_DIR, LOGS_DIR, DATABASE_DIR, MODELS_DIR]:
    dir_path.mkdir(parents=True, exist_ok=True)

# ============================================================================
# ANGEL ONE SMARTAPI CREDENTIALS
# ============================================================================
# Store these in .env file for security
ANGEL_API_KEY = os.getenv("ANGEL_API_KEY", "")
ANGEL_CLIENT_ID = os.getenv("ANGEL_CLIENT_ID", "")
ANGEL_PIN = os.getenv("ANGEL_PIN", "")
ANGEL_TOTP_SECRET = os.getenv("ANGEL_TOTP_SECRET", "")

# ============================================================================
# TRADING PARAMETERS
# ============================================================================
class TradingConfig:
    # Capital and Risk
    INITIAL_CAPITAL = 100000  # ₹1,00,000 for paper trading
    MAX_RISK_PER_TRADE = 0.02  # 2% of capital per trade
    MAX_DAILY_LOSS = 0.05  # 5% daily drawdown limit
    MAX_POSITIONS = 3  # Maximum concurrent positions

    # Position Sizing
    DEFAULT_LOT_SIZE_NIFTY = 50  # NIFTY lot size (changes periodically)
    DEFAULT_LOT_SIZE_BANKNIFTY = 15  # BANKNIFTY lot size

    # Slippage & Costs
    SLIPPAGE_PERCENT = 0.05  # 0.05% slippage simulation
    BROKERAGE_PER_ORDER = 20  # ₹20 per order (Angel One)
    STT_PERCENT = 0.0005  # 0.05% STT on sell side

    # Paper Trading
    PAPER_TRADING_MODE = True  # Set to False for live trading


# ============================================================================
# MARKET HOURS (IST)
# ============================================================================
class MarketHours:
    MARKET_OPEN = "09:15"
    MARKET_CLOSE = "15:30"
    INTRADAY_SQUARE_OFF = "15:15"  # Square off 15 mins before close

    # Pre-market
    PRE_MARKET_START = "09:00"
    PRE_MARKET_END = "09:08"

    # Opening Range (for ORB strategy)
    ORB_START = "09:15"
    ORB_END = "09:30"


# ============================================================================
# INSTRUMENTS
# ============================================================================
class Instruments:
    # Index Symbols
    NIFTY = "NIFTY"
    BANKNIFTY = "BANKNIFTY"

    # Exchange codes
    NSE = "NSE"
    NFO = "NFO"  # NSE F&O segment

    # Symbol tokens (to be updated from API)
    NIFTY_TOKEN = "99926000"
    BANKNIFTY_TOKEN = "99926009"


# ============================================================================
# STRATEGY PARAMETERS
# ============================================================================
class StrategyConfig:
    # Opening Range Breakout
    ORB_RANGE_MINUTES = 15  # First 15 minutes for range
    ORB_BREAKOUT_BUFFER = 0.1  # 0.1% buffer above/below range
    ORB_TARGET_RR = 2.0  # Risk-Reward ratio
    ORB_MAX_TRADES_PER_DAY = 2

    # VWAP Mean Reversion
    VWAP_DEVIATION_ENTRY = 0.5  # Enter when 0.5% away from VWAP
    VWAP_DEVIATION_EXIT = 0.1  # Exit when within 0.1% of VWAP

    # Volatility Breakout
    VIX_SPIKE_THRESHOLD = 15  # VIX value to consider "high"
    ATR_MULTIPLIER = 1.5  # ATR multiplier for stops

    # ML Models
    ML_CONFIDENCE_THRESHOLD = 0.7  # Minimum confidence for ML signals
    ML_LOOKBACK_DAYS = 60  # Days of data for training
    ML_RETRAIN_FREQUENCY_DAYS = 7  # Retrain every week


# ============================================================================
# LOGGING CONFIGURATION
# ============================================================================
class LogConfig:
    LOG_LEVEL = "INFO"
    LOG_FORMAT = "{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} - {message}"
    LOG_FILE = LOGS_DIR / "trading_{time:YYYY-MM-DD}.log"
    LOG_ROTATION = "1 day"
    LOG_RETENTION = "30 days"


# ============================================================================
# DATABASE CONFIGURATION
# ============================================================================
class DatabaseConfig:
    DB_PATH = DATABASE_DIR / "trades.db"
    SQLITE_URI = f"sqlite:///{DB_PATH}"


# ============================================================================
# WEBSOCKET CONFIGURATION
# ============================================================================
class WebSocketConfig:
    RECONNECT_DELAY = 5  # Seconds to wait before reconnecting
    MAX_RECONNECT_ATTEMPTS = 10
    PING_INTERVAL = 30  # Seconds between ping messages
    SUBSCRIPTION_MODE = 3  # 1=LTP, 2=Quote, 3=SnapQuote (full)
