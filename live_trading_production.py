#!/usr/bin/env python3
"""
LIVE TRADING - Breakout Strategy v6.29 (For Railway)
M5 swing break as primary signal (v78) — direct MARKET entry.
H1/H4 used as filter layers only. No LIMIT orders, no pending system.
H4 DI trend filter, 20 pip TP, fixed 20 pip SL, 30-min cooldown.
Trading pairs: EUR/JPY, GBP/JPY, AUD/JPY, USD/JPY.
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

from forexconnect import ForexConnect, fxcorepy
import pandas as pd
import numpy as np


os.makedirs('logs', exist_ok=True)
os.makedirs('results', exist_ok=True)

# Separate log levels: console=INFO (Railway), file=INFO (detailed)
logger_file = logging.FileHandler('logs/live_trading.log')
logger_file.setLevel(logging.INFO)
logger_console = logging.StreamHandler(sys.stdout)
logger_console.setLevel(logging.INFO)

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
        'breakout_conf_pips': 1.5,  # Baseline (v6.17): 51% fill rate, 5299 wins/4yr
    },
    'GBP/JPY': {
        'pip_mult': 0.01,
        'max_spread': 3.0,
        'breakout_conf_pips': 1.5,  # Baseline (v6.17): same profile as EUR/JPY
    },
    'AUD/JPY': {
        'pip_mult': 0.01,
        'max_spread': 3.0,
        'breakout_conf_pips': 5.0,  # Baseline (v6.17): higher conf needed for AUD/JPY
    },
    'USD/JPY': {
        'pip_mult': 0.01,
        'max_spread': 3.0,
        'breakout_conf_pips': 7.0,  # H1 analysis (5yr): 81.8% WR at 7.0p
    },
}

RSI_PERIOD = 14
TP_PIPS = 20  # Fixed TP target
MIN_SL_PIPS = 20  # Fixed SL distance
VERSION = "79d"  # v79c + NY LONG block + JPY correlation guard
ATR_PERIOD = 14  # ATR calculation period
BREAKOUT_CONFIRMATION_PIPS = 1.5  # Min breakout distance (pips beyond swing level) for BO entries
LEVEL_COOLDOWN_HOURS = 4  # Block re-entry at same BO level for this many hours (prevents refire)
SIGNAL_TIMEFRAME = 'H1'  # 1-hour data for RSI, ATR, and swing detection
SIGNAL_DAYS = 5  # Days of signal data to fetch
COOLDOWN_MINUTES = 30  # Cooldown between signals on same pair
CHECK_INTERVAL = 10  # Interval between signal checks (seconds)
M5_MIN_BREAK_VOLUME = 500  # v73: Minimum M5 bar tick volume for a valid break
M15_SWING_LOOKBACK = 16    # v79: M15 swing detection lookback (16 bars = 4 hours)
MAX_ERROR_RETRIES = 5  # Max consecutive errors before shutdown

ADX_STRONG_TREND = 40  # Trend following when ADX > 40
ADX_RANGE = 25  # RSI reversal when ADX < 25

MEAN_REVERSION_THRESHOLD = 35.0  # Max BO entry distance from swing level (pips)

TREND_FILTER = 'h4_di'  # Trend filter mode: 'h1_6bar' (6-bar H1 close), 'h4_di' (H4 DI cross), 'consensus' (both)
DI_THRESHOLD = 3.0  # Minimum DI+/DI- difference to confirm H4 trend direction

USER_ID = os.environ.get('FXCM_USER_ID', 'D103537483')
PASSWORD = os.environ.get('FXCM_PASSWORD', 'gUy7p')
URL = os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp')
CONNECTION = os.environ.get('FXCM_CONNECTION', 'Demo')

PAIRS = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY', 'USD/JPY']
MAX_OPEN_POSITIONS = 4  # Global max positions limit


class RSILiveTrader:
    """
    Hybrid MR + BO strategy on H1 data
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
        
        # v5.4: ATR-based SL tracking per position
        self.position_sl_pips = {}  # {instrument: sl_pips_value}
        self._processed_bar = set()  # Track processed H1 bars -> one signal per bar
        self._signal_fired_this_cycle = False  # Correlation filter: only 1 trade per cycle
        self.exhausted_bo_levels = {}  # {instrument: [(entry_level, expiry_time)]} -- same-level refire guard
        
        # Setup signal handler
        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGTERM, self._signal_handler)
        
        logger.info("="*60)
        logger.info(f"BO-ONLY STRATEGY v{VERSION} - MR Paths Removed")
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
        logger.info(f"Strategy: M5 Primary (v78 — M5 swing break → direct MARKET)")
        logger.info(f"  - Fixed SL: {MIN_SL_PIPS} pips")
        logger.info(f"  - Fixed TP: {TP_PIPS} pips")
        logger.info(f"  - M5 break check: recent (≤3 bars) + volume > {M5_MIN_BREAK_VOLUME}")
        logger.info(f"  - Order type: MARKET only (no LIMIT)")
        logger.info(f"  - Filters: H4 DI trend, H1 6-bar trend, P1 distance, RSI gates")
        logger.info(f"Check Interval: {CHECK_INTERVAL}s")
        logger.info(f"VERSION: v{VERSION} - BO-Only (MR Removed)")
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
                'BidLow': 'Low',
                'Volume': 'Volume'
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
        
        # v74: Trailing-edge detection — last bar can be a swing
        if len(df) >= 3:
            last = len(df) - 1
            if df['High'].iloc[last] > df['High'].iloc[last - 1]:
                df.iloc[last, df.columns.get_loc('IsSwingHigh')] = True
                df.iloc[last, df.columns.get_loc('SwingHigh')] = df['High'].iloc[last]
            if df['Low'].iloc[last] < df['Low'].iloc[last - 1]:
                df.iloc[last, df.columns.get_loc('IsSwingLow')] = True
                df.iloc[last, df.columns.get_loc('SwingLow')] = df['Low'].iloc[last]
        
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
    
    def _is_m15_low_broken(self, instrument, df_m5):
        """
        v79: Check if nearest M15 swing low (4h lookback) has been broken below.
        Used to filter SHORT signals. If M15 hasn't confirmed a downtrend, block SHORT.
        Returns: True if broken or unknown (allow), False if unbroken (block).
        """
        try:
            df_m15 = df_m5.resample('15min').agg({
                'Open': 'first', 'High': 'max', 'Low': 'min', 'Close': 'last', 'Volume': 'sum'
            }).dropna()

            if len(df_m15) < M15_SWING_LOOKBACK * 2 + 1:
                return True

            lookback = M15_SWING_LOOKBACK
            swing_times = []
            swing_vals = []

            for i in range(lookback, len(df_m15) - lookback):
                is_low = True
                for j in range(i - lookback, i):
                    if df_m15['Low'].iloc[j] < df_m15['Low'].iloc[i]:
                        is_low = False
                        break
                if is_low:
                    for j in range(i + 1, i + lookback + 1):
                        if df_m15['Low'].iloc[j] < df_m15['Low'].iloc[i]:
                            is_low = False
                            break
                if is_low:
                    swing_times.append(df_m15.index[i])
                    swing_vals.append(df_m15['Low'].iloc[i])

            if len(swing_times) == 0:
                return True

            current_time = df_m5.index[-1]
            nearest_time = None
            nearest_val = None

            for t, v in zip(swing_times, swing_vals):
                if t <= current_time:
                    nearest_time = t
                    nearest_val = v

            if nearest_time is None:
                return True

            after = df_m15.loc[nearest_time:]
            if len(after) <= 1:
                return True

            broken = after['Low'].min() < nearest_val

            if broken:
                logger.debug(f"{instrument}: [M15 LOW] Swing {nearest_val:.5f} BROKEN")
            else:
                logger.info(f"{instrument}: [M15 LOW] Swing {nearest_val:.5f} UNBROKEN - blocking SHORT")

            return broken

        except Exception as e:
            logger.warning(f"{instrument}: [M15 LOW] Error: {e} - defaulting to allow")
            return True

    def _is_m15_high_broken(self, instrument, df_m5):
        """
        v79: Check if nearest M15 swing high (4h lookback) has been broken above.
        Used to filter LONG signals. If M15 hasn't confirmed an uptrend, block LONG.
        Returns: True if broken or unknown (allow), False if unbroken (block).
        """
        try:
            df_m15 = df_m5.resample('15min').agg({
                'Open': 'first', 'High': 'max', 'Low': 'min', 'Close': 'last', 'Volume': 'sum'
            }).dropna()

            if len(df_m15) < M15_SWING_LOOKBACK * 2 + 1:
                return True

            lookback = M15_SWING_LOOKBACK
            swing_times = []
            swing_vals = []

            for i in range(lookback, len(df_m15) - lookback):
                is_high = True
                for j in range(i - lookback, i):
                    if df_m15['High'].iloc[j] > df_m15['High'].iloc[i]:
                        is_high = False
                        break
                if is_high:
                    for j in range(i + 1, i + lookback + 1):
                        if df_m15['High'].iloc[j] > df_m15['High'].iloc[i]:
                            is_high = False
                            break
                if is_high:
                    swing_times.append(df_m15.index[i])
                    swing_vals.append(df_m15['High'].iloc[i])

            if len(swing_times) == 0:
                return True

            current_time = df_m5.index[-1]
            nearest_time = None
            nearest_val = None

            for t, v in zip(swing_times, swing_vals):
                if t <= current_time:
                    nearest_time = t
                    nearest_val = v

            if nearest_time is None:
                return True

            after = df_m15.loc[nearest_time:]
            if len(after) <= 1:
                return True

            broken = after['High'].max() > nearest_val

            if broken:
                logger.debug(f"{instrument}: [M15 HIGH] Swing {nearest_val:.5f} BROKEN")
            else:
                logger.info(f"{instrument}: [M15 HIGH] Swing {nearest_val:.5f} UNBROKEN - blocking LONG")

            return broken

        except Exception as e:
            logger.warning(f"{instrument}: [M15 HIGH] Error: {e} - defaulting to allow")
            return True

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
        M5 swing break as primary signal (v78).
        
        Layers:
        1. H4 DI trend filter → block_short/block_long
        2. H1 P1 distance / 6-bar trend / RSI gates → filter only
        3. M5 swing break check → direct MARKET entry
        
        Check: find most recent unbroken M5 swing in last 36 bars.
        If just broken (≤3 bars since break) with volume > M5_MIN_BREAK_VOLUME → signal.
        
        Returns: (signal, rsi_value, regime, adx_value, entry_level, level_type, sl_pips, use_market_order)
        """
        logger.debug(f"{instrument}: [HYBRID v{VERSION}] get_adaptive_signal called")
        
        pip_mult = PAIRS_CONFIG.get(instrument, {}).get('pip_mult', 0.0001)
        breakout_conf = PAIRS_CONFIG.get(instrument, {}).get('breakout_conf_pips', BREAKOUT_CONFIRMATION_PIPS)
        
        # Get H4 data for ADX/DI and trend
        df_h4 = self.get_historical_data(instrument, 'H4', days=10)
        if df_h4 is None or len(df_h4) < 20:
            return None, None, 'UNKNOWN', 0, None, None, MIN_SL_PIPS, False
        
        df_h4 = self.calculate_adx(df_h4, 14)
        
        # H4 DI directional preference -- blocking filter for BO signals
        di_pos = df_h4['DI+'].iloc[-1] if 'DI+' in df_h4.columns else 0
        di_neg = df_h4['DI-'].iloc[-1] if 'DI-' in df_h4.columns else 0
        di_valid = not (pd.isna(di_pos) or pd.isna(di_neg) or di_pos == 0 or di_neg == 0)
        if di_valid:
            h4_di_bullish = di_pos > di_neg
        else:
            h4_di_bullish = False  # Don't filter if DI data is invalid

        # Determine block_short/block_long from H4 DI trend
        if di_valid:
            block_short = not h4_di_bullish  # Only allow SHORT when H4 is bearish
            block_long = h4_di_bullish       # Only allow LONG when H4 is bullish
            if abs(di_pos - di_neg) < DI_THRESHOLD:
                block_short = block_long = False  # Below threshold — don't block
        else:
            block_short = block_long = False
        
        # Get H1 data for RSI confirmation, ATR, and swing detection
        df_signal = self.get_historical_data(instrument, SIGNAL_TIMEFRAME, days=SIGNAL_DAYS)
        if df_signal is None or len(df_signal) < 30:
            return None, None, 'UNKNOWN', 0, None, None, MIN_SL_PIPS, False
        
        df_signal = self.calculate_rsi(df_signal, RSI_PERIOD)
        df_signal = self.calculate_atr(df_signal, ATR_PERIOD)
        df_signal = self.calculate_swing_points(df_signal)
        
        # Get current H1 ATR for logging (NOT used for SL - fixed at MIN_SL_PIPS)
        sig_atr = df_signal['ATR'].iloc[-1] if 'ATR' in df_signal.columns and not pd.isna(df_signal['ATR'].iloc[-1]) else 0
        
        # Fixed SL = MIN_SL_PIPS (25). ATR-based SL was tested and rejected (PF 0.97 vs 2.75)
        sl_pips = MIN_SL_PIPS
        
        # Log ATR for reference only
        if sig_atr > 0:
            atr_pips = sig_atr / pip_mult
            logger.info(f"{instrument}: [ATR] ATR_{SIGNAL_TIMEFRAME}={sig_atr:.5f} ({atr_pips:.1f} pips) - SL fixed at {MIN_SL_PIPS}p (ATR-based SL rejected)")
        else:
            logger.warning(f"{instrument}: [ATR] ATR unavailable - SL fixed at {MIN_SL_PIPS}p")
        
        # Get current H4 bar (previous) for ADX/DI
        h4_previous = df_h4.iloc[-2]
        adx_value = h4_previous['ADX'] if not pd.isna(h4_previous['ADX']) else 0
        
        # Get DI values
        raw_plus_di = h4_previous.get('PLUS_DI', None)
        raw_minus_di = h4_previous.get('MINUS_DI', None)
        
        # Check if DI values are invalid
        if raw_plus_di is None or raw_minus_di is None or pd.isna(raw_plus_di) or pd.isna(raw_minus_di):
            logger.warning(f"{instrument}: [DI INVALID] DI values are NaN/None - skipping signal")
            return None, None, 'INVALID_DI', adx_value, None, None, sl_pips, False
        
        plus_di = h4_previous['PLUS_DI'] if 'PLUS_DI' in h4_previous and not pd.isna(h4_previous['PLUS_DI']) else 0
        minus_di = h4_previous['MINUS_DI'] if 'MINUS_DI' in h4_previous and not pd.isna(h4_previous['MINUS_DI']) else 0
        
        if plus_di == 0 and minus_di == 0:
            logger.warning(f"{instrument}: [DI INVALID] Both DI values are 0 - skipping signal")
            return None, None, 'INVALID_DI', adx_value, None, None, sl_pips, False
        
        logger.info(f"{instrument}: [DI] +DI={plus_di:.2f}, -DI={minus_di:.2f}")
        
        # Get current m15 bar for RSI
        sig_current = df_signal.iloc[-1]
        rsi_value = sig_current['RSI']
        
        if pd.isna(rsi_value):
            return None, None, 'UNKNOWN', adx_value, None, None, sl_pips, False
        
        # Get current price from offer (use passed offer if available, avoid double API call)
        if offer is None:
            offer = self.get_offer(instrument)
        if offer is None:
            return None, rsi_value, 'UNKNOWN', adx_value, None, None, sl_pips, False
        
        current_price = float(offer.bid)
        
        # Calculate distance to nearest swing levels (for P1 filter)
        nearest_high_pre, _ = self.get_nearest_swing(df_signal, 'high', current_price)
        nearest_low_pre, _ = self.get_nearest_swing(df_signal, 'low', current_price)
        
        # P1: Skip 0-5 pip danger zone - signals too close to swing level have lowest WR
        if nearest_high_pre is not None:
            dist_to_high_pips = abs(current_price - nearest_high_pre) / pip_mult
            if dist_to_high_pips < 2:
                logger.info(f"{instrument}: P1 filtered - distance {dist_to_high_pips:.1f}p < 2p from high")
                return None, None, 'UNKNOWN', 0, None, None, MIN_SL_PIPS, False
        if nearest_low_pre is not None:
            dist_to_low_pips = abs(current_price - nearest_low_pre) / pip_mult
            if dist_to_low_pips < 2:
                logger.info(f"{instrument}: P1 filtered - distance {dist_to_low_pips:.1f}p < 2p from low")
                return None, None, 'UNKNOWN', 0, None, None, MIN_SL_PIPS, False
        
        # Check spread
        spread = (offer.ask - offer.bid) / pip_mult
        max_spread = PAIRS_CONFIG.get(instrument, {}).get('max_spread', 3.0)
        if spread > max_spread * 2:
            logger.info(f"{instrument}: Spread too wide ({spread:.1f} pips), skipping")
            return None, rsi_value, 'WIDE_SPREAD', adx_value, None, None, sl_pips, False
        
        # Get recent swing points from H1
        swing_high, swing_high_idx = self.get_recent_swing(df_signal, swing_type='high')
        swing_low, swing_low_idx = self.get_recent_swing(df_signal, swing_type='low')
        
        # H1 swings are responsive, no crash mode fallback needed
        swing_source = SIGNAL_TIMEFRAME
        
        # H1 swings are responsive, no crash mode needed
        if swing_high is not None and swing_low is not None:
            dist_to_high = abs(current_price - swing_high) / pip_mult
            dist_to_low = abs(current_price - swing_low) / pip_mult
        
        if swing_high is None or swing_low is None:
            logger.info(f"{instrument}: No swing points found, skipping")
            return None, rsi_value, 'NO_SWING', adx_value, None, None, sl_pips, False
        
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
        
        # Check both BO signal paths (MR paths removed in v6.16)
        # Priority order below. First valid signal wins.
        # Uses get_nearest_swing for levels closer than get_recent_swing
        
        nearest_high, nearest_high_idx = self.get_nearest_swing(df_signal, 'high', current_price)
        nearest_low, nearest_low_idx = self.get_nearest_swing(df_signal, 'low', current_price)
        
        if nearest_high:
            logger.info(f"{instrument}: [SWING] Nearest_high={nearest_high:.5f}, dist={abs(current_price-nearest_high)/pip_mult:.1f}pips")
        if nearest_low:
            logger.info(f"{instrument}: [SWING] Nearest_low={nearest_low:.5f}, dist={abs(current_price-nearest_low)/pip_mult:.1f}pips")
        
        # Price-action trend filter (6 H1 bars -- same timeframe as entries)
        # Compare each bar's close to the first bar (catches trends that sequential counting misses)
        trend_bar_count = 6
        if len(df_signal) > trend_bar_count:
            closes = df_signal.tail(trend_bar_count)['Close'].values
            first_close = closes[0]
            above_first = sum(1 for c in closes[1:] if c > first_close)
            recent_uptrend = above_first >= 4
            recent_downtrend = above_first <= 2
            if recent_uptrend:
                logger.info(f"{instrument}: [TREND] Uptrend (6x H1) - skipping SHORT")
            if recent_downtrend:
                logger.info(f"{instrument}: [TREND] Downtrend (6x H1) - skipping LONG")
        else:
            recent_uptrend = False
            recent_downtrend = False
        
        # v78: M5 swing break as primary signal — direct MARKET entry
        # No H1 breakout, no pending system. Breaks detected immediately.
        use_market_order = False

        # NY LONG block (proven unprofitable: -3,760 pips in 1.3yr backtest)
        from datetime import datetime, timezone
        current_session = 'CLOSED'
        utc_hour = datetime.now(timezone.utc).hour
        if 0 <= utc_hour < 8:
            current_session = 'TOKYO'
        elif 8 <= utc_hour < 13:
            current_session = 'LONDON'
        elif 13 <= utc_hour < 21:
            current_session = 'NY'
        if current_session == 'NY':
            block_long = True
            logger.info(f"{instrument}: [SESSION] NY 21:00-05:00 MYT — blocking LONG")
        try:
            df_m5 = self.get_historical_data(instrument, 'm5', days=1)
        except Exception:
            df_m5 = None
        
        if df_m5 is not None and len(df_m5) >= 15:
            df_m5 = self.calculate_swing_points(df_m5)
            recent_m5 = df_m5.tail(36)
            
            # v79: M15 4h swing break filter — compute once before M5 loops
            m15_low_broken = self._is_m15_low_broken(instrument, df_m5)
            m15_high_broken = self._is_m15_high_broken(instrument, df_m5)
            
            # SHORT: find M5 swing low recently broken below
            if not block_short and rsi_value is not None and not pd.isna(rsi_value) and rsi_value < 60:
                m5_lows = recent_m5[recent_m5['IsSwingLow'] == True]
                for idx in reversed(m5_lows.index):
                    sw = m5_lows.loc[idx, 'SwingLow']
                    after_swing = df_m5.loc[idx:]
                    if after_swing['Low'].min() >= sw:
                        continue
                    broken_bars = after_swing[after_swing['Low'] < sw]
                    break_bar_idx = broken_bars.index[0]
                    bars_since = len(df_m5.loc[break_bar_idx:])
                    if bars_since > 3:
                        continue
                    break_vol = broken_bars.iloc[0].get('Volume', 0) or 0
                    if break_vol <= M5_MIN_BREAK_VOLUME:
                        logger.info(f"{instrument}: [M5 BREAK] SHORT swing {sw:.5f} broken (vol={break_vol} < {M5_MIN_BREAK_VOLUME}) - filtered")
                        continue
                    if not m15_low_broken:
                        logger.info(f"{instrument}: [M15 FILTER] SHORT blocked - M15 4h swing unbroken")
                        continue
                    signal = 'SHORT'
                    use_market_order = True
                    entry_level = sw
                    level_type = 'M5_SWING_BREAK'
                    logger.info(f"{instrument}: [M5 BREAK] SHORT - swing {sw:.5f} broken (vol={break_vol}), MARKET entry")
                    break
            
            # LONG: find M5 swing high recently broken above
            if not block_long and rsi_value is not None and not pd.isna(rsi_value) and rsi_value > 40 and not signal:
                m5_highs = recent_m5[recent_m5['IsSwingHigh'] == True]
                for idx in reversed(m5_highs.index):
                    sw = m5_highs.loc[idx, 'SwingHigh']
                    after_swing = df_m5.loc[idx:]
                    if after_swing['High'].max() <= sw:
                        continue
                    broken_bars = after_swing[after_swing['High'] > sw]
                    break_bar_idx = broken_bars.index[0]
                    bars_since = len(df_m5.loc[break_bar_idx:])
                    if bars_since > 3:
                        continue
                    break_vol = broken_bars.iloc[0].get('Volume', 0) or 0
                    if break_vol <= M5_MIN_BREAK_VOLUME:
                        logger.info(f"{instrument}: [M5 BREAK] LONG swing {sw:.5f} broken (vol={break_vol} < {M5_MIN_BREAK_VOLUME}) - filtered")
                        continue
                    if not m15_high_broken:
                        logger.info(f"{instrument}: [M15 FILTER] LONG blocked - M15 4h swing high unbroken")
                        continue
                    signal = 'LONG'
                    use_market_order = True
                    entry_level = sw
                    level_type = 'M5_SWING_BREAK'
                    logger.info(f"{instrument}: [M5 BREAK] LONG - swing {sw:.5f} broken (vol={break_vol}), MARKET entry")
                    break
        
        if signal is None:
            logger.info(f"{instrument}: No signal")
        
        if signal:
            logger.info(f"{instrument}: [SIGNAL] {signal} {level_type} entry={entry_level:.5f} rsi={rsi_value:.1f}")
        
        return signal, rsi_value, regime, adx_value, entry_level, level_type, sl_pips, use_market_order
    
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
            
            return positions
        except Exception as e:
            logger.error(f"Error getting positions: {e}")
            return []
    
    def place_order(self, instrument, direction, sl_pips=None, level_type=None, entry_level=None, use_market_order=False):
        """Place MARKET or LIMIT entry with TP/SL"""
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
            
            logger.info(f"  SL calculation: {sl_pips:.1f} pips (fixed)")
            
            # Safety-net: cancel any existing orders for this instrument
            # at FXCM before placing a new one (prevents orphan pileup)
            try:
                orders = self.fx.get_table(ForexConnect.ORDERS)
                if orders.size > 0:
                    cols = orders.get_row(0).columns
                    col_names = [cols.get(i).id for i in range(cols.size)]
                    oid_idx = col_names.index('order_id')
                    offer_idx = col_names.index('offer_id')
                    amt_idx = col_names.index('amount')
                    bs_idx = col_names.index('buy_sell')
                    rate_idx = col_names.index('rate')
                    acct_id = account.account_id
                    cancelled_orphans = 0
                    for j in range(orders.size):
                        o = orders.get_row(j)
                        if str(o.get_cell(offer_idx)) == str(offer.offer_id):
                            oid = str(o.get_cell(oid_idx))
                            cancel_req = self.fx.create_order_request(
                                command=fxcorepy.Constants.Commands.DELETE_ORDER,
                                order_type=fxcorepy.Constants.Orders.LIMIT,
                                OFFER_ID=str(offer.offer_id),
                                ACCOUNT_ID=acct_id,
                                ORDER_ID=oid,
                                AMOUNT=o.get_cell(amt_idx),
                                BUY_SELL=o.get_cell(bs_idx),
                                RATE=o.get_cell(rate_idx),
                            )
                            cancel_resp = self.fx.send_request(cancel_req)
                            if cancel_resp:
                                cancelled_orphans += 1
                    if cancelled_orphans > 0:
                        logger.warning(f"[SAFETY] Cancelled {cancelled_orphans} existing order(s) for {instrument} before placing new order")
            except Exception as e:
                logger.warning(f"[SAFETY] Cleanup failed for {instrument}: {e} -- proceeding anyway")

            # v78: Always MARKET entry at current price
            entry_price = offer.bid if direction == 'SHORT' else offer.ask
            order_type = fxcorepy.Constants.Orders.MARKET_OPEN
            label = "MARKET"
            logger.info(f"  MARKET {direction} at {entry_price:.5f}")
    
            if direction == 'LONG':
                sl_price = entry_price - (sl_pips * pip_mult)
                tp_price = entry_price + (TP_PIPS * pip_mult)
                buy_sell = fxcorepy.Constants.BUY
            else:
                sl_price = entry_price + (sl_pips * pip_mult)
                tp_price = entry_price - (TP_PIPS * pip_mult)
                buy_sell = fxcorepy.Constants.SELL
            
            logger.info(f"\n{'='*60}")
            logger.info(f"{label} ORDER: {instrument} {direction}")
            logger.info(f"{'='*60}")
            logger.info(f"  Entry: {entry_price:.5f}")
            logger.info(f"  TP: {tp_price:.5f} ({TP_PIPS} pips)")
            logger.info(f"  SL: {sl_price:.5f} ({sl_pips:.1f} pips - fixed)")
            logger.info(f"  Amount: {amount} units")
            
            request = self.fx.create_order_request(
                command=fxcorepy.Constants.Commands.CREATE_ORDER,
                order_type=order_type,
                OFFER_ID=offer.offer_id,
                ACCOUNT_ID=account.account_id,
                BUY_SELL=buy_sell,
                AMOUNT=amount,
                RATE=entry_price,
                RATE_STOP=sl_price,
                RATE_LIMIT=tp_price,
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
                
                # Mark BO level as exhausted -- prevent re-entry at same level
                if instrument not in self.exhausted_bo_levels:
                    self.exhausted_bo_levels[instrument] = []
                self.exhausted_bo_levels[instrument].append(
                    (entry_price, datetime.now() + timedelta(hours=LEVEL_COOLDOWN_HOURS))
                )
                logger.info(f"{instrument}: BO level {entry_price:.5f} marked exhausted ({LEVEL_COOLDOWN_HOURS}h)")
                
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
        self._signal_fired_this_cycle = False  # Reset correlation filter for this cycle
        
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
            if offer is None:
                logger.warning(f"{instrument}: Cannot get offer - skipping signal check")
                results.append({'instrument': instrument, 'status': 'no_offer'})
                continue
            spread = (offer.ask - offer.bid) * 10000 if 'JPY' not in instrument else (offer.ask - offer.bid) * 100
            logger.info(f"{instrument}: Bid={offer.bid:.5f} Ask={offer.ask:.5f} Spread={spread:.1f} pips")
            
            # Check if a trade already executed this cycle (correlation filter for JPY pairs)
            if self._signal_fired_this_cycle:
                logger.info(f"{instrument}: Correlation filter active - skipping, another pair traded this cycle")
                results.append({'instrument': instrument, 'status': 'correlation_filter'})
                continue
            
            positions = self.get_open_positions(instrument)
            if len(positions) > 0:
                logger.info(f"{instrument}: Already have position ({positions[0]['direction']})")
                results.append({'instrument': instrument, 'status': 'has_position'})
                continue
            
            signal, rsi, regime, adx, entry_level, level_type, sl_pips, use_market_order = self.get_adaptive_signal(instrument, offer=offer)
            
            rsi_str = f"{rsi:.2f}" if rsi is not None else "N/A"
            logger.info(f"{instrument}: ADX={adx:.1f} Regime={regime}, RSI={rsi_str}")
            
            if signal is None:
                if regime == 'WIDE_SPREAD' or regime == 'INVALID_DI':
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
            
            # NEW v6.9.4: BO level exhaustion -- prevent same-level re-entry within LEVEL_COOLDOWN_HOURS
            if signal and level_type in ('SWING_HIGH_BREAK', 'SWING_LOW_BREAK', 'M5_SWING_BREAK'):
                inst_levels = self.exhausted_bo_levels.get(instrument, [])
                inst_levels = [(er, ut) for er, ut in inst_levels if datetime.now() < ut]
                self.exhausted_bo_levels[instrument] = inst_levels
                exhausted = False
                for er, ut in inst_levels:
                    pip_mult = PAIRS_CONFIG.get(instrument, {}).get('pip_mult', 0.01)
                    if abs(entry_level - er) < pip_mult * 1.5:
                        logger.info(f"{instrument}: BO level {entry_level:.3f} exhausted -- fired {int((ut-datetime.now()).total_seconds()/60)}min ago")
                        results.append({'instrument': instrument, 'status': 'exhausted_level'})
                        exhausted = True
                        break
                if exhausted:
                    continue
            
            # Signals fire mid-bar. BO LIMITs capture intra-bar pullbacks.
            bar_key = f"{instrument}_{datetime.now().strftime('%Y-%m-%d %H:00')}"
            if bar_key in self._processed_bar:
                logger.info(f"{instrument}: Bar already processed, skipping")
                results.append({'instrument': instrument, 'status': 'bar_dedup'})
                continue
            self._processed_bar.add(bar_key)
            
            logger.info(f"\n{'='*60}")
            logger.info(f"EXECUTING TRADE: {instrument} {signal}")
            logger.info(f"{'='*60}")
            
            order_id = self.place_order(instrument, signal, sl_pips=sl_pips, level_type=level_type, entry_level=entry_level, use_market_order=use_market_order)
            
            if order_id:
                self._signal_fired_this_cycle = True  # Block other JPY pairs this cycle
                self.last_signal_time[instrument] = datetime.now()
                self.position_sl_pips[instrument] = sl_pips
                self.total_signals += 1

                # JPY correlation guard: cooldown ALL JPY pairs when any JPY fires
                if 'JPY' in instrument:
                    for p in PAIRS:
                        if 'JPY' in p and p != instrument:
                            self.last_signal_time[p] = datetime.now()
                            logger.info(f"{p}: [JPY CORRELATION] Cooldown set (correlated to {instrument})")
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
                trade_id = "unknown"
                try:
                    trade = trades.get_row(i)
                    instrument = trade.instrument
                    trade_id = str(trade.trade_id)
                
                    if instrument not in PAIRS:
                        continue
                    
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
                    pip_mult = PAIRS_CONFIG.get(instrument, {}).get('pip_mult', 0.0001)
                    pnl_pips = (current_rate - entry_rate) / pip_mult * direction
                    
                    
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
                        'pnl_dollars': 0,
                        'tp_pips': TP_PIPS,
                        'sl_pips': current_sl_pips,
                        'status': 'TP' if pnl_pips >= TP_PIPS else ('SL' if pnl_pips <= -current_sl_pips else 'OPEN')
                    }
                    
                    # Save position snapshot
                    self._save_position_snapshot(position_record)

                    if pnl_pips >= TP_PIPS:
                        logger.info(f"{instrument} [TID:{trade_id}]: TP HIT +{pnl_pips:.1f} pips - CLOSING")
                        self.close_position(instrument, trade.amount, direction, trade, pnl_pips)
                        self.position_sl_pips.pop(trade_id, None)
                        self.position_sl_pips.pop(instrument, None)
                    elif pnl_pips <= -current_sl_pips:
                        logger.info(f"{instrument} [TID:{trade_id}]: SL HIT {pnl_pips:.1f} pips - CLOSING")
                        self.close_position(instrument, trade.amount, direction, trade, pnl_pips)
                        self.position_sl_pips.pop(trade_id, None)
                        self.position_sl_pips.pop(instrument, None)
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
            offer = self.get_offer(instrument)
            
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
    
    def _cancel_all_pending_orders(self):
        """Cancel all pending orders for configured PAIRS (stale cleanup)."""
        try:
            orders = self.fx.get_table(ForexConnect.ORDERS)
            if orders.size == 0:
                return
            cols = orders.get_row(0).columns
            col_names = [cols.get(i).id for i in range(cols.size)]
            oid_idx = col_names.index('order_id')
            offer_idx = col_names.index('offer_id')
            amt_idx = col_names.index('amount')
            bs_idx = col_names.index('buy_sell')
            rate_idx = col_names.index('rate')
            accounts_table = self.fx.get_table(ForexConnect.ACCOUNTS)
            acct_id = accounts_table.get_row(0).account_id if accounts_table.size > 0 else None
            if acct_id is None:
                return
            offers = self.fx.get_table(ForexConnect.OFFERS)
            pair_offer_ids = set()
            for i in range(offers.size):
                o = offers.get_row(i)
                if o.instrument in PAIRS:
                    pair_offer_ids.add(str(o.offer_id))
            cancelled = 0
            for j in range(orders.size):
                try:
                    o = orders.get_row(j)
                    oid = str(o.get_cell(oid_idx) or '')
                    offer_id = str(o.get_cell(offer_idx) or '')
                    if offer_id not in pair_offer_ids:
                        continue
                    amt = o.get_cell(amt_idx) or 0
                    bs = o.get_cell(bs_idx) or 'B'
                    rate = o.get_cell(rate_idx) or 0
                    cancel_req = self.fx.create_order_request(
                        command=fxcorepy.Constants.Commands.DELETE_ORDER,
                        order_type=fxcorepy.Constants.Orders.LIMIT,
                        OFFER_ID=offer_id,
                        ACCOUNT_ID=acct_id,
                        ORDER_ID=oid,
                        AMOUNT=amt,
                        BUY_SELL=bs,
                        RATE=rate,
                    )
                    resp = self.fx.send_request(cancel_req)
                    if resp:
                        cancelled += 1
                except Exception:
                    continue
            if cancelled > 0:
                logger.info(f"[CLEANUP] Cancelled {cancelled} stale pending order(s)")
        except Exception as e:
            logger.warning(f"[CLEANUP] Pending order cleanup error: {e}")

    def run(self):
        """Main trading loop"""
        logger.info("Starting connection to FXCM...")
        
        if not self.connect():
            logger.error("Failed to connect, exiting")
            return
        
        # Cleanup orphaned pending orders from previous versions
        self._cancel_all_pending_orders()
        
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
            test_signal, test_rsi, test_regime, test_adx, test_entry, test_level, test_sl_pips, _ = self.get_adaptive_signal('EUR/JPY')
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
        for pair, cfg in PAIRS_CONFIG.items():
            logger.info(f"  {pair}.breakout_conf_pips: {cfg.get('breakout_conf_pips', BREAKOUT_CONFIRMATION_PIPS)}")
        logger.info(f"  BREAKOUT_CONFIRMATION_PIPS (default): {BREAKOUT_CONFIRMATION_PIPS}")
        logger.info(f"  LEVEL_COOLDOWN_HOURS: {LEVEL_COOLDOWN_HOURS}")
        logger.info(f"  MEAN_REVERSION_THRESHOLD (max BO distance): {MEAN_REVERSION_THRESHOLD}")
        logger.info(f"  ADX_STRONG_TREND: {ADX_STRONG_TREND}")
        logger.info(f"  ADX_RANGE: {ADX_RANGE}")
        logger.info("="*60)
        logger.info("SANITY CHECKS COMPLETE - Starting main loop")
        logger.info("="*60)
        
        # Set cooldown for pairs with existing pending orders (prevent restart-triggered signals)
        try:
            orders_table = self.fx.get_table(ForexConnect.ORDERS)
            if orders_table.size > 0:
                # Build offer_id -> instrument mapping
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
        
        # Pre-populate SL for any existing open positions (survive restarts)
        try:
            trades_table = self.fx.get_table(ForexConnect.TRADES)
            loaded = 0
            for i in range(trades_table.size):
                trade = trades_table.get_row(i)
                if trade.instrument in PAIRS:
                    self.position_sl_pips[str(trade.trade_id)] = MIN_SL_PIPS
                    loaded += 1
            if loaded > 0:
                logger.info(f"Loaded SL for {loaded} existing positions")
        except Exception as e:
            logger.debug(f"SL pre-populate skipped: {e}")
        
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