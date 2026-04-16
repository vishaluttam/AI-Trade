"""
Performance Analyzer
Calculates advanced trading metrics and generates reports.
"""

import pandas as pd
import numpy as np
from datetime import datetime, date, timedelta
from typing import Dict, List, Optional
from loguru import logger


class PerformanceAnalyzer:
    """
    Analyzes trading performance with advanced metrics.
    """

    def __init__(self, trade_journal=None):
        self.journal = trade_journal

    def analyze_trades(self, trades: List[Dict]) -> Dict:
        """
        Comprehensive analysis of trade list.

        Args:
            trades: List of trade dictionaries

        Returns:
            Dictionary with performance metrics
        """
        if not trades:
            return {}

        df = pd.DataFrame(trades)

        # Filter closed trades
        df = df[df['status'] == 'CLOSED'].copy()

        if df.empty:
            return {}

        # Basic metrics
        total_trades = len(df)
        winning_trades = len(df[df['net_pnl'] > 0])
        losing_trades = len(df[df['net_pnl'] < 0])
        breakeven_trades = len(df[df['net_pnl'] == 0])

        win_rate = (winning_trades / total_trades) * 100 if total_trades > 0 else 0

        # P&L metrics
        total_pnl = df['net_pnl'].sum()
        avg_pnl = df['net_pnl'].mean()
        std_pnl = df['net_pnl'].std()

        gross_profit = df[df['net_pnl'] > 0]['net_pnl'].sum()
        gross_loss = abs(df[df['net_pnl'] < 0]['net_pnl'].sum())

        avg_win = df[df['net_pnl'] > 0]['net_pnl'].mean() if winning_trades > 0 else 0
        avg_loss = df[df['net_pnl'] < 0]['net_pnl'].mean() if losing_trades > 0 else 0

        largest_win = df['net_pnl'].max()
        largest_loss = df['net_pnl'].min()

        # Risk metrics
        profit_factor = gross_profit / gross_loss if gross_loss > 0 else float('inf')

        # Expectancy = (Win% * Avg Win) - (Loss% * Avg Loss)
        expectancy = (win_rate/100 * avg_win) + ((1 - win_rate/100) * avg_loss)

        # Risk-reward ratio
        risk_reward = abs(avg_win / avg_loss) if avg_loss != 0 else float('inf')

        # Consecutive wins/losses
        df_sorted = df.sort_values('timestamp' if 'timestamp' in df.columns else 'entry_time')
        consecutive_wins, consecutive_losses = self._calculate_consecutive(df_sorted['net_pnl'].tolist())

        # Holding time analysis
        avg_holding_time = df['holding_time_minutes'].mean() if 'holding_time_minutes' in df.columns else 0
        avg_win_holding = df[df['net_pnl'] > 0]['holding_time_minutes'].mean() if winning_trades > 0 else 0
        avg_loss_holding = df[df['net_pnl'] < 0]['holding_time_minutes'].mean() if losing_trades > 0 else 0

        return {
            'total_trades': total_trades,
            'winning_trades': winning_trades,
            'losing_trades': losing_trades,
            'breakeven_trades': breakeven_trades,
            'win_rate': round(win_rate, 2),

            'total_pnl': round(total_pnl, 2),
            'avg_pnl': round(avg_pnl, 2),
            'std_pnl': round(std_pnl, 2),

            'gross_profit': round(gross_profit, 2),
            'gross_loss': round(gross_loss, 2),

            'avg_win': round(avg_win, 2),
            'avg_loss': round(avg_loss, 2),
            'largest_win': round(largest_win, 2),
            'largest_loss': round(largest_loss, 2),

            'profit_factor': round(profit_factor, 2),
            'expectancy': round(expectancy, 2),
            'risk_reward': round(risk_reward, 2),

            'max_consecutive_wins': consecutive_wins,
            'max_consecutive_losses': consecutive_losses,

            'avg_holding_time_mins': round(avg_holding_time, 1),
            'avg_win_holding_mins': round(avg_win_holding, 1),
            'avg_loss_holding_mins': round(avg_loss_holding, 1),
        }

    def _calculate_consecutive(self, pnl_list: List[float]) -> tuple:
        """Calculate max consecutive wins and losses."""
        max_wins = 0
        max_losses = 0
        current_wins = 0
        current_losses = 0

        for pnl in pnl_list:
            if pnl > 0:
                current_wins += 1
                current_losses = 0
                max_wins = max(max_wins, current_wins)
            elif pnl < 0:
                current_losses += 1
                current_wins = 0
                max_losses = max(max_losses, current_losses)
            else:
                current_wins = 0
                current_losses = 0

        return max_wins, max_losses

    def calculate_sharpe_ratio(
        self,
        returns: List[float],
        risk_free_rate: float = 0.065,
        periods_per_year: int = 252
    ) -> float:
        """
        Calculate Sharpe Ratio.

        Args:
            returns: List of period returns
            risk_free_rate: Annual risk-free rate
            periods_per_year: Number of trading periods per year
        """
        if not returns or len(returns) < 2:
            return 0.0

        returns_array = np.array(returns)
        excess_returns = returns_array - (risk_free_rate / periods_per_year)

        if np.std(excess_returns) == 0:
            return 0.0

        sharpe = np.mean(excess_returns) / np.std(excess_returns)
        return sharpe * np.sqrt(periods_per_year)

    def calculate_sortino_ratio(
        self,
        returns: List[float],
        risk_free_rate: float = 0.065,
        periods_per_year: int = 252
    ) -> float:
        """
        Calculate Sortino Ratio (only considers downside volatility).
        """
        if not returns or len(returns) < 2:
            return 0.0

        returns_array = np.array(returns)
        excess_returns = returns_array - (risk_free_rate / periods_per_year)

        # Only negative returns for downside deviation
        negative_returns = excess_returns[excess_returns < 0]

        if len(negative_returns) == 0 or np.std(negative_returns) == 0:
            return float('inf') if np.mean(excess_returns) > 0 else 0.0

        downside_std = np.std(negative_returns)
        sortino = np.mean(excess_returns) / downside_std

        return sortino * np.sqrt(periods_per_year)

    def calculate_max_drawdown(self, equity_curve: List[float]) -> Dict:
        """
        Calculate maximum drawdown and related metrics.

        Returns:
            Dictionary with max_drawdown, max_drawdown_pct, drawdown_duration
        """
        if not equity_curve or len(equity_curve) < 2:
            return {'max_drawdown': 0, 'max_drawdown_pct': 0, 'drawdown_duration': 0}

        equity = np.array(equity_curve)
        peak = np.maximum.accumulate(equity)
        drawdown = (peak - equity)
        drawdown_pct = drawdown / peak * 100

        max_dd = np.max(drawdown)
        max_dd_pct = np.max(drawdown_pct)

        # Find drawdown duration
        in_drawdown = drawdown > 0
        drawdown_periods = []
        current_period = 0

        for in_dd in in_drawdown:
            if in_dd:
                current_period += 1
            else:
                if current_period > 0:
                    drawdown_periods.append(current_period)
                current_period = 0

        if current_period > 0:
            drawdown_periods.append(current_period)

        max_duration = max(drawdown_periods) if drawdown_periods else 0

        return {
            'max_drawdown': round(max_dd, 2),
            'max_drawdown_pct': round(max_dd_pct, 2),
            'drawdown_duration': max_duration
        }

    def calculate_calmar_ratio(
        self,
        annual_return: float,
        max_drawdown_pct: float
    ) -> float:
        """Calculate Calmar Ratio (annual return / max drawdown)."""
        if max_drawdown_pct == 0:
            return float('inf') if annual_return > 0 else 0.0
        return annual_return / max_drawdown_pct

    def analyze_by_time(self, trades: List[Dict]) -> Dict:
        """Analyze performance by time of day, day of week."""
        if not trades:
            return {}

        df = pd.DataFrame(trades)
        df = df[df['status'] == 'CLOSED'].copy()

        if df.empty:
            return {}

        # Parse timestamps
        df['entry_dt'] = pd.to_datetime(df['entry_time'])
        df['hour'] = df['entry_dt'].dt.hour
        df['day_of_week'] = df['entry_dt'].dt.day_name()

        # By hour
        hourly = df.groupby('hour').agg({
            'net_pnl': ['count', 'sum', 'mean']
        }).round(2)
        hourly.columns = ['trades', 'total_pnl', 'avg_pnl']
        hourly_dict = hourly.to_dict('index')

        # By day of week
        daily = df.groupby('day_of_week').agg({
            'net_pnl': ['count', 'sum', 'mean']
        }).round(2)
        daily.columns = ['trades', 'total_pnl', 'avg_pnl']
        daily_dict = daily.to_dict('index')

        return {
            'by_hour': hourly_dict,
            'by_day_of_week': daily_dict,
            'best_hour': max(hourly_dict.items(), key=lambda x: x[1]['avg_pnl'])[0] if hourly_dict else None,
            'worst_hour': min(hourly_dict.items(), key=lambda x: x[1]['avg_pnl'])[0] if hourly_dict else None,
            'best_day': max(daily_dict.items(), key=lambda x: x[1]['avg_pnl'])[0] if daily_dict else None,
            'worst_day': min(daily_dict.items(), key=lambda x: x[1]['avg_pnl'])[0] if daily_dict else None,
        }

    def analyze_by_strategy(self, trades: List[Dict]) -> Dict[str, Dict]:
        """Analyze performance by strategy."""
        if not trades:
            return {}

        df = pd.DataFrame(trades)
        df = df[df['status'] == 'CLOSED'].copy()

        if df.empty:
            return {}

        results = {}

        for strategy in df['strategy_name'].unique():
            strategy_trades = df[df['strategy_name'] == strategy].to_dict('records')
            results[strategy or 'Unknown'] = self.analyze_trades(strategy_trades)

        return results

    def generate_equity_curve(
        self,
        trades: List[Dict],
        initial_capital: float = 100000
    ) -> List[Dict]:
        """
        Generate equity curve from trades.

        Returns:
            List of {timestamp, equity, drawdown} dictionaries
        """
        if not trades:
            return []

        df = pd.DataFrame(trades)
        df = df[df['status'] == 'CLOSED'].copy()

        if df.empty:
            return []

        df = df.sort_values('exit_time' if 'exit_time' in df.columns else 'timestamp')
        df['cumulative_pnl'] = df['net_pnl'].cumsum()
        df['equity'] = initial_capital + df['cumulative_pnl']

        # Calculate drawdown
        df['peak'] = df['equity'].cummax()
        df['drawdown'] = df['peak'] - df['equity']
        df['drawdown_pct'] = (df['drawdown'] / df['peak']) * 100

        curve = []
        for _, row in df.iterrows():
            curve.append({
                'timestamp': row.get('exit_time', row.get('timestamp')),
                'equity': round(row['equity'], 2),
                'drawdown': round(row['drawdown'], 2),
                'drawdown_pct': round(row['drawdown_pct'], 2),
            })

        return curve

    def generate_report(
        self,
        trades: List[Dict],
        initial_capital: float = 100000
    ) -> Dict:
        """
        Generate comprehensive performance report.
        """
        basic_metrics = self.analyze_trades(trades)

        if not basic_metrics:
            return {'error': 'No closed trades to analyze'}

        equity_curve = self.generate_equity_curve(trades, initial_capital)
        equity_values = [e['equity'] for e in equity_curve]

        # Calculate daily returns for ratio calculations
        if len(equity_values) > 1:
            returns = [(equity_values[i] - equity_values[i-1]) / equity_values[i-1]
                      for i in range(1, len(equity_values))]
        else:
            returns = []

        drawdown_metrics = self.calculate_max_drawdown(equity_values)

        # Calculate annualized return
        if equity_curve:
            total_return = (equity_values[-1] - initial_capital) / initial_capital
            # Assume ~252 trading days per year
            trading_days = len(equity_curve)
            if trading_days > 0:
                annualized_return = ((1 + total_return) ** (252 / trading_days) - 1) * 100
            else:
                annualized_return = 0
        else:
            annualized_return = 0
            total_return = 0

        return {
            'summary': basic_metrics,
            'returns': {
                'total_return_pct': round(total_return * 100, 2),
                'annualized_return_pct': round(annualized_return, 2),
                'initial_capital': initial_capital,
                'final_capital': equity_values[-1] if equity_values else initial_capital,
            },
            'risk_metrics': {
                'sharpe_ratio': round(self.calculate_sharpe_ratio(returns), 2),
                'sortino_ratio': round(self.calculate_sortino_ratio(returns), 2),
                'calmar_ratio': round(self.calculate_calmar_ratio(annualized_return, drawdown_metrics['max_drawdown_pct']), 2),
                **drawdown_metrics,
            },
            'time_analysis': self.analyze_by_time(trades),
            'strategy_analysis': self.analyze_by_strategy(trades),
            'equity_curve': equity_curve[-100:] if len(equity_curve) > 100 else equity_curve,  # Last 100 points
        }
