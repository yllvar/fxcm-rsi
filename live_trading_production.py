#!/usr/bin/env python3
"""
LIVE TRADING — v79: M5 Swing Break + M15 4h Trend Confirmation
==============================================================
M5 swing break → MARKET entry with M15 4h trend confirmation

Signal Flow (evaluation order in get_adaptive_signal):
1. H4 ADX/DI → block_short/block_long (DI+ - DI- < 3.0 → no block)
2. H1 P1 filter → skip if price < 2p from nearest H1 swing
3. H1 Spread check → skip if > 2x max_spread (default 6.0p)
4. H1 6-bar trend filter → block_short if 4+/6 closes above first
5. H1 RSI gates → SHORT requires RSI < 60, LONG requires RSI > 40
6. M5 swing break detection → find M5 swing low/high broken in last 3 bars
7. M15 4h swing filter → block SHORT if nearest M15 4h swing low not wick-broken

Pairs: EUR/JPY, GBP/JPY, AUD/JPY (3 JPY pairs)
Entry: MARKET at break-bar close (no LIMIT/pending)
SL/TP: 20p fixed
Loop: 3-second continuous evaluation
"""
import sys, os, time, logging, signal, json, hashlib
from datetime import datetime, timedelta
from pathlib import Path
os.chdir(Path(__file__).parent)
from forexconnect import ForexConnect, fxcorepy
import pandas as pd
import numpy as np

os.makedirs('logs', exist_ok=True)
os.makedirs('results', exist_ok=True)
logger_console = logging.StreamHandler(sys.stdout)
logger_console.setLevel(logging.INFO)
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s',
                    handlers=[logger_console])
logger = logging.getLogger(__name__)

# ═══════════════════════════════════════════════════════════
# CONSTANTS
# ═══════════════════════════════════════════════════════════

PAIRS = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY']
SESSIONS = {
    'TOKYO':  {'start': 0,  'end': 9,  'exit': 9},
    'LONDON': {'start': 7,  'end': 16, 'exit': 16},
    'NY':     {'start': 13, 'end': 22, 'exit': 22},
}

# v79 Constants
M5_MIN_BREAK_VOLUME = 500
M15_SWING_LOOKBACK = 16  # 4 hours of M15 bars
DI_THRESHOLD = 3.0
MIN_SL_PIPS = 20
TP_PIPS = 20
COOLDOWN_MINUTES = 30
CHECK_INTERVAL = 3  # 3-second loop (was 1 second in v4.2)
MAX_ERROR_RETRIES = 5

# Trading parameters
PIP_MULT = 0.01
LOT_SIZE = 1.0
TRADE_AMOUNT = int(LOT_SIZE * 100000)
PIP_VALUE = 10

# H1 parameters
RSI_PERIOD = 14
ATR_PERIOD = 14

# User credentials
USER_ID = os.environ.get('FXCM_USER_ID', 'D103537483')
PASSWORD = os.environ.get('FXCM_PASSWORD', 'gUy7p')
URL = os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp')
CONNECTION = os.environ.get('FXCM_CONNECTION', 'Demo')
SESSION_ID = os.environ.get('FXCM_SESSION', 'Session1')
PIN = os.environ.get('FXCM_PIN', '')

# Version
VERSION = "v79"


class TickListener(fxcorepy.AO2GTableListener):
    def __init__(self, trader):
        super().__init__()
        self.trader = trader
    def on_added(self, _, row):
        try:
            pair = str(row.get_cell(1))  # instrument column
            bid = float(row.get_cell(3))  # bid column
            ask = float(row.get_cell(4))  # ask column
            if pair in PAIRS:
                self.trader.m1_bid[pair] = bid
                self.trader.m1_ask[pair] = ask
                self.trader._accumulate_m1_tick(pair, bid)
        except Exception:
            pass
    def on_changed(self, _, row):
        self.on_added(_, row)


class SessionOpenBreakTrader:
    def __init__(self):
        self.fx = ForexConnect()
        self.is_running = True
        self.positions = {}
        self.open_time = {}
        self.session_dates = {}
        self.last_report = datetime.utcnow()
        self.error_count = 0
        self.daily_trades = {}
        self.offers = {}
        self.account_summary = None
        self.consec_losses = {}
        self.cool_until = {}
        self.last_scores = {}
        self.regime_sessions = {}
        self.m5_cache = {}
        self.m15_cache = {}
        self.h1_cache = {}
        self.h4_cache = {}
        self.m1_bid = {}
        self.m1_ask = {}
        self.m1_ticks = {}
        self.m1_bars = {}
        self._last_m1_minute = {}
        self._offer_listener = None
        self._last_bar_id = None
        self._last_regime_refresh = None
        self.session_states = {}
        self.last_signal_time = {}  # For cooldown
        try:
            from src.analysis.regime_filter import RegimeFilter
            self.regime_filter = RegimeFilter()
            logger.info("REGIME FILTER loaded: skip R2")
        except Exception as e:
            logger.info(f"REGIME FILTER not available: {e}")
            self.regime_filter = None
        signal.signal(signal.SIGINT, self._handler)

    def _handler(self, sig, frame):
        logger.info("Shutdown requested")
        self.is_running = False

    def connect(self):
        try:
            logger.info(f"Connecting to {URL} as {USER_ID}...")
            self.fx.login(USER_ID, PASSWORD, URL, CONNECTION, SESSION_ID, PIN)
            logger.info("Connected")
            try:
                offers = self.fx.get_table(ForexConnect.OFFERS)
                for i in range(offers.size):
                    row = offers.get_row(i)
                    pair = str(row.get_cell(1))  # instrument column
                    if pair in PAIRS:
                        self.offers[pair] = row
                logger.info(f"Loaded {len(self.offers)} offers")
            except Exception as e:
                logger.error(f"Offer load: {e}")
            try:
                accounts = self.fx.get_table(ForexConnect.ACCOUNTS)
                if accounts.size > 0:
                    self.account_summary = accounts.get_row(0)
                    bal = float(self.account_summary.get_cell(0))  # balance column
                    logger.info(f"Account balance: ${bal:.2f}")
            except Exception as e:
                logger.error(f"Account load: {e}")
            # Load existing positions from FXCM
            self._load_fxcm_positions()
            self._start_streaming()
            return True
        except Exception as e:
            logger.error(f"Connection error: {e}")
            return False

    def _has_position_for_pair(self, pair):
        """Check if any position exists for this pair (FXCM-loaded or new)."""
        for key in self.positions:
            if key.startswith(f"{pair}_"):
                return True
        return False

    def _load_fxcm_positions(self):
        """Load existing open positions from FXCM on startup."""
        try:
            trades = self.fx.get_table(ForexConnect.TRADES)
            loaded_count = 0
            for i in range(trades.size):
                tr = trades.get_row(i)
                if tr.instrument not in PAIRS:
                    continue
                direction = 'LONG' if str(tr.buy_sell) == 'B' else 'SHORT'
                # Calculate SL/TP using standard rules
                entry = tr.open_rate
                if direction == 'LONG':
                    sl = entry - MIN_SL_PIPS * PIP_MULT
                    tp = entry + TP_PIPS * PIP_MULT
                else:
                    sl = entry + MIN_SL_PIPS * PIP_MULT
                    tp = entry - TP_PIPS * PIP_MULT
                # Use consistent key format: {pair}_FXCM
                pos_key = f"{tr.instrument}_FXCM"
                self.positions[pos_key] = {
                    'pair': tr.instrument,
                    'direction': direction,
                    'entry': entry,
                    'sl': sl,
                    'tp': tp,
                    'amount': tr.amount,
                    'order_id': str(tr.trade_id),
                    'session': 'FXCM',
                    'time': str(tr.open_time),
                    'type': 'EXISTING',
                }
                loaded_count += 1
                logger.info(f"Loaded FXCM position: {tr.instrument} {direction} @ {entry:.5f} "
                           f"SL={sl:.5f} TP={tp:.5f} trade_id={tr.trade_id}")
            logger.info(f"Loaded {loaded_count} existing positions from FXCM")
        except Exception as e:
            logger.error(f"Error loading FXCM positions: {e}")

    def disconnect(self):
        try:
            self._stop_streaming()
            self.fx.logout()
            logger.info("Disconnected")
        except Exception:
            pass

    def _start_streaming(self):
        """Start streaming price updates."""
        try:
            self._offer_listener = TickListener(self)
            for pair in PAIRS:
                if pair in self.offers:
                    offer = self.offers[pair]
                    self.fx.subscribe_table(
                        table=ForexConnect.Offers,
                        listener=self._offer_listener,
                        columns=[0, 1, 3, 4],  # instrument, bid, ask
                        filter_=f"OfferID={offer.offer_id}"
                    )
            logger.info("Streaming started")
        except Exception as e:
            logger.warning(f"Streaming not available: {e}")
            logger.info("Using historical data fetch as fallback")
            self._fetch_historical_data()

    def _fetch_historical_data(self):
        """Fetch historical data for all pairs."""
        for pair in PAIRS:
            try:
                # Fetch M1 data for the last 96 hours (4 days) to get enough H4 bars
                offer = self.offers.get(pair)
                if not offer:
                    continue
                
                # Get current time
                end_time = datetime.utcnow()
                start_time = end_time - timedelta(hours=96)
                
                # Fetch historical data
                history = self.fx.get_history(
                    instrument=pair,
                    timeframe='m1',
                    date_from=start_time,
                    date_to=end_time
                )
                
                if history is not None and len(history) > 0:
                    # Convert to M1 bars
                    # history is a numpy array with columns: Time, BidOpen, BidHigh, BidLow, BidClose, AskOpen, AskHigh, AskLow, AskClose, TickQty
                    m1_bars = []
                    for i in range(len(history)):
                        bar = {
                            'time': history[i][0],  # Time
                            'open': history[i][1],  # BidOpen
                            'high': history[i][2],  # BidHigh
                            'low': history[i][3],   # BidLow
                            'close': history[i][4], # BidClose
                            'volume': history[i][9] # TickQty
                        }
                        m1_bars.append(bar)
                    
                    self.m1_bars[pair] = m1_bars
                    logger.info(f"Fetched {len(m1_bars)} M1 bars for {pair}")
                    
                    # Update current prices from latest bar
                    if m1_bars:
                        latest = m1_bars[-1]
                        self.m1_bid[pair] = latest['close']
                        self.m1_ask[pair] = latest['close'] + 0.03  # Assume 3 pip spread
                        logger.info(f"Updated prices for {pair}: bid={self.m1_bid[pair]:.5f}, ask={self.m1_ask[pair]:.5f}")
            except Exception as e:
                logger.error(f"Error fetching historical data for {pair}: {e}")

    def _stop_streaming(self):
        """Stop streaming price updates."""
        if self._offer_listener:
            try:
                self.fx.unsubscribe_table(self._offer_listener)
            except Exception:
                pass

    def _accumulate_m1_tick(self, pair, bid):
        """Accumulate M1 ticks for bar building."""
        now = datetime.utcnow()
        current_minute = now.replace(second=0, microsecond=0)
        
        if pair not in self.m1_ticks:
            self.m1_ticks[pair] = []
            self.m1_bars[pair] = []
        
        # Add tick
        self.m1_ticks[pair].append({'time': now, 'bid': bid})
        
        # Keep only recent ticks (last 5 minutes)
        cutoff = now - timedelta(minutes=5)
        self.m1_ticks[pair] = [t for t in self.m1_ticks[pair] if t['time'] > cutoff]
        
        # Build M1 bar every minute
        if pair not in self._last_m1_minute or current_minute > self._last_m1_minute[pair]:
            if len(self.m1_ticks[pair]) > 0:
                bids = [t['bid'] for t in self.m1_ticks[pair]]
                bar = {
                    'time': current_minute,
                    'open': bids[0],
                    'high': max(bids),
                    'low': min(bids),
                    'close': bids[-1],
                    'volume': len(self.m1_ticks[pair])
                }
                self.m1_bars[pair].append(bar)
                # Keep only last 100 M1 bars
                if len(self.m1_bars[pair]) > 100:
                    self.m1_bars[pair] = self.m1_bars[pair][-100:]
                self._last_m1_minute[pair] = current_minute

    def _get_m5_bars(self, pair, lookback=50):
        """Get M5 bars from M1 data."""
        if pair not in self.m1_bars or len(self.m1_bars[pair]) < 5:
            return []
        
        m1_df = pd.DataFrame(self.m1_bars[pair])
        m1_df['time'] = pd.to_datetime(m1_df['time'])
        
        # Resample to 5-minute bars
        m5_df = m1_df.resample('5min', on='time').agg({
            'open': 'first',
            'high': 'max',
            'low': 'min',
            'close': 'last',
            'volume': 'sum'
        }).dropna()
        
        if len(m5_df) == 0:
            return []
        
        # Convert to list of dicts
        m5_bars = []
        for idx, row in m5_df.iterrows():
            m5_bars.append({
                'time': idx,
                'open': row['open'],
                'high': row['high'],
                'low': row['low'],
                'close': row['close'],
                'volume': row['volume']
            })
        
        return m5_bars[-lookback:]

    def _get_m15_bars(self, pair, lookback=32):
        """Get M15 bars from M5 data."""
        m5_bars = self._get_m5_bars(pair, lookback * 3)
        if len(m5_bars) < 3:
            return []
        
        m5_df = pd.DataFrame(m5_bars)
        m5_df['time'] = pd.to_datetime(m5_df['time'])
        
        # Resample to 15-minute bars
        m15_df = m5_df.resample('15min', on='time').agg({
            'open': 'first',
            'high': 'max',
            'low': 'min',
            'close': 'last',
            'volume': 'sum'
        }).dropna()
        
        if len(m15_df) == 0:
            return []
        
        # Convert to list of dicts
        m15_bars = []
        for idx, row in m15_df.iterrows():
            m15_bars.append({
                'time': idx,
                'open': row['open'],
                'high': row['high'],
                'low': row['low'],
                'close': row['close'],
                'volume': row['volume']
            })
        
        return m15_bars[-lookback:]

    def _get_h1_bars(self, pair, lookback=24):
        """Get H1 bars from M15 data."""
        m15_bars = self._get_m15_bars(pair, lookback * 4)
        if len(m15_bars) < 4:
            return []
        
        m15_df = pd.DataFrame(m15_bars)
        m15_df['time'] = pd.to_datetime(m15_df['time'])
        
        # Resample to 1-hour bars
        h1_df = m15_df.resample('1H', on='time').agg({
            'open': 'first',
            'high': 'max',
            'low': 'min',
            'close': 'last',
            'volume': 'sum'
        }).dropna()
        
        if len(h1_df) == 0:
            return []
        
        # Convert to list of dicts
        h1_bars = []
        for idx, row in h1_df.iterrows():
            h1_bars.append({
                'time': idx,
                'open': row['open'],
                'high': row['high'],
                'low': row['low'],
                'close': row['close'],
                'volume': row['volume']
            })
        
        return h1_bars[-lookback:]

    def _get_h4_bars(self, pair, lookback=24):
        """Get H4 bars from H1 data."""
        h1_bars = self._get_h1_bars(pair, lookback * 4)
        if len(h1_bars) < 4:
            return []
        
        h1_df = pd.DataFrame(h1_bars)
        h1_df['time'] = pd.to_datetime(h1_df['time'])
        
        # Resample to 4-hour bars
        h4_df = h1_df.resample('4H', on='time').agg({
            'open': 'first',
            'high': 'max',
            'low': 'min',
            'close': 'last',
            'volume': 'sum'
        }).dropna()
        
        if len(h4_df) == 0:
            return []
        
        # Convert to list of dicts
        h4_bars = []
        for idx, row in h4_df.iterrows():
            h4_bars.append({
                'time': idx,
                'open': row['open'],
                'high': row['high'],
                'low': row['low'],
                'close': row['close'],
                'volume': row['volume']
            })
        
        return h4_bars[-lookback:]

    def _calculate_rsi(self, closes, period=14):
        """Calculate RSI."""
        if len(closes) < period + 1:
            return 50.0
        
        deltas = np.diff(closes)
        gains = np.where(deltas > 0, deltas, 0)
        losses = np.where(deltas < 0, -deltas, 0)
        
        avg_gain = np.mean(gains[-period:])
        avg_loss = np.mean(losses[-period:])
        
        if avg_loss == 0:
            return 100.0
        
        rs = avg_gain / avg_loss
        rsi = 100 - (100 / (1 + rs))
        return rsi

    def _calculate_di(self, high, low, close, period=14):
        """Calculate DI+ and DI-."""
        if len(high) < period + 1:
            return 0, 0
        
        up = high - high.shift(1)
        down = low.shift(1) - low
        tr = np.maximum(high - low, np.maximum(np.abs(high - close.shift(1)), np.abs(low - close.shift(1))))
        
        up_smooth = up.ewm(span=period, adjust=False).mean()
        down_smooth = down.ewm(span=period, adjust=False).mean()
        tr_smooth = tr.ewm(span=period, adjust=False).mean()
        
        plus_di = 100 * up_smooth / tr_smooth
        minus_di = 100 * down_smooth / tr_smooth
        
        return plus_di.iloc[-1], minus_di.iloc[-1]

    def _calculate_adx(self, high, low, close, period=14):
        """Calculate ADX."""
        if len(high) < period + 1:
            return 0
        
        up = high - high.shift(1)
        down = low.shift(1) - low
        tr = np.maximum(high - low, np.maximum(np.abs(high - close.shift(1)), np.abs(low - close.shift(1))))
        
        up_smooth = up.ewm(span=period, adjust=False).mean()
        down_smooth = down.ewm(span=period, adjust=False).mean()
        tr_smooth = tr.ewm(span=period, adjust=False).mean()
        
        plus_di = 100 * up_smooth / tr_smooth
        minus_di = 100 * down_smooth / tr_smooth
        
        dx = 100 * np.abs(plus_di - minus_di) / (plus_di + minus_di)
        adx = dx.ewm(span=period, adjust=False).mean()
        
        return adx.iloc[-1]

    def _find_nearest_swing(self, bars, lookback=3, is_high=True):
        """Find nearest swing high or low."""
        if len(bars) < lookback + 1:
            return None
        
        prices = [bar['high'] if is_high else bar['low'] for bar in bars[-lookback-1:]]
        
        if is_high:
            # Find highest point
            max_idx = np.argmax(prices)
        else:
            # Find lowest point
            max_idx = np.argmin(prices)
        
        if max_idx == 0 or max_idx == len(prices) - 1:
            return None
        
        return bars[-lookback-1 + max_idx]

    def _is_m15_low_broken(self, pair, current_price):
        """Check if nearest M15 4h swing low has been wick-broken."""
        m15_bars = self._get_m15_bars(pair, M15_SWING_LOOKBACK)
        if len(m15_bars) < M15_SWING_LOOKBACK:
            return True  # No data, allow trade
        
        # Find nearest M15 swing low
        swing_low = self._find_nearest_swing(m15_bars, lookback=3, is_high=False)
        if swing_low is None:
            return True  # No swing found, allow trade
        
        swing_low_price = swing_low['low']
        
        # Find the index of the swing bar
        try:
            swing_idx = m15_bars.index(swing_low)
        except ValueError:
            return True  # Swing bar not found, allow trade
        
        # Check if any bar AFTER the swing bar has low < swing_low_price
        for bar in m15_bars[swing_idx + 1:]:
            if bar['low'] < swing_low_price:
                return True  # Broken
        
        return False  # Not broken, block SHORT

    def _is_m15_high_broken(self, pair, current_price):
        """Check if nearest M15 4h swing high has been broken above."""
        m15_bars = self._get_m15_bars(pair, M15_SWING_LOOKBACK)
        if len(m15_bars) < M15_SWING_LOOKBACK:
            return True  # No data, allow trade
        
        # Find nearest M15 swing high
        swing_high = self._find_nearest_swing(m15_bars, lookback=3, is_high=True)
        if swing_high is None:
            return True  # No swing found, allow trade
        
        swing_high_price = swing_high['high']
        
        # Find the index of the swing bar
        try:
            swing_idx = m15_bars.index(swing_high)
        except ValueError:
            return True  # Swing bar not found, allow trade
        
        # Check if any bar AFTER the swing bar has high > swing_high_price
        for bar in m15_bars[swing_idx + 1:]:
            if bar['high'] > swing_high_price:
                return True  # Broken
        
        return False  # Not broken, block LONG

    def _get_adaptive_signal(self, pair, prices):
        """Get signal using v79 multi-filter approach."""
        try:
            # Get current prices
            if pair not in prices:
                logger.info(f"{pair}: No prices in dict")
                return None, None, None, None, None, None
            
            bid = prices[pair]['bid']
            ask = prices[pair]['ask']
            # Use bid price for break detection (more conservative)
            # This avoids false signals from spread inflation
            current_price = bid
            
            # Layer 1: H4 ADX/DI filter
            h4_bars = self._get_h4_bars(pair, 24)
            if len(h4_bars) < 14:
                logger.debug(f"{pair}: Not enough H4 bars ({len(h4_bars)} < 14)")
                return None, None, None, None, None, None
            
            h4_df = pd.DataFrame(h4_bars)
            h4_high = pd.Series([bar['high'] for bar in h4_bars])
            h4_low = pd.Series([bar['low'] for bar in h4_bars])
            h4_close = pd.Series([bar['close'] for bar in h4_bars])
            
            plus_di, minus_di = self._calculate_di(h4_high, h4_low, h4_close)
            di_diff = plus_di - minus_di
            
            block_short = di_diff > DI_THRESHOLD  # Too bullish
            block_long = di_diff < -DI_THRESHOLD  # Too bearish
            
            # Layer 2: H1 P1 filter (skip if price < 2p from nearest H1 swing)
            h1_bars = self._get_h1_bars(pair, 24)
            if len(h1_bars) < 14:
                return None, None, None, None, None, None
            
            h1_high = [bar['high'] for bar in h1_bars]
            h1_low = [bar['low'] for bar in h1_bars]
            
            nearest_high = max(h1_high[-3:]) if len(h1_high) >= 3 else h1_high[-1]
            nearest_low = min(h1_low[-3:]) if len(h1_low) >= 3 else h1_low[-1]
            
            dist_to_high = abs(current_price - nearest_high) / PIP_MULT
            dist_to_low = abs(current_price - nearest_low) / PIP_MULT
            
            if dist_to_high < 2 or dist_to_low < 2:
                return None, None, None, None, None, None  # Too close to swing
            
            # Layer 3: H1 Spread check
            spread = (ask - bid) / PIP_MULT
            if spread > 6.0:
                return None, None, None, None, None, None
            
            # Layer 4: H1 6-bar trend filter
            if len(h1_bars) >= 6:
                first_close = h1_bars[-6]['close']
                closes_above = sum(1 for bar in h1_bars[-6:] if bar['close'] > first_close)
                if closes_above >= 4:  # Uptrend
                    block_short = True
                elif closes_above <= 2:  # Downtrend
                    block_long = True
            
            # Layer 5: H1 RSI gates
            h1_closes = pd.Series([bar['close'] for bar in h1_bars])
            rsi = self._calculate_rsi(h1_closes, RSI_PERIOD)
            
            rsi_long_ok = rsi > 40
            rsi_short_ok = rsi < 60
            
            # Layer 6: M5 swing break detection
            m5_bars = self._get_m5_bars(pair, 50)
            if len(m5_bars) < 10:
                logger.debug(f"{pair}: Not enough M5 bars ({len(m5_bars)} < 10)")
                return None, None, None, None, None, None
            
            # Find nearest M5 swing high/low in last 3 bars
            recent_m5 = m5_bars[-3:]
            swing_high = max([bar['high'] for bar in recent_m5])
            swing_low = min([bar['low'] for bar in recent_m5])
            
            # Check if current price breaks the swing
            # Use the most recent bar's close for confirmation
            last_bar = m5_bars[-1]
            volume_ok = last_bar['volume'] >= M5_MIN_BREAK_VOLUME
            
            m5_signal = None
            if volume_ok:
                if current_price > swing_high:
                    m5_signal = 'LONG'
                elif current_price < swing_low:
                    m5_signal = 'SHORT'
            
            # Debug logging for M5 swing break (only when signal detected)
            if m5_signal is not None:
                logger.info(f"{pair}: M5 swing break: current={current_price:.5f}, swing_high={swing_high:.5f}, swing_low={swing_low:.5f}, m5_signal={m5_signal}")
            
            # Layer 7: M15 4h swing filter
            m15_low_broken = self._is_m15_low_broken(pair, current_price)
            m15_high_broken = self._is_m15_high_broken(pair, current_price)
            
            # Combine all filters
            signal = None
            if m5_signal == 'LONG' and not block_long and rsi_long_ok and m15_high_broken:
                signal = 'LONG'
            elif m5_signal == 'SHORT' and not block_short and rsi_short_ok and m15_low_broken:
                signal = 'SHORT'
            
            # Debug logging
            if m5_signal is not None:
                logger.info(f"{pair} signal: m5={m5_signal}, signal={signal}, "
                           f"block_long={block_long}, block_short={block_short}, "
                           f"rsi={rsi:.1f}, m15_low_broken={m15_low_broken}, m15_high_broken={m15_high_broken}")
            
            return signal, rsi, current_price, bid, ask, m5_signal
            
        except Exception as e:
            logger.error(f"Error in get_adaptive_signal for {pair}: {e}")
            return None, None, None, None, None, None

    def _open_fxcm_position(self, pair, direction, entry_price, sl, tp, amount):
        """Open a position on FXCM."""
        try:
            offer = self.get_offer(pair)
            if not offer:
                logger.error(f"OPEN FAILED {pair}: no offer")
                return None
            
            accounts = self.fx.get_table(ForexConnect.ACCOUNTS)
            if accounts.size == 0:
                logger.error(f"OPEN FAILED {pair}: no account")
                return None
            
            account = accounts.get_row(0)
            buy_sell = fxcorepy.Constants.BUY if direction == 'LONG' else fxcorepy.Constants.SELL
            
            request = self.fx.create_order_request(
                command=fxcorepy.Constants.Commands.CREATE_ORDER,
                order_type=fxcorepy.Constants.Orders.TRUE_MARKET_OPEN,
                OFFER_ID=str(offer.offer_id),
                ACCOUNT_ID=str(account.account_id),
                BUY_SELL=buy_sell,
                AMOUNT=str(amount),
                RATE=str(entry_price),
                RATE_STOP=str(sl),
                RATE_LIMIT=str(tp),
            )
            
            response = self.fx.send_request(request)
            order_id = response.order_id if response else None
            
            if order_id:
                logger.info(f"OPENED {pair} {direction} @ {entry_price:.5f} SL={sl:.5f} TP={tp:.5f} ID={order_id}")
            else:
                logger.error(f"OPEN FAILED {pair}: no order_id in response")
            
            return order_id
            
        except Exception as e:
            logger.error(f"OPEN FAILED {pair}: {e}")
            return None

    def _close_fxcm_position(self, pair, pos_key, prices):
        """Close a position on FXCM."""
        pos = self.positions.get(pos_key)
        if not pos:
            return True
        
        order_id = pos.get('order_id')
        if order_id and order_id != 'TEST123':
            try:
                offer = self.get_offer(pair)
                if not offer:
                    logger.error(f"CLOSE FAILED {pair}: no offer")
                    return False
                
                accounts = self.fx.get_table(ForexConnect.ACCOUNTS)
                if accounts.size == 0:
                    logger.error(f"CLOSE FAILED {pair}: no account")
                    return False
                
                account = accounts.get_row(0)
                direction = pos['direction']
                buy_sell = fxcorepy.Constants.SELL if direction == 'LONG' else fxcorepy.Constants.BUY
                amount = str(pos['amount'])
                
                request = self.fx.create_order_request(
                    command=fxcorepy.Constants.Commands.CREATE_ORDER,
                    order_type=fxcorepy.Constants.Orders.TRUE_MARKET_CLOSE,
                    OFFER_ID=str(offer.offer_id),
                    ACCOUNT_ID=str(account.account_id),
                    BUY_SELL=buy_sell,
                    AMOUNT=amount,
                    TRADE_ID=order_id,
                )
                
                response = self.fx.send_request(request)
                logger.info(f"CLOSE {pair} {direction} amt={amount}")
            except Exception as e:
                logger.error(f"CLOSE FAILED {pair}: {e}")
                return False
        else:
            logger.info(f"CLOSE (sim) {pair}")
        
        return True

    def get_offer(self, pair):
        """Get offer for a pair."""
        return self.offers.get(pair)
    
    def _get_current_prices(self, pair):
        """Get current bid/ask prices from FXCM offers table."""
        try:
            offer = self.offers.get(pair)
            if offer:
                # offer is a row from the offers table
                # Get bid and ask columns
                bid = float(offer.get_cell(3))  # bid column
                ask = float(offer.get_cell(4))  # ask column
                return bid, ask
        except Exception:
            pass
        return None, None

    def check_entries(self, prices, now):
        """Check for new entry signals using v79 strategy."""
        for pair in PAIRS:
            # Check cooldown
            last_signal = self.last_signal_time.get(pair)
            if last_signal and (now - last_signal).total_seconds() < COOLDOWN_MINUTES * 60:
                continue
            
            # Check if position already exists
            if self._has_position_for_pair(pair):
                continue
            
            # Log prices for debugging (only when signal detected)
            # Removed to reduce noise - will log in signal generation instead
            
            # Get signal
            signal, rsi, current_price, bid, ask, m5_signal = self._get_adaptive_signal(pair, prices)
            
            if signal is None:
                # Log why no signal
                if m5_signal is not None:
                    logger.info(f"{pair}: m5_signal={m5_signal} but no final signal (filters blocked)")
                continue
            
            # Calculate SL/TP
            if signal == 'LONG':
                entry_price = ask
                sl = entry_price - MIN_SL_PIPS * PIP_MULT
                tp = entry_price + TP_PIPS * PIP_MULT
            else:
                entry_price = bid
                sl = entry_price + MIN_SL_PIPS * PIP_MULT
                tp = entry_price - TP_PIPS * PIP_MULT
            
            # Log entry decision
            logger.info(f"ENTRY_DECISION pair={pair} signal={signal} rsi={rsi:.1f} "
                       f"entry={entry_price:.5f} sl={sl:.5f} tp={tp:.5f} m5_signal={m5_signal}")
            
            # Open position
            order_id = self._open_fxcm_position(pair, signal, entry_price, sl, tp, TRADE_AMOUNT)
            
            if order_id:
                pos_key = f"{pair}_v79"
                self.positions[pos_key] = {
                    'pair': pair,
                    'direction': signal,
                    'entry': entry_price,
                    'sl': sl,
                    'tp': tp,
                    'amount': TRADE_AMOUNT,
                    'order_id': order_id,
                    'session': 'v79',
                    'time': now.isoformat(),
                    'type': 'M5_BREAK',
                }
                self.last_signal_time[pair] = now

    def check_exits(self, prices):
        """Check for exit signals (TP/SL hit)."""
        for pos_key in list(self.positions.keys()):
            pos = self.positions[pos_key]
            pair = pos['pair']
            
            # Get real-time prices from FXCM offers table (not stale historical data)
            # This ensures SL/TP are checked against current market prices
            real_bid, real_ask = self._get_current_prices(pair)
            if real_bid is None or real_ask is None:
                # Fallback to historical prices if real-time unavailable
                price = prices.get(pair)
                if not price:
                    continue
                bid = price['bid']
                ask = price['ask']
            else:
                bid = real_bid
                ask = real_ask
            
            direction = pos['direction']
            sl = pos['sl']
            tp = pos['tp']
            entry = pos['entry']
            
            # Check if SL or TP is hit
            hit_sl = (direction == 'LONG' and bid <= sl) or (direction == 'SHORT' and ask >= sl)
            hit_tp = (direction == 'LONG' and ask >= tp) or (direction == 'SHORT' and bid <= tp)
            
            if hit_sl or hit_tp:
                exit_price = sl if hit_sl else tp
                pnl_pips = (exit_price - entry) / PIP_MULT if direction == 'LONG' else (entry - exit_price) / PIP_MULT
                pnl_usd = pnl_pips * PIP_VALUE
                outcome = 'TP' if hit_tp else 'SL'
                
                logger.info(f"EXIT_DECISION pair={pair} direction={direction} outcome={outcome} "
                           f"entry={entry:.5f} exit={exit_price:.5f} "
                           f"sl={sl:.5f} tp={tp:.5f} "
                           f"pnl_pips={pnl_pips:+.1f} pnl_usd={pnl_usd:+.2f}")
                
                if self._close_fxcm_position(pair, pos_key, prices):
                    self._log_trade(pos, exit_price, outcome, pnl_pips, pnl_usd)
                    del self.positions[pos_key]
                    logger.info(f"EXIT {outcome} {pair} {direction} pnl={pnl_pips:+.1f}p")

    def _log_trade(self, pos, exit_price, outcome, pnl_pips, pnl_usd):
        """Log trade to file."""
        trade = {
            'time': datetime.utcnow().isoformat(),
            'instrument': pos['pair'],
            'direction': pos['direction'],
            'entry_price': pos['entry'],
            'exit_price': exit_price,
            'pnl_pips': pnl_pips,
            'pnl_usd': pnl_usd,
            'outcome': outcome,
            'amount': pos['amount'],
            'order_id': pos['order_id'],
        }
        date = datetime.utcnow().strftime('%Y%m%d')
        trade_file = f'results/trade_{date}.jsonl'
        try:
            with open(trade_file, 'a') as f:
                f.write(json.dumps(trade) + '\n')
        except Exception:
            pass
        if date not in self.daily_trades:
            self.daily_trades[date] = []
        self.daily_trades[date].append(trade)

    def report(self):
        """Generate daily report."""
        now = datetime.utcnow()
        today = self.daily_trades.get(now.strftime('%Y%m%d'), [])
        total_pnl = sum((t.get('pnl_usd') or 0) for t in today)
        wins = sum(1 for t in today if (t.get('pnl_usd') or 0) > 0)
        logger.info(f"--- {now.strftime('%Y-%m-%d')} Report ---")
        logger.info(f"Open positions: {len(self.positions)}")
        logger.info(f"Today trades: {len(today)}")
        if today:
            logger.info(f"WR: {wins}/{len(today)} ({wins/max(len(today),1)*100:.1f}%)")
            logger.info(f"P/L: ${total_pnl:+.2f}")
        if self.account_summary:
            try:
                bal = float(self.account_summary.get_cell('Balance'))
                logger.info(f"Balance: ${bal:.2f}")
            except Exception:
                pass

    def run(self):
        """Main trading loop."""
        if not self.connect():
            logger.error("Connection failed, exiting")
            return
        
        logger.info(f"--- LIVE TRADING ENGINE STARTED ({VERSION}) ---")
        logger.info(f"Startup time: {datetime.utcnow()}")
        logger.info(f"Strategy: M5 Swing Break + M15 4h Trend Confirmation")
        logger.info(f"Loop interval: {CHECK_INTERVAL} seconds")
        
        # Track last data refresh time
        last_data_refresh = datetime.utcnow()
        DATA_REFRESH_INTERVAL = 60  # Refresh data every 60 seconds
        
        while self.is_running:
            try:
                now = datetime.utcnow()
                
                # Periodically refresh historical data (when streaming is unavailable)
                if (now - last_data_refresh).total_seconds() >= DATA_REFRESH_INTERVAL:
                    logger.info("Refreshing historical data...")
                    self._fetch_historical_data()
                    last_data_refresh = now
                
                # Get current prices
                prices = {}
                for pair in PAIRS:
                    if pair in self.m1_bid and pair in self.m1_ask:
                        prices[pair] = {
                            'bid': self.m1_bid[pair],
                            'ask': self.m1_ask[pair],
                        }
                
                if len(prices) == 0:
                    time.sleep(CHECK_INTERVAL)
                    continue
                
                # Check for new entries
                self.check_entries(prices, now)
                
                # Check for exits
                self.check_exits(prices)
                
                # Report every hour
                if (now - self.last_report).total_seconds() >= 3600:
                    self.report()
                    self.last_report = now
                
                time.sleep(CHECK_INTERVAL)
                
            except KeyboardInterrupt:
                logger.info("Keyboard interrupt, shutting down")
                self.is_running = False
            except Exception as e:
                logger.error(f"Error in main loop: {e}")
                time.sleep(CHECK_INTERVAL)
        
        self.disconnect()
        logger.info("Trading engine stopped")


if __name__ == '__main__':
    trader = SessionOpenBreakTrader()
    trader.run()
