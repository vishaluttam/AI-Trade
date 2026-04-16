"""
Option Chain Processor
Fetches and processes option chain data with Greeks calculation.
"""

import math
from datetime import datetime, date
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass
from scipy.stats import norm
import numpy as np
from loguru import logger


@dataclass
class OptionData:
    """Represents a single option contract."""
    symbol: str
    token: str
    strike: float
    expiry: date
    option_type: str  # CE or PE
    ltp: float
    bid: float
    ask: float
    oi: int
    volume: int
    iv: float = 0.0
    delta: float = 0.0
    gamma: float = 0.0
    theta: float = 0.0
    vega: float = 0.0


class BlackScholes:
    """Black-Scholes model for options pricing and Greeks."""

    @staticmethod
    def d1(S: float, K: float, T: float, r: float, sigma: float) -> float:
        """Calculate d1 parameter."""
        if T <= 0 or sigma <= 0:
            return 0
        return (math.log(S / K) + (r + 0.5 * sigma ** 2) * T) / (sigma * math.sqrt(T))

    @staticmethod
    def d2(S: float, K: float, T: float, r: float, sigma: float) -> float:
        """Calculate d2 parameter."""
        if T <= 0 or sigma <= 0:
            return 0
        return BlackScholes.d1(S, K, T, r, sigma) - sigma * math.sqrt(T)

    @staticmethod
    def call_price(S: float, K: float, T: float, r: float, sigma: float) -> float:
        """Calculate theoretical call option price."""
        if T <= 0:
            return max(S - K, 0)
        d1 = BlackScholes.d1(S, K, T, r, sigma)
        d2 = BlackScholes.d2(S, K, T, r, sigma)
        return S * norm.cdf(d1) - K * math.exp(-r * T) * norm.cdf(d2)

    @staticmethod
    def put_price(S: float, K: float, T: float, r: float, sigma: float) -> float:
        """Calculate theoretical put option price."""
        if T <= 0:
            return max(K - S, 0)
        d1 = BlackScholes.d1(S, K, T, r, sigma)
        d2 = BlackScholes.d2(S, K, T, r, sigma)
        return K * math.exp(-r * T) * norm.cdf(-d2) - S * norm.cdf(-d1)

    @staticmethod
    def implied_volatility(
        market_price: float,
        S: float,
        K: float,
        T: float,
        r: float,
        option_type: str,
        max_iterations: int = 100,
        tolerance: float = 1e-5
    ) -> float:
        """
        Calculate implied volatility using Newton-Raphson method.

        Args:
            market_price: Actual market price of option
            S: Spot price
            K: Strike price
            T: Time to expiry in years
            r: Risk-free rate
            option_type: 'CE' for call, 'PE' for put
        """
        if T <= 0 or market_price <= 0:
            return 0.0

        # Initial guess
        sigma = 0.3

        for _ in range(max_iterations):
            if option_type == "CE":
                price = BlackScholes.call_price(S, K, T, r, sigma)
            else:
                price = BlackScholes.put_price(S, K, T, r, sigma)

            vega = BlackScholes.vega(S, K, T, r, sigma)

            if vega < 1e-10:
                break

            diff = market_price - price

            if abs(diff) < tolerance:
                break

            sigma += diff / vega

            # Bounds check
            sigma = max(0.01, min(5.0, sigma))

        return sigma

    @staticmethod
    def delta(S: float, K: float, T: float, r: float, sigma: float, option_type: str) -> float:
        """Calculate delta."""
        if T <= 0:
            if option_type == "CE":
                return 1.0 if S > K else 0.0
            else:
                return -1.0 if S < K else 0.0

        d1 = BlackScholes.d1(S, K, T, r, sigma)

        if option_type == "CE":
            return norm.cdf(d1)
        else:
            return norm.cdf(d1) - 1

    @staticmethod
    def gamma(S: float, K: float, T: float, r: float, sigma: float) -> float:
        """Calculate gamma (same for calls and puts)."""
        if T <= 0 or sigma <= 0:
            return 0.0

        d1 = BlackScholes.d1(S, K, T, r, sigma)
        return norm.pdf(d1) / (S * sigma * math.sqrt(T))

    @staticmethod
    def theta(S: float, K: float, T: float, r: float, sigma: float, option_type: str) -> float:
        """Calculate theta (daily decay)."""
        if T <= 0:
            return 0.0

        d1 = BlackScholes.d1(S, K, T, r, sigma)
        d2 = BlackScholes.d2(S, K, T, r, sigma)

        first_term = -(S * norm.pdf(d1) * sigma) / (2 * math.sqrt(T))

        if option_type == "CE":
            second_term = -r * K * math.exp(-r * T) * norm.cdf(d2)
        else:
            second_term = r * K * math.exp(-r * T) * norm.cdf(-d2)

        return (first_term + second_term) / 365  # Daily theta

    @staticmethod
    def vega(S: float, K: float, T: float, r: float, sigma: float) -> float:
        """Calculate vega (same for calls and puts)."""
        if T <= 0:
            return 0.0

        d1 = BlackScholes.d1(S, K, T, r, sigma)
        return S * math.sqrt(T) * norm.pdf(d1) / 100  # Per 1% change in IV


class OptionChainProcessor:
    """
    Processes and analyzes option chain data.
    """

    def __init__(self, connector, risk_free_rate: float = 0.065):
        """
        Initialize with connector and risk-free rate.

        Args:
            connector: AngelOneConnector instance
            risk_free_rate: Annual risk-free rate (default 6.5% for India)
        """
        self.connector = connector
        self.risk_free_rate = risk_free_rate
        self.option_chain: Dict[str, Dict[float, Dict[str, OptionData]]] = {}
        self.spot_price: float = 0.0

    def fetch_option_chain(
        self,
        underlying: str = "NIFTY",
        expiry_date: str = None
    ) -> Dict[float, Dict[str, OptionData]]:
        """
        Fetch and process option chain for an underlying.

        Args:
            underlying: NIFTY or BANKNIFTY
            expiry_date: Expiry date (format: DDMMMYYYY, e.g., 10APR2026)

        Returns:
            Dict mapping strike -> {"CE": OptionData, "PE": OptionData}
        """
        try:
            # Get spot price first
            self.spot_price = self._get_spot_price(underlying)

            if self.spot_price == 0:
                logger.error("Could not fetch spot price")
                return {}

            # Fetch option chain from API, passing spot price so ATM strikes are prioritised
            raw_chain = self.connector.get_option_chain(underlying, expiry_date, spot_price=self.spot_price)

            if not raw_chain:
                logger.warning("Empty option chain received")
                return {}

            # Process the chain
            chain = self._process_raw_chain(raw_chain, underlying, expiry_date)
            self.option_chain[underlying] = chain

            return chain

        except Exception as e:
            logger.error(f"Error fetching option chain: {e}")
            return {}

    def _get_spot_price(self, underlying: str) -> float:
        """Get spot price for underlying index."""
        token_map = {
            "NIFTY": "99926000",
            "BANKNIFTY": "99926009"
        }

        token = token_map.get(underlying)
        if not token:
            logger.error(f"Unknown underlying: {underlying}")
            return 0.0

        ltp = self.connector.get_ltp("NSE", underlying, token)
        return ltp or 0.0

    def _process_raw_chain(
        self,
        raw_chain: Dict,
        underlying: str,
        expiry_date: str
    ) -> Dict[float, Dict[str, OptionData]]:
        """Process raw API response into structured option chain."""
        chain = {}

        # Parse expiry date
        if expiry_date:
            try:
                expiry = datetime.strptime(expiry_date, "%d%b%Y").date()
            except:
                expiry = date.today()
        else:
            expiry = date.today()

        T = self._calculate_time_to_expiry(expiry)
        if T <= 0:
            T = 1/365  # Minimum 1 day

        # Process each option
        options_list = raw_chain.get("options", [])
        if not options_list:
            logger.warning(f"No options in raw chain for {underlying}")
            return chain

        for option in options_list:
            try:
                strike = float(option.get("strikePrice", 0))
                opt_type = option.get("optionType", "").upper()

                if strike <= 0 or opt_type not in ["CE", "PE"]:
                    continue

                if strike not in chain:
                    chain[strike] = {}

                # Create OptionData
                ltp = float(option.get("ltp", 0) or 0)
                bid = float(option.get("bidPrice", 0) or 0)
                ask = float(option.get("askPrice", 0) or 0)
                oi = int(option.get("openInterest", 0) or 0)
                volume = int(option.get("volume", 0) or 0)

                # Calculate IV and Greeks (only if we have price data)
                iv = 0.0
                if ltp > 0 and self.spot_price > 0:
                    try:
                        iv = BlackScholes.implied_volatility(
                            ltp, self.spot_price, strike, T, self.risk_free_rate, opt_type
                        )
                    except:
                        iv = 0.2  # Default 20% IV

                opt_data = OptionData(
                    symbol=option.get("tradingSymbol", ""),
                    token=str(option.get("symbolToken", "")),
                    strike=strike,
                    expiry=expiry,
                    option_type=opt_type,
                    ltp=ltp,
                    bid=bid,
                    ask=ask,
                    oi=oi,
                    volume=volume,
                    iv=iv,
                    delta=BlackScholes.delta(self.spot_price, strike, T, self.risk_free_rate, iv or 0.2, opt_type),
                    gamma=BlackScholes.gamma(self.spot_price, strike, T, self.risk_free_rate, iv or 0.2),
                    theta=BlackScholes.theta(self.spot_price, strike, T, self.risk_free_rate, iv or 0.2, opt_type),
                    vega=BlackScholes.vega(self.spot_price, strike, T, self.risk_free_rate, iv or 0.2),
                )

                chain[strike][opt_type] = opt_data
            except Exception as e:
                logger.debug(f"Error processing option: {e}")
                continue

        logger.info(f"Processed {len(chain)} strikes for {underlying}")
        return chain

    def _calculate_time_to_expiry(self, expiry: date) -> float:
        """Calculate time to expiry in years."""
        today = date.today()
        days = (expiry - today).days

        # Add intraday component if same day
        if days == 0:
            now = datetime.now()
            market_close = datetime.combine(today, datetime.strptime("15:30", "%H:%M").time())
            remaining_seconds = (market_close - now).total_seconds()
            return max(0, remaining_seconds / (365 * 24 * 3600))

        return max(0, days / 365)

    def get_atm_strike(self, underlying: str = "NIFTY") -> float:
        """Get At-The-Money strike price."""
        if underlying not in self.option_chain:
            return 0.0

        strikes = sorted(self.option_chain[underlying].keys())
        if not strikes:
            return 0.0

        # Find nearest strike to spot
        return min(strikes, key=lambda x: abs(x - self.spot_price))

    def get_strikes_by_moneyness(
        self,
        underlying: str = "NIFTY",
        num_strikes: int = 5
    ) -> Dict[str, List[float]]:
        """
        Get strikes categorized by moneyness.

        Returns:
            Dict with keys: 'ITM_CE', 'ATM', 'OTM_CE', 'ITM_PE', 'OTM_PE'
        """
        if underlying not in self.option_chain:
            return {}

        atm = self.get_atm_strike(underlying)
        strikes = sorted(self.option_chain[underlying].keys())

        atm_idx = strikes.index(atm) if atm in strikes else len(strikes) // 2

        return {
            "ITM_CE": strikes[max(0, atm_idx - num_strikes):atm_idx],  # Lower strikes for calls
            "ATM": [atm],
            "OTM_CE": strikes[atm_idx + 1:atm_idx + 1 + num_strikes],  # Higher strikes for calls
            "ITM_PE": strikes[atm_idx + 1:atm_idx + 1 + num_strikes],  # Higher strikes for puts
            "OTM_PE": strikes[max(0, atm_idx - num_strikes):atm_idx],  # Lower strikes for puts
        }

    def get_max_pain(self, underlying: str = "NIFTY") -> float:
        """
        Calculate max pain strike price.
        Max pain is the strike where option writers lose the least.
        """
        if underlying not in self.option_chain:
            return 0.0

        chain = self.option_chain[underlying]
        strikes = sorted(chain.keys())

        min_pain = float('inf')
        max_pain_strike = strikes[len(strikes) // 2]

        for settlement_price in strikes:
            total_pain = 0

            for strike, options in chain.items():
                # Call pain (ITM calls)
                if "CE" in options and settlement_price > strike:
                    call_pain = (settlement_price - strike) * options["CE"].oi
                    total_pain += call_pain

                # Put pain (ITM puts)
                if "PE" in options and settlement_price < strike:
                    put_pain = (strike - settlement_price) * options["PE"].oi
                    total_pain += put_pain

            if total_pain < min_pain:
                min_pain = total_pain
                max_pain_strike = settlement_price

        return max_pain_strike

    def get_pcr(self, underlying: str = "NIFTY", use_oi: bool = True) -> float:
        """
        Calculate Put-Call Ratio.

        Args:
            use_oi: True for OI-based PCR, False for volume-based
        """
        if underlying not in self.option_chain:
            return 0.0

        chain = self.option_chain[underlying]
        total_put = 0
        total_call = 0

        for strike, options in chain.items():
            if "CE" in options:
                total_call += options["CE"].oi if use_oi else options["CE"].volume
            if "PE" in options:
                total_put += options["PE"].oi if use_oi else options["PE"].volume

        if total_call == 0:
            return 0.0

        return total_put / total_call

    def get_option_by_delta(
        self,
        underlying: str,
        option_type: str,
        target_delta: float
    ) -> Optional[OptionData]:
        """
        Find option closest to target delta.

        Useful for delta-based strike selection.
        """
        if underlying not in self.option_chain:
            return None

        chain = self.option_chain[underlying]
        best_option = None
        min_diff = float('inf')

        for strike, options in chain.items():
            if option_type in options:
                opt = options[option_type]
                diff = abs(abs(opt.delta) - abs(target_delta))
                if diff < min_diff:
                    min_diff = diff
                    best_option = opt

        return best_option

    def get_straddle_price(self, underlying: str, strike: float = None) -> Tuple[float, float]:
        """
        Get straddle price (ATM call + ATM put).

        Returns:
            (straddle_price, combined_iv)
        """
        if underlying not in self.option_chain:
            return 0.0, 0.0

        if strike is None:
            strike = self.get_atm_strike(underlying)

        chain = self.option_chain[underlying]

        if strike not in chain:
            return 0.0, 0.0

        options = chain[strike]
        call_price = options.get("CE", OptionData("", "", 0, date.today(), "CE", 0, 0, 0, 0, 0)).ltp
        put_price = options.get("PE", OptionData("", "", 0, date.today(), "PE", 0, 0, 0, 0, 0)).ltp

        call_iv = options.get("CE", OptionData("", "", 0, date.today(), "CE", 0, 0, 0, 0, 0)).iv
        put_iv = options.get("PE", OptionData("", "", 0, date.today(), "PE", 0, 0, 0, 0, 0)).iv

        straddle_price = call_price + put_price
        avg_iv = (call_iv + put_iv) / 2 if call_iv and put_iv else 0

        return straddle_price, avg_iv

    def get_expected_move(self, underlying: str = "NIFTY", days: int = 1) -> float:
        """
        Calculate expected move based on ATM straddle.

        This is often used to estimate the market's expected range.
        """
        straddle_price, _ = self.get_straddle_price(underlying)

        if straddle_price == 0 or self.spot_price == 0:
            return 0.0

        # Adjust for time if not 1 day
        # Using sqrt of time rule
        return straddle_price * math.sqrt(days)

    def print_chain_summary(self, underlying: str = "NIFTY"):
        """Print a summary of the option chain."""
        if underlying not in self.option_chain:
            print("No option chain data available")
            return

        atm = self.get_atm_strike(underlying)
        pcr = self.get_pcr(underlying)
        max_pain = self.get_max_pain(underlying)
        straddle, iv = self.get_straddle_price(underlying)
        expected_move = self.get_expected_move(underlying)

        print(f"\n{'='*60}")
        print(f"{underlying} Option Chain Summary")
        print(f"{'='*60}")
        print(f"Spot Price:     {self.spot_price:,.2f}")
        print(f"ATM Strike:     {atm:,.0f}")
        print(f"PCR (OI):       {pcr:.2f}")
        print(f"Max Pain:       {max_pain:,.0f}")
        print(f"ATM Straddle:   {straddle:.2f}")
        print(f"ATM IV:         {iv*100:.1f}%")
        print(f"Expected Move:  ±{expected_move:.2f} ({expected_move/self.spot_price*100:.2f}%)")
        print(f"{'='*60}\n")
