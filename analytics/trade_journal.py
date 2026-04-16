"""
Trade Journal
Logs and retrieves trade data from SQLite database.
"""

import sqlite3
from datetime import datetime, date
from pathlib import Path
from typing import Dict, List, Optional
import json
from contextlib import contextmanager
from loguru import logger

from config import DatabaseConfig


class TradeJournal:
    """
    SQLite-based trade journal for logging and analyzing trades.
    """

    def __init__(self, db_path: Path = None):
        self.db_path = db_path or DatabaseConfig.DB_PATH
        self._init_database()

    def _init_database(self):
        """Initialize database with schema."""
        schema_path = Path(__file__).parent.parent / "database" / "schema.sql"

        with self._get_connection() as conn:
            if schema_path.exists():
                with open(schema_path, 'r') as f:
                    conn.executescript(f.read())
            logger.info(f"Database initialized at {self.db_path}")

    @contextmanager
    def _get_connection(self):
        """Get database connection with context manager."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception as e:
            conn.rollback()
            raise e
        finally:
            conn.close()

    # =========================================================================
    # TRADE LOGGING
    # =========================================================================

    def log_trade_entry(
        self,
        trade_id: str,
        symbol: str,
        transaction_type: str,
        quantity: int,
        entry_price: float,
        strategy_name: str = "",
        token: str = "",
        exchange: str = "NFO",
        entry_reason: str = "",
        market_trend: str = "",
        vix_at_entry: float = None,
        spot_price_at_entry: float = None
    ) -> bool:
        """Log a new trade entry."""
        try:
            with self._get_connection() as conn:
                conn.execute("""
                    INSERT INTO trades (
                        trade_id, timestamp, symbol, token, exchange,
                        transaction_type, quantity, entry_price,
                        strategy_name, entry_reason, entry_time,
                        market_trend, vix_at_entry, spot_price_at_entry,
                        status
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'OPEN')
                """, (
                    trade_id, datetime.now(), symbol, token, exchange,
                    transaction_type, quantity, entry_price,
                    strategy_name, entry_reason, datetime.now(),
                    market_trend, vix_at_entry, spot_price_at_entry
                ))
            logger.debug(f"Logged trade entry: {trade_id}")
            return True
        except Exception as e:
            logger.error(f"Error logging trade entry: {e}")
            return False

    def log_trade_exit(
        self,
        trade_id: str,
        exit_price: float,
        exit_reason: str = "",
        brokerage: float = 0
    ) -> bool:
        """Log trade exit and calculate P&L."""
        try:
            with self._get_connection() as conn:
                # Get entry details
                cursor = conn.execute(
                    "SELECT * FROM trades WHERE trade_id = ?", (trade_id,)
                )
                trade = cursor.fetchone()

                if not trade:
                    logger.warning(f"Trade not found: {trade_id}")
                    return False

                # Calculate P&L
                entry_price = trade['entry_price']
                quantity = trade['quantity']
                transaction_type = trade['transaction_type']

                if transaction_type == 'BUY':
                    pnl = (exit_price - entry_price) * quantity
                else:
                    pnl = (entry_price - exit_price) * quantity

                pnl_percent = (pnl / (entry_price * quantity)) * 100
                net_pnl = pnl - brokerage

                # Calculate holding time
                entry_time = datetime.fromisoformat(trade['entry_time'])
                holding_time = (datetime.now() - entry_time).total_seconds() / 60

                # Update trade
                conn.execute("""
                    UPDATE trades SET
                        exit_price = ?,
                        pnl = ?,
                        pnl_percent = ?,
                        brokerage = ?,
                        net_pnl = ?,
                        exit_time = ?,
                        holding_time_minutes = ?,
                        exit_reason = ?,
                        status = 'CLOSED',
                        updated_at = ?
                    WHERE trade_id = ?
                """, (
                    exit_price, pnl, pnl_percent, brokerage, net_pnl,
                    datetime.now(), holding_time, exit_reason,
                    datetime.now(), trade_id
                ))

            logger.debug(f"Logged trade exit: {trade_id}, P&L: {pnl:.2f}")
            return True
        except Exception as e:
            logger.error(f"Error logging trade exit: {e}")
            return False

    def log_order(
        self,
        order_id: str,
        symbol: str,
        transaction_type: str,
        order_type: str,
        quantity: int,
        status: str,
        token: str = "",
        exchange: str = "NFO",
        product_type: str = "INTRADAY",
        price: float = None,
        trigger_price: float = None,
        filled_price: float = None,
        filled_quantity: int = 0,
        rejection_reason: str = "",
        strategy_name: str = "",
        tag: str = ""
    ) -> bool:
        """Log an order."""
        try:
            with self._get_connection() as conn:
                conn.execute("""
                    INSERT OR REPLACE INTO order_log (
                        order_id, timestamp, symbol, token, exchange,
                        transaction_type, order_type, product_type, quantity,
                        price, trigger_price, filled_price, filled_quantity,
                        status, rejection_reason, strategy_name, tag
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    order_id, datetime.now(), symbol, token, exchange,
                    transaction_type, order_type, product_type, quantity,
                    price, trigger_price, filled_price, filled_quantity,
                    status, rejection_reason, strategy_name, tag
                ))
            return True
        except Exception as e:
            logger.error(f"Error logging order: {e}")
            return False

    # =========================================================================
    # TRADE RETRIEVAL
    # =========================================================================

    def get_trade(self, trade_id: str) -> Optional[Dict]:
        """Get a single trade by ID."""
        with self._get_connection() as conn:
            cursor = conn.execute(
                "SELECT * FROM trades WHERE trade_id = ?", (trade_id,)
            )
            row = cursor.fetchone()
            return dict(row) if row else None

    def get_trades(
        self,
        start_date: date = None,
        end_date: date = None,
        strategy: str = None,
        symbol: str = None,
        status: str = None,
        limit: int = 100
    ) -> List[Dict]:
        """Get trades with optional filters."""
        query = "SELECT * FROM trades WHERE 1=1"
        params = []

        if start_date:
            query += " AND DATE(timestamp) >= ?"
            params.append(start_date.isoformat())

        if end_date:
            query += " AND DATE(timestamp) <= ?"
            params.append(end_date.isoformat())

        if strategy:
            query += " AND strategy_name = ?"
            params.append(strategy)

        if symbol:
            query += " AND symbol LIKE ?"
            params.append(f"%{symbol}%")

        if status:
            query += " AND status = ?"
            params.append(status)

        query += " ORDER BY timestamp DESC LIMIT ?"
        params.append(limit)

        with self._get_connection() as conn:
            cursor = conn.execute(query, params)
            return [dict(row) for row in cursor.fetchall()]

    def get_open_trades(self) -> List[Dict]:
        """Get all open trades."""
        return self.get_trades(status='OPEN', limit=1000)

    def get_today_trades(self) -> List[Dict]:
        """Get today's trades."""
        today = date.today()
        return self.get_trades(start_date=today, end_date=today, limit=1000)

    # =========================================================================
    # DAILY PERFORMANCE
    # =========================================================================

    def update_daily_performance(self, target_date: date = None):
        """Calculate and store daily performance metrics."""
        target_date = target_date or date.today()

        trades = self.get_trades(
            start_date=target_date,
            end_date=target_date,
            status='CLOSED',
            limit=10000
        )

        if not trades:
            return

        # Calculate metrics
        total_trades = len(trades)
        winning_trades = len([t for t in trades if t['net_pnl'] > 0])
        losing_trades = len([t for t in trades if t['net_pnl'] < 0])
        win_rate = (winning_trades / total_trades * 100) if total_trades > 0 else 0

        gross_pnl = sum(t['pnl'] for t in trades)
        brokerage = sum(t['brokerage'] for t in trades)
        net_pnl = sum(t['net_pnl'] for t in trades)

        wins = [t['net_pnl'] for t in trades if t['net_pnl'] > 0]
        losses = [t['net_pnl'] for t in trades if t['net_pnl'] < 0]

        avg_win = sum(wins) / len(wins) if wins else 0
        avg_loss = sum(losses) / len(losses) if losses else 0
        largest_win = max(wins) if wins else 0
        largest_loss = min(losses) if losses else 0

        profit_factor = abs(sum(wins) / sum(losses)) if losses and sum(losses) != 0 else 0

        # Strategy breakdown
        strategy_breakdown = {}
        for trade in trades:
            strat = trade['strategy_name'] or 'Unknown'
            if strat not in strategy_breakdown:
                strategy_breakdown[strat] = {'trades': 0, 'pnl': 0}
            strategy_breakdown[strat]['trades'] += 1
            strategy_breakdown[strat]['pnl'] += trade['net_pnl']

        with self._get_connection() as conn:
            conn.execute("""
                INSERT OR REPLACE INTO daily_performance (
                    date, total_trades, winning_trades, losing_trades, win_rate,
                    gross_pnl, brokerage, net_pnl, avg_win, avg_loss,
                    largest_win, largest_loss, profit_factor, strategy_breakdown
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                target_date.isoformat(), total_trades, winning_trades, losing_trades,
                win_rate, gross_pnl, brokerage, net_pnl, avg_win, avg_loss,
                largest_win, largest_loss, profit_factor,
                json.dumps(strategy_breakdown)
            ))

        logger.info(f"Updated daily performance for {target_date}: {total_trades} trades, P&L: {net_pnl:.2f}")

    def get_daily_performance(self, target_date: date = None) -> Optional[Dict]:
        """Get daily performance for a specific date."""
        target_date = target_date or date.today()

        with self._get_connection() as conn:
            cursor = conn.execute(
                "SELECT * FROM daily_performance WHERE date = ?",
                (target_date.isoformat(),)
            )
            row = cursor.fetchone()

            if row:
                result = dict(row)
                if result.get('strategy_breakdown'):
                    result['strategy_breakdown'] = json.loads(result['strategy_breakdown'])
                return result

        return None

    def get_performance_history(self, days: int = 30) -> List[Dict]:
        """Get performance history for last N days."""
        with self._get_connection() as conn:
            cursor = conn.execute("""
                SELECT * FROM daily_performance
                ORDER BY date DESC
                LIMIT ?
            """, (days,))

            results = []
            for row in cursor.fetchall():
                r = dict(row)
                if r.get('strategy_breakdown'):
                    r['strategy_breakdown'] = json.loads(r['strategy_breakdown'])
                results.append(r)

            return results

    # =========================================================================
    # MARKET SNAPSHOTS
    # =========================================================================

    def log_market_snapshot(
        self,
        nifty_spot: float = None,
        banknifty_spot: float = None,
        vix: float = None,
        nifty_pcr: float = None,
        banknifty_pcr: float = None,
        nifty_max_pain: float = None,
        banknifty_max_pain: float = None,
        nifty_atm_iv: float = None,
        banknifty_atm_iv: float = None
    ):
        """Log market snapshot."""
        try:
            with self._get_connection() as conn:
                conn.execute("""
                    INSERT INTO market_snapshots (
                        timestamp, nifty_spot, banknifty_spot, vix,
                        nifty_pcr, banknifty_pcr, nifty_max_pain, banknifty_max_pain,
                        nifty_atm_iv, banknifty_atm_iv
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    datetime.now(), nifty_spot, banknifty_spot, vix,
                    nifty_pcr, banknifty_pcr, nifty_max_pain, banknifty_max_pain,
                    nifty_atm_iv, banknifty_atm_iv
                ))
        except Exception as e:
            logger.error(f"Error logging market snapshot: {e}")

    # =========================================================================
    # STATISTICS
    # =========================================================================

    def get_statistics(self, days: int = 30) -> Dict:
        """Get overall trading statistics."""
        with self._get_connection() as conn:
            cursor = conn.execute("""
                SELECT
                    COUNT(*) as total_trades,
                    SUM(CASE WHEN net_pnl > 0 THEN 1 ELSE 0 END) as winning_trades,
                    SUM(CASE WHEN net_pnl < 0 THEN 1 ELSE 0 END) as losing_trades,
                    SUM(net_pnl) as total_pnl,
                    AVG(net_pnl) as avg_pnl,
                    MAX(net_pnl) as best_trade,
                    MIN(net_pnl) as worst_trade,
                    AVG(holding_time_minutes) as avg_holding_time
                FROM trades
                WHERE status = 'CLOSED'
                AND DATE(timestamp) >= DATE('now', ?)
            """, (f'-{days} days',))

            row = cursor.fetchone()

            if not row or row['total_trades'] == 0:
                return {}

            return {
                'total_trades': row['total_trades'],
                'winning_trades': row['winning_trades'],
                'losing_trades': row['losing_trades'],
                'win_rate': (row['winning_trades'] / row['total_trades'] * 100) if row['total_trades'] > 0 else 0,
                'total_pnl': row['total_pnl'],
                'avg_pnl': row['avg_pnl'],
                'best_trade': row['best_trade'],
                'worst_trade': row['worst_trade'],
                'avg_holding_time': row['avg_holding_time'],
            }

    def get_strategy_statistics(self, days: int = 30) -> Dict[str, Dict]:
        """Get statistics by strategy."""
        with self._get_connection() as conn:
            cursor = conn.execute("""
                SELECT
                    strategy_name,
                    COUNT(*) as total_trades,
                    SUM(CASE WHEN net_pnl > 0 THEN 1 ELSE 0 END) as winning_trades,
                    SUM(net_pnl) as total_pnl,
                    AVG(net_pnl) as avg_pnl
                FROM trades
                WHERE status = 'CLOSED'
                AND DATE(timestamp) >= DATE('now', ?)
                GROUP BY strategy_name
            """, (f'-{days} days',))

            results = {}
            for row in cursor.fetchall():
                strategy = row['strategy_name'] or 'Unknown'
                results[strategy] = {
                    'total_trades': row['total_trades'],
                    'winning_trades': row['winning_trades'],
                    'win_rate': (row['winning_trades'] / row['total_trades'] * 100) if row['total_trades'] > 0 else 0,
                    'total_pnl': row['total_pnl'],
                    'avg_pnl': row['avg_pnl'],
                }

            return results
