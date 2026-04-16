-- AI Trading System Database Schema
-- SQLite compatible

-- Trades table - stores all executed trades
CREATE TABLE IF NOT EXISTS trades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    trade_id TEXT UNIQUE NOT NULL,
    timestamp DATETIME NOT NULL,
    symbol TEXT NOT NULL,
    token TEXT,
    exchange TEXT DEFAULT 'NFO',

    -- Order details
    transaction_type TEXT NOT NULL,  -- BUY or SELL
    quantity INTEGER NOT NULL,
    entry_price REAL NOT NULL,
    exit_price REAL,

    -- P&L
    pnl REAL DEFAULT 0,
    pnl_percent REAL DEFAULT 0,
    brokerage REAL DEFAULT 0,
    net_pnl REAL DEFAULT 0,

    -- Timing
    entry_time DATETIME,
    exit_time DATETIME,
    holding_time_minutes REAL,

    -- Strategy
    strategy_name TEXT,
    signal_type TEXT,
    entry_reason TEXT,
    exit_reason TEXT,

    -- Market conditions at entry
    market_trend TEXT,
    vix_at_entry REAL,
    spot_price_at_entry REAL,

    -- Status
    status TEXT DEFAULT 'OPEN',  -- OPEN, CLOSED, CANCELLED

    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- Daily performance summary
CREATE TABLE IF NOT EXISTS daily_performance (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date DATE UNIQUE NOT NULL,

    -- Trade stats
    total_trades INTEGER DEFAULT 0,
    winning_trades INTEGER DEFAULT 0,
    losing_trades INTEGER DEFAULT 0,
    win_rate REAL DEFAULT 0,

    -- P&L
    gross_pnl REAL DEFAULT 0,
    brokerage REAL DEFAULT 0,
    net_pnl REAL DEFAULT 0,

    -- Capital
    starting_capital REAL,
    ending_capital REAL,
    max_drawdown REAL DEFAULT 0,

    -- Risk metrics
    sharpe_ratio REAL,
    profit_factor REAL,
    avg_win REAL,
    avg_loss REAL,
    largest_win REAL,
    largest_loss REAL,

    -- By strategy breakdown (JSON)
    strategy_breakdown TEXT,

    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- Strategy performance tracking
CREATE TABLE IF NOT EXISTS strategy_performance (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    strategy_name TEXT NOT NULL,
    date DATE NOT NULL,

    total_trades INTEGER DEFAULT 0,
    winning_trades INTEGER DEFAULT 0,
    losing_trades INTEGER DEFAULT 0,
    win_rate REAL DEFAULT 0,

    gross_pnl REAL DEFAULT 0,
    net_pnl REAL DEFAULT 0,
    avg_pnl REAL DEFAULT 0,

    avg_holding_time REAL,
    max_drawdown REAL,

    UNIQUE(strategy_name, date)
);

-- ML model versions and performance
CREATE TABLE IF NOT EXISTS ml_models (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    model_name TEXT NOT NULL,
    version INTEGER NOT NULL,

    trained_date DATETIME NOT NULL,
    training_samples INTEGER,
    validation_accuracy REAL,
    test_accuracy REAL,

    -- Live performance
    live_predictions INTEGER DEFAULT 0,
    live_correct INTEGER DEFAULT 0,
    live_accuracy REAL DEFAULT 0,

    -- Model parameters (JSON)
    parameters TEXT,
    feature_importance TEXT,

    -- File path
    model_path TEXT,

    is_active BOOLEAN DEFAULT 0,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,

    UNIQUE(model_name, version)
);

-- Order log - all orders including cancelled/rejected
CREATE TABLE IF NOT EXISTS order_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id TEXT UNIQUE NOT NULL,
    timestamp DATETIME NOT NULL,

    symbol TEXT NOT NULL,
    token TEXT,
    exchange TEXT,

    transaction_type TEXT NOT NULL,
    order_type TEXT NOT NULL,
    product_type TEXT,
    quantity INTEGER NOT NULL,

    price REAL,
    trigger_price REAL,
    filled_price REAL,
    filled_quantity INTEGER DEFAULT 0,

    status TEXT NOT NULL,
    rejection_reason TEXT,

    strategy_name TEXT,
    tag TEXT,

    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- Market snapshots for analysis
CREATE TABLE IF NOT EXISTS market_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp DATETIME NOT NULL,

    nifty_spot REAL,
    banknifty_spot REAL,
    vix REAL,

    nifty_pcr REAL,
    banknifty_pcr REAL,

    nifty_max_pain REAL,
    banknifty_max_pain REAL,

    -- ATM IV
    nifty_atm_iv REAL,
    banknifty_atm_iv REAL,

    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- Indexes for faster queries
CREATE INDEX IF NOT EXISTS idx_trades_timestamp ON trades(timestamp);
CREATE INDEX IF NOT EXISTS idx_trades_symbol ON trades(symbol);
CREATE INDEX IF NOT EXISTS idx_trades_strategy ON trades(strategy_name);
CREATE INDEX IF NOT EXISTS idx_trades_status ON trades(status);
CREATE INDEX IF NOT EXISTS idx_daily_performance_date ON daily_performance(date);
CREATE INDEX IF NOT EXISTS idx_strategy_performance_strategy ON strategy_performance(strategy_name);
CREATE INDEX IF NOT EXISTS idx_order_log_timestamp ON order_log(timestamp);
CREATE INDEX IF NOT EXISTS idx_market_snapshots_timestamp ON market_snapshots(timestamp);
