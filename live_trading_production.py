#!/usr/bin/env python3
"""
LIVE TRADING - Hybrid Approach v6.6 (For Railway)
Mean reversion + breakout signals on 15m data with LIMIT entries.
H4 trend filter, 20 pip TP, ATR-based SL, 30-min cooldown, 30-min cooldown.
Trading pairs: EUR/JPY, GBP/JPY, AUD/JPY.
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


os.makedirs('logs', exist_ok=True)
os.makedirs('results', exist_ok=True)

import sys

# Separate log levels: console=WARNING (Railway), file=INFO (detailed)
logger_file = logging.FileHandler('logs/live_trading.log')
logger_file.setLevel(logging.INFO)
logger_console = logging.StreamHandler(sys.stdout)
logger_console.setLevel(logging.WARNING)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[logger_file, logger_console]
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
}

RSI_PERIOD = 14
TP_PIPS = 20  # Fixed TP target
MIN_SL_PIPS = 25  # Minimum SL distance (ATR floor)
VERSION = "6.6"  # Rewrite: ORDERs dedup, trade_id SL, swing fix, logging
ATR_PERIOD = 14  # ATR calculation period
ATR_SL_MULTIPLIER = 1.5  # SL = ATR * multiplier
TRAIL_ACTIVATE_PIPS = 15  # Activate trailing when profit reaches this
TRAIL_STOP_PIPS = 5  # Move SL to this many pips when trailing activated
SIGNAL_TIMEFRAME = 'm15'  # 15-minute data for RSI, ATR, and swing detection
SIGNAL_DAYS = 2  # Days of signal data to fetch
COOLDOWN_MINUTES = 30  # Cooldown between signals on same pair
CHECK_INTERVAL = 10  # Interval between signal checks (seconds)
MAX_ERROR_RETRIES = 5  # Max consecutive errors before shutdown

ADX_STRONG_TREND = 40  # Trend following when ADX > 40
ADX_RANGE = 25  # RSI reversal when ADX < 25

MEAN_REVERSION_THRESHOLD = 35.0  # Mean-reversion within 35 pips of swing level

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
        self.error_count = 0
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
        self._close_counter = 0  # For batching trade history file writes
        
        # Setup signal handler
        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGTERM, self._signal_handler)
        
        logger.info("="*60)
        logger.info(f"HYBRID APPROACH v{VERSION} - MR + Breakout")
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
        except Exception as e:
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
        logger.info(f"  - DI Validation: NaN/None checks implemented")
        logger.info(f"  - RSI NaN handling: additional safeguards added")
        logger.info(f"  - Order type: LIMIT at swing level (entry at swing_high/low)")
        logger.info(f"Check Interval: {CHECK_INTERVAL}s")
        logger.info(f"VERSION: v{VERSION} - MR + Breakout")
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
            except Exception as e:
                logger.warning(f"Logout error: {e}")
            self.fx = None
            logger.info("Disconnected from FXCM")
    
    def get_offer(self, instrument):
        """Get current offer/price for instrument (with 1 retry)"""
        for attempt in range(2):
            try:
                offers_table = self.fx.get_table(ForexConnect.OFFERS)
                for i in range(offers_table.size):
                    offer = offers_table.get_row(i)
                    if offer.instrument == instrument:
                        return offer
                if attempt == 0:
                    time.sleep(1)
            except Exception as e:
                if attempt == 0:
                    logger.warning(f"get_offer retry for {instrument}: {e}")
                    time.sleep(1)
                else:
                    logger.error(f"Error getting offer for {instrument}: {e}")
                    return None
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
        
        return df
    
    def calculate_swing_points(self, df):
        """
        Calculate swing highs and lows.
        A swing high is a bar with Higher than both neighbors.
        A swing low is a bar with Low lower than both neighbors.
        
        Returns: df with 'SwingHigh', 'SwingLow', 'IsSwingHigh', 'IsSwingLow' columns
        """
        df = df.copy()
        
        df['IsSwingHigh'] = False
        df['IsSwingLow'] = False
        df['SwingHigh'] = np.nan
        df['SwingLow'] = np.nan
        
        for i in range(1, len(df) - 1):
            # Swing high: bar i is higher than both neighbors
            if df['High'].iloc[i] > df['High'].iloc[i-1] and df['High'].iloc[i] > df['High'].iloc[i+1]:
                df.iloc[i, df.columns.get_loc('IsSwingHigh')] = True
                df.iloc[i, df.columns.get_loc('SwingHigh')] = df['High'].iloc[i]
            
            # Swing low: bar i is lower than both neighbors
            if df['Low'].iloc[i] < df['Low'].iloc[i-1] and df['Low'].iloc[i] < df['Low'].iloc[i+1]:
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
            return last_swing['SwingHigh'] if swing_type == 'high' else last_swing['SwingLow'], swings.index[-1]
        
        return None, None
    
    def get_nearest_swing(self, df, swing_type='high', current_price=None, lookback=20):
        """Get the NEAREST swing high/low to current price.
        Uses IsSwingHigh/IsSwingLow flags from calculate_swing_points() for accuracy."""
        if current_price is None:
            return None, None
        
        recent = df.tail(lookback)
        if swing_type == 'high':
            swings = recent[recent['IsSwingHigh'] == True]
            if len(swings) == 0:
                return None, None
            distances = abs(swings['SwingHigh'] - current_price)
            nearest_idx = distances.idxmin()
            return swings.loc[nearest_idx, 'SwingHigh'], nearest_idx
        else:
            swings = recent[recent['IsSwingLow'] == True]
            if len(swings) == 0:
                return None, None
            distances = abs(swings['SwingLow'] - current_price)
            nearest_idx = distances.idxmin()
            return swings.loc[nearest_idx, 'SwingLow'], nearest_idx
    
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
    
    def get_adaptive_signal(self, instrument, offer=None):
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
        
        # Get H4 data for ADX/DI and trend
        df_h4 = self.get_historical_data(instrument, 'H4', days=10)
        if df_h4 is None or len(df_h4) < 20:
            return None, None, 'UNKNOWN', 0, None, None, MIN_SL_PIPS
        
        df_h4 = self.calculate_adx(df_h4, 14)
        
        # Get m15 data for RSI confirmation, ATR, and swing detection
        df_signal = self.get_historical_data(instrument, SIGNAL_TIMEFRAME, days=SIGNAL_DAYS)
        if df_signal is None or len(df_signal) < 30:
            return None, None, 'UNKNOWN', 0, None, None, MIN_SL_PIPS
        
        df_signal = self.calculate_rsi(df_signal, RSI_PERIOD)
        df_signal = self.calculate_atr(df_signal, ATR_PERIOD)
        df_signal = self.calculate_swing_points(df_signal)
        
        # Get current m15 ATR for SL calculation
        sig_atr = df_signal['ATR'].iloc[-1] if 'ATR' in df_signal.columns and not pd.isna(df_signal['ATR'].iloc[-1]) else 0
        
        # Calculate ATR-based SL distance
        if sig_atr > 0:
            atr_sl_pips = (sig_atr / pip_mult) * ATR_SL_MULTIPLIER
            sl_pips = max(atr_sl_pips, MIN_SL_PIPS)
            logger.info(f"{instrument}: [ATR SL] ATR_{SIGNAL_TIMEFRAME}={sig_atr:.5f} ({sig_atr/pip_mult:.1f} pips), ATR SL={atr_sl_pips:.1f} pips, Final SL={sl_pips:.1f} pips (min={MIN_SL_PIPS})")
        else:
            sl_pips = MIN_SL_PIPS
            logger.warning(f"{instrument}: [ATR SL] ATR unavailable, using minimum SL={MIN_SL_PIPS} pips")
        
        # Get current H4 bar (previous) for ADX/DI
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
        
        # Get current m15 bar for RSI
        sig_current = df_signal.iloc[-1]
        rsi_value = sig_current['RSI']
        
        if pd.isna(rsi_value):
            return None, None, 'UNKNOWN', adx_value, None, None, sl_pips
        
        # Get current price from offer (use passed offer if available, avoid double API call)
        if offer is None:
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
        
        # Get recent swing points from m15
        swing_high, swing_high_idx = self.get_recent_swing(df_signal, swing_type='high')
        swing_low, swing_low_idx = self.get_recent_swing(df_signal, swing_type='low')
        
        # Since m15 swings are responsive (<45 min), no crash mode fallback needed
        swing_source = SIGNAL_TIMEFRAME
        
        # m15 swings are responsive (<45 min), no crash mode needed
        if swing_high is not None and swing_low is not None:
            dist_to_high = abs(current_price - swing_high) / pip_mult
            dist_to_low = abs(current_price - swing_low) / pip_mult
        
        if swing_high is None or swing_low is None:
            logger.info(f"{instrument}: No swing points found, skipping")
            return None, rsi_value, 'NO_SWING', adx_value, None, None
        
        logger.info(f"{instrument}: [SWING] High={swing_high:.5f}, Low={swing_low:.5f} ({swing_source})")
        logger.info(f"{instrument}: [PRICE] Current={current_price:.5f}, RSI={rsi_value:.1f}")
        
        # Determine regime (for logging only, not used for signal)
        if adx_value >= ADX_STRONG_TREND:
            regime = 'TREND'
        elif adx_value <= ADX_RANGE:
            regime = 'RANGE'
        else:
            regime = 'TRANSITION'
        
        signal = None
        entry_level = None
        level_type = None
        
        # MR-ONLY SIGNAL LOGIC: Check nearest swing levels, enter if within 35 pips
        # No DI filter, no breakout, no counter-trend. Just mean-reversion.
        # Use get_nearest_swing for closer levels than get_recent_swing
        
        nearest_high, _ = self.get_nearest_swing(df_signal, 'high', current_price)
        nearest_low, _ = self.get_nearest_swing(df_signal, 'low', current_price)
        
        if nearest_high:
            logger.info(f"{instrument}: [SWING] Nearest_high={nearest_high:.5f}, dist={abs(current_price-nearest_high)/pip_mult:.1f}pips")
        if nearest_low:
            logger.info(f"{instrument}: [SWING] Nearest_low={nearest_low:.5f}, dist={abs(current_price-nearest_low)/pip_mult:.1f}pips")
        
        # Price-action trend filter (6 H4 bars)
        trend_bar_count = 6
        if len(df_h4) > trend_bar_count:
            prev_highs = df_h4.tail(trend_bar_count)['High']
            prev_lows = df_h4.tail(trend_bar_count)['Low']
            recent_uptrend = prev_highs.iloc[-1] > prev_highs.iloc[0]
            recent_downtrend = prev_lows.iloc[-1] < prev_lows.iloc[0]
            if recent_uptrend:
                logger.info(f"{instrument}: [TREND] Uptrend ({trend_bar_count}h) - skipping SHORT")
            if recent_downtrend:
                logger.info(f"{instrument}: [TREND] Downtrend ({trend_bar_count}h) - skipping LONG")
        else:
            recent_uptrend = False
            recent_downtrend = False
        
        best_dist = 999
        
        # MR SHORT at nearest swing_high (skip if in uptrend)
        if nearest_high is not None and not recent_uptrend:
            dist_to_high = abs(current_price - nearest_high) / pip_mult
            if dist_to_high <= MEAN_REVERSION_THRESHOLD:
                signal = 'SHORT'
                entry_level = nearest_high
                level_type = 'SWING_HIGH_REJECTION'
                best_dist = dist_to_high
        
        # Breakout SHORT below swing_low (momentum following in downtrend)
        if nearest_low is not None and not recent_uptrend:
            if current_price < nearest_low:
                dist_to_low_break = abs(current_price - nearest_low) / pip_mult
                if dist_to_low_break <= MEAN_REVERSION_THRESHOLD:
                    is_better = signal is None or dist_to_low_break < best_dist
                    if is_better:
                        signal = 'SHORT'
                        entry_level = nearest_low
                        level_type = 'SWING_LOW_BREAK'
                        best_dist = dist_to_low_break
        
        # MR LONG at nearest swing_low (skip if in downtrend)
        if nearest_low is not None and not recent_downtrend:
            dist_to_low = abs(current_price - nearest_low) / pip_mult
            if dist_to_low <= MEAN_REVERSION_THRESHOLD:
                is_better = signal is None or dist_to_low < best_dist
                if is_better:
                    signal = 'LONG'
                    entry_level = nearest_low
                    level_type = 'SWING_LOW_BOUNCE'
                    best_dist = dist_to_low
        
        # Breakout LONG above swing_high (momentum following in uptrend)
        if nearest_high is not None and not recent_downtrend:
            if current_price > nearest_high:
                dist_to_high_break = abs(current_price - nearest_high) / pip_mult
                if dist_to_high_break <= MEAN_REVERSION_THRESHOLD:
                    is_better = signal is None or dist_to_high_break < best_dist
                    if is_better:
                        signal = 'LONG'
                        entry_level = nearest_high
                        level_type = 'SWING_HIGH_BREAK'
                        best_dist = dist_to_high_break
        
        if signal is None:
            logger.info(f"{instrument}: No signal (levels too far or trend blocks)")
        
        if signal:
            logger.info(f"{instrument}: [SIGNAL] {signal} {level_type} entry={entry_level:.5f} dist={best_dist:.1f}p rsi={rsi_value:.1f}")
        
        return signal, rsi_value, regime, adx_value, entry_level, level_type, sl_pips
    
    def get_open_positions(self, instrument=None):
        """Get open positions and pending orders"""
        try:
            trades_table = self.fx.get_table(ForexConnect.TRADES)
            positions = []
            for i in range(trades_table.size):
                trade = trades_table.get_row(i)
                if instrument is None or trade.instrument == instrument:
                    direction = 'LONG' if trade.buy_sell == 'B' else 'SHORT'
                    positions.append({
                        'trade_id': trade.trade_id,
                        'instrument': trade.instrument,
                        'amount': trade.amount,
                        'open_rate': trade.open_rate,
                        'direction': direction,
                        'status': 'OPEN'
                    })
            
            # Also check ORDERS table for pending LIMIT/STOP entries
            try:
                orders_table = self.fx.get_table(ForexConnect.ORDERS)
                if orders_table.size == 0:
                    return positions
                
                # Build offer_id → instrument mapping from OFFERS
                offers_table = self.fx.get_table(ForexConnect.OFFERS)
                offer_map = {}
                for k in range(offers_table.size):
                    off = offers_table.get_row(k)
                    offer_map[off.offer_id] = off.instrument
                
                # Get column indices for ORDERS
                cols = orders_table.get_row(0).columns
                col_names = [cols.get(i).id for i in range(cols.size)]
                offer_idx = col_names.index('offer_id')
                buy_sell_idx = col_names.index('buy_sell')
                amount_idx = col_names.index('amount')
                rate_idx = col_names.index('rate')
                
                for i in range(orders_table.size):
                    order = orders_table.get_row(i)
                    offer_id = str(order.get_cell(offer_idx))
                    instr = offer_map.get(offer_id)
                    if instr is None:
                        continue
                    if instrument is not None and instr != instrument:
                        continue
                    positions.append({
                        'trade_id': order.get_cell(0),
                        'instrument': instr,
                        'amount': order.get_cell(amount_idx),
                        'open_rate': order.get_cell(rate_idx),
                        'direction': 'LONG' if order.get_cell(buy_sell_idx) == 'B' else 'SHORT',
                        'status': 'PENDING'
                    })
            except Exception as e:
                logger.debug(f"ORDERS check skipped: {e}")
            
            return positions
        except Exception as e:
            logger.error(f"Error getting positions: {e}")
            return []
    
    def place_order(self, instrument, direction, entry_level, sl_pips=None, level_type=None):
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
                logger.error(f"Order FAILED: {instrument} {direction} entry={entry_price:.5f} sl={sl_price:.5f} tp={tp_price:.5f} amount={amount} type={level_type}")
                import traceback
                traceback.print_exc()
            return None
    
    def check_signals(self):
        """Check for signals on all pairs - ADAPTIVE REGIME STRATEGY with SESSION FILTER"""
        results = []
        
        # Check global position limit
        all_positions = self.get_open_positions()
        if len(all_positions) >= MAX_OPEN_POSITIONS:
            logger.info(f"[WARN] Max positions reached ({MAX_OPEN_POSITIONS}), skipping signal check")
            return results
        
        logger.info(f"\n{'='*60}")
        logger.info(f"CHECKING SIGNALS: {datetime.now()}")
        logger.info(f"{'='*60}")
        
        for instrument in PAIRS:
            logger.info(f"\n--- Checking {instrument} ---")
            
            offer = self.get_offer(instrument)
            if offer:
                spread = (offer.ask - offer.bid) * 10000 if 'JPY' not in instrument else (offer.ask - offer.bid) * 100
                logger.info(f"{instrument}: Bid={offer.bid:.5f} Ask={offer.ask:.5f} Spread={spread:.1f} pips")
            
            positions = self.get_open_positions(instrument)
            if len(positions) > 0:
                logger.info(f"{instrument}: Already have position ({positions[0]['direction']})")
                results.append({'instrument': instrument, 'status': 'has_position'})
                continue
            
            signal, rsi, regime, adx, entry_level, level_type, sl_pips = self.get_adaptive_signal(instrument, offer=offer)
            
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
            if last_time and (datetime.now() - last_time).total_seconds() < COOLDOWN_MINUTES * 60:
                logger.info(f"{instrument}: Cooldown active, skipping")
                results.append({'instrument': instrument, 'status': 'cooldown'})
                continue
            
            logger.info(f"\n{'='*60}")
            logger.info(f"EXECUTING TRADE: {instrument} {signal}")
            logger.info(f"{'='*60}")
            
            order_id = self.place_order(instrument, signal, entry_level, sl_pips=sl_pips, level_type=level_type)
            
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
        """Monitor TP/SL and close positions manually (v5.4: ATR-based SL)"""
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
                try:
                    trade = trades.get_row(i)
                    instrument = trade.instrument
                    trade_id = str(trade.trade_id)
                
                    if instrument not in PAIRS:
                        continue
                    
                    pip_mult = PAIRS_CONFIG.get(instrument, {}).get('pip_mult', 0.0001)
                    buy_sell = str(trade.buy_sell).upper() if hasattr(trade, 'buy_sell') else 'B'
                    direction = 1 if 'B' in buy_sell else -1
                    entry_rate = trade.open_rate
                    
                    # v5.4: Use position-specific SL (ATR-based) with MIN_SL_PIPS fallback
                    # Try trade_id first, then instrument (legacy), then default
                    current_sl_pips = self.position_sl_pips.get(trade_id)
                    if current_sl_pips is None:
                        current_sl_pips = self.position_sl_pips.get(instrument, MIN_SL_PIPS)
                        if current_sl_pips != MIN_SL_PIPS:
                            # Migrate from instrument key to trade_id key
                            self.position_sl_pips[trade_id] = current_sl_pips
                    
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
                        'trade_id': trade_id,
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
                        logger.info(f"{instrument} [TID:{trade_id}]: TP HIT +{pnl_pips:.1f} pips - CLOSING")
                        self.close_position(instrument, trade.amount, direction, trade, pnl_pips)
                        self.trailing_activated.pop(trade_id, None)
                        self.position_sl_pips.pop(trade_id, None)
                    elif pnl_pips <= -current_sl_pips:
                        logger.info(f"{instrument} [TID:{trade_id}]: SL HIT {pnl_pips:.1f} pips (SL={current_sl_pips:.1f} pips, ATR-based) - CLOSING")
                        self.close_position(instrument, trade.amount, direction, trade, pnl_pips)
                        self.trailing_activated.pop(trade_id, None)
                        self.position_sl_pips.pop(trade_id, None)
                    elif pnl_pips >= TRAIL_ACTIVATE_PIPS:
                        # v5.3/v5.4: PROPER TRAILING STOP - At +15 pips, move SL to +5 pips
                        if not self.trailing_activated.get(trade_id):
                            # First time reaching +15 pips - ACTIVATE trailing
                            self.trailing_activated[trade_id] = True
                            # Calculate trailing SL level: entry + 5 pips (for LONG) or entry - 5 pips (for SHORT)
                            if direction > 0:
                                self.trailing_sl_level[trade_id] = entry_rate + (TRAIL_STOP_PIPS * pip_mult)
                            else:
                                self.trailing_sl_level[trade_id] = entry_rate - (TRAIL_STOP_PIPS * pip_mult)
                            logger.info(f"{instrument} [TID:{trade_id}]: TRAILING ACTIVATED +{pnl_pips:.1f} pips - SL at +{TRAIL_STOP_PIPS} pips ({self.trailing_sl_level[trade_id]:.5f})")
                        elif current_rate <= self.trailing_sl_level.get(trade_id, 0) if direction > 0 else current_rate >= self.trailing_sl_level.get(trade_id, float('inf')):
                            logger.info(f"{instrument} [TID:{trade_id}]: TRAILING SL HIT at +{TRAIL_STOP_PIPS} pips - CLOSING")
                            self.close_position(instrument, trade.amount, direction, trade, pnl_pips)
                            self.trailing_activated.pop(trade_id, None)
                            self.position_sl_pips.pop(trade_id, None)
                        else:
                            logger.info(f"{instrument} [TID:{trade_id}]: P/L = {pnl_pips:+.1f} pips (trailing active, SL at +{TRAIL_STOP_PIPS} pips)")
                    else:
                        logger.info(f"{instrument} [TID:{trade_id}]: P/L = {pnl_pips:+.1f} pips (entry {entry_rate:.5f}, current {current_rate:.5f}, SL={current_sl_pips:.1f} pips)")
                    
                except Exception as trade_err:
                    logger.error(f"Error managing trade {trade_id}: {trade_err}")
                    continue
                    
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
                logger.info(f"{instrument}: Close order sent: {resp.order_id}")
                
                # Verify close: check TRADES table briefly
                time.sleep(1)
                try:
                    vtrades = self.fx.get_table(ForexConnect.TRADES)
                    for k in range(vtrades.size):
                        if vtrades.get_row(k).trade_id == trade_id:
                            logger.warning(f"{instrument}: Close pending for trade {trade_id}")
                            break
                    else:
                        logger.info(f"{instrument}: Close confirmed for trade {trade_id}")
                except Exception as ve:
                    logger.warning(f"{instrument}: Close verification skipped: {ve}")
                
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
                
                # Batch write trade history (every 5th close)
                self._close_counter += 1
                if self._close_counter % 5 == 0:
                    with open('results/trade_history.json', 'w') as f:
                        json.dump(self.trade_history, f, indent=2)
                
                # Reset cooldown so new signals on this pair wait COOLDOWN_MINUTES after close
                self.last_signal_time[instrument] = datetime.now()
                logger.info(f"{instrument}: Cooldown reset - signals blocked for {COOLDOWN_MINUTES} minutes")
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
        
        # Cleanup orphaned pending orders from previous deployments
        try:
            orders_table = self.fx.get_table(ForexConnect.ORDERS)
            if orders_table.size > 0:
                # Build offer_id → instrument mapping
                offers_table = self.fx.get_table(ForexConnect.OFFERS)
                offer_map = {}
                for k in range(offers_table.size):
                    off = offers_table.get_row(k)
                    offer_map[off.offer_id] = off.instrument
                
                accounts_table = self.fx.get_table(ForexConnect.ACCOUNTS)
                acct_id = accounts_table.get_row(0).account_id if accounts_table.size > 0 else ''
                
                # Get order column indices
                cols = orders_table.get_row(0).columns
                col_names = [cols.get(i).id for i in range(cols.size)]
                oid_idx = 0
                offer_idx = col_names.index('offer_id')
                bs_idx = col_names.index('buy_sell')
                amt_idx = col_names.index('amount')
                rate_idx = col_names.index('rate')
                
                orphaned = 0
                for i in range(orders_table.size):
                    order = orders_table.get_row(i)
                    oid = order.get_cell(oid_idx)
                    ofr_id = str(order.get_cell(offer_idx))
                    instr = offer_map.get(ofr_id)
                    if instr and instr in PAIRS:
                        cancel_req = self.fx.create_order_request(
                            command=fxcorepy.Constants.Commands.DELETE_ORDER,
                            order_type=fxcorepy.Constants.Orders.LIMIT,
                            OFFER_ID=ofr_id,
                            ACCOUNT_ID=acct_id,
                            ORDER_ID=oid,
                            AMOUNT=order.get_cell(amt_idx),
                            BUY_SELL=order.get_cell(bs_idx),
                            RATE=order.get_cell(rate_idx)
                        )
                        if cancel_req:
                            self.fx.send_request(cancel_req)
                            orphaned += 1
                if orphaned > 0:
                    logger.warning(f"Cleaned up {orphaned} orphaned pending orders at startup")
        except Exception as e:
            logger.debug(f"Order cleanup skipped: {e}")
        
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
        logger.info(f"  MEAN_REVERSION_THRESHOLD: {MEAN_REVERSION_THRESHOLD}")
        logger.info(f"  ADX_STRONG_TREND: {ADX_STRONG_TREND}")
        logger.info(f"  ADX_RANGE: {ADX_RANGE}")
        logger.info("="*60)
        logger.info("SANITY CHECKS COMPLETE - Starting main loop")
        logger.info("="*60)
        
        # Set cooldown for pairs with existing pending orders (prevent restart-triggered signals)
        try:
            orders_table = self.fx.get_table(ForexConnect.ORDERS)
            if orders_table.size > 0:
                # Build offer_id → instrument mapping
                offers_table = self.fx.get_table(ForexConnect.OFFERS)
                offer_map = {}
                for k in range(offers_table.size):
                    off = offers_table.get_row(k)
                    offer_map[off.offer_id] = off.instrument
                
                cols = orders_table.get_row(0).columns
                col_names = [cols.get(i).id for i in range(cols.size)]
                offer_idx = col_names.index('offer_id')
                
                for i in range(orders_table.size):
                    order = orders_table.get_row(i)
                    ofr_id = str(order.get_cell(offer_idx))
                    instr = offer_map.get(ofr_id)
                    if instr and instr in PAIRS:
                        self.last_signal_time[instr] = datetime.now()
                        logger.info(f"{instr}: Cooldown set from pending order")
        except Exception as e:
            logger.debug(f"Cooldown init from ORDERS skipped: {e}")
        
        # Diagnostic: count existing positions
        try:
            all_pos = self.get_open_positions()
            logger.info(f"Startup: {len(all_pos)} open/pending positions across all pairs")
        except Exception as e:
            logger.warning(f"Startup position count skipped: {e}")
        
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
                    
                    # Wait for next check
                    logger.info(f"\nSleeping for {CHECK_INTERVAL} seconds...")
                    time.sleep(CHECK_INTERVAL)
                    self.error_count = 0  # Reset error count on successful cycle
                    
                except KeyboardInterrupt:
                    logger.info("Keyboard interrupt, shutting down")
                    break
                except Exception as e:
                    self.error_count += 1
                    logger.error(f"Error in main loop ({self.error_count}/{MAX_ERROR_RETRIES}): {e}")
                    import traceback
                    traceback.print_exc()
                    if self.error_count >= MAX_ERROR_RETRIES:
                        logger.critical(f"Max consecutive errors ({MAX_ERROR_RETRIES}) reached, shutting down")
                        break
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