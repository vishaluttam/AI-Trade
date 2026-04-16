"""
AI Trading System - Main Entry Point
Orchestrates the trading system components.
"""

import sys
import time
import signal
import schedule
from datetime import datetime, timedelta, time as dt_time
from typing import Dict, List, Optional
from loguru import logger

# Configure logging
from config import LogConfig, TradingConfig, MarketHours, PROJECT_ROOT

logger.remove()
logger.add(
    sys.stderr,
    format=LogConfig.LOG_FORMAT,
    level=LogConfig.LOG_LEVEL
)
logger.add(
    str(LogConfig.LOG_FILE),
    format=LogConfig.LOG_FORMAT,
    level=LogConfig.LOG_LEVEL,
    rotation=LogConfig.LOG_ROTATION,
    retention=LogConfig.LOG_RETENTION
)

from data import AngelOneConnector, MarketDataFeed, OptionChainProcessor, HistoricalDataFetcher
from data.websocket_feed import create_feed_from_connector
from execution import PaperTrader
from strategies import ORBStrategy, VWAPStrategy
from analytics import TradeJournal, PerformanceAnalyzer


class TradingEngine:
    """
    Main trading engine that orchestrates all components.
    """

    def __init__(self, paper_trading: bool = True):
        self.paper_trading = paper_trading
        self.is_running = False

        # Initialize components
        self.connector: Optional[AngelOneConnector] = None
        self.market_feed: Optional[MarketDataFeed] = None
        self.option_chain: Optional[OptionChainProcessor] = None
        self.historical: Optional[HistoricalDataFetcher] = None

        self.trader: Optional[PaperTrader] = None
        self.journal: Optional[TradeJournal] = None
        self.analyzer: Optional[PerformanceAnalyzer] = None

        # Strategies
        self.strategies: Dict[str, any] = {}
        self.active_strategy: Optional[str] = None

        # Market data
        self.current_prices: Dict[str, float] = {}
        self.subscribed_tokens: List[Dict] = []

        # Setup signal handlers
        signal.signal(signal.SIGINT, self._handle_shutdown)
        signal.signal(signal.SIGTERM, self._handle_shutdown)

        logger.info("Trading Engine initialized")

    def initialize(self) -> bool:
        """Initialize all components."""
        try:
            # Initialize connector
            logger.info("Initializing Angel One connector...")
            self.connector = AngelOneConnector()

            if not self.connector.connect():
                logger.error("Failed to connect to Angel One")
                return False

            # Initialize components
            self.option_chain = OptionChainProcessor(self.connector)
            self.historical = HistoricalDataFetcher(self.connector)

            # Initialize WebSocket feed
            self.market_feed = create_feed_from_connector(self.connector)

            # Initialize trader
            self.trader = PaperTrader(
                initial_capital=TradingConfig.INITIAL_CAPITAL,
                connector=self.connector if not self.paper_trading else None
            )

            # Initialize trade journal
            self.journal = TradeJournal()
            self.analyzer = PerformanceAnalyzer(self.journal)

            # Add trade logging callback
            self.trader.add_trade_callback(self._on_trade)

            # Initialize strategies
            self._initialize_strategies()

            # Fetch initial option chain data
            self._fetch_option_chains()

            logger.info("All components initialized successfully")
            return True

        except Exception as e:
            logger.error(f"Initialization error: {e}")
            return False

    def _initialize_strategies(self):
        """Initialize trading strategies."""
        self.strategies['ORB'] = ORBStrategy()
        self.strategies['VWAP'] = VWAPStrategy()

        logger.info(f"Initialized strategies: {list(self.strategies.keys())}")

    def _fetch_option_chains(self):
        """Fetch option chain data for trading."""
        try:
            logger.info("Fetching option chains...")
            self.option_chain.fetch_option_chain("NIFTY")
            self.option_chain.fetch_option_chain("BANKNIFTY")
            logger.info("Option chains fetched successfully")
        except Exception as e:
            logger.error(f"Error fetching option chains: {e}")

    def _on_trade(self, trade: Dict):
        """Callback when a trade is executed."""
        try:
            # Log to journal
            self.journal.log_order(
                order_id=trade.get('order_id', ''),
                symbol=trade.get('symbol', ''),
                transaction_type=trade.get('transaction_type', ''),
                order_type=trade.get('order_type', ''),
                quantity=trade.get('quantity', 0),
                status='FILLED',
                filled_price=trade.get('price', 0),
                filled_quantity=trade.get('quantity', 0),
                strategy_name=trade.get('strategy', ''),
                tag=trade.get('tag', '')
            )
            logger.info(f"Trade logged: {trade.get('transaction_type')} {trade.get('quantity')} {trade.get('symbol')}")
        except Exception as e:
            logger.error(f"Error logging trade: {e}")

    def start(self):
        """Start the trading engine."""
        if self.is_running:
            logger.warning("Engine already running")
            return

        logger.info("Starting trading engine...")
        self.is_running = True

        # Schedule market hours tasks
        self._schedule_tasks()

        # Start main loop
        self._run_loop()

    def stop(self):
        """Stop the trading engine."""
        logger.info("Stopping trading engine...")
        self.is_running = False

        # Close all positions
        if self.trader:
            self.trader.close_all_positions()

        # Disconnect
        if self.market_feed:
            self.market_feed.disconnect()

        if self.connector:
            self.connector.disconnect()

        # Update daily performance
        if self.journal:
            self.journal.update_daily_performance()

        logger.info("Trading engine stopped")

    def _handle_shutdown(self, signum, frame):
        """Handle shutdown signals."""
        logger.info(f"Received signal {signum}, shutting down...")
        self.stop()
        sys.exit(0)

    def _schedule_tasks(self):
        """Schedule recurring tasks."""
        # Pre-market preparation
        schedule.every().day.at("09:00").do(self._pre_market_prep)

        # Market open
        schedule.every().day.at("09:15").do(self._on_market_open)

        # Regular price updates
        schedule.every(5).seconds.do(self._update_prices)

        # Check signals
        schedule.every(10).seconds.do(self._check_signals)

        # Check exits
        schedule.every(5).seconds.do(self._check_exits)

        # End of day
        schedule.every().day.at("15:20").do(self._end_of_day)

    def _run_loop(self):
        """Main event loop."""
        logger.info("Entering main loop...")

        while self.is_running:
            try:
                # Run scheduled tasks
                schedule.run_pending()

                # Small sleep to prevent CPU spinning
                time.sleep(0.1)

            except Exception as e:
                logger.error(f"Error in main loop: {e}")
                time.sleep(1)

    def _pre_market_prep(self):
        """Pre-market preparation tasks."""
        if not self._is_trading_day():
            logger.info("Not a trading day, skipping")
            return

        logger.info("Running pre-market preparation...")

        # Fetch option chain
        try:
            self.option_chain.fetch_option_chain("NIFTY")
            self.option_chain.fetch_option_chain("BANKNIFTY")
            self.option_chain.print_chain_summary("NIFTY")
        except Exception as e:
            logger.error(f"Error fetching option chain: {e}")

    def _on_market_open(self):
        """Tasks to run at market open."""
        if not self._is_trading_day():
            return

        logger.info("Market opened!")

        # Fetch option chains
        self._fetch_option_chains()

        # Reset strategy states
        for strategy in self.strategies.values():
            strategy.reset_daily_state()

        # Subscribe to market data
        self._subscribe_market_data()

    def _subscribe_market_data(self):
        """Subscribe to required market data."""
        if not self.market_feed:
            return

        # Subscribe to NIFTY and BANKNIFTY
        tokens = [
            {"exchange": "NSE", "token": "99926000"},  # NIFTY
            {"exchange": "NSE", "token": "99926009"},  # BANKNIFTY
        ]

        self.subscribed_tokens = tokens

        if self.market_feed.is_connected:
            self.market_feed.subscribe(tokens)
            logger.info("Subscribed to market data")

    def _update_prices(self):
        """Update current prices."""
        if not self._is_market_hours():
            return

        # Get prices from connector
        try:
            nifty_price = self.connector.get_ltp("NSE", "NIFTY 50", "99926000")
            banknifty_price = self.connector.get_ltp("NSE", "NIFTY BANK", "99926009")

            if nifty_price:
                self.current_prices['NIFTY'] = nifty_price
                self.trader.update_market_price('NIFTY', nifty_price)

            if banknifty_price:
                self.current_prices['BANKNIFTY'] = banknifty_price
                self.trader.update_market_price('BANKNIFTY', banknifty_price)

        except Exception as e:
            logger.warning(f"Error updating prices: {e}")

    def _check_signals(self):
        """Check strategies for signals."""
        if not self._is_market_hours():
            return

        can_trade, reason = self.trader.can_trade()
        if not can_trade:
            logger.debug(f"Trading disabled: {reason}")
            return

        # Get market data
        for underlying in ['NIFTY', 'BANKNIFTY']:
            price = self.current_prices.get(underlying)
            if not price:
                continue

            # Get historical data for strategies (last 5 days rolling window)
            try:
                symbol_name = "NIFTY 50" if underlying == "NIFTY" else "NIFTY BANK"
                from_date = datetime.now().replace(hour=9, minute=15, second=0, microsecond=0)
                # Go back up to 5 days to handle holidays / pre-market
                from_date = from_date - timedelta(days=5)
                market_data = self.historical.get_historical_data(
                    symbol=symbol_name,
                    token="99926000" if underlying == "NIFTY" else "99926009",
                    exchange="NSE",
                    interval="FIVE_MINUTE",
                    from_date=from_date,
                    to_date=datetime.now()
                )
                if market_data is not None and market_data.empty:
                    logger.warning(f"No historical data for {underlying} — strategies may not signal")
            except Exception as e:
                logger.error(f"Historical data fetch failed for {underlying}: {e}")
                market_data = None

            # Check each active strategy
            for name, strategy in self.strategies.items():
                if not strategy.is_active:
                    continue

                try:
                    signal = strategy.generate_signal(
                        market_data=market_data,
                        current_price=price,
                        symbol=underlying
                    )

                    if signal:
                        self._execute_signal(signal, underlying)

                except Exception as e:
                    logger.error(f"Error checking {name} strategy: {e}")

    def _execute_signal(self, signal, underlying: str):
        """Execute a trading signal."""
        logger.info(f"Executing signal: {signal.signal_type.value} {underlying}")

        # Get option to trade
        option_chain = self.option_chain.option_chain.get(underlying, {})

        if not option_chain:
            # Fallback: Create simulated option for paper trading
            logger.warning(f"No option chain for {underlying}, using simulated option")
            option_data = self._create_simulated_option(signal, underlying)
            if not option_data:
                return
        else:
            # Select appropriate option from chain
            option_data = self._select_option(
                spot_price=signal.entry_price,
                option_chain=option_chain,
                option_type=signal.option_type
            )
            if not option_data:
                logger.warning("Could not find suitable option")
                return

        # Calculate position size
        lot_size = TradingConfig.DEFAULT_LOT_SIZE_NIFTY if underlying == "NIFTY" else TradingConfig.DEFAULT_LOT_SIZE_BANKNIFTY

        quantity = self.trader.risk_manager.calculate_position_size(
            entry_price=option_data['premium'],
            stop_loss=option_data['premium'] * 0.7,  # 30% SL on premium
            lot_size=lot_size
        )

        if quantity == 0:
            quantity = lot_size  # Minimum 1 lot

        # Seed market price so paper trader can fill this MARKET order
        if option_data['symbol'] not in self.trader.market_prices:
            self.trader.update_market_price(option_data['symbol'], option_data['premium'])

        # Place order
        order = self.trader.place_order(
            symbol=option_data['symbol'],
            token=option_data['token'],
            exchange="NFO",
            transaction_type="BUY",  # Always buy options
            quantity=quantity,
            order_type="MARKET",
            strategy_name=signal.strategy_name,
            tag=signal.reason[:50]
        )

        if order:
            # Log trade entry
            self.journal.log_trade_entry(
                trade_id=order.order_id,
                symbol=option_data['symbol'],
                transaction_type="BUY",
                quantity=quantity,
                entry_price=order.average_price,
                strategy_name=signal.strategy_name,
                entry_reason=signal.reason,
                spot_price_at_entry=signal.entry_price
            )

    def _create_simulated_option(self, signal, underlying: str) -> Optional[Dict]:
        """Create a simulated option for paper trading when real chain unavailable."""
        from datetime import datetime

        spot_price = signal.entry_price
        option_type = signal.option_type  # CE or PE

        # Round to nearest 50 for NIFTY, 100 for BANKNIFTY
        if underlying == "NIFTY":
            strike = round(spot_price / 50) * 50
            lot_size = TradingConfig.DEFAULT_LOT_SIZE_NIFTY
        else:
            strike = round(spot_price / 100) * 100
            lot_size = TradingConfig.DEFAULT_LOT_SIZE_BANKNIFTY

        # Generate symbol (e.g., NIFTY17APR2523800CE)
        expiry_str = datetime.now().strftime("%d%b%y").upper()
        symbol = f"{underlying}{expiry_str}{int(strike)}{option_type}"

        # Estimate premium (roughly 1-2% of spot for ATM)
        premium = spot_price * 0.015  # 1.5% of spot as estimated premium

        logger.info(f"Created simulated option: {symbol} @ {premium:.2f}")

        return {
            'symbol': symbol,
            'token': 'SIMULATED',
            'strike': strike,
            'option_type': option_type,
            'premium': premium,
        }

    def _select_option(self, spot_price: float, option_chain: Dict, option_type: str) -> Optional[Dict]:
        """Select appropriate option contract."""
        strikes = sorted(option_chain.keys())

        if not strikes:
            return None

        # Find ATM strike
        atm_strike = min(strikes, key=lambda x: abs(x - spot_price))

        # Get option data
        option = option_chain.get(atm_strike, {}).get(option_type)

        if option:
            # Fetch LTP if not already available
            premium = option.ltp
            if premium == 0 and option.token:
                try:
                    ltp = self.connector.get_ltp("NFO", option.symbol, option.token)
                    premium = ltp if ltp else spot_price * 0.015  # Fallback: ~1.5% of spot
                except:
                    premium = spot_price * 0.015

            return {
                'symbol': option.symbol,
                'token': option.token,
                'strike': atm_strike,
                'option_type': option_type,
                'premium': premium,
            }

        return None

    def _check_exits(self):
        """Check for exit conditions on open positions."""
        if not self._is_market_hours():
            return

        positions = self.trader.get_positions()

        for position in positions:
            symbol = position['symbol']
            current_price = self.trader.market_prices.get(symbol)

            if not current_price:
                continue

            # Check strategy exit conditions
            strategy_name = position.get('strategy_name', '')
            strategy = self.strategies.get(strategy_name)

            if strategy:
                exit_signal = strategy.should_exit(position, current_price)

                if exit_signal:
                    self._execute_exit(position, exit_signal)

    def _execute_exit(self, position: Dict, signal):
        """Execute an exit signal."""
        logger.info(f"Executing exit: {position['symbol']} - {signal.reason}")

        pnl = self.trader.close_position(position['symbol'])

        if pnl is not None:
            # Log trade exit
            self.journal.log_trade_exit(
                trade_id=position.get('trade_id', ''),
                exit_price=signal.entry_price,
                exit_reason=signal.reason
            )

            # Update strategy performance
            strategy = self.strategies.get(position.get('strategy_name', ''))
            if strategy:
                strategy.update_performance(pnl)

    def _end_of_day(self):
        """End of day tasks."""
        if not self._is_trading_day():
            return

        logger.info("Running end of day tasks...")

        # Close all positions
        self.trader.close_all_positions()

        # Update daily performance
        self.journal.update_daily_performance()

        # Generate report
        report = self.analyzer.generate_report(
            self.journal.get_today_trades(),
            TradingConfig.INITIAL_CAPITAL
        )

        logger.info(f"Daily Report: {report.get('summary', {})}")

    def _is_trading_day(self) -> bool:
        """Check if today is a trading day."""
        today = datetime.now()
        # Skip weekends
        if today.weekday() >= 5:
            return False
        # TODO: Add holiday check
        return True

    def _is_market_hours(self) -> bool:
        """Check if currently within market hours."""
        now = datetime.now().time()
        market_open = dt_time(9, 15)
        market_close = dt_time(15, 30)
        return market_open <= now <= market_close

    def get_status(self) -> Dict:
        """Get current engine status."""
        return {
            'is_running': self.is_running,
            'paper_trading': self.paper_trading,
            'connected': self.connector.is_connected if self.connector else False,
            'current_prices': self.current_prices,
            'positions': self.trader.get_positions() if self.trader else [],
            'pnl': self.trader.get_pnl() if self.trader else {},
            'strategies': {name: s.get_performance() for name, s in self.strategies.items()},
        }


def main():
    """Main entry point."""
    logger.info("=" * 60)
    logger.info("AI Trading System Starting")
    logger.info("=" * 60)

    # Create engine
    engine = TradingEngine(paper_trading=TradingConfig.PAPER_TRADING_MODE)

    # Initialize
    if not engine.initialize():
        logger.error("Failed to initialize trading engine")
        sys.exit(1)

    # Start trading
    try:
        engine.start()
    except KeyboardInterrupt:
        logger.info("Interrupted by user")
    finally:
        engine.stop()


if __name__ == "__main__":
    main()
