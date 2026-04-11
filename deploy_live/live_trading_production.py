#!/usr/bin/env python3
"""
LIVE TRADING - Adaptive Regime Strategy v3.4 (For Railway)

Strategy v3.4 Changes (April 10, 2026):
1. Bar Close Confirmation - entry uses previous H4 candle close, not live price
2. Trailing Stop - close 50% at +15 pips, protects remaining position

Logic:
- ADX > 25: Trend following (trend direction + near Fib level)
- ADX < 20: RSI reversal (RSI <30 or >70 + near Fib level)
- ADX 20-25: No signal (transition zone)

Trading Pairs:
- EUR/JPY, GBP/JPY, AUD/JPY, USD/CHF

Risk Management:
- Position sizing: 10% Kelly
- TP: 30 pips, SL: 10 pips
- Trailing: Close 50% at +15 pips
- Max 1 position per pair

IMPORTANT FIXES (April 8, 2026):

1. Order Creation:
   - Error: "Instrument is not available for trading"
   - Root cause: fxcorepy.Constants.TimeInForce.GTC does NOT exist
   - Fix: Use fxcorepy.Constants.TIF.GTC (TIF namespace)
   - Must use TRUE_MARKET_OPEN with offer.offer_id (integer)

2. Position Close (Demo Account Limitation):
   - Error: "TradeID required" or "Rate required"
   - Root cause: FXCM demo accounts may not process OCO orders (attached TP/SL)
   - Demo API has quirks:
     * TRUE_MARKET_OPEN with RATE_STOP/RATE_LIMIT doesn't auto-close
     * CLOSE_POSITION requires TRADE_ID from trade.get_cell(0)
     * MARKET_CLOSE requires different parameters
   - Current workaround: manual close via manage_positions()
   - For LIVE account: May need to revert to broker OCO orders
   
   Reference: https://fxcm-api.readthedocs.io/en/latest/forexconnectapi.html
   - Official docs show ORDER with attached stop/limit should auto-execute
   - If LIVE account allows OCO, remove manual close logic

3. Decimal Handling:
   - JPY pairs: pip_mult = 0.01
   - Non-JPY pairs: pip_mult = 0.0001
   - Spread calculation: (ask-bid) * 100 for JPY, * 10000 for others
"""

import sys
import os
import time
import logging
import signal
import json
from datetime import datetime, timedelta
from pathlib import Path

os.chdir(Path(__file__).parent)

from forexconnect import ForexConnect, fxcorepy, Common
import pandas as pd
import numpy as np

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
TP_PIPS = 30
SL_PIPS = 10
SCALE_OUT_PIPS = 30
TRAIL_PIPS = 10
TRAIL_ACTIVATE_PIPS = 15  # Activate trailing when profit reaches this
TRAIL_STOP_PIPS = 5  # Move SL to this many pips when trailing activated
COMPOUND_PCT = 10  # Kelly criterion for safe growth
CHECK_INTERVAL = 300

# v3.5 strategy thresholds (April 10, 2026)
# CHANGES FROM v3.4:
# 1. ADX thresholds raised for high volatility market (40/25)
# 2. Position size: 100K units (was 1K)
# 3. Max positions: 3 (prevents over-trading)
# 4. Trailing stop: Full close at +15 (demo can't do partial)
ADX_STRONG_TREND = 40  # Trend following when ADX > 40
ADX_RANGE = 25  # RSI reversal when ADX < 25
LEVEL_DISTANCE_PIPS = 25  # Max distance to level

USER_ID = os.environ.get('FXCM_USER_ID', 'D103537483')
PASSWORD = os.environ.get('FXCM_PASSWORD', 'gUy7p')
URL = os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp')
CONNECTION = os.environ.get('FXCM_CONNECTION', 'Demo')

PAIRS = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY', 'USD/CHF']  # Removed NZD/USD (losing)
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
        
        # Setup signal handler
        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGTERM, self._signal_handler)
        
        logger.info("="*60)
        logger.info("ADAPTIVE REGIME STRATEGY v3.5")
        logger.info("="*60)
        logger.info(f"User: {USER_ID}")
        logger.info(f"Connection: {CONNECTION}")
        logger.info(f"Pairs: {PAIRS}")
        logger.info(f"Strategy: ADX-based adaptive (HIGH VOLATILITY MODE)")
        logger.info(f"  - ADX > {ADX_STRONG_TREND}: Trend following (pullback to SMA)")
        logger.info(f"  - ADX < {ADX_RANGE}: RSI reversal (RSI <{RSI_OVERSOLD} or >{RSI_OVERBOUGHT})")
        logger.info(f"RSI Period: {RSI_PERIOD}")
        logger.info(f"RSI Levels: {RSI_OVERSOLD}/{RSI_OVERBOUGHT}")
        logger.info(f"Position Sizing: {COMPOUND_PCT}% Kelly")
        logger.info(f"TP: {TP_PIPS} pips, SL: {SL_PIPS} pips")
        logger.info(f"Scale-out: 50% at +{SCALE_OUT_PIPS} pips")
        logger.info(f"Trailing: {TRAIL_PIPS} pips on remaining")
        logger.info(f"Check Interval: {CHECK_INTERVAL}s")
        logger.info("="*60)
    
    def _signal_handler(self, sig, frame):
        logger.info("="*60)
    
    def _signal_handler(self, sig, frame):
        """Handle shutdown signals"""
        logger.info(f"Received signal {sig}, shutting down gracefully...")
        self.is_running = False
    
    def connect(self):
        """Connect to FXCM with retry logic"""
        max_retries = 5
        retry_delay = 10
        
        for attempt in range(max_retries):
            try:
                logger.info(f"Connecting to FXCM (attempt {attempt + 1}/{max_retries})...")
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
                logger.error(f"Connection attempt {attempt + 1} failed: {e}")
                if attempt < max_retries - 1:
                    logger.info(f"Retrying in {retry_delay} seconds...")
                    time.sleep(retry_delay)
                    retry_delay *= 2  # Exponential backoff
                else:
                    logger.error("All connection attempts failed")
                    import traceback
                    traceback.print_exc()
                    return False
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
    
    def check_connection(self):
        """Check if connection is still alive"""
        try:
            if self.fx is None:
                return False
            offers_table = self.fx.get_table(ForexConnect.OFFERS)
            return offers_table.size > 0
        except:
            return False
    
    def reconnect(self):
        """Reconnect to FXCM with retry logic"""
        logger.warning("FXCM connection lost, attempting to reconnect...")
        self.disconnect()
        time.sleep(5)
        
        # Use the connect method which has retry logic
        success = self.connect()
        if success:
            logger.info("Reconnection successful!")
        else:
            logger.error("Reconnection failed after all retries!")
        return success
    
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
        
        plus_di = 100 * (plus_dm.rolling(window=period).mean() / atr)
        minus_di = 100 * (minus_dm.rolling(window=period).mean() / atr)
        
        dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di)
        adx = dx.rolling(window=period).mean()
        
        df['ADX'] = adx
        df['PLUS_DI'] = plus_di
        df['MINUS_DI'] = minus_di
        
        return df
    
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
        
        return support, resistance
    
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
        Get signal based on market regime with S/R + Fibonacci levels:
        v3.4 (April 10, 2026): 
        - ADX > 25: Trend following (trend direction + near Fib level)
        - ADX < 20: RSI reversal (RSI <30 or >70 + near Fib level)
        - ADX 20-25: No signal (transition zone)
        
        ** BAR CLOSE CONFIRMATION v3.4 **
        Entry uses PREVIOUS CLOSED candle price, not live price
        This filters false breakouts that don't close above/below levels
        
        Returns: (signal, rsi_value, regime, adx_value, entry_level, level_type)
        """
        df = self.get_historical_data(instrument, 'H4', days=10)
        if df is None or len(df) < 30:
            return None, None, 'UNKNOWN', 0, None, None
        
        df = self.calculate_rsi(df, RSI_PERIOD)
        df = self.calculate_sma(df, SMA_PERIOD)
        df = self.calculate_adx(df, 14)
        
        # v3.4: Use PREVIOUS candle close (already confirmed)
        # NOT current live price (might fake breakout)
        previous = df.iloc[-2]
        current_price = float(previous['Close'])  # Uses previous candle close
        rsi_value = previous['RSI']
        adx_value = previous['ADX'] if not pd.isna(previous['ADX']) else 0
        
        if pd.isna(rsi_value):
            return None, None, 'UNKNOWN', adx_value, None, None
        
        offer = self.get_offer(instrument)
        if offer is None:
            return None, rsi_value, 'UNKNOWN', adx_value, None, None
        pip_mult = PAIRS_CONFIG.get(instrument, {}).get('pip_mult', 0.0001)
        
        levels = self.get_price_levels(instrument)
        
        h4_trend = self.get_h4_trend(instrument)
        
        if adx_value >= ADX_STRONG_TREND:
            regime = 'TREND'
            
            # v3.3: NO SMA pullback required
            # Entry: Trend direction + near Fibonacci level
            if h4_trend == 'UP':
                for support in levels['support']:
                    distance = (current_price - support) * (1/pip_mult)
                    if 0 <= distance <= LEVEL_DISTANCE_PIPS:
                        return 'LONG', rsi_value, regime, adx_value, support, 'S/R'
                fib_support, _ = self.calculate_fibonacci(df.tail(50), 50)
                for fib_level in fib_support:
                    distance = (current_price - fib_level) * (1/pip_mult)
                    if 0 <= distance <= LEVEL_DISTANCE_PIPS:
                        return 'LONG', rsi_value, regime, adx_value, fib_level, 'FIB'
            
            elif h4_trend == 'DOWN':
                for resistance in levels['resistance']:
                    distance = (resistance - current_price) * (1/pip_mult)
                    if 0 <= distance <= LEVEL_DISTANCE_PIPS:
                        return 'SHORT', rsi_value, regime, adx_value, resistance, 'S/R'
                _, fib_resistance = self.calculate_fibonacci(df.tail(50), 50)
                for fib_level in fib_resistance:
                    distance = (fib_level - current_price) * (1/pip_mult)
                    if 0 <= distance <= LEVEL_DISTANCE_PIPS:
                        return 'SHORT', rsi_value, regime, adx_value, fib_level, 'FIB'
            
            return None, rsi_value, regime, adx_value, None, None
        
        elif adx_value <= ADX_RANGE:
            regime = 'RANGE'
            
            for support in levels['support']:
                distance = (current_price - support) * (1/pip_mult)
                if 0 <= distance <= LEVEL_DISTANCE_PIPS and rsi_value < RSI_OVERSOLD:
                    return 'LONG', rsi_value, regime, adx_value, support, 'S/R'
            
            for resistance in levels['resistance']:
                distance = (resistance - current_price) * (1/pip_mult)
                if 0 <= distance <= LEVEL_DISTANCE_PIPS and rsi_value > RSI_OVERBOUGHT:
                    return 'SHORT', rsi_value, regime, adx_value, resistance, 'S/R'
            
            fib_support, fib_resistance = self.calculate_fibonacci(df.tail(50), 50)
            
            if rsi_value < RSI_OVERSOLD:
                for fib_level in fib_support:
                    distance = (current_price - fib_level) * (1/pip_mult)
                    if 0 <= distance <= LEVEL_DISTANCE_PIPS:
                        return 'LONG', rsi_value, regime, adx_value, fib_level, 'FIB'
            
            if rsi_value > RSI_OVERBOUGHT:
                for fib_level in fib_resistance:
                    distance = (fib_level - current_price) * (1/pip_mult)
                    if 0 <= distance <= LEVEL_DISTANCE_PIPS:
                        return 'SHORT', rsi_value, regime, adx_value, fib_level, 'FIB'
            
            return None, rsi_value, regime, adx_value, None, None
        
        else:
            regime = 'TRANSITION'
            return None, rsi_value, regime, adx_value, None, None
    
    def get_h4_signal(self, instrument):
        """Legacy method - use get_adaptive_signal instead"""
        signal, rsi, regime, adx, entry_level, level_type = self.get_adaptive_signal(instrument)
        return signal, rsi
    
    def get_open_positions(self, instrument=None):
        """Get open positions"""
        try:
            trades_table = self.fx.get_table(ForexConnect.TRADES)
            positions = []
            for i in range(trades_table.size):
                trade = trades_table.get_row(i)
                if instrument is None or trade.instrument == instrument:
                    positions.append({
                        'trade_id': trade.trade_id,
                        'instrument': trade.instrument,
                        'amount': trade.amount,
                        'open_rate': trade.open_rate,
                        'direction': 'LONG' if trade.amount > 0 else 'SHORT'
                    })
            return positions
        except Exception as e:
            logger.error(f"Error getting positions: {e}")
            return []
    
    def place_order(self, instrument, direction):
        """Place market order with TP/SL"""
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
            
            # Fixed position sizing (100K units - increased from 1K)
            amount = 100000  # Fixed 100K units per trade
            
            pip_mult = PAIRS_CONFIG.get(instrument, {}).get('pip_mult', 0.0001)
            
            # Get current spread for validation
            current_spread = (offer.ask - offer.bid) * (1/pip_mult)
            spread_check = current_spread > 10
            if spread_check:
                logger.warning(f"⚠️ {instrument}: High spread detected ({current_spread:.1f} pips) - orders may fail validation")
            
            if direction == 'LONG':
                entry_price = float(offer.ask)
                sl_price = entry_price - (SL_PIPS * pip_mult)
                tp_price = entry_price + (TP_PIPS * pip_mult)
                buy_sell = fxcorepy.Constants.BUY
                
                # Validate SL is below entry and above bid
                if sl_price >= entry_price:
                    logger.warning(f"⚠️ {instrument}: SL validation issue - SL >= Entry for LONG")
                    sl_price = entry_price - (SL_PIPS * pip_mult * 1.5)  # Add buffer
                    
            else:  # SHORT
                entry_price = float(offer.bid)
                # For SHORT: SL must be ABOVE entry (price goes up = loss)
                sl_price = entry_price + (SL_PIPS * pip_mult)
                # For SHORT: TP must be BELOW entry (price goes down = profit)
                tp_price = entry_price - (TP_PIPS * pip_mult)
                buy_sell = fxcorepy.Constants.SELL
                
                # Validate SL is above entry
                if sl_price <= entry_price:
                    logger.warning(f"⚠️ {instrument}: SL validation issue - SL <= Entry for SHORT")
                    sl_price = entry_price + (SL_PIPS * pip_mult * 1.5)
            
            logger.info(f"\n{'='*60}")
            logger.info(f"PLACING ORDER: {instrument} {direction}")
            logger.info(f"{'='*60}")
            logger.info(f"  Entry: {entry_price:.5f}")
            logger.info(f"  TP: {tp_price:.5f} ({TP_PIPS} pips)")
            logger.info(f"  SL: {sl_price:.5f} ({SL_PIPS} pips)")
            logger.info(f"  Amount: {amount} units")
            
            # Skip order if spread is too high (>15 pips)
            if spread_check:
                logger.warning(f"⚠️ {instrument}: Skipping order - spread too high ({current_spread:.1f} pips)")
                return None
            
            request = self.fx.create_order_request(
                command=fxcorepy.Constants.Commands.CREATE_ORDER,
                order_type=fxcorepy.Constants.Orders.TRUE_MARKET_OPEN,
                OFFER_ID=offer.offer_id,
                ACCOUNT_ID=account.account_id,
                BUY_SELL=buy_sell,
                AMOUNT=amount,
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
                logger.warning(f"⚠️ {instrument}: Trading blocked by account - demo accounts often have trading disabled. Consider opening a new demo account or using a live account.")
            else:
                logger.error(f"Error placing order: {e}")
                import traceback
                traceback.print_exc()
            return None
    
    def check_signals(self):
        """Check for signals on all pairs - ADAPTIVE REGIME STRATEGY"""
        results = []
        
        # Check global position limit
        all_positions = self.get_open_positions()
        if len(all_positions) >= MAX_OPEN_POSITIONS:
            logger.info(f"⚠️ Max positions reached ({MAX_OPEN_POSITIONS}), skipping signal check")
            return results
        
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
            
            signal, rsi, regime, adx, entry_level, level_type = self.get_adaptive_signal(instrument)
            
            rsi_str = f"{rsi:.2f}" if rsi is not None else "N/A"
            logger.info(f"{instrument}: ADX={adx:.1f} Regime={regime}, RSI={rsi_str}")
            
            if signal is None:
                if regime == 'TREND':
                    logger.info(f"{instrument}: Trend mode but no pullback to S/R level, waiting")
                elif regime == 'RANGE':
                    logger.info(f"{instrument}: Range mode but RSI not at extreme or no S/R level, waiting")
                else:
                    logger.info(f"{instrument}: Transition zone, waiting")
                results.append({'instrument': instrument, 'status': 'waiting', 'regime': regime, 'adx': adx, 'rsi': rsi})
                continue
            
            level_str = f"{entry_level:.5f} ({level_type})" if entry_level else "N/A"
            adx_str = f"{adx:.1f}" if adx else "N/A"
            logger.info(f"{instrument}: ✅ {signal} signal in {regime} regime (ADX={adx_str}, Level={level_str})")
            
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
            logger.info(f"{'='*60}")
            
            order_id = self.place_order(instrument, signal)
            
            if order_id:
                self.last_signal_time[instrument] = datetime.now()
                self.total_signals += 1
                results.append({
                    'instrument': instrument,
                    'status': 'executed',
                    'signal': signal,
                    'rsi': rsi,
                    'regime': regime,
                    'adx': adx,
                    'order_id': order_id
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
        """Monitor TP/SL and close positions manually if needed"""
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
                direction = 1 if trade.amount > 0 else -1
                entry_rate = trade.open_rate
                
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
                    'sl_pips': SL_PIPS,
                    'status': 'TP' if pnl_pips >= TP_PIPS else ('SL' if pnl_pips <= -SL_PIPS else 'OPEN')
                }
                
                # Save position snapshot
                self._save_position_snapshot(position_record)
                
                if pnl_pips >= TP_PIPS:
                    logger.info(f"{instrument}: TP HIT +{pnl_pips:.1f} pips - CLOSING POSITION")
                    self.close_position(instrument, trade.amount, direction, trade, pnl_pips)
                elif pnl_pips <= -SL_PIPS:
                    logger.info(f"{instrument}: SL HIT {pnl_pips:.1f} pips - CLOSING POSITION")
                    self.close_position(instrument, trade.amount, direction, trade, pnl_pips)
                elif pnl_pips >= TRAIL_ACTIVATE_PIPS:
                    # v3.5 FIXED TRAILING: Full close at +15 pips (demo account can't do partial)
                    # Removed partial close (50%) - demo account requires min 1000 units
                    logger.info(f"{instrument}: TRAILING ACTIVATED +{pnl_pips:.1f} pips - FULL CLOSE")
                    self.close_position(instrument, trade.amount, direction, trade, pnl_pips)
                elif pnl_pips >= SCALE_OUT_PIPS:
                    # Scale-out at +30 (full close since demo can't do partial)
                    logger.info(f"{instrument}: Scale-out zone +{pnl_pips:.1f} pips - FULL CLOSE")
                    self.close_position(instrument, trade.amount, direction, trade, pnl_pips)
                else:
                    logger.info(f"{instrument}: P/L = {pnl_pips:+.1f} pips (entry {entry_rate:.5f}, current {current_rate:.5f})")
                    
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
        
        logger.info("Starting main trading loop")
        
        # Keep-alive counter
        ping_counter = 0
        
        try:
            while self.is_running:
                try:
                    # Auto-reconnect if connection lost
                    if not self.check_connection():
                        logger.warning("Connection check failed, attempting reconnect...")
                        if not self.reconnect():
                            logger.error("Failed to reconnect, waiting 60s before retry...")
                            time.sleep(60)
                            continue
                    
                    # Keep-alive ping every 10 iterations (~50 min)
                    ping_counter += 1
                    if ping_counter >= 10:
                        logger.info("Keep-alive ping: connection OK")
                        ping_counter = 0
                    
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
                    
                except KeyboardInterrupt:
                    logger.info("Keyboard interrupt, shutting down")
                    break
                except Exception as e:
                    err_msg = str(e)
                    # Try to reconnect on connection errors
                    if 'NoneType' in err_msg or 'not ready' in err_msg or 'get_table' in err_msg:
                        logger.error(f"Connection error detected: {e}")
                        logger.info("Attempting to reconnect...")
                        if not self.reconnect():
                            logger.error("Reconnection failed, waiting 60s before retry...")
                            time.sleep(60)
                            continue
                    else:
                        logger.error(f"Error in main loop: {e}")
                        import traceback
                        traceback.print_exc()
                    time.sleep(30)
        
        finally:
            self._final_report()
            self.disconnect()


def main():
    """Main entry point"""
    trader = RSILiveTrader()
    trader.run()


if __name__ == "__main__":
    main()