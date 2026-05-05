#!/usr/bin/env python3
"""
LIVE TRADING - Hybrid Approach v5.10.5 - NEAREST SWING FIX

Strategy v5.10.5 Changes (May 4, 2026):
- MEAN-REVERSION FIX: Now uses NEAREST swing level, not most recent
- FIXES: Missed signals when older swing level is closer to current price
- VERSION string SINGLE SOURCE OF TRUTH - Now defined at line 165
- Fixed cosmetic log strings - All log now says v5.10.2 consistently
- Added STARTUP SANITY CHECKS - Verify pairs connect, test signal, log config
 LIMIT ENTRY FIX - Changed from LIMIT to LIMIT_ENTRY for proper execution
 
 Problem identified:
 - LIMIT order type was rejected without TradeID parameter
 - Changed to LIMIT_ENTRY which properly creates entry limit orders
 - Verified working in live trading April 29, 2026

 Additional fixes:
 - Removed dead code at line 787 (unreachable return in get_fibonacci_zone)
 - Added counter-trend signal logging for debugging

Previous v5.8 Changes (April 28, 2026):
 LIMIT ORDER AT SWING LEVEL - Fix entry price to be at swing level, not current price
 
 Problem identified:
 - Market orders executed at current price (15-48 pips past swing level) causing poor entry
 - Limit orders at swing level fill 89% of the time and improve win rate from 30-45% to 72-75%
 
 Fix:
 - Use LIMIT order at swing_high/swing_low instead of MARKET at offer.ask/bid
 - Entry price now exactly at swing level (0 pips past)
 - Same signal detection logic (HYBRID approach) unchanged
 
 Strategy v5.7 Changes (April 23, 2026):
 ENTRY DISTANCE FILTER BUG FIX
 
 Bug identified (April 23, 2026):
 - Entry distance was using WRONG formula: (current_price - swing_high) for LONG
 - This gave NEGATIVE values which ALWAYS PASSED the filter (> 30)
 - Filter was completely non-functional for LONG positions
 
 Fix:
 - Use abs() to get positive distance for both LONG and SHORT
 - Entry distance now correctly measures reentry distance after breakout
 
 Previous v5.4 Changes (April 18, 2026):
 ATR-BASED STOP LOSS with trailing stop
 
 Based on backtest results (90 days, 3 pairs):
 - Fixed 20/20: 608 trades, 64.0% WR, 2,050 pips, PF 1.47
 - ATR 1.5x SL H1 + Trail: 586 trades, 73.5% WR, 2,274 pips, PF 1.46
 - ATR 1.5x SL H1 Min25 + Trail: 581 trades, 75.0% WR, 2,442 pips, PF 1.50 ✅ BEST
 
 Key changes:
 - SL = max(ATR_H1 * 1.5, 25 pips) instead of fixed 20 pips
 - Minimum SL of 25 pips prevents ultra-tight stops in low volatility
 - Trailing stop: activate at +15 pips, move SL to +5 pips (unchanged from v5.3)
 - TP remains fixed at 20 pips
 
 Strategy v5.3 Changes (April 17, 2026):
 PROPER TRAILING STOP - At +15 pips, move SL to +5 pips (don't close)
 
 Previous behavior (v5.1): Close position at +15 pips
 New behavior (v5.3): At +15 pips, activate trailing SL at +5 pips
 
 Expected outcomes:
 - Best case: +20 pips (TP)
 - Worst case (after trailing): +5 pips
 - Worst case (before trailing): varies by ATR (avg ~34 pips)
 
 Strategy v5.1 Changes (April 16, 2026):
 ENTRY DISTANCE FILTER - Prevents late entries when price is > 30 pips from swing point
 
 Strategy v5.0 Changes (April 16, 2026):
 HYBRID APPROACH - Price action + RSI confirmation + DI trend filter
 
 HYBRID APPROACH:
 - Trigger: Price breaks swing high/low
 - Confirmation: RSI > 40 (LONG) or RSI < 60 (SHORT)
 - Trend filter: DI+ > DI- (LONG) or DI- > DI+ (SHORT)
 
 Key Insight:
 - RSI extremes (30/70) are too rare and lagging
 - RSI mid-range (40-60) with price action is more reliable
 - Price action as trigger = better timing, less lag
 
 Session Filter: DISABLED - Trade all sessions with better signal quality
 
 Trading Pairs:
 - EUR/JPY, GBP/JPY, AUD/JPY
 
 Risk Management:
 - Position sizing: 10% Kelly
 - TP: 20 pips, SL: 20 pips
 - Trailing stop: At +15 pips, move SL to +5 pips
 - Max 3 positions globally
 """

import sys
import os
import time
import logging
import signal
import json
import hashlib
from datetime import datetime, timedelta
from pathlib import Path

os.chdir(Path(__file__).parent)

from forexconnect import ForexConnect, fxcorepy, Common
import pandas as pd
import numpy as np

# Import economic data modules
# Temporarily disabled - Railway build issue with forexconnect
ECONOMIC_DATA_ENABLED = False
try:
    from economic_event_alerts import EconomicEventAlert
    from rate_differential_analysis import RateDifferentialAnalysis
    ECONOMIC_DATA_ENABLED = True
except ImportError as e:
    ECONOMIC_DATA_ENABLED = False
except Exception as e:
    ECONOMIC_DATA_ENABLED = False

os.makedirs('logs', exist_ok=True)
os.makedirs('results', exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('logs/live_trading.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

PAIRS_CONFIG = {
    'EUR/JPY': {
        'pip_mult': 0.01,
        'max_spread': 3.0,
    },
    'GBP/JPY': {
        'pip_mult': 0.01,
        'max_spread': 3.0,
    },
    'AUD/JPY': {
        'pip_mult': 0.01,
        'max_spread': 3.0,
    },
    'NZD/USD': {
        'pip_mult': 0.0001,
        'max_spread': 2.5,
    },
    'USD/CHF': {
        'pip_mult': 0.0001,
        'max_spread': 2.5,
    },
}

RSI_PERIOD = 14
RSI_OVERSOLD = 30  # For range/calm mode
RSI_OVERBOUGHT = 70
SMA_PERIOD = 20
TP_PIPS = 20  # Fixed TP target
SL_PIPS = 25  # DEPRECATED - now ATR-based with MIN_SL_PIPS as floor
MIN_SL_PIPS = 25  # Minimum SL distance (ATR floor) - backtested: 75% WR, PF 1.50
VERSION = "5.10.7"  # MIN BREAKOUT FIX: Skip breakouts < ATR*0.2 or 5 pips minimum
ATR_PERIOD = 14  # ATR calculation period
ATR_SL_MULTIPLIER = 1.5  # SL = ATR * multiplier
SCALE_OUT_PIPS = 20  # Match TP
TRAIL_PIPS = 10
TRAIL_ACTIVATE_PIPS = 15  # Activate trailing when profit reaches this
TRAIL_STOP_PIPS = 5  # Move SL to this many pips when trailing activated
COMPOUND_PCT = 10  # Kelly criterion for safe growth
CHECK_INTERVAL = 10  # Reduced from 30s to 10s to catch price spikes faster

# v3.5 strategy thresholds (April 10, 2026)
# CHANGES FROM v3.4:
# 1. ADX thresholds raised for high volatility market (40/25)
# 2. Position size: 100K units (was 1K)
# 3. Max positions: 3 (prevents over-trading)
# 4. Trailing stop: Full close at +15 (demo can't do partial)
ADX_STRONG_TREND = 40  # Trend following when ADX > 40
ADX_RANGE = 25  # RSI reversal when ADX < 25
LEVEL_DISTANCE_PIPS = 25  # Max distance to level

# SESSION FILTER PARAMETERS (v4.1)
# DISABLED: Session filter removed - trade all sessions with better signal quality
SESSION_FILTER_ENABLED = False  # Disabled - using hybrid approach instead
TOKYO_SESSION_START = 0   # 00:00 UTC
TOKYO_SESSION_END = 9     # 09:00 UTC
LONDON_SESSION_START = 7  # 07:00 UTC
LONDON_SESSION_END = 16  # 16:00 UTC
NY_SESSION_START = 13     # 13:00 UTC
NY_SESSION_END = 21       # 21:00 UTC

# Pair-Session Mapping (which pairs to trade in which session)
PAIR_SESSION_MAP = {
    'EUR/JPY': ['TOKYO'],      # JPY pairs: Tokyo session only
    'GBP/JPY': ['TOKYO'],      # JPY pairs: Tokyo session only
    'AUD/JPY': ['TOKYO'],      # JPY pairs: Tokyo session only
    'USD/JPY': ['TOKYO'],      # JPY pairs: Tokyo session only
    'EUR/USD': ['LONDON', 'NEW_YORK'],  # EUR/USD: London and NY
    'GBP/USD': ['LONDON', 'NEW_YORK'],  # GBP/USD: London and NY
    'USD/CAD': ['NEW_YORK'],   # USD/CAD: NY session only
}

# ENTRY DISTANCE FILTER (v5.1/v5.3)
# Prevents late entries when price is too far from swing point
# Based on backtest analysis (April 16, 2026):
# - Entries <= 30 pips: 75-85% WR
# - Entries > 50 pips: 73% WR
# - Median entry distance: 31.2 pips
# NOTE: Reverted to 30 pips on April 23 - 40 pips filter was wrong direction
MAX_ENTRY_DISTANCE_PIPS = 15  # v5.7: Reduced from 30 to filter late entries
COUNTER_TREND_DISTANCE_PIPS = 5.0  # v5.9: Counter-trend signal within 5 pips of swing level
MEAN_REVERSION_THRESHOLD = 35.0  # v5.10: Mean-reversion at support/resistance (support/resistance zones)

# PULLBACK FILTER PARAMETERS (v3.6)
# Entry at original level, but only if pullback happened in past 20 bars
PULLBACK_MIN_DISTANCE = 5   # Price moved 5+ pips away from level
PULLBACK_RETURN_PIPS = 10  # Returned within 10 pips of level
PULLBACK_LOOKBACK = 20     # Check past 20 bars for pullback

# VOLUME ANALYSIS PARAMETERS (v4.0)
VOLUME_LOOKBACK = 20        # For average volume calculation
VOLUME_MULTIPLIER = 1.5     # Volume must be 1.5x average for confirmation
SPREAD_MULTIPLIER = 2.0     # Skip if spread > 2x average
OBV_DIVERGENCE_LOOKBACK = 10  # Bars to check for divergence

USER_ID = os.environ.get('FXCM_USER_ID', 'D103537483')
PASSWORD = os.environ.get('FXCM_PASSWORD', 'gUy7p')
URL = os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp')
CONNECTION = os.environ.get('FXCM_CONNECTION', 'Demo')

PAIRS = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY']  # Removed USD/CHF (low volatility, losing)
MAX_OPEN_POSITIONS = 3  # Global max positions limit


class RSILiveTrader:
    """
    Live RSI Multi-Timeframe Strategy
    """
    
    def __init__(self):
        self.fx = None
        self.account = None
        self.last_signal_time = {}
        self.is_running = True
        self.start_time = datetime.now()
        self.last_report_time = datetime.now()
        
        # Statistics
        self.total_checks = 0
        self.total_signals = 0
        self.total_trades = 0
        self.trade_history = []
        
        # PULLBACK TRACKING (v3.6)
        # Track when price first touches a level, requires pullback before entry
        # Structure: {pair: {'level': float, 'price_at_touch': float, 'touched_at': datetime, 'direction': 'LONG/SHORT'}}
        self.pullback_tracking = {}
        
        # TRAILING STOP TRACKING (v5.3)
        # Track trailing stop activation and SL level for each instrument
        self.trailing_activated = {}  # {instrument: True/False}
        self.trailing_sl_level = {}   # {instrument: price_level}
        
        # v5.4: ATR-based SL tracking per position
        self.position_sl_pips = {}  # {instrument: sl_pips_value}
        
        # Economic Data Integration
        self.economic_alert_system = None
        self.rate_analysis = None
        self.last_economic_check = datetime.now()
        self.economic_check_interval = 3600  # Check every hour
        
        if ECONOMIC_DATA_ENABLED:
            try:
                self.economic_alert_system = EconomicEventAlert()
                self.rate_analysis = RateDifferentialAnalysis()
                logger.info("Economic data integration: ENABLED")
            except Exception as e:
                logger.warning(f"Economic data integration failed: {e}")
        else:
            logger.info("Economic data integration: DISABLED")
        
        # Setup signal handler
        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGTERM, self._signal_handler)
        
        logger.info("="*60)
        logger.info(f"HYBRID APPROACH v{VERSION} - Counter-trend + Mean-reversion Signals")
        logger.info("="*60)
        # IMMUTABLE FINGERPRINT - CANNOT BE FAKED
        try:
            import subprocess
            git_commit = subprocess.check_output(['git', 'rev-parse', '--short', 'HEAD'], 
                                                cwd=os.path.dirname(os.path.abspath(__file__))).decode().strip()
            git_commit_full = subprocess.check_output(['git', 'rev-parse', 'HEAD'], 
                                                cwd=os.path.dirname(os.path.abspath(__file__))).decode().strip()
            git_status = subprocess.check_output(['git', 'status', '--porcelain'], 
                                                cwd=os.path.dirname(os.path.abspath(__file__))).decode().strip()
            is_dirty = "DIRTY" if git_status else "CLEAN"
        except:
            git_commit = "UNKNOWN"
            git_commit_full = "UNKNOWN"
            is_dirty = "UNKNOWN"
        
        file_hash = hashlib.md5(open(__file__, 'rb').read()).hexdigest()[:8]
        deploy_timestamp = datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')
        
        logger.info(f"DEPLOYMENT FINGERPRINT:")
        logger.info(f"  - Git Commit: {git_commit} ({is_dirty})")
        logger.info(f"  - Git Full: {git_commit_full}")
        logger.info(f"  - File MD5: {file_hash}")
        logger.info(f"  - Deploy Time: {deploy_timestamp}")
        logger.info(f"  - File: {os.path.basename(__file__)}")
        logger.info(f"User: {USER_ID}")
        logger.info(f"Connection: {CONNECTION}")
        logger.info(f"Pairs: {PAIRS}")
        logger.info(f"Strategy: Hybrid (Price + RSI + DI)")
        logger.info(f"  - ATR-based SL: {ATR_SL_MULTIPLIER}x ATR (min {MIN_SL_PIPS} pips)")
        logger.info(f"  - Fixed TP: {TP_PIPS} pips")
        logger.info(f"  - Trailing: activate +{TRAIL_ACTIVATE_PIPS}, stop +{TRAIL_STOP_PIPS}")
        logger.info(f"  - Entry distance filter: {MAX_ENTRY_DISTANCE_PIPS} pips (abs() validated)")
        logger.info(f"  - DI Validation: NaN/None checks implemented")
        logger.info(f"  - RSI NaN handling: additional safeguards added")
        logger.info(f"  - Order type: LIMIT at swing level (entry at swing_high/low)")
        logger.info(f"  - Counter-trend: WITHIN {COUNTER_TREND_DISTANCE_PIPS} pips of swing level")
        logger.info(f"Check Interval: {CHECK_INTERVAL}s")
        logger.info(f"VERSION: v{VERSION} - Counter-trend + Mean-reversion + Crash Recovery")
        logger.info(f"STARTUP_VERIFICATION: If you see this, v{VERSION} code is RUNNING (commit {git_commit})")
        logger.info("="*60)
    
    def _signal_handler(self, sig, frame):
        """Handle shutdown signals"""
        logger.info(f"Received signal {sig}, shutting down gracefully...")
        self.is_running = False
    
    def connect(self):
        """Connect to FXCM"""
        try:
            self.fx = ForexConnect()
            self.fx.login(user_id=USER_ID, password=PASSWORD, url=URL, connection=CONNECTION)
            logger.info("Connected to FXCM")
            
            # Get account
            accounts_table = self.fx.get_table(ForexConnect.ACCOUNTS)
            if accounts_table.size > 0:
                self.account = accounts_table.get_row(0)
                logger.info(f"Account: {self.account.account_id}")
                logger.info(f"Balance: ${self.account.balance:,.2f}")
                logger.info(f"Equity: ${self.account.equity:,.2f}")
            
            return True
        except Exception as e:
            logger.error(f"Failed to connect: {e}")
            import traceback
            traceback.print_exc()
            return False
    
    def disconnect(self):
        """Disconnect from FXCM"""
        if self.fx:
            try:
                self.fx.logout()
            except:
                pass
            self.fx = None
            logger.info("Disconnected from FXCM")
    
    def _get_current_session(self, hour_utc):
        """Determine which trading session is currently active (UTC time)"""
        if TOKYO_SESSION_START <= hour_utc < TOKYO_SESSION_END:
            return 'TOKYO'
        elif LONDON_SESSION_START <= hour_utc < LONDON_SESSION_END:
            return 'LONDON'
        elif NY_SESSION_START <= hour_utc < NY_SESSION_END:
            return 'NEW_YORK'
        else:
            return 'CLOSED'
    
    def get_offer(self, instrument):
        """Get current offer/price for instrument"""
        try:
            offers_table = self.fx.get_table(ForexConnect.OFFERS)
            for i in range(offers_table.size):
                offer = offers_table.get_row(i)
                if offer.instrument == instrument:
                    return offer
            return None
        except Exception as e:
            logger.error(f"Error getting offer for {instrument}: {e}")
            return None
    
    def get_historical_data(self, instrument, timeframe, days=30):
        """Get historical OHLCV data"""
        try:
            date_to = datetime.now()
            date_from = date_to - timedelta(days=days)
            
            history = self.fx.get_history(
                instrument=instrument,
                timeframe=timeframe,
                date_from=date_from,
                date_to=date_to
            )
            
            if history is None or len(history) == 0:
                return None
            
            df = pd.DataFrame(history)
            df['datetime'] = pd.to_datetime(df['Date'])
            df.set_index('datetime', inplace=True)
            df = df.sort_index()
            df = df.rename(columns={
                'BidClose': 'Close',
                'BidOpen': 'Open',
                'BidHigh': 'High',
                'BidLow': 'Low'
            })
            
            return df
        except Exception as e:
            logger.error(f"Error getting historical data for {instrument}: {e}")
            return None
    
    def calculate_rsi(self, df, period=14):
        """Calculate RSI"""
        delta = df['Close'].diff()
        gain = delta.where(delta > 0, 0).rolling(window=period).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
        df['RSI'] = 100 - (100 / (1 + gain/loss))
        return df
    
    def calculate_sma(self, df, period=20):
        """Calculate SMA"""
        df['SMA'] = df['Close'].rolling(window=period).mean()
        return df
    
    def calculate_adx(self, df, period=14):
        """Calculate ADX (Average Directional Index)"""
        high = df['High']
        low = df['Low']
        close = df['Close']
        
        plus_dm = high.diff()
        minus_dm = -low.diff()
        
        plus_dm = plus_dm.where(plus_dm > 0, 0)
        minus_dm = minus_dm.where(minus_dm > 0, 0)
        
        tr1 = high - low
        tr2 = abs(high - close.shift())
        tr3 = abs(low - close.shift())
        tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
        
        atr = tr.rolling(window=period).mean()
        
        # DEBUG: Log ATR values to check for division issues
        last_atr = atr.iloc[-2] if len(atr) > 1 else atr.iloc[-1]
        logger.debug(f"[ADX DEBUG] Last ATR value: {last_atr}")
        
        # Calculate DI with safety check for division by zero
        plus_di = 100 * (plus_dm.rolling(window=period).mean() / atr.replace(0, np.nan))
        minus_di = 100 * (minus_dm.rolling(window=period).mean() / atr.replace(0, np.nan))
        
        # Replace inf with nan
        plus_di = plus_di.replace([np.inf, -np.inf], np.nan)
        minus_di = minus_di.replace([np.inf, -np.inf], np.nan)
        
        dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di)
        adx = dx.rolling(window=period).mean()
        
        df['ADX'] = adx
        df['PLUS_DI'] = plus_di
        df['MINUS_DI'] = minus_di
        
        # DEBUG: Log last DI values
        if len(df) > 1:
            last_plus_di = plus_di.iloc[-2]
            last_minus_di = minus_di.iloc[-2]
            logger.info(f"[ADX DEBUG] Calculated +DI={last_plus_di:.2f}, -DI={last_minus_di:.2f} for last bar")
        
        return df
    
    def calculate_swing_points(self, df, lookback=3):
        """
        Calculate swing highs and lows for price action signals
        
        A swing high is a peak surrounded by lower highs
        A swing low is a trough surrounded by higher lows
        
        Returns: df with 'SwingHigh', 'SwingLow', 'IsSwingHigh', 'IsSwingLow' columns
        """
        df = df.copy()
        
        # Find local maxima and minima
        df['IsSwingHigh'] = False
        df['IsSwingLow'] = False
        df['SwingHigh'] = np.nan
        df['SwingLow'] = np.nan
        
        for i in range(lookback, len(df) - lookback):
            # Check for swing high (peak)
            is_swing_high = True
            for j in range(1, lookback + 1):
                if df['High'].iloc[i] <= df['High'].iloc[i-j] or df['High'].iloc[i] <= df['High'].iloc[i+j]:
                    is_swing_high = False
                    break
            
            if is_swing_high:
                df.iloc[i, df.columns.get_loc('IsSwingHigh')] = True
                df.iloc[i, df.columns.get_loc('SwingHigh')] = df['High'].iloc[i]
            
            # Check for swing low (trough)
            is_swing_low = True
            for j in range(1, lookback + 1):
                if df['Low'].iloc[i] >= df['Low'].iloc[i-j] or df['Low'].iloc[i] >= df['Low'].iloc[i+j]:
                    is_swing_low = False
                    break
            
            if is_swing_low:
                df.iloc[i, df.columns.get_loc('IsSwingLow')] = True
                df.iloc[i, df.columns.get_loc('SwingLow')] = df['Low'].iloc[i]
        
        return df
    
    def get_recent_swing(self, df, swing_type='high', lookback=20):
        """
        Get the most recent swing high or low
        
        Returns: (swing_price, swing_index) or (None, None)
        """
        if swing_type == 'high':
            swings = df[df['IsSwingHigh'] == True]
        else:
            swings = df[df['IsSwingLow'] == True]
        
        if len(swings) > 0:
            last_swing = swings.iloc[-1]
            return last_swing['High'] if swing_type == 'high' else last_swing['Low'], swings.index[-1]
        
        return None, None
    
    def get_nearest_swing(self, df, swing_type='high', current_price=None, lookback=20):
        """Get the NEAREST swing high/low to current price.
        Uses simple peak detection (lookback=1) to find ALL nearby levels,
        not just the strict IsSwingHigh/IsSwingLow from calculate_swing_points(lookback=3).

        This is used for mean-reversion which needs to detect broader support/resistance zones."""
        if current_price is None:
            return None, None
        
        recent = df.tail(lookback)
        nearest_val = None
        nearest_idx = None
        min_dist = float('inf')
        
        col = 'High' if swing_type == 'high' else 'Low'
        
        for i in range(1, len(recent) - 1):
            if swing_type == 'high':
                is_peak = (recent[col].iloc[i] > recent[col].iloc[i-1] and
                          recent[col].iloc[i] >= recent[col].iloc[i+1])
            else:
                is_peak = (recent[col].iloc[i] < recent[col].iloc[i-1] and
                          recent[col].iloc[i] <= recent[col].iloc[i+1])
            
            if is_peak:
                dist = abs(current_price - recent[col].iloc[i])
                if dist < min_dist:
                    min_dist = dist
                    nearest_val = recent[col].iloc[i]
                    nearest_idx = recent.index[i]
        
        return nearest_val, nearest_idx
    
    def calculate_atr(self, df, period=14):
        """Calculate ATR (Average True Range)"""
        high = df['High']
        low = df['Low']
        close = df['Close']
        
        tr1 = high - low
        tr2 = abs(high - close.shift())
        tr3 = abs(low - close.shift())
        tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
        
        df['ATR'] = tr.rolling(window=period).mean()
        
        return df
    
    def calculate_obv(self, df):
        """Calculate On-Balance Volume"""
        obv = [0]
        for i in range(1, len(df)):
            if df['Close'].iloc[i] > df['Close'].iloc[i-1]:
                obv.append(obv[-1] + df['Volume'].iloc[i])
            elif df['Close'].iloc[i] < df['Close'].iloc[i-1]:
                obv.append(obv[-1] - df['Volume'].iloc[i])
            else:
                obv.append(obv[-1])
        df['OBV'] = obv
        df['OBV_SMA'] = pd.Series(obv).rolling(window=20).mean()
        return df
    
    def detect_obv_divergence(self, df, lookback=10):
        """
        Detect OBV divergence:
        - Bullish divergence: Price making lower lows, OBV making higher lows
        - Bearish divergence: Price making higher highs, OBV making lower highs
        
        Returns: 'BULLISH', 'BEARISH', or None
        """
        if len(df) < lookback + 5:
            return None
        
        recent = df.iloc[-lookback:]
        
        price_highs = recent['High'].values
        price_lows = recent['Low'].values
        obv_values = recent['OBV'].values
        
        # Check for bearish divergence (price up, OBV down)
        price_high1 = max(price_highs[:lookback//2])
        price_high2 = max(price_highs[lookback//2:])
        
        obv_high1 = max(obv_values[:lookback//2])
        obv_high2 = max(obv_values[lookback//2:])
        
        if price_high2 > price_high1 and obv_high2 < obv_high1:
            return 'BEARISH'
        
        # Check for bullish divergence (price down, OBV up)
        price_low1 = min(price_lows[:lookback//2])
        price_low2 = min(price_lows[lookback//2:])
        
        obv_low1 = min(obv_values[:lookback//2])
        obv_low2 = min(obv_values[lookback//2:])
        
        if price_low2 < price_low1 and obv_low2 > obv_low1:
            return 'BULLISH'
        
        return None
    
    def calculate_volume_profile(self, df, lookback=100, num_bins=20):
        """Calculate volume profile - where most volume occurred at each price level."""
        if len(df) < lookback:
            return {}
        
        recent = df.iloc[-lookback:]
        
        price_min = recent['Low'].min()
        price_max = recent['High'].max()
        bin_size = (price_max - price_min) / num_bins
        
        volume_profile = {}
        
        for _, row in recent.iterrows():
            low = row['Low']
            high = row['High']
            volume = row['Volume']
            
            for i in range(num_bins):
                bin_low = price_min + i * bin_size
                bin_high = bin_low + bin_size
                
                if high >= bin_low and low <= bin_high:
                    overlap = min(high, bin_high) - max(low, bin_low)
                    if overlap > 0:
                        bin_price = bin_low + bin_size/2
                        if bin_price not in volume_profile:
                            volume_profile[bin_price] = 0
                        volume_profile[bin_price] += volume * (overlap / (high - low))
        
        return volume_profile
    
    def get_high_volume_nodes(self, volume_profile, threshold_pct=0.7):
        """Get high volume nodes - price levels with significant volume."""
        if not volume_profile:
            return []
        
        volumes = list(volume_profile.values())
        max_volume = max(volumes)
        threshold = max_volume * threshold_pct
        
        hvn = [price for price, vol in volume_profile.items() if vol >= threshold]
        return sorted(hvn)
    
    def get_d1_trend(self, instrument):
        """Get D1 trend"""
        df = self.get_historical_data(instrument, 'D1', days=60)
        if df is None or len(df) < 30:
            return 'NEUTRAL'
        
        df = self.calculate_sma(df, SMA_PERIOD)
        
        recent = df.tail(3)
        if all(recent['Close'] > recent['SMA']):
            return 'UP'
        elif all(recent['Close'] < recent['SMA']):
            return 'DOWN'
        else:
            return 'NEUTRAL'
    
    def get_h4_trend(self, instrument):
        """Get H4 trend"""
        df = self.get_historical_data(instrument, 'H4', days=30)
        if df is None or len(df) < 30:
            return 'NEUTRAL'
        
        df = self.calculate_sma(df, SMA_PERIOD)
        
        recent = df.tail(3)
        if all(recent['Close'] > recent['SMA']):
            return 'UP'
        elif all(recent['Close'] < recent['SMA']):
            return 'DOWN'
        else:
            return 'NEUTRAL'
    
    def find_swing_levels(self, df, lookback=10):
        """
        Find swing highs and lows using local extrema.
        Returns (support_levels, resistance_levels)
        """
        if df is None or len(df) < lookback * 2:
            return [], []
        
        high_col = 'BidHigh' if 'BidHigh' in df.columns else 'High'
        low_col = 'BidLow' if 'BidLow' in df.columns else 'Low'
        
        highs = df[high_col].values
        lows = df[low_col].values
        
        support = []
        resistance = []
        
        for i in range(lookback, len(df) - lookback):
            if all(highs[i] >= highs[i-j] for j in range(1, lookback+1)) and \
               all(highs[i] >= highs[i+j] for j in range(1, lookback+1)):
                resistance.append(highs[i])
            
            if all(lows[i] <= lows[i-j] for j in range(1, lookback+1)) and \
               all(lows[i] <= lows[i+j] for j in range(1, lookback+1)):
                support.append(lows[i])
        
        return support, resistance
    
    def calculate_fibonacci(self, df, lookback=50):
        """
        Calculate Fibonacci retracement levels from recent swing.
        Returns (support_levels, resistance_levels) with Fibonacci ratios.
        """
        if df is None or len(df) < lookback:
            return [], []
        
        high_col = 'BidHigh' if 'BidHigh' in df.columns else 'High'
        low_col = 'BidLow' if 'BidLow' in df.columns else 'Low'
        
        recent = df.tail(lookback)
        swing_high = recent[high_col].max()
        swing_low = recent[low_col].min()
        
        diff = swing_high - swing_low
        if diff == 0:
            return [], []
        
        fib_ratios = [0.236, 0.382, 0.5, 0.618, 0.786]
        
        fib_levels = {}
        for ratio in fib_ratios:
            level = swing_high - ratio * diff
            fib_levels[ratio] = level
        
        support = [swing_high - r * diff for r in fib_ratios]
        resistance = [swing_low + r * diff for r in fib_ratios]
        
        return support, resistance
    
    def get_fibonacci_zone(self, instrument):
        """
        Get Fibonacci retracement zones and check if price is in a zone.
        Returns (in_zone, zone_type, level, distance_pips)
        """
        h4_df = self.get_historical_data(instrument, 'H4', days=60)
        if h4_df is None or len(h4_df) < 50:
            return False, None, None, float('inf')
        
        high_col = 'BidHigh' if 'BidHigh' in h4_df.columns else 'High'
        low_col = 'BidLow' if 'BidLow' in h4_df.columns else 'Low'
        
        recent = h4_df.tail(50)
        swing_high = recent[high_col].max()
        swing_low = recent[low_col].min()
        
        offer = self.get_offer(instrument)
        if offer is None:
            return False, None, None, float('inf')
        
        current_price = float(offer.bid)
        pip_mult = PAIRS_CONFIG.get(instrument, {}).get('pip_mult', 0.0001)
        
        diff = swing_high - swing_low
        if diff == 0:
            return False, None, None, float('inf')
        
        fib_ratios = [0.236, 0.382, 0.5, 0.618, 0.786]
        zone_tolerance = 0.015
        
        for ratio in fib_ratios:
            fib_level = swing_high - ratio * diff
            
            if 'JPY' in instrument:
                zone_pips = 0.30
            else:
                zone_pips = 30
            
            distance = (current_price - fib_level) * (1/pip_mult)
            
            if abs(distance) <= zone_pips:
                if ratio <= 0.382:
                    zone_type = 'DEEP'
                elif ratio <= 0.5:
                    zone_type = 'MEDIUM'
                else:
                    zone_type = 'SHALLOW'
                
                logger.info(f"{instrument}: In Fibonacci zone {zone_type} ({ratio*100:.1f}%) at {fib_level:.5f}, distance: {distance:.1f} pips")
                return True, zone_type, fib_level, distance
        
        return False, None, None, float('inf')
    
    def calculate_pivot_points(self, d1_df):
        """
        Calculate daily pivot points from D1 data.
        Returns dict with P, R1, R2, S1, S2
        """
        if d1_df is None or len(d1_df) < 2:
            return {}
        
        last = d1_df.iloc[-1]
        high_col = 'BidHigh' if 'BidHigh' in d1_df.columns else 'High'
        low_col = 'BidLow' if 'BidLow' in d1_df.columns else 'Low'
        close_col = 'BidClose' if 'BidClose' in d1_df.columns else 'Close'
        
        pivot = (last[high_col] + last[low_col] + last[close_col]) / 3
        
        return {
            'P': pivot,
            'R1': 2 * pivot - last[low_col],
            'R2': pivot + (last[high_col] - last[low_col]),
            'S1': 2 * pivot - last[high_col],
            'S2': pivot - (last[high_col] - last[low_col]),
        }
    
    def get_price_levels(self, instrument):
        """
        Get all price levels (S/R + Fibonacci + Pivot) for an instrument.
        v3.2: Only use Fibonacci for resistance (exclude swing_high - only 17.8% WR)
        Returns dict with support_levels, resistance_levels, pivot_dict
        """
        h4_df = self.get_historical_data(instrument, 'H4', days=60)
        d1_df = self.get_historical_data(instrument, 'D1', days=30)
        
        levels = {
            'support': [],
            'resistance': [],
            'pivot': {},
        }
        
        if h4_df is not None and len(h4_df) > 20:
            h4_support, h4_resistance = self.find_swing_levels(h4_df, lookback=10)
            
            levels['support'].extend(h4_support)  # swing_low OK
            # v3.2: Exclude swing_high for resistance - only use Fibonacci
            # Analysis showed swing_high has only 17.8% WR
            
            fib_support, fib_resistance = self.calculate_fibonacci(h4_df, lookback=50)
            levels['support'].extend(fib_support)
            levels['resistance'].extend(fib_resistance)  # Only fib for SHORT
            
            logger.info(f"{instrument}: Found {len(h4_support)} swing sup (fib excl), {len(fib_support)} fib sup, {len(fib_resistance)} fib res")
        
        if d1_df is not None and len(d1_df) > 2:
            pivot = self.calculate_pivot_points(d1_df)
            levels['pivot'] = pivot
            
            if pivot:
                levels['resistance'].extend([pivot.get('R1', 0), pivot.get('R2', 0)])
                levels['support'].extend([pivot.get('S1', 0), pivot.get('S2', 0)])
        
        return levels
    
    def check_level_proximity(self, instrument, direction):
        """
        Check if current price is near support (for LONG) or resistance (for SHORT).
        Returns (is_near_level, distance_pips, level_price)
        """
        offer = self.get_offer(instrument)
        if offer is None:
            return False, float('inf'), None
        
        current_price = float(offer.bid)
        levels = self.get_price_levels(instrument)
        
        if not levels['support'] and not levels['resistance']:
            logger.warning(f"{instrument}: No S/R levels found!")
        
        pip_mult = PAIRS_CONFIG.get(instrument, {}).get('pip_mult', 0.0001)
        max_distance_pips = LEVEL_DISTANCE_PIPS  # v3.2: 20 pips
        
        if direction == 'LONG':
            for support_price in levels['support']:
                distance_pips = (current_price - support_price) * (1/pip_mult)
                if 0 <= distance_pips <= max_distance_pips:
                    return True, distance_pips, support_price
            for resistance_price in levels['resistance']:
                distance_pips = (current_price - resistance_price) * (1/pip_mult)
                if -max_distance_pips <= distance_pips < 0:
                    return True, distance_pips, resistance_price
        else:
            for resistance_price in levels['resistance']:
                distance_pips = (resistance_price - current_price) * (1/pip_mult)
                if 0 <= distance_pips <= max_distance_pips:
                    return True, distance_pips, resistance_price
            for support_price in levels['support']:
                distance_pips = (support_price - current_price) * (1/pip_mult)
                if -max_distance_pips <= distance_pips < 0:
                    return True, distance_pips, support_price
        
        logger.info(f"{instrument}: No levels within {max_distance_pips} pips")
        return False, float('inf'), None
    
    def get_adaptive_signal(self, instrument):
        """
        Get signal based on HYBRID APPROACH (v5.4)
        
        Based on backtest results (90 days):
        - Hybrid approach: 162 trades, 76.5% WR, +1720 pips
        - Current approach (RSI 30/70): 0 trades (RSI 30/70 too rare)
        
        HYBRID APPROACH:
        - Trigger: Price breaks swing high/low
        - Confirmation: RSI > 40 (LONG) or RSI < 60 (SHORT)
        - Trend filter: DI+ > DI- (LONG) or DI- > DI+ (SHORT)
        
        v5.4: Returns ATR value for dynamic SL calculation
        
        Returns: (signal, rsi_value, regime, adx_value, entry_level, level_type, atr_value)
        """
        logger.info(f"{instrument}: [HYBRID v{VERSION}] get_adaptive_signal called")
        
        pip_mult = PAIRS_CONFIG.get(instrument, {}).get('pip_mult', 0.0001)
        
        # Get H4 data for swing points and trend
        df_h4 = self.get_historical_data(instrument, 'H4', days=10)
        if df_h4 is None or len(df_h4) < 30:
            return None, None, 'UNKNOWN', 0, None, None, MIN_SL_PIPS
        
        df_h4 = self.calculate_rsi(df_h4, RSI_PERIOD)
        df_h4 = self.calculate_adx(df_h4, 14)
        df_h4 = self.calculate_swing_points(df_h4, lookback=3)
        
        # Get H1 data for RSI confirmation and ATR
        df_h1 = self.get_historical_data(instrument, 'H1', days=5)
        if df_h1 is None or len(df_h1) < 30:
            return None, None, 'UNKNOWN', 0, None, None, MIN_SL_PIPS
        
        df_h1 = self.calculate_rsi(df_h1, RSI_PERIOD)
        df_h1 = self.calculate_atr(df_h1, ATR_PERIOD)
        df_h1 = self.calculate_swing_points(df_h1, lookback=3)
        
        # Get current H1 ATR for SL calculation (v5.4)
        h1_atr = df_h1['ATR'].iloc[-1] if 'ATR' in df_h1.columns and not pd.isna(df_h1['ATR'].iloc[-1]) else 0
        
        # Calculate ATR-based SL distance
        if h1_atr > 0:
            atr_sl_pips = (h1_atr / pip_mult) * ATR_SL_MULTIPLIER
            sl_pips = max(atr_sl_pips, MIN_SL_PIPS)
            logger.info(f"{instrument}: [ATR SL] ATR_H1={h1_atr:.5f} ({h1_atr/pip_mult:.1f} pips), ATR SL={atr_sl_pips:.1f} pips, Final SL={sl_pips:.1f} pips (min={MIN_SL_PIPS})")
        else:
            sl_pips = MIN_SL_PIPS
            logger.warning(f"{instrument}: [ATR SL] ATR unavailable, using minimum SL={MIN_SL_PIPS} pips")
        
        # Get current H4 bar (previous confirmed)
        h4_previous = df_h4.iloc[-2]
        adx_value = h4_previous['ADX'] if not pd.isna(h4_previous['ADX']) else 0
        
        # Get DI values
        raw_plus_di = h4_previous.get('PLUS_DI', None)
        raw_minus_di = h4_previous.get('MINUS_DI', None)
        
        # Check if DI values are invalid
        if raw_plus_di is None or raw_minus_di is None or pd.isna(raw_plus_di) or pd.isna(raw_minus_di):
            logger.warning(f"{instrument}: [DI INVALID] DI values are NaN/None - skipping signal")
            return None, None, 'INVALID_DI', adx_value, None, None, sl_pips
        
        plus_di = h4_previous['PLUS_DI'] if 'PLUS_DI' in h4_previous and not pd.isna(h4_previous['PLUS_DI']) else 0
        minus_di = h4_previous['MINUS_DI'] if 'MINUS_DI' in h4_previous and not pd.isna(h4_previous['MINUS_DI']) else 0
        
        if plus_di == 0 and minus_di == 0:
            logger.warning(f"{instrument}: [DI INVALID] Both DI values are 0 - skipping signal")
            return None, None, 'INVALID_DI', adx_value, None, None, sl_pips
        
        logger.info(f"{instrument}: [DI] +DI={plus_di:.2f}, -DI={minus_di:.2f}")
        
        # Determine trend direction from DI
        trend_direction = 'UP' if plus_di > minus_di else 'DOWN'
        logger.info(f"{instrument}: [TREND] Direction: {trend_direction}")
        
        # Get current H1 bar for RSI
        h1_current = df_h1.iloc[-1]
        rsi_value = h1_current['RSI']
        
        if pd.isna(rsi_value):
            return None, None, 'UNKNOWN', adx_value, None, None, sl_pips
        
        # Get current price from offer
        offer = self.get_offer(instrument)
        if offer is None:
            return None, rsi_value, 'UNKNOWN', adx_value, None, None, sl_pips
        
        current_price = float(offer.bid)
        
        # Check spread
        spread = (offer.ask - offer.bid) / pip_mult
        max_spread = PAIRS_CONFIG.get(instrument, {}).get('max_spread', 3.0)
        if spread > max_spread * 2:
            logger.info(f"{instrument}: Spread too wide ({spread:.1f} pips), skipping")
            return None, rsi_value, 'WIDE_SPREAD', adx_value, None, None, sl_pips
        
        # Get recent swing points from H4 (default)
        swing_high, swing_high_idx = self.get_recent_swing(df_h4, swing_type='high')
        swing_low, swing_low_idx = self.get_recent_swing(df_h4, swing_type='low')
        
        # v5.10.1: CRASH RECOVERY - If price moved >200 pips from H4 swing, use H1 levels
        crash_threshold = 200  # pips
        use_h1_swing = False
        proxy_swing = False
        
        if swing_high is not None and swing_low is not None:
            dist_to_high = abs(current_price - swing_high) / pip_mult
            dist_to_low = abs(current_price - swing_low) / pip_mult
            
            if dist_to_high > crash_threshold or dist_to_low > crash_threshold:
                logger.info(f"{instrument}: [CRASH MODE] Price {current_price:.5f} is {max(dist_to_high, dist_to_low):.1f} pips from H4 swing - trying H1")
                # Use H1 swing levels (more responsive to crashes)
                h1_high, h1_high_idx = self.get_recent_swing(df_h1, swing_type='high')
                h1_low, h1_low_idx = self.get_recent_swing(df_h1, swing_type='low')
                
                # v5.10.2: If H1 is ALSO stale (>200 pips), use current price as proxy
                if h1_high is not None and h1_low is not None:
                    h1_dist_high = abs(current_price - h1_high) / pip_mult
                    h1_dist_low = abs(current_price - h1_low) / pip_mult
                    
                    if h1_dist_high > crash_threshold or h1_dist_low > crash_threshold:
                        logger.info(f"{instrument}: [CRASH MODE] H1 levels ALSO stale (high={h1_dist_high:.1f}, low={h1_dist_low:.1f} pips) - using proxy")
                        # Use current price ± 50 pips as proxy swing levels
                        swing_high = current_price + (50.0 * pip_mult)
                        swing_low = current_price - (50.0 * pip_mult)
                        proxy_swing = True
                        use_h1_swing = True
                    else:
                        swing_high, swing_low = h1_high, h1_low
                        use_h1_swing = True
                else:
                    # H1 returned None - use proxy
                    logger.info(f"{instrument}: [CRASH MODE] H1 levels None - using proxy")
                    swing_high = current_price + (50.0 * pip_mult)
                    swing_low = current_price - (50.0 * pip_mult)
                    proxy_swing = True
                    use_h1_swing = True
        
        if swing_high is None or swing_low is None:
            logger.info(f"{instrument}: No swing points found, skipping")
            return None, rsi_value, 'NO_SWING', adx_value, None, None
        
        logger.info(f"{instrument}: [SWING] High={swing_high:.5f}, Low={swing_low:.5f} ({'PROXY' if proxy_swing else ('H1' if use_h1_swing else 'H4')})")
        logger.info(f"{instrument}: [PRICE] Current={current_price:.5f}, RSI={rsi_value:.1f} ({'PROXY' if proxy_swing else ('H1' if use_h1_swing else 'H4')} swing)")
        
        # Mean-reversion uses NEAREST swing level, not most recent
        nearest_swing_high, nearest_sh_idx = self.get_nearest_swing(df_h4, 'high', current_price)
        nearest_swing_low, nearest_sl_idx = self.get_nearest_swing(df_h4, 'low', current_price)
        # Fallback to recent swing if nearest fails
        if nearest_swing_high is None:
            nearest_swing_high = swing_high
        if nearest_swing_low is None:
            nearest_swing_low = swing_low
        if nearest_swing_high != swing_high:
            logger.info(f"{instrument}: [NEAREST] Mean-reversion will target nearest swing_high {nearest_swing_high:.5f} instead of recent {swing_high:.5f}")
        if nearest_swing_low != swing_low:
            logger.info(f"{instrument}: [NEAREST] Mean-reversion will target nearest swing_low {nearest_swing_low:.5f} instead of recent {swing_low:.5f}")
        
        # v5.10.1: CRASH RECOVERY - If >200 pips from H4, use H1 and relax thresholds
        crash_mode = use_h1_swing  # Already using H1 because of crash
        if crash_mode:
            logger.info(f"{instrument}: [CRASH MODE] Using H1 swing levels for recovery (>{crash_threshold} pips from H4)")
        
        # Determine regime (for logging only, not used for signal)
        if adx_value >= ADX_STRONG_TREND:
            regime = 'TREND'
        elif adx_value <= ADX_RANGE:
            regime = 'RANGE'
        else:
            regime = 'TRANSITION'
        
        # Dynamic mean-reversion threshold based on ADX trend strength.
        # Range: use full MEAN_REVERSION_THRESHOLD (35 pips).
        # Strong trend: very tight (10 pips) - only catch extremely close levels.
        # In strong trends, 30+ pip pullbacks are unlikely; orders would never fill.
        if crash_mode:
            mr_threshold = 50.0
        elif adx_value <= ADX_RANGE:
            mr_threshold = MEAN_REVERSION_THRESHOLD  # 35 pips
        elif adx_value >= ADX_STRONG_TREND:
            mr_threshold = 10.0
        else:
            ratio = (adx_value - ADX_RANGE) / (ADX_STRONG_TREND - ADX_RANGE)
            mr_threshold = MEAN_REVERSION_THRESHOLD - (MEAN_REVERSION_THRESHOLD - 10) * ratio
        
        # Minimum breakout distance to filter out false breakouts in low volume.
        # A 2-3 pip breakout is often noise, especially in range/low-volume conditions.
        # Use dynamic minimum based on ATR: at least ATR_pips * 0.2, floor 5 pips.
        if h1_atr > 0:
            min_breakout_pips = max((h1_atr / pip_mult) * 0.2, 5.0)
        else:
            min_breakout_pips = 5.0
        
        logger.info(f"{instrument}: [MR THRESHOLD] ADX={adx_value:.1f} regime={regime} mr_threshold={mr_threshold:.1f} pips")
        
        signal = None
        entry_level = None
        level_type = None
        entry_distance = 999  # Initialize
        
        # HYBRID APPROACH: Price action trigger + RSI confirmation + DI trend filter
        # v5.1/v5.3: Added entry distance filter to prevent late entries
        # v5.9: Fixed one-directional bug - added counter-trend signals at swing levels
        # v5.10: Added mean-reversion signals at support/resistance (no RSI required)
        
        # ==========================================
        # LONG SIGNALS
        # ==========================================
        if plus_di > minus_di:  # Uptrend
            # --- BREAKOUT LONG: Price breaks above swing_high ---
            if current_price > swing_high:
                entry_distance = abs(current_price - swing_high) / pip_mult
                logger.info(f"{instrument}: [ENTRY_DIST] LONG: price={current_price:.5f}, swing_high={swing_high:.5f}, distance={entry_distance:.1f} pips")
                
                # v5.10.1: Relax threshold in crash mode
                max_dist = 50.0 if crash_mode else MAX_ENTRY_DISTANCE_PIPS
                if entry_distance > max_dist:
                    logger.info(f"{instrument}: [SKIP] Entry too far from swing high ({entry_distance:.1f} > {max_dist} pips){' [CRASH MODE]' if crash_mode else ''}")
                elif entry_distance < min_breakout_pips:
                    logger.info(f"{instrument}: [SKIP] Breakout too small ({entry_distance:.1f} < {min_breakout_pips:.1f} pips) - possible false breakout")
                elif rsi_value > 40:  # RSI confirmation for breakout
                    signal = 'LONG'
                    entry_level = swing_high
                    level_type = 'SWING_HIGH_BREAK'
                    logger.info(f"{instrument}: [HYBRID LONG] Price broke swing high {swing_high:.5f} ({entry_distance:.1f} pips), RSI={rsi_value:.1f} > 40, +DI={plus_di:.1f} > -DI={minus_di:.1f}")
                else:
                    logger.info(f"{instrument}: [HYBRID SKIP] LONG - RSI={rsi_value:.1f} not > 40")
            
            # --- COUNTER-TREND SHORT: Price near swing_high (resistance rejection) ---
            if signal is None:  # Only if no breakout signal
                distance_to_swing_high = abs(current_price - swing_high) / pip_mult
                logger.info(f"{instrument}: [COUNTER_CHECK] dist_to_high={distance_to_swing_high:.1f}pips, RSI={rsi_value:.1f}, threshold={COUNTER_TREND_DISTANCE_PIPS}")
                if distance_to_swing_high <= COUNTER_TREND_DISTANCE_PIPS and rsi_value < 60:
                    signal = 'SHORT'
                    entry_level = swing_high
                    level_type = 'SWING_HIGH_REJECTION'
                    logger.info(f"{instrument}: [HYBRID COUNTER-TREND SHORT] Price near swing_high {swing_high:.5f} ({distance_to_swing_high:.1f} pips), RSI={rsi_value:.1f} < 60, +DI={plus_di:.1f} > -DI={minus_di:.1f}")
            
            # --- MEAN-REVERSION LONG: Price near swing_low (support bounce) ---
            if signal is None:  # Only if no other signal
                distance_to_swing_low = abs(current_price - nearest_swing_low) / pip_mult
                logger.info(f"{instrument}: [MEAN-REV CHECK] dist_to_low={distance_to_swing_low:.1f}pips, threshold={mr_threshold:.1f} ({regime}, {'CRASH' if crash_mode else 'ADX=' + str(adx_value)})")
                if distance_to_swing_low <= mr_threshold:
                    signal = 'LONG'
                    entry_level = nearest_swing_low
                    level_type = 'SWING_LOW_BOUNCE'
                    logger.info(f"{instrument}: [MEAN-REVERSION LONG] Price near swing_low {nearest_swing_low:.5f} ({distance_to_swing_low:.1f} pips), no RSI required, +DI={plus_di:.1f} > -DI={minus_di:.1f}{' [CRASH MODE]' if crash_mode else ''}")
        
        # ==========================================
        # SHORT SIGNALS  
        # ==========================================
        elif minus_di > plus_di:  # Downtrend
            # --- BREAKOUT SHORT: Price breaks below swing_low ---
            if current_price < swing_low:
                entry_distance = abs(swing_low - current_price) / pip_mult
                logger.info(f"{instrument}: [ENTRY_DIST] SHORT: price={current_price:.5f}, swing_low={swing_low:.5f}, distance={entry_distance:.1f} pips")
                
                # v5.10.1: Relax threshold in crash mode
                max_dist = 50.0 if crash_mode else MAX_ENTRY_DISTANCE_PIPS
                if entry_distance > max_dist:
                    logger.info(f"{instrument}: [SKIP] Entry too far from swing low ({entry_distance:.1f} > {max_dist} pips){' [CRASH MODE]' if crash_mode else ''}")
                elif entry_distance < min_breakout_pips:
                    logger.info(f"{instrument}: [SKIP] Breakout too small ({entry_distance:.1f} < {min_breakout_pips:.1f} pips) - possible false breakout")
                elif rsi_value < 60:  # RSI confirmation for breakout
                    signal = 'SHORT'
                    entry_level = swing_low
                    level_type = 'SWING_LOW_BREAK'
                    logger.info(f"{instrument}: [HYBRID SHORT] Price broke swing low {swing_low:.5f} ({entry_distance:.1f} pips), RSI={rsi_value:.1f} < 60, -DI={minus_di:.1f} > +DI={plus_di:.1f}")
                else:
                    logger.info(f"{instrument}: [HYBRID SKIP] SHORT - RSI={rsi_value:.1f} not < 60")
            
            # --- COUNTER-TREND LONG: Price near swing_low (support bounce) ---
            if signal is None:
                distance_to_swing_low = abs(current_price - swing_low) / pip_mult
                logger.info(f"{instrument}: [COUNTER_CHECK] dist_to_low={distance_to_swing_low:.1f}pips, RSI={rsi_value:.1f}, threshold={COUNTER_TREND_DISTANCE_PIPS}")
                if distance_to_swing_low <= COUNTER_TREND_DISTANCE_PIPS and rsi_value > 40:
                    signal = 'LONG'
                    entry_level = swing_low
                    level_type = 'SWING_LOW_BOUNCE'
                    logger.info(f"{instrument}: [HYBRID COUNTER-TREND LONG] Price near swing_low {swing_low:.5f} ({distance_to_swing_low:.1f} pips), RSI={rsi_value:.1f} > 40, -DI={minus_di:.1f} > +DI={plus_di:.1f}")
            
            # --- MEAN-REVERSION SHORT: Price near swing_high (resistance rejection) ---
            if signal is None:  # Only if no other signal
                distance_to_swing_high = abs(current_price - nearest_swing_high) / pip_mult
                logger.info(f"{instrument}: [MEAN-REV CHECK] dist_to_high={distance_to_swing_high:.1f}pips, threshold={mr_threshold:.1f} ({regime}, {'CRASH' if crash_mode else 'ADX=' + str(adx_value)})")
                if distance_to_swing_high <= mr_threshold:
                    signal = 'SHORT'
                    entry_level = nearest_swing_high
                    level_type = 'SWING_HIGH_REJECTION'
                    logger.info(f"{instrument}: [MEAN-REVERSION SHORT] Price near swing_high {nearest_swing_high:.5f} ({distance_to_swing_high:.1f} pips), no RSI required, -DI={minus_di:.1f} > +DI={plus_di:.1f}{' [CRASH MODE]' if crash_mode else ''}")
        
        else:
            logger.info(f"{instrument}: [HYBRID SKIP] - No clear trend direction (+DI={plus_di:.1f}, -DI={minus_di:.1f})")
        
        if signal:
            logger.info(f"{instrument}: [SIGNAL] {signal} | Entry={entry_level:.5f} | RSI={rsi_value:.1f} | ADX={adx_value:.1f} | +DI={plus_di:.1f} | -DI={minus_di:.1f} | SL={sl_pips:.1f} pips (ATR)")
        
        return signal, rsi_value, regime, adx_value, entry_level, level_type, sl_pips
    
    def _check_pullback(self, instrument, level, direction, current_price, pip_mult):
        """
        v3.6: PULLBACK ENTRY LOGIC
        
        Only return valid=True if:
        1. Price has first touched this level (recorded in tracking)
        2. Price moved away more than PULLBACK_MIN_DISTANCE pips from that touch
        3. Price has returned to within PULLBACK_RETURN_PIPS of level
        
        Returns: {
            'valid': bool,
            'touched_pips': float (distance when first touched),
            'moved_pips': float (max distance moved away),
            'returned_pips': float (current distance from level)
        }
        """
        current_distance = abs(current_price - level) / pip_mult
        tracking_key = f"{instrument}_{direction}_{level:.5f}"
        
        # Check if this level is being tracked
        if tracking_key not in self.pullback_tracking:
            # First time touching this level - record it
            self.pullback_tracking[tracking_key] = {
                'level': level,
                'direction': direction,
                'price_at_touch': current_price,
                'touched_at': datetime.now(),
                'max_distance': current_distance,
                'confirmed': False
            }
            return {
                'valid': False,
                'touched_pips': current_distance,
                'moved_pips': 0,
                'returned_pips': current_distance
            }
        
        tracking = self.pullback_tracking[tracking_key]
        
        # Update max distance moved away from the touch point
        price_at_touch = tracking['price_at_touch']
        
        if direction == 'LONG':
            # For LONG: max distance is how far price dropped below touch point
            if current_price < price_at_touch:
                distance_moved = (price_at_touch - current_price) / pip_mult
                if distance_moved > tracking['max_distance']:
                    tracking['max_distance'] = distance_moved
        else:
            # For SHORT: max distance is how far price rose above touch point
            if current_price > price_at_touch:
                distance_moved = (current_price - price_at_touch) / pip_mult
                if distance_moved > tracking['max_distance']:
                    tracking['max_distance'] = distance_moved
        
        max_moved = tracking['max_distance']
        
        # Check if pullback is valid (with small epsilon for float precision)
        # Valid if: moved away >= 10 pips AND returned to within 5 pips
        if max_moved >= PULLBACK_MIN_DISTANCE and current_distance <= PULLBACK_RETURN_PIPS + 0.01:
            tracking['confirmed'] = True
            return {
                'valid': True,
                'touched_pips': abs(price_at_touch - level) / pip_mult,
                'moved_pips': max_moved,
                'returned_pips': current_distance
            }
        
        # Clear tracking if price moved too far away (missed the trade)
        if current_distance > LEVEL_DISTANCE_PIPS:
            del self.pullback_tracking[tracking_key]
        
        return {
            'valid': False,
            'touched_pips': abs(price_at_touch - level) / pip_mult,
            'moved_pips': max_moved,
            'returned_pips': current_distance
        }
    
    def get_h4_signal(self, instrument):
        """Legacy method - use get_adaptive_signal instead"""
        signal, rsi, regime, adx, entry_level, level_type, sl_pips = self.get_adaptive_signal(instrument)
        return signal, rsi
    
    def get_open_positions(self, instrument=None):
        """Get open positions"""
        try:
            trades_table = self.fx.get_table(ForexConnect.TRADES)
            positions = []
            for i in range(trades_table.size):
                trade = trades_table.get_row(i)
                if instrument is None or trade.instrument == instrument:
                    # FXCM uses 'buy_sell' attribute: 'B' = LONG, 'S' = SHORT
                    direction = 'LONG' if trade.buy_sell == 'B' else 'SHORT'
                    positions.append({
                        'trade_id': trade.trade_id,
                        'instrument': trade.instrument,
                        'amount': trade.amount,
                        'open_rate': trade.open_rate,
                        'direction': direction
                    })
            return positions
        except Exception as e:
            logger.error(f"Error getting positions: {e}")
            return []
    
    def place_order(self, instrument, direction, entry_level, sl_pips=None):
        """Place LIMIT order at swing level with TP/SL (v5.8: LIMIT at swing)"""
        try:
            offer = self.get_offer(instrument)
            if offer is None:
                logger.error(f"Cannot get offer for {instrument}")
                return None
            
            accounts_table = self.fx.get_table(ForexConnect.ACCOUNTS)
            if accounts_table.size == 0:
                logger.error("No account found")
                return None
            
            account = accounts_table.get_row(0)
            
            login_rules = self.fx.login_rules
            trading_settings = login_rules.trading_settings_provider
            base_unit_size = trading_settings.get_base_unit_size(instrument, account)
            
            # Fixed position sizing (100K units)
            amount = 100000  # Fixed 100K units per trade
            
            pip_mult = PAIRS_CONFIG.get(instrument, {}).get('pip_mult', 0.0001)
            
            # v5.4: Use ATR-based SL (passed from signal) with minimum floor
            if sl_pips is None:
                sl_pips = MIN_SL_PIPS
            
            logger.info(f"  SL calculation: {sl_pips:.1f} pips (ATR-based, min={MIN_SL_PIPS})")
            
            # v5.8: Use LIMIT order at swing level, not MARKET at current price
            if direction == 'LONG':
                entry_price = entry_level  # Enter at swing_high, not current price
                sl_price = entry_price - (sl_pips * pip_mult)
                tp_price = entry_price + (TP_PIPS * pip_mult)
                buy_sell = fxcorepy.Constants.BUY
            else:
                entry_price = entry_level  # Enter at swing_low, not current price
                sl_price = entry_price + (sl_pips * pip_mult)
                tp_price = entry_price - (TP_PIPS * pip_mult)
                buy_sell = fxcorepy.Constants.SELL
            
            logger.info(f"\n{'='*60}")
            logger.info(f"PLACING ORDER: {instrument} {direction}")
            logger.info(f"{'='*60}")
            logger.info(f"  Entry: {entry_price:.5f}")
            logger.info(f"  TP: {tp_price:.5f} ({TP_PIPS} pips)")
            logger.info(f"  SL: {sl_price:.5f} ({sl_pips:.1f} pips - ATR-based)")
            logger.info(f"  Amount: {amount} units")
            
            request = self.fx.create_order_request(
                command=fxcorepy.Constants.Commands.CREATE_ORDER,
                order_type=fxcorepy.Constants.Orders.LIMIT_ENTRY,
                OFFER_ID=offer.offer_id,
                ACCOUNT_ID=account.account_id,
                BUY_SELL=buy_sell,
                AMOUNT=amount,
                RATE=entry_price,
                RATE_STOP=sl_price,
                RATE_LIMIT=tp_price,
                TIME_IN_FORCE=fxcorepy.Constants.TIF.GTC,
            )
            
            response = self.fx.send_request(request)
            
            if response:
                logger.info(f"Order placed! ID: {response.order_id}")
                
                trade_record = {
                    'time': datetime.now().isoformat(),
                    'instrument': instrument,
                    'direction': direction,
                    'entry_price': entry_price,
                    'tp_price': tp_price,
                    'sl_price': sl_price,
                    'sl_pips': sl_pips,
                    'tp_pips': TP_PIPS,
                    'amount': amount,
                    'order_id': response.order_id
                }
                self.trade_history.append(trade_record)
                self.total_trades += 1
                
                self._save_trade(trade_record)
                
                return response.order_id
            else:
                logger.error("Failed to place order - response was None")
                return None
                
        except Exception as e:
            err_msg = str(e)
            if "not available for trading" in err_msg:
                logger.warning(f"[WARN] {instrument}: Trading blocked by account - demo accounts often have trading disabled. Consider opening a new demo account or using a live account.")
            else:
                logger.error(f"Error placing order: {e}")
                import traceback
                traceback.print_exc()
            return None
    
    def _get_pending_le_for_pair(self, instrument, entry_price):
        """Check if a pending LE order already exists for this pair at this price.
        Returns: list of order_ids for existing LEs, or empty list if none."""
        try:
            offer = self.get_offer(instrument)
            if offer is None:
                return []
            
            orders_table = self.fx.get_table(ForexConnect.ORDERS)
            existing = []
            for i in range(orders_table.size):
                o = orders_table.get_row(i)
                if (o['offer_id'] == offer.offer_id and 
                    o['type'] == 'LE' and 
                    abs(o['rate'] - entry_price) / 0.0001 < 0.1):
                    existing.append(o['order_id'])
            return existing
        except Exception as e:
            logger.warning(f"Error checking pending orders: {e}")
            return []
    
    def _cancel_pending_order(self, order_id):
        """Cancel a single pending order by ID using DELETE_ORDER command."""
        try:
            accounts_table = self.fx.get_table(ForexConnect.ACCOUNTS)
            if accounts_table.size == 0:
                logger.error("No account found for cancelling order")
                return False
            
            account = accounts_table.get_row(0)
            
            # Delete the order directly by ID
            request = self.fx.create_order_request(
                command=fxcorepy.Constants.Commands.DELETE_ORDER,
                order_type=fxcorepy.Constants.Orders.LIMIT_ENTRY,
                ACCOUNT_ID=account.account_id,
                ORDER_ID=str(order_id),
                TIME_IN_FORCE=fxcorepy.Constants.TIF.IOC,
            )
            response = self.fx.send_request(request)
            logger.info(f"Cancelled order {order_id}")
            return True
        except Exception as e:
            logger.warning(f"Error cancelling order {order_id}: {e}")
            return False
    
    def _cleanup_duplicate_orders(self):
        """On startup, cancel duplicate pending LE orders (same pair, same entry level)."""
        try:
            orders_table = self.fx.get_table(ForexConnect.ORDERS)
            if orders_table.size == 0:
                logger.info("No pending orders to clean up")
                return
            
            logger.info(f"Checking {orders_table.size} pending orders for duplicates...")
            
            # Group LE orders by (offer_id, rate)
            order_groups = {}
            for i in range(orders_table.size):
                o = orders_table.get_row(i)
                if o['type'] == 'LE':
                    key = (o['offer_id'], round(o['rate'], 5))
                    if key not in order_groups:
                        order_groups[key] = []
                    order_groups[key].append({
                        'order_id': o['order_id'],
                        'rate': o['rate'],
                        'offer_id': o['offer_id'],
                        'buy_sell': o['buy_sell'],
                        'amount': o['amount'],
                    })
            
            total_cancelled = 0
            for key, orders in order_groups.items():
                if len(orders) > 1:
                    kept = orders[0]
                    for dup in orders[1:]:
                        logger.info(f"  Duplicate LE: {dup['order_id']} (offer={dup['offer_id']}, "
                                   f"rate={dup['rate']:.5f}) - keeping {kept['order_id']}")
                        if self._cancel_pending_order(dup['order_id']):
                            total_cancelled += 1
            
            if total_cancelled == 0:
                logger.info("No duplicate orders found - system is clean")
            else:
                logger.info(f"Cleaned up {total_cancelled} duplicate order(s)")
                
        except Exception as e:
            logger.error(f"Error cleaning up duplicate orders: {e}")
    
    def check_signals(self):
        """Check for signals on all pairs - ADAPTIVE REGIME STRATEGY with SESSION FILTER"""
        results = []
        
        # Check global position limit
        all_positions = self.get_open_positions()
        if len(all_positions) >= MAX_OPEN_POSITIONS:
            logger.info(f"[WARN] Max positions reached ({MAX_OPEN_POSITIONS}), skipping signal check")
            return results
        
        # Get current UTC time for session filter
        current_utc = datetime.utcnow()
        current_hour = current_utc.hour
        current_session = self._get_current_session(current_hour)
        
        logger.info(f"\n{'='*60}")
        logger.info(f"SESSION FILTER: Current UTC time: {current_utc.strftime('%Y-%m-%d %H:%M:%S')}")
        logger.info(f"Current hour (UTC): {current_hour:02d}:00")
        logger.info(f"Current session: {current_session}")
        logger.info(f"Session filter enabled: {SESSION_FILTER_ENABLED}")
        logger.info(f"{'='*60}")
        
        for instrument in PAIRS:
            logger.info(f"\n--- Checking {instrument} ---")
            
            # Check session filter
            if SESSION_FILTER_ENABLED:
                allowed_sessions = PAIR_SESSION_MAP.get(instrument, [])
                if current_session not in allowed_sessions:
                    logger.info(f"{instrument}: Skipping - not in allowed session (current: {current_session}, allowed: {allowed_sessions})")
                    results.append({'instrument': instrument, 'status': 'wrong_session', 'session': current_session})
                    continue
                else:
                    logger.info(f"{instrument}: [OK] Session OK ({current_session})")
            
            offer = self.get_offer(instrument)
            if offer:
                spread = (offer.ask - offer.bid) * 10000 if 'JPY' not in instrument else (offer.ask - offer.bid) * 100
                logger.info(f"{instrument}: Bid={offer.bid:.5f} Ask={offer.ask:.5f} Spread={spread:.1f} pips")
            
            positions = self.get_open_positions(instrument)
            if len(positions) > 0:
                logger.info(f"{instrument}: Already have position ({positions[0]['direction']})")
                results.append({'instrument': instrument, 'status': 'has_position'})
                continue
            
            signal, rsi, regime, adx, entry_level, level_type, sl_pips = self.get_adaptive_signal(instrument)
            
            rsi_str = f"{rsi:.2f}" if rsi is not None else "N/A"
            logger.info(f"{instrument}: ADX={adx:.1f} Regime={regime}, RSI={rsi_str}")
            
            if signal is None:
                if regime == 'WIDE_SPREAD':
                    logger.info(f"{instrument}: Spread too wide, waiting")
                elif regime == 'TREND':
                    logger.info(f"{instrument}: TREND mode but not near level, waiting")
                elif regime == 'RANGE':
                    logger.info(f"{instrument}: RANGE mode but conditions not met, waiting")
                else:
                    logger.info(f"{instrument}: Transition zone, waiting")
                results.append({'instrument': instrument, 'status': 'waiting', 'regime': regime, 'adx': adx, 'rsi': rsi})
                continue
            
            level_str = f"{entry_level:.5f} ({level_type})" if entry_level else "N/A"
            adx_str = f"{adx:.1f}" if adx else "N/A"
            logger.info(f"{instrument}: [OK] {signal} signal in {regime} regime (ADX={adx_str}, Level={level_str})")
            
            last_time = self.last_signal_time.get(instrument)
            if last_time and (datetime.now() - last_time).total_seconds() < 4 * 3600:
                logger.info(f"{instrument}: Cooldown active, skipping")
                results.append({'instrument': instrument, 'status': 'cooldown'})
                continue
            
            if signal is None:
                logger.info(f"{instrument}: No valid signal, skipping")
                results.append({'instrument': instrument, 'status': 'no_signal', 'rsi': rsi, 'trend': d1_trend})
                continue
            
            logger.info(f"\n{'='*60}")
            logger.info(f"EXECUTING TRADE: {instrument} {signal}")
            rsi_str = f"{rsi:.2f}" if rsi is not None else "N/A"
            level_str = f"{entry_level:.5f} ({level_type})" if entry_level else "N/A"
            logger.info(f"Regime: {regime}, ADX: {adx:.1f}, RSI: {rsi_str}, Level: {level_str}")
            logger.info(f"Session: {current_session} (UTC {current_hour:02d}:00)")
            logger.info(f"{'='*60}")
            
            # Guard: Skip if a pending LE already exists at this entry level
            existing_les = self._get_pending_le_for_pair(instrument, entry_level)
            if existing_les:
                logger.info(f"{instrument}: Pending LE already exists at {entry_level:.5f} "
                          f"(order_id={existing_les[0]}), skipping duplicate")
                results.append({'instrument': instrument, 'status': 'duplicate_le'})
                continue
            
            order_id = self.place_order(instrument, signal, entry_level, sl_pips=sl_pips)
            
            if order_id:
                self.last_signal_time[instrument] = datetime.now()
                self.position_sl_pips[instrument] = sl_pips
                self.total_signals += 1
                results.append({
                    'instrument': instrument,
                    'status': 'executed',
                    'signal': signal,
                    'rsi': rsi,
                    'regime': regime,
                    'adx': adx,
                    'order_id': order_id,
                    'session': current_session
                })
            else:
                results.append({'instrument': instrument, 'status': 'failed', 'signal': signal})
        
        return results
    
    def _save_trade(self, trade_record):
        """Save trade to file with full details"""
        trade_file = f"results/trade_{datetime.now().strftime('%Y%m%d')}.jsonl"
        with open(trade_file, 'a') as f:
            f.write(json.dumps(trade_record) + '\n')
        
        # Also append to consolidated history
        history_file = "results/trade_history.json"
        try:
            history = []
            if os.path.exists(history_file):
                with open(history_file, 'r') as f:
                    history = json.load(f)
            history.append(trade_record)
            with open(history_file, 'w') as f:
                json.dump(history, f, indent=2)
        except Exception as e:
            logger.error(f"Error updating history: {e}")
    
    def _save_position_snapshot(self, position_record):
        """Save position snapshot to JSON"""
        snapshot_file = f"results/positions_{datetime.now().strftime('%Y%m%d')}.json"
        try:
            snapshots = []
            if os.path.exists(snapshot_file):
                with open(snapshot_file, 'r') as f:
                    snapshots = json.load(f)
            snapshots.append(position_record)
            with open(snapshot_file, 'w') as f:
                json.dump(snapshots, f, indent=2)
        except Exception as e:
            logger.debug(f"Snapshot save error (non-critical): {e}")
    
    def manage_positions(self):
        """Monitor TP/SL and close positions manually if needed (v5.4: ATR-based SL)"""
        try:
            trades = self.fx.get_table(ForexConnect.TRADES)
            if trades.size == 0:
                return
            
            open_offers = self.fx.get_table(ForexConnect.OFFERS)
            accounts = self.fx.get_table(ForexConnect.ACCOUNTS)
            account = accounts.get_row(0) if accounts.size > 0 else None
            
            if not account:
                return
            
            for i in range(trades.size):
                trade = trades.get_row(i)
                instrument = trade.instrument
                
                if instrument not in PAIRS:
                    continue
                
                pip_mult = PAIRS_CONFIG.get(instrument, {}).get('pip_mult', 0.0001)
                buy_sell = str(trade.buy_sell).upper() if hasattr(trade, 'buy_sell') else 'B'
                direction = 1 if 'B' in buy_sell else -1
                entry_rate = trade.open_rate
                
                # v5.4: Use position-specific SL (ATR-based) with MIN_SL_PIPS fallback
                current_sl_pips = self.position_sl_pips.get(instrument, MIN_SL_PIPS)
                
                offer = None
                for j in range(open_offers.size):
                    o = open_offers.get_row(j)
                    if o.instrument == instrument:
                        offer = o
                        break
                
                if not offer:
                    continue
                
                current_rate = offer.bid if direction > 0 else offer.ask
                pnl_pips = (current_rate - entry_rate) / pip_mult * direction
                
                # Get current P/L in dollars
                pip_value = pip_mult * 10000 if pip_mult == 0.0001 else pip_mult * 100
                pnl_dollars = pnl_pips * pip_value * abs(trade.amount) / 1000
                
                # Record position state
                position_record = {
                    'timestamp': datetime.now().isoformat(),
                    'instrument': instrument,
                    'direction': 'LONG' if direction > 0 else 'SHORT',
                    'entry_rate': float(entry_rate),
                    'current_rate': float(current_rate),
                    'amount': abs(trade.amount),
                    'pnl_pips': round(pnl_pips, 2),
                    'pnl_dollars': round(pnl_dollars, 2),
                    'tp_pips': TP_PIPS,
                    'sl_pips': current_sl_pips,
                    'status': 'TP' if pnl_pips >= TP_PIPS else ('SL' if pnl_pips <= -current_sl_pips else 'OPEN')
                }
                
                # Save position snapshot
                self._save_position_snapshot(position_record)
                
                if pnl_pips >= TP_PIPS:
                    # TP HIT - close and reset trailing
                    logger.info(f"{instrument}: TP HIT +{pnl_pips:.1f} pips - CLOSING POSITION")
                    self.close_position(instrument, trade.amount, direction, trade, pnl_pips)
                    self.trailing_activated[instrument] = False
                    self.position_sl_pips.pop(instrument, None)
                elif pnl_pips <= -current_sl_pips:
                    # SL HIT - close and reset trailing (v5.4: ATR-based SL)
                    logger.info(f"{instrument}: SL HIT {pnl_pips:.1f} pips (SL={current_sl_pips:.1f} pips, ATR-based) - CLOSING POSITION")
                    self.close_position(instrument, trade.amount, direction, trade, pnl_pips)
                    self.trailing_activated[instrument] = False
                    self.position_sl_pips.pop(instrument, None)
                elif pnl_pips >= TRAIL_ACTIVATE_PIPS:
                    # v5.3/v5.4: PROPER TRAILING STOP - At +15 pips, move SL to +5 pips
                    if not self.trailing_activated.get(instrument):
                        # First time reaching +15 pips - ACTIVATE trailing
                        self.trailing_activated[instrument] = True
                        # Calculate trailing SL level: entry + 5 pips (for LONG) or entry - 5 pips (for SHORT)
                        if direction > 0:
                            self.trailing_sl_level[instrument] = entry_rate + (TRAIL_STOP_PIPS * pip_mult)
                        else:
                            self.trailing_sl_level[instrument] = entry_rate - (TRAIL_STOP_PIPS * pip_mult)
                        logger.info(f"{instrument}: TRAILING ACTIVATED +{pnl_pips:.1f} pips - SL moved to +{TRAIL_STOP_PIPS} pips ({self.trailing_sl_level[instrument]:.5f})")
                    elif current_rate <= self.trailing_sl_level.get(instrument, 0) if direction > 0 else current_rate >= self.trailing_sl_level.get(instrument, float('inf')):
                        # Price hit trailing SL at +5 pips - CLOSE
                        logger.info(f"{instrument}: TRAILING SL HIT at +{TRAIL_STOP_PIPS} pips - CLOSING")
                        self.close_position(instrument, trade.amount, direction, trade, pnl_pips)
                        self.trailing_activated[instrument] = False
                        self.position_sl_pips.pop(instrument, None)
                    else:
                        # Still in trailing zone, monitoring
                        logger.info(f"{instrument}: P/L = {pnl_pips:+.1f} pips (trailing active, SL at +{TRAIL_STOP_PIPS} pips)")
                else:
                    logger.info(f"{instrument}: P/L = {pnl_pips:+.1f} pips (entry {entry_rate:.5f}, current {current_rate:.5f}, SL={current_sl_pips:.1f} pips)")
                    
        except Exception as e:
            logger.error(f"Error managing positions: {e}")
    
    def close_position(self, instrument, amount, direction, trade, pnl_pips=0):
        """Close a position using FXCM close trade API"""
        try:
            accounts_table = self.fx.get_table(ForexConnect.ACCOUNTS)
            account = accounts_table.get_row(0) if accounts_table.size > 0 else None
            
            if not account:
                logger.error(f"{instrument}: No account found")
                return
            
            account_id = account.account_id
            offer = Common.get_offer(self.fx, instrument)
            
            if not offer:
                logger.error(f"{instrument}: Offer not found")
                return
            
            trade_id = trade.get_cell(0)
            amount_to_close = amount
            
            buy = fxcorepy.Constants.BUY
            sell = fxcorepy.Constants.SELL
            buy_sell = sell if trade.buy_sell == buy else buy
            
            request = self.fx.create_order_request(
                order_type=fxcorepy.Constants.Orders.TRUE_MARKET_CLOSE,
                OFFER_ID=offer.offer_id,
                ACCOUNT_ID=account_id,
                BUY_SELL=buy_sell,
                AMOUNT=amount_to_close,
                TRADE_ID=trade_id
            )
            
            if request is None:
                logger.error(f"{instrument}: Cannot create close request")
                return
            
            logger.info(f"{instrument}: Sending close order for trade {trade_id}, amount {amount_to_close}")
            resp = self.fx.send_request(request)
            
            if resp and resp.order_id:
                logger.info(f"{instrument}: Close order sent successfully: {resp.order_id}")
                
                self.trade_history.append({
                    'timestamp': datetime.now().isoformat(),
                    'instrument': instrument,
                    'action': 'CLOSE',
                    'trade_id': str(trade_id),
                    'amount': amount_to_close,
                    'pnl_pips': round(pnl_pips, 1),
                    'status': 'CLOSED'
                })
                
                logger.info(f"{instrument}: Trade history updated - total trades: {len(self.trade_history)}")
                
                with open('results/trade_history.json', 'w') as f:
                    json.dump(self.trade_history, f, indent=2)
                logger.info(f"{instrument}: Trade history saved to file")
            else:
                logger.warning(f"{instrument}: Close order response empty")
                
        except Exception as e:
            logger.error(f"{instrument}: Error closing position: {e}")

    def _periodic_report(self):
        """Generate periodic report"""
        accounts_table = self.fx.get_table(ForexConnect.ACCOUNTS)
        account = accounts_table.get_row(0) if accounts_table.size > 0 else None
        
        report = {
            'timestamp': datetime.now().isoformat(),
            'uptime_hours': (datetime.now() - self.start_time).total_seconds() / 3600,
            'total_checks': self.total_checks,
            'total_signals': self.total_signals,
            'total_trades': self.total_trades,
            'account_balance': float(account.balance) if account else 0,
            'account_equity': float(account.equity) if account else 0,
            'open_positions': len(self.get_open_positions())
        }
        
        report_file = f"results/status_{datetime.now().strftime('%Y%m%d_%H%M')}.json"
        with open(report_file, 'w') as f:
            json.dump(report, f, indent=2)
        
        logger.info(f"\n{'='*60}")
        logger.info("PERIODIC REPORT")
        logger.info(f"{'='*60}")
        logger.info(f"Uptime: {report['uptime_hours']:.1f} hours")
        logger.info(f"Total Checks: {self.total_checks}")
        logger.info(f"Total Signals: {self.total_signals}")
        logger.info(f"Total Trades: {self.total_trades}")
        logger.info(f"Balance: ${report['account_balance']:,.2f}")
        logger.info(f"Equity: ${report['account_equity']:,.2f}")
        logger.info(f"Open Positions: {report['open_positions']}")
        logger.info(f"{'='*60}\n")
    
    def _check_economic_alerts(self):
        """Check for economic data releases and rate differentials"""
        if not self.economic_alert_system:
            return
        
        try:
            logger.info(f"\n{'='*60}")
            logger.info("ECONOMIC DATA CHECK")
            logger.info(f"{'='*60}")
            
            # Check for new economic releases
            alerts = self.economic_alert_system.check_for_updates()
            
            if alerts:
                logger.info(f"\n🔔 {len(alerts)} NEW ECONOMIC RELEASE(S) DETECTED!")
                for alert in alerts:
                    logger.info(self.economic_alert_system.format_alert(alert))
            else:
                # Show recent releases
                recent = self.economic_alert_system.get_recent_releases(7)
                if recent:
                    logger.info(f"\n[ECO] Recent Economic Releases (Last 7 days): {len(recent)}")
                    for release in recent[:3]:
                        importance = '[HIGH]' if release['importance'] == 'HIGH' else '[MED]'
                        logger.info(f"{importance} {release['name']}: {release['value']:.2f} ({release['pct_change']:+.2f}%)")
            
            # Show rate differentials for trading pairs
            if self.rate_analysis:
                logger.info(f"\n[RATES] Rate Differentials:")
                for pair in ['USD/JPY', 'EUR/USD', 'GBP/USD', 'AUD/USD']:
                    diff = self.rate_analysis.get_rate_differential(pair)
                    if diff:
                        direction = '[UP]' if diff['differential'] > 0 else '[DOWN]'
                        logger.info(f"{direction} {pair}: {diff['differential']:+.2f}% (US: {diff['us_rate']:.2f}%, {diff['other_country']}: {diff['other_rate']:.2f}%)")
            
            logger.info(f"{'='*60}\n")
            
        except Exception as e:
            logger.error(f"Error checking economic alerts: {e}")
    
    def _final_report(self):
        """Generate final report on shutdown"""
        accounts_table = self.fx.get_table(ForexConnect.ACCOUNTS) if self.fx else None
        account = accounts_table.get_row(0) if accounts_table and accounts_table.size > 0 else None
        
        final_report = {
            'timestamp': datetime.now().isoformat(),
            'start_time': self.start_time.isoformat(),
            'duration_hours': (datetime.now() - self.start_time).total_seconds() / 3600,
            'total_checks': self.total_checks,
            'total_signals': self.total_signals,
            'total_trades': self.total_trades,
            'final_balance': float(account.balance) if account else 0,
            'final_equity': float(account.equity) if account else 0,
            'trade_history': self.trade_history
        }
        
        with open('results/final_report.json', 'w') as f:
            json.dump(final_report, f, indent=2)
        
        logger.info("="*60)
        logger.info("LIVE TRADING STOPPED")
        logger.info("="*60)
        logger.info(f"Duration: {final_report['duration_hours']:.1f} hours")
        logger.info(f"Total Checks: {self.total_checks}")
        logger.info(f"Total Signals: {self.total_signals}")
        logger.info(f"Total Trades: {self.total_trades}")
        logger.info(f"Final Balance: ${final_report['final_balance']:,.2f}")
        logger.info(f"Final Equity: ${final_report['final_equity']:,.2f}")
        logger.info("="*60)
    
    def run(self):
        """Main trading loop"""
        logger.info("Starting connection to FXCM...")
        
        if not self.connect():
            logger.error("Failed to connect, exiting")
            return
        
        # ==========================================
        # STARTUP SANITY CHECKS
        # ==========================================
        logger.info("="*60)
        logger.info("RUNNING STARTUP SANITY CHECKS...")
        logger.info("="*60)
        
        # Check 1: Verify all pairs can connect
        logger.info("[CHECK 1] Verifying all pairs can fetch offers...")
        for pair in PAIRS:
            offer = self.get_offer(pair)
            if offer is None:
                logger.error(f"[FAIL] Cannot fetch offer for {pair}")
            else:
                logger.info(f"[PASS] {pair}: Bid={offer.bid:.5f}, Ask={offer.ask:.5f}")
        
        # Check 2: Run test signal for EUR/JPY
        logger.info("[CHECK 2] Running test signal check on EUR/JPY...")
        try:
            test_signal, test_rsi, test_regime, test_adx, test_entry, test_level, test_indicators = self.get_adaptive_signal('EUR/JPY')
            if test_signal is not None:
                logger.info(f"[PASS] Test signal: {test_signal} at {test_entry}")
            else:
                logger.info(f"[INFO] No signal (normal - waiting for setup)")
            logger.info(f"[PASS] Signal function executed successfully")
        except Exception as e:
            logger.error(f"[FAIL] Signal check failed: {e}")
        
        # Check 3: Log all config values
        logger.info("="*60)
        logger.info("[CHECK 3] Configuration Values:")
        logger.info(f"  VERSION: v{VERSION}")
        logger.info(f"  PAIRS: {PAIRS}")
        logger.info(f"  CHECK_INTERVAL: {CHECK_INTERVAL}s")
        logger.info(f"  TP_PIPS: {TP_PIPS}")
        logger.info(f"  MIN_SL_PIPS: {MIN_SL_PIPS}")
        logger.info(f"  ATR_SL_MULTIPLIER: {ATR_SL_MULTIPLIER}")
        logger.info(f"  TRAIL_ACTIVATE_PIPS: {TRAIL_ACTIVATE_PIPS}")
        logger.info(f"  TRAIL_STOP_PIPS: {TRAIL_STOP_PIPS}")
        logger.info(f"  MAX_ENTRY_DISTANCE_PIPS: {MAX_ENTRY_DISTANCE_PIPS}")
        logger.info(f"  COUNTER_TREND_DISTANCE_PIPS: {COUNTER_TREND_DISTANCE_PIPS}")
        logger.info(f"  MEAN_REVERSION_THRESHOLD: {MEAN_REVERSION_THRESHOLD}")
        logger.info(f"  ADX_STRONG_TREND: {ADX_STRONG_TREND}")
        logger.info(f"  ADX_RANGE: {ADX_RANGE}")
        logger.info("="*60)
        logger.info("SANITY CHECKS COMPLETE - Starting main loop")
        logger.info("="*60)
        
        # Clean up duplicate pending orders from previous deployments
        self._cleanup_duplicate_orders()
        
        logger.info("Starting main trading loop")
        
        try:
            while self.is_running:
                try:
                    now = datetime.now()
                    logger.info(f"\n{'='*60}")
                    logger.info(f"CHECKING SIGNALS: {now}")
                    logger.info(f"{'='*60}")
                    
                    self.check_signals()
                    self.total_checks += 1
                    
                    # Manage open positions (scale-out + trailing)
                    self.manage_positions()
                    
                    # Periodic report every hour
                    if (datetime.now() - self.last_report_time).total_seconds() >= 3600:
                        self._periodic_report()
                        self.last_report_time = datetime.now()
                    
                    # Economic data check every hour
                    if self.economic_alert_system and (datetime.now() - self.last_economic_check).total_seconds() >= self.economic_check_interval:
                        self._check_economic_alerts()
                        self.last_economic_check = datetime.now()
                    
                    # Wait for next check
                    logger.info(f"\nSleeping for {CHECK_INTERVAL} seconds...")
                    time.sleep(CHECK_INTERVAL)
                    
                except KeyboardInterrupt:
                    logger.info("Keyboard interrupt, shutting down")
                    break
                except Exception as e:
                    logger.error(f"Error in main loop: {e}")
                    import traceback
                    traceback.print_exc()
                    time.sleep(60)
        
        finally:
            self._final_report()
            self.disconnect()


def main():
    """Main entry point"""
    trader = RSILiveTrader()
    trader.run()


if __name__ == "__main__":
    main()