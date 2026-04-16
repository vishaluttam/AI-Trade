# AI Options Trading System - Project Context

## Project Overview

This is an AI-powered algorithmic trading system for trading NIFTY/BANKNIFTY options on the Indian stock market (NSE) using Angel One SmartAPI. The system is designed for paper trading first, with the goal of learning and testing various trading algorithms before deploying with real capital.

## User Profile

- **Experience Level**: Advanced Python/ML skills
- **Trading Focus**: Equity F&O (Options) - NIFTY, BANKNIFTY
- **Timeframe**: Intraday/Scalping (positions closed by 3:15 PM IST)
- **Capital**: ₹50K - ₹1L (focus on option buying strategies)
- **Platform**: Angel One (SmartAPI)
- **Status**: Has Angel One account, needs to enable SmartAPI

## Project Structure

```
AI-Trade/
├── config/settings.py       # All configuration (API, trading params, market hours)
├── data/
│   ├── connector.py         # Angel One SmartAPI wrapper (auth, orders, positions)
│   ├── websocket_feed.py    # Real-time tick data streaming
│   ├── option_chain.py      # Option chain with Greeks (Black-Scholes)
│   └── historical.py        # Historical OHLCV data fetcher
├── execution/
│   ├── paper_trader.py      # Main paper trading engine
│   ├── order_manager.py     # Order lifecycle management
│   ├── position_manager.py  # Position tracking and P&L
│   └── risk_manager.py      # Position sizing, daily limits
├── strategies/
│   ├── base_strategy.py     # Abstract base class for strategies
│   ├── orb_strategy.py      # Opening Range Breakout strategy
│   └── vwap_strategy.py     # VWAP Mean Reversion strategy
├── analytics/
│   ├── trade_journal.py     # SQLite trade logging
│   └── performance.py       # Sharpe, Sortino, drawdown metrics
├── dashboard/app.py         # Streamlit monitoring dashboard
├── database/schema.sql      # SQLite schema for trades
├── main.py                  # Main trading engine orchestrator
└── .env                     # API credentials (not committed)
```

## Key Technical Details

### Angel One SmartAPI Integration
- Uses `smartapi-python` library
- Requires: API Key, Client ID, PIN, TOTP Secret
- WebSocket for real-time data (modes: LTP, Quote, SnapQuote)
- REST API for orders, positions, historical data

### Trading Strategies Implemented

1. **ORB (Opening Range Breakout)**
   - Calculates first 15-min high/low range
   - Enters on breakout with volume confirmation
   - Best for: Trending days, Mondays, expiry days

2. **VWAP Mean Reversion**
   - Uses VWAP with 2-sigma bands
   - Enters when price at bands, targets VWAP
   - Best for: Range-bound days, low VIX

### Risk Management Rules
- Max 2% capital risk per trade (₹1-2K)
- Max 3 concurrent positions
- 5% daily loss limit (auto-stop trading)
- Focus on ATM/slightly OTM options (better liquidity)
- BANKNIFTY preferred (smaller lot size: 15 vs NIFTY: 50)

### Database Schema
- `trades`: All trade entries/exits with P&L
- `daily_performance`: Daily aggregated metrics
- `strategy_performance`: Per-strategy tracking
- `ml_models`: ML model versions and accuracy
- `order_log`: All orders including cancelled/rejected
- `market_snapshots`: Periodic market state captures

## Commands Reference

```bash
# Install dependencies
pip install -r requirements.txt

# Run paper trading
python main.py

# Launch dashboard
streamlit run dashboard/app.py

# Test connection
python -c "from data.connector import AngelOneConnector; c = AngelOneConnector(); print(c.connect())"
```

## Configuration

Key settings in `config/settings.py`:
- `INITIAL_CAPITAL = 100000` (paper trading)
- `MAX_RISK_PER_TRADE = 0.02` (2%)
- `MAX_DAILY_LOSS = 0.05` (5%)
- `MAX_POSITIONS = 3`
- `PAPER_TRADING_MODE = True`

## Future Enhancements Planned

1. **ML Strategies** (not yet implemented):
   - LSTM Direction Predictor
   - XGBoost Entry Signal
   - Random Forest Volatility

2. **Backtesting Framework**:
   - `backtest/` directory exists but not implemented
   - Walk-forward optimization needed

3. **Additional Features**:
   - Telegram/Discord alerts
   - Multi-timeframe analysis
   - Sentiment analysis integration

## Important Notes

- Always run paper trading for 30+ days before live
- Require positive expectancy before going live
- Options trading carries significant risk
- Market hours: 9:15 AM - 3:30 PM IST
- Square off by 3:15 PM for intraday

## Dependencies

Core: `smartapi-python`, `pandas`, `numpy`, `scipy`
ML: `scikit-learn`, `xgboost`, `tensorflow`
Dashboard: `streamlit`, `plotly`
Database: `sqlalchemy` (SQLite)
