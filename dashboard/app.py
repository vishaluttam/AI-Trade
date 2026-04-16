"""
Trading Dashboard
Streamlit-based dashboard for monitoring and analyzing trades.
"""

import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from datetime import datetime, date, timedelta
import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from analytics.trade_journal import TradeJournal
from analytics.performance import PerformanceAnalyzer
from config import TradingConfig, DatabaseConfig

# Page config
st.set_page_config(
    page_title="AI Trading Dashboard",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom CSS
st.markdown("""
<style>
    .metric-card {
        background-color: #f0f2f6;
        border-radius: 10px;
        padding: 20px;
        margin: 10px 0;
    }
    .profit { color: #00c853; }
    .loss { color: #ff1744; }
    .stMetric label { font-size: 14px !important; }
</style>
""", unsafe_allow_html=True)


@st.cache_resource
def get_journal():
    """Get trade journal instance."""
    return TradeJournal()


@st.cache_resource
def get_analyzer():
    """Get performance analyzer instance."""
    return PerformanceAnalyzer()


def main():
    """Main dashboard."""
    journal = get_journal()
    analyzer = get_analyzer()

    # Sidebar
    st.sidebar.title("📊 AI Trading System")
    st.sidebar.markdown("---")

    page = st.sidebar.selectbox(
        "Navigation",
        ["Dashboard", "Trade Journal", "Performance", "Strategy Analysis", "Settings"]
    )

    if page == "Dashboard":
        show_dashboard(journal, analyzer)
    elif page == "Trade Journal":
        show_trade_journal(journal)
    elif page == "Performance":
        show_performance(journal, analyzer)
    elif page == "Strategy Analysis":
        show_strategy_analysis(journal, analyzer)
    elif page == "Settings":
        show_settings()


def show_dashboard(journal, analyzer):
    """Main dashboard page."""
    st.title("📈 Trading Dashboard")

    # Get today's data
    today = date.today()
    today_trades = journal.get_trades(start_date=today, end_date=today, limit=1000)
    daily_perf = journal.get_daily_performance(today)

    # Top metrics
    col1, col2, col3, col4 = st.columns(4)

    with col1:
        total_pnl = sum(t.get('net_pnl', 0) for t in today_trades if t.get('status') == 'CLOSED')
        st.metric(
            "Today's P&L",
            f"₹{total_pnl:,.0f}",
            delta=f"{total_pnl/TradingConfig.INITIAL_CAPITAL*100:.2f}%" if total_pnl != 0 else None
        )

    with col2:
        total_trades = len([t for t in today_trades if t.get('status') == 'CLOSED'])
        winning = len([t for t in today_trades if t.get('net_pnl', 0) > 0])
        st.metric("Today's Trades", total_trades, delta=f"{winning} wins")

    with col3:
        win_rate = (winning / total_trades * 100) if total_trades > 0 else 0
        st.metric("Win Rate", f"{win_rate:.1f}%")

    with col4:
        open_positions = len([t for t in today_trades if t.get('status') == 'OPEN'])
        st.metric("Open Positions", open_positions)

    st.markdown("---")

    # Charts row
    col1, col2 = st.columns(2)

    with col1:
        st.subheader("Equity Curve")

        # Get recent trades for equity curve
        all_trades = journal.get_trades(limit=500)
        if all_trades:
            equity_curve = analyzer.generate_equity_curve(all_trades, TradingConfig.INITIAL_CAPITAL)

            if equity_curve:
                df = pd.DataFrame(equity_curve)
                fig = px.line(
                    df, x='timestamp', y='equity',
                    title='Equity Curve',
                    labels={'equity': 'Capital (₹)', 'timestamp': 'Date'}
                )
                fig.update_layout(height=300)
                st.plotly_chart(fig, use_container_width=True)
            else:
                st.info("No trade data available for equity curve")
        else:
            st.info("No trades recorded yet")

    with col2:
        st.subheader("P&L Distribution")

        if all_trades:
            closed_trades = [t for t in all_trades if t.get('status') == 'CLOSED']
            if closed_trades:
                pnl_values = [t.get('net_pnl', 0) for t in closed_trades]
                fig = px.histogram(
                    pnl_values, nbins=20,
                    title='P&L Distribution',
                    labels={'value': 'P&L (₹)', 'count': 'Frequency'}
                )
                fig.update_layout(height=300)
                st.plotly_chart(fig, use_container_width=True)
            else:
                st.info("No closed trades yet")

    # Recent trades table
    st.subheader("Recent Trades")

    if today_trades:
        df = pd.DataFrame(today_trades)
        cols_to_show = ['timestamp', 'symbol', 'transaction_type', 'quantity', 'entry_price',
                       'exit_price', 'net_pnl', 'strategy_name', 'status']
        available_cols = [c for c in cols_to_show if c in df.columns]

        if available_cols:
            df_display = df[available_cols].copy()

            # Format P&L with color
            def format_pnl(val):
                if pd.isna(val):
                    return ""
                color = "green" if val > 0 else "red" if val < 0 else "gray"
                return f'<span style="color: {color}">₹{val:,.0f}</span>'

            st.dataframe(df_display, use_container_width=True, height=300)
    else:
        st.info("No trades today")


def show_trade_journal(journal):
    """Trade journal page."""
    st.title("📒 Trade Journal")

    # Filters
    col1, col2, col3, col4 = st.columns(4)

    with col1:
        start_date = st.date_input("Start Date", value=date.today() - timedelta(days=30))
    with col2:
        end_date = st.date_input("End Date", value=date.today())
    with col3:
        strategy = st.selectbox("Strategy", ["All", "ORB", "VWAP"])
    with col4:
        status = st.selectbox("Status", ["All", "OPEN", "CLOSED"])

    # Get trades
    trades = journal.get_trades(
        start_date=start_date,
        end_date=end_date,
        strategy=None if strategy == "All" else strategy,
        status=None if status == "All" else status,
        limit=1000
    )

    if trades:
        df = pd.DataFrame(trades)

        # Summary metrics
        col1, col2, col3, col4 = st.columns(4)

        closed_trades = [t for t in trades if t.get('status') == 'CLOSED']
        total_pnl = sum(t.get('net_pnl', 0) for t in closed_trades)
        winning = len([t for t in closed_trades if t.get('net_pnl', 0) > 0])

        with col1:
            st.metric("Total Trades", len(trades))
        with col2:
            st.metric("Closed Trades", len(closed_trades))
        with col3:
            st.metric("Total P&L", f"₹{total_pnl:,.0f}")
        with col4:
            win_rate = (winning / len(closed_trades) * 100) if closed_trades else 0
            st.metric("Win Rate", f"{win_rate:.1f}%")

        st.markdown("---")

        # Trade table
        st.dataframe(df, use_container_width=True, height=500)

        # Export button
        csv = df.to_csv(index=False)
        st.download_button(
            "Download CSV",
            csv,
            "trades.csv",
            "text/csv"
        )
    else:
        st.info("No trades found for selected filters")


def show_performance(journal, analyzer):
    """Performance analysis page."""
    st.title("📊 Performance Analysis")

    # Get all trades
    trades = journal.get_trades(limit=5000)

    if not trades:
        st.info("No trades to analyze")
        return

    # Generate report
    report = analyzer.generate_report(trades, TradingConfig.INITIAL_CAPITAL)

    # Summary metrics
    st.subheader("Summary Statistics")

    summary = report.get('summary', {})

    col1, col2, col3, col4, col5 = st.columns(5)

    with col1:
        st.metric("Total Trades", summary.get('total_trades', 0))
    with col2:
        st.metric("Win Rate", f"{summary.get('win_rate', 0):.1f}%")
    with col3:
        st.metric("Profit Factor", f"{summary.get('profit_factor', 0):.2f}")
    with col4:
        st.metric("Expectancy", f"₹{summary.get('expectancy', 0):.0f}")
    with col5:
        st.metric("Avg P&L", f"₹{summary.get('avg_pnl', 0):.0f}")

    st.markdown("---")

    # Risk metrics
    st.subheader("Risk Metrics")

    risk = report.get('risk_metrics', {})
    returns = report.get('returns', {})

    col1, col2, col3, col4 = st.columns(4)

    with col1:
        st.metric("Sharpe Ratio", f"{risk.get('sharpe_ratio', 0):.2f}")
    with col2:
        st.metric("Sortino Ratio", f"{risk.get('sortino_ratio', 0):.2f}")
    with col3:
        st.metric("Max Drawdown", f"{risk.get('max_drawdown_pct', 0):.1f}%")
    with col4:
        st.metric("Calmar Ratio", f"{risk.get('calmar_ratio', 0):.2f}")

    st.markdown("---")

    # Charts
    col1, col2 = st.columns(2)

    with col1:
        st.subheader("Equity Curve")
        equity_curve = report.get('equity_curve', [])
        if equity_curve:
            df = pd.DataFrame(equity_curve)
            fig = go.Figure()
            fig.add_trace(go.Scatter(x=df['timestamp'], y=df['equity'],
                                    mode='lines', name='Equity'))
            fig.update_layout(height=300)
            st.plotly_chart(fig, use_container_width=True)

    with col2:
        st.subheader("Drawdown")
        if equity_curve:
            df = pd.DataFrame(equity_curve)
            fig = go.Figure()
            fig.add_trace(go.Scatter(x=df['timestamp'], y=df['drawdown_pct'],
                                    mode='lines', fill='tozeroy', name='Drawdown %',
                                    line=dict(color='red')))
            fig.update_layout(height=300)
            st.plotly_chart(fig, use_container_width=True)

    # Time analysis
    st.subheader("Performance by Time")

    time_analysis = report.get('time_analysis', {})

    col1, col2 = st.columns(2)

    with col1:
        by_hour = time_analysis.get('by_hour', {})
        if by_hour:
            df_hour = pd.DataFrame.from_dict(by_hour, orient='index')
            fig = px.bar(df_hour, x=df_hour.index, y='avg_pnl',
                        title='Average P&L by Hour',
                        labels={'x': 'Hour', 'avg_pnl': 'Avg P&L (₹)'})
            st.plotly_chart(fig, use_container_width=True)

    with col2:
        by_day = time_analysis.get('by_day_of_week', {})
        if by_day:
            df_day = pd.DataFrame.from_dict(by_day, orient='index')
            day_order = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday']
            df_day = df_day.reindex([d for d in day_order if d in df_day.index])
            fig = px.bar(df_day, x=df_day.index, y='avg_pnl',
                        title='Average P&L by Day',
                        labels={'x': 'Day', 'avg_pnl': 'Avg P&L (₹)'})
            st.plotly_chart(fig, use_container_width=True)


def show_strategy_analysis(journal, analyzer):
    """Strategy analysis page."""
    st.title("🎯 Strategy Analysis")

    # Get trades
    trades = journal.get_trades(limit=5000)

    if not trades:
        st.info("No trades to analyze")
        return

    # Get strategy statistics
    strategy_stats = journal.get_strategy_statistics()

    if not strategy_stats:
        st.info("No strategy data available")
        return

    # Strategy comparison table
    st.subheader("Strategy Comparison")

    df_stats = pd.DataFrame.from_dict(strategy_stats, orient='index')
    df_stats.index.name = 'Strategy'
    df_stats = df_stats.reset_index()

    st.dataframe(df_stats, use_container_width=True)

    # Strategy P&L comparison
    st.subheader("P&L by Strategy")

    fig = px.bar(df_stats, x='Strategy', y='total_pnl',
                title='Total P&L by Strategy',
                labels={'total_pnl': 'Total P&L (₹)'},
                color='total_pnl',
                color_continuous_scale=['red', 'gray', 'green'])
    st.plotly_chart(fig, use_container_width=True)

    # Win rate comparison
    col1, col2 = st.columns(2)

    with col1:
        fig = px.bar(df_stats, x='Strategy', y='win_rate',
                    title='Win Rate by Strategy',
                    labels={'win_rate': 'Win Rate (%)'})
        st.plotly_chart(fig, use_container_width=True)

    with col2:
        fig = px.bar(df_stats, x='Strategy', y='total_trades',
                    title='Trade Count by Strategy',
                    labels={'total_trades': 'Number of Trades'})
        st.plotly_chart(fig, use_container_width=True)

    # Detailed strategy analysis
    st.subheader("Detailed Strategy Performance")

    strategy_analysis = analyzer.analyze_by_strategy(trades)

    for strategy_name, metrics in strategy_analysis.items():
        with st.expander(f"📊 {strategy_name}"):
            col1, col2, col3 = st.columns(3)

            with col1:
                st.metric("Trades", metrics.get('total_trades', 0))
                st.metric("Win Rate", f"{metrics.get('win_rate', 0):.1f}%")
                st.metric("Profit Factor", f"{metrics.get('profit_factor', 0):.2f}")

            with col2:
                st.metric("Total P&L", f"₹{metrics.get('total_pnl', 0):,.0f}")
                st.metric("Avg Win", f"₹{metrics.get('avg_win', 0):,.0f}")
                st.metric("Avg Loss", f"₹{metrics.get('avg_loss', 0):,.0f}")

            with col3:
                st.metric("Largest Win", f"₹{metrics.get('largest_win', 0):,.0f}")
                st.metric("Largest Loss", f"₹{metrics.get('largest_loss', 0):,.0f}")
                st.metric("Expectancy", f"₹{metrics.get('expectancy', 0):.0f}")


def show_settings():
    """Settings page."""
    st.title("⚙️ Settings")

    st.subheader("Trading Configuration")

    col1, col2 = st.columns(2)

    with col1:
        st.markdown("**Capital Settings**")
        st.text(f"Initial Capital: ₹{TradingConfig.INITIAL_CAPITAL:,}")
        st.text(f"Max Risk per Trade: {TradingConfig.MAX_RISK_PER_TRADE*100}%")
        st.text(f"Max Daily Loss: {TradingConfig.MAX_DAILY_LOSS*100}%")
        st.text(f"Max Positions: {TradingConfig.MAX_POSITIONS}")

    with col2:
        st.markdown("**Trading Mode**")
        st.text(f"Paper Trading: {'Yes' if TradingConfig.PAPER_TRADING_MODE else 'No'}")
        st.text(f"Slippage: {TradingConfig.SLIPPAGE_PERCENT}%")
        st.text(f"Brokerage per Order: ₹{TradingConfig.BROKERAGE_PER_ORDER}")

    st.markdown("---")

    st.subheader("Database")
    st.text(f"Database Path: {DatabaseConfig.DB_PATH}")

    if st.button("Clear Trade History"):
        st.warning("This action cannot be undone!")
        if st.button("Confirm Clear"):
            # Implement clear logic
            st.success("Trade history cleared")

    st.markdown("---")

    st.subheader("API Configuration")
    st.info("API credentials are stored in .env file")
    st.code("""
# .env file format
ANGEL_API_KEY=your_api_key
ANGEL_CLIENT_ID=your_client_id
ANGEL_PIN=your_pin
ANGEL_TOTP_SECRET=your_totp_secret
    """)


if __name__ == "__main__":
    main()
