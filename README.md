# AI Options Trading System for Indian Market

An AI-powered algorithmic trading system for NIFTY/BANKNIFTY options on the Indian market using Angel One SmartAPI.

## Features

- **Paper Trading Engine**: Simulate trades with realistic slippage and execution
- **Multiple Strategies**: ORB (Opening Range Breakout), VWAP Mean Reversion
- **Real-time Market Data**: WebSocket streaming from Angel One
- **Option Chain Analysis**: Greeks calculation, IV analysis, max pain
- **Risk Management**: Position sizing, daily loss limits, max positions
- **Trade Journal**: SQLite-based logging with performance analytics
- **Dashboard**: Streamlit-based monitoring and analysis

## Quick Start

### 1. Install Dependencies

```bash
cd Desktop/AI-Trade
pip install -r requirements.txt
```

### 2. Configure Angel One API

1. Go to https://smartapi.angelbroking.com/ and sign up
2. Create an App to get your API Key
3. Copy `.env.example` to `.env` and fill in your credentials:

```bash
cp .env.example .env
```

Edit `.env`:
```
ANGEL_API_KEY=your_api_key_here
ANGEL_CLIENT_ID=your_client_id_here
ANGEL_PIN=your_pin_here
ANGEL_TOTP_SECRET=your_totp_secret_here
```

### 3. Run Paper Trading

```bash
python main.py
```

### 4. Launch Dashboard

```bash
streamlit run dashboard/app.py
```

## Project Structure

```
AI-Trade/
├── config/               # Configuration and settings
│   └── settings.py       # Trading parameters, API config
├── data/                 # Data layer
│   ├── connector.py      # Angel One SmartAPI wrapper
│   ├── websocket_feed.py # Real-time market data
│   ├── option_chain.py   # Option chain processor
│   └── historical.py     # Historical data fetcher
├── execution/            # Execution layer
│   ├── paper_trader.py   # Paper trading engine
│   ├── order_manager.py  # Order management
│   ├── position_manager.py # Position tracking
│   └── risk_manager.py   # Risk management
├── strategies/           # Trading strategies
│   ├── base_strategy.py  # Abstract base class
│   ├── orb_strategy.py   # Opening Range Breakout
│   └── vwap_strategy.py  # VWAP Mean Reversion
├── analytics/            # Analytics and reporting
│   ├── trade_journal.py  # Trade logging
│   └── performance.py    # Performance metrics
├── dashboard/            # Streamlit dashboard
│   └── app.py            # Dashboard application
├── database/             # Database
│   └── schema.sql        # SQLite schema
├── main.py               # Main entry point
└── requirements.txt      # Dependencies
```

## Trading Strategies

### 1. Opening Range Breakout (ORB)
- Calculates high/low of first 15 minutes
- Enters on breakout above/below range
- Best for trending days

### 2. VWAP Mean Reversion
- Calculates intraday VWAP
- Enters when price deviates significantly
- Targets VWAP as exit
- Best for range-bound days

## Configuration

Edit `config/settings.py` to customize:

```python
class TradingConfig:
    INITIAL_CAPITAL = 100000      # Paper trading capital
    MAX_RISK_PER_TRADE = 0.02     # 2% risk per trade
    MAX_DAILY_LOSS = 0.05         # 5% daily loss limit
    MAX_POSITIONS = 3             # Max concurrent positions
    PAPER_TRADING_MODE = True     # Toggle paper/live
```

## Risk Management

- **Position Sizing**: Based on ATR or fixed percentage
- **Daily Loss Limit**: Auto-stops at 5% daily drawdown
- **Max Positions**: Limits concurrent exposure
- **Slippage Simulation**: Realistic paper trading

## Adding New Strategies

1. Create a new file in `strategies/`
2. Inherit from `BaseStrategy`
3. Implement `generate_signal()` method
4. Register in `main.py`

Example:
```python
from strategies.base_strategy import BaseStrategy, Signal, SignalType

class MyStrategy(BaseStrategy):
    def __init__(self):
        super().__init__(name="MyStrategy")

    def generate_signal(self, market_data, current_price, **kwargs):
        # Your logic here
        if buy_condition:
            return Signal(
                signal_type=SignalType.BUY,
                symbol="NIFTY",
                entry_price=current_price,
                stop_loss=current_price * 0.99,
                target=current_price * 1.02,
                strategy_name=self.name
            )
        return None
```

## Paper Trading Checklist

Before going live:
- [ ] Run paper trading for minimum 30 trading days
- [ ] Achieve positive expectancy across all strategies
- [ ] Win rate > 40% with 1:2 risk-reward
- [ ] Backtest strategies on historical data
- [ ] Verify risk limits are working
- [ ] Test emergency stop functionality

## Important Notes

- Start with paper trading only
- Never risk more than you can afford to lose
- Options trading carries significant risk
- This is for educational purposes
- Past performance doesn't guarantee future results

## License

MIT License - Use at your own risk.
