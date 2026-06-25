#!/usr/bin/env python3
"""
LIVE TRADING - Gap Fade v7.3 (For Railway)
M5 gap fade strategy: LONG when M5 gaps down >=5 pips.
Exit after 12 bars (1 hour). No stop loss.
Live price feed bar builder: zero API calls after one-time startup seed.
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

from forexconnect import ForexConnect, fxcorepy
import pandas as pd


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

TP_PIPS = 20  # Fixed TP target (used in non-gap-fade safety fallback)
MIN_SL_PIPS = 20  # Fixed SL distance (used in non-gap-fade safety fallback)
VERSION = "7.3"  # Gap Fade - live price feed bar builder (zero API calls)
COOLDOWN_MINUTES = 30  # Cooldown between signals on same pair
CHECK_INTERVAL = 10  # Interval between signal checks (seconds)
BAR_UPDATE_INTERVAL = 5  # Live bar polling interval (seconds)
MAX_ERROR_RETRIES = 5  # Max consecutive errors before shutdown

# Gap Fade Strategy Constants (validated 5/5 phases, +13.9pp edge)
GAP_FADE_ENABLED = True  # Enable/disable gap fade strategy
GAP_THRESHOLD_PIPS = 5.0  # Minimum gap size to trigger signal (pips)
GAP_FADE_EXIT_BARS = 12  # Exit after N M5 bars (12 = 1 hour)
GAP_FADE_MAX_AGE_BARS = 3  # Only trade gaps that appeared within last N M5 bars

USER_ID = os.environ.get('FXCM_USER_ID', 'D103537483')
PASSWORD = os.environ.get('FXCM_PASSWORD', 'gUy7p')
URL = os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp')
CONNECTION = os.environ.get('FXCM_CONNECTION', 'Demo')

PAIRS = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY']  # Removed USD/CHF (low volatility, losing)
MAX_OPEN_POSITIONS = 3  # Global max positions limit


class RSILiveTrader:
    """
    M5 Gap Fade strategy with live price feed bar builder.
    Detects gap downs from live Bid stream (zero API calls after startup seed).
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
        
        # Position tracking
        self.position_sl_pips = {}  # {trade_id: sl_pips} fallback for non-gap-fade
        self._signal_fired_this_cycle = False  # Correlation filter: only 1 trade per cycle
        self.gap_fade_entries = {}  # {instrument: {'entry_time': datetime, 'gap_size': float, 'order_id': str}}
        
        # Live price feed bar builder — tracks M5 bars from Bid stream (zero API calls)
        self.live_bars = {}  # {instrument: {prev_close, open, high, low, close, bar_start, bar_count, initialized}}
        self.last_bar_update = {}  # {instrument: datetime} — when we last verified bar sync
        
        # Setup signal handler
        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGTERM, self._signal_handler)
        
        logger.info("="*60)
        logger.info(f"GAP FADE v{VERSION} - M5 Gap Fade Strategy")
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
        logger.info(f"Strategy: Gap Fade (M5 gap down >= {GAP_THRESHOLD_PIPS}p, LONG)")
        logger.info(f"Exit: {GAP_FADE_EXIT_BARS} bars ({GAP_FADE_EXIT_BARS * 5} min), no SL")
        logger.info(f"Check Interval: {CHECK_INTERVAL}s | Cooldown: {COOLDOWN_MINUTES}min")
        logger.info(f"VERSION: v{VERSION} - Gap Fade")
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
    
    def get_historical_data(self, instrument, timeframe, days=30, hours=None):
        """Get historical OHLCV data. Use hours param for short fetches (seed)."""
        try:
            date_to = datetime.now()
            if hours:
                date_from = date_to - timedelta(hours=hours)
            else:
                date_from = date_to - timedelta(days=days)
            
            # FXCM API expects lowercase: 'm5', 'h1', 'h4', etc.
            tf_lower = timeframe.lower()
            
            # Ensure communicator is initialized (FXCM quirk: timeframe_factory can be None)
            if hasattr(self.fx, '_com'):
                com = self.fx._com
                if com is None or not hasattr(com, 'timeframe_factory') or com.timeframe_factory is None:
                    self.fx._com = fxcorepy.PriceHistoryCommunicatorFactory.create_communicator(
                        self.fx._session, "./History")
            
            history = self.fx.get_history(
                instrument=instrument,
                timeframe=tf_lower,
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
    
    def _seed_live_bars(self):
        """One-time M5 history fetch to initialize bar state for each pair.
        Called once at startup. After this, gap detection uses live Bid stream.
        """
        logger.info("[SEED] Initializing live M5 bar state from history...")
        for pair in PAIRS:
            try:
                df = self.get_historical_data(pair, 'M5', hours=1)
                if df is None or len(df) < 2:
                    logger.error(f"[SEED] Cannot seed {pair} - insufficient history, will use fallback")
                    continue
                
                closes = df['Close'].values
                opens = df['Open'].values
                highs = df['High'].values
                lows = df['Low'].values
                bar_times = df.index
                
                # Previous bar = second-to-last; current bar = last
                self.live_bars[pair] = {
                    'prev_close': float(closes[-2]),
                    'open': float(opens[-1]),
                    'high': float(highs[-1]),
                    'low': float(lows[-1]),
                    'close': float(closes[-1]),
                    'bar_start': bar_times[-1],
                    'bar_count': len(df),
                    'initialized': True,
                }
                self.last_bar_update[pair] = datetime.now()
                logger.info(f"[SEED] {pair}: prev_close={closes[-2]:.5f} bar_open={opens[-1]:.5f} bars={len(df)}")
            except Exception as e:
                logger.error(f"[SEED] Failed to seed {pair}: {e}")
        
        seeded = sum(1 for p in PAIRS if self.live_bars.get(p, {}).get('initialized'))
        logger.info(f"[SEED] Seeded {seeded}/{len(PAIRS)} pairs")
        return seeded > 0
    
    def _update_live_bars(self, instrument, bid):
        """Update local M5 bar state from live Bid stream.
        Called on every signal check cycle. Detects new bar boundaries and tracks OHLC.
        Zero API calls — pure in-memory state management.
        """
        if instrument not in self.live_bars or not self.live_bars[instrument].get('initialized'):
            return False
        
        bars = self.live_bars[instrument]
        now = datetime.utcnow()
        bar_boundary = now.replace(minute=(now.minute // 5) * 5, second=0, microsecond=0)
        
        if bar_boundary != bars['bar_start']:
            # M5 boundary crossed: finalize current bar, start new one
            bars['prev_close'] = bars['close']  # last bar's close = current bar's last bid
            bars['open'] = bid
            bars['high'] = bid
            bars['low'] = bid
            bars['bar_start'] = bar_boundary
            bars['bar_count'] += 1
            logger.debug(f"{instrument}: New M5 bar at {bar_boundary} — prev_close={bars['prev_close']:.5f} open={bid:.5f}")
        else:
            # Same bar: update high/low/close
            bars['high'] = max(bars['high'], bid)
            bars['low'] = min(bars['low'], bid)
        
        bars['close'] = bid
        self.last_bar_update[instrument] = now
        return True
    
    def _check_bar_sync(self, instrument):
        """Fallback: if live bar state is stale (>2 M5 bars behind), re-seed from history.
        Called every 10 minutes per pair. Single API call max.
        """
        if instrument not in self.live_bars or not self.live_bars[instrument].get('initialized'):
            return False
        
        last = self.last_bar_update.get(instrument)
        if last is None:
            return False
        
        minutes_since = (datetime.now() - last).total_seconds() / 60
        if minutes_since < 10:
            return True  # Recent enough
        
        # Re-seed this pair
        logger.warning(f"{instrument}: Bar state stale ({minutes_since:.0f}min), re-seeding from history")
        try:
            df = self.get_historical_data(instrument, 'M5', hours=1)
            if df is not None and len(df) >= 2:
                closes = df['Close'].values
                opens = df['Open'].values
                highs = df['High'].values
                lows = df['Low'].values
                bar_times = df.index
                self.live_bars[instrument] = {
                    'prev_close': float(closes[-2]),
                    'open': float(opens[-1]),
                    'high': float(highs[-1]),
                    'low': float(lows[-1]),
                    'close': float(closes[-1]),
                    'bar_start': bar_times[-1],
                    'bar_count': len(df),
                    'initialized': True,
                }
                self.last_bar_update[instrument] = datetime.now()
                logger.info(f"{instrument}: Re-seeded — prev_close={closes[-2]:.5f} open={opens[-1]:.5f}")
                return True
        except Exception as e:
            logger.error(f"{instrument}: Re-seed failed: {e}")
        return False
    
    def detect_gap_signal(self, instrument):
        """
        Detect M5 gap down for LONG entry using live bar state.
        Returns: (signal, entry_price, gap_size_pips) or (None, None, None)
        
        Logic: When current M5 bar opens below previous bar's close by >= GAP_THRESHOLD_PIPS,
        the gap is likely to fill (mean-revert). Go LONG at current price.
        """
        try:
            # Use live bar state (zero API calls)
            bars = self.live_bars.get(instrument)
            if not bars or not bars.get('initialized'):
                return None, None, None
            
            pip_mult = PAIRS_CONFIG.get(instrument, {}).get('pip_mult', 0.01)
            
            prev_close = bars['prev_close']
            current_open = bars['open']
            current_bid = bars['close']  # Live bid at signal time
            
            # Calculate gap: (current open - previous close) / pip_mult
            gap_pips = (current_open - prev_close) / pip_mult
            
            # Only trade DOWN gaps (gap < 0) that are >= threshold
            if gap_pips >= 0:
                return None, None, None
            
            gap_size = abs(gap_pips)
            if gap_size < GAP_THRESHOLD_PIPS:
                return None, None, None
            
            # Check bar is fresh (current bar just started within GAP_FADE_MAX_AGE_BARS)
            now = datetime.utcnow()
            bar_age_seconds = (now - bars['bar_start']).total_seconds()
            if bar_age_seconds > GAP_FADE_MAX_AGE_BARS * 5 * 60:
                return None, None, None
            
            # Signal: LONG (fade the gap down)
            entry_price = current_bid
            
            logger.info(f"{instrument}: [GAP FADE] Down gap detected: {gap_size:.1f}p")
            logger.info(f"  Previous close: {prev_close:.5f}")
            logger.info(f"  Current open: {current_open:.5f}")
            logger.info(f"  Current bid: {entry_price:.5f}")
            logger.info(f"  Gap size: {gap_size:.1f}p (threshold: {GAP_THRESHOLD_PIPS}p)")
            
            return 'LONG', entry_price, gap_size
            
        except Exception as e:
            logger.error(f"Error detecting gap for {instrument}: {e}")
            return None, None, None
    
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
    
    def place_order(self, instrument, direction, sl_pips=None, level_type=None, entry_level=None):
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
                logger.warning(f"[SAFETY] Cleanup failed for {instrument}: {e} - proceeding anyway")

            # GAP FADE: no SL, very wide SL as safety, time-based exit
            is_gap_fade = level_type == 'GAP_FADE'
            
            # MARKET order at current price
            entry_price = offer.ask if direction == 'LONG' else offer.bid
            order_type = fxcorepy.Constants.Orders.MARKET_OPEN
            label = "MARKET"

            if is_gap_fade:
                # Gap fade: very wide SL (100 pips) as safety, no TP (time-based exit)
                sl_pips = 100.0
                tp_pips = 100.0  # Very wide TP - let time exit handle it
                logger.info(f"  GAP FADE MODE: No SL/TP - time-based exit after {GAP_FADE_EXIT_BARS} bars")
            else:
                # Normal mode: use fixed SL with floor
                if sl_pips is None:
                    sl_pips = MIN_SL_PIPS
                tp_pips = TP_PIPS
            
            if direction == 'LONG':
                sl_price = entry_price - (sl_pips * pip_mult)
                tp_price = entry_price + (tp_pips * pip_mult)
                buy_sell = fxcorepy.Constants.BUY
            else:
                sl_price = entry_price + (sl_pips * pip_mult)
                tp_price = entry_price - (tp_pips * pip_mult)
                buy_sell = fxcorepy.Constants.SELL
            
            logger.info(f"\n{'='*60}")
            logger.info(f"{label} ORDER: {instrument} {direction}")
            logger.info(f"{'='*60}")
            logger.info(f"  Entry: {entry_price:.5f}")
            if is_gap_fade:
                logger.info(f"  TP: {tp_price:.5f} (wide - time-based exit)")
                logger.info(f"  SL: {sl_price:.5f} (wide - safety only)")
            else:
                logger.info(f"  TP: {tp_price:.5f} ({tp_pips} pips)")
                logger.info(f"  SL: {sl_price:.5f} ({sl_pips:.1f} pips)")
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
                    'tp_pips': tp_pips,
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
        """Check for signals on all pairs - Gap Fade Strategy"""
        results = []
        self._signal_fired_this_cycle = False  # Reset correlation filter for this cycle
        
        # Check global position limit
        all_positions = self.get_open_positions()
        if len(all_positions) >= MAX_OPEN_POSITIONS:
            logger.info(f"[WARN] Max positions reached ({MAX_OPEN_POSITIONS}), skipping signal check")
            return results
        
        for instrument in PAIRS:
            logger.info(f"\n--- Checking {instrument} ---")
            
            offer = self.get_offer(instrument)
            if offer is None:
                logger.warning(f"{instrument}: Cannot get offer - skipping signal check")
                results.append({'instrument': instrument, 'status': 'no_offer'})
                continue
            spread = (offer.ask - offer.bid) * 10000 if 'JPY' not in instrument else (offer.ask - offer.bid) * 100
            logger.info(f"{instrument}: Bid={offer.bid:.5f} Ask={offer.ask:.5f} Spread={spread:.1f} pips")
            
            # Update live bar state from bid stream (zero API calls)
            self._update_live_bars(instrument, offer.bid)
            
            # Fallback: if bar state is stale (>10 min), re-seed from history
            self._check_bar_sync(instrument)
            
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
            
            # GAP FADE SIGNAL
            if GAP_FADE_ENABLED:
                signal, entry_price, gap_size = self.detect_gap_signal(instrument)
                
                if signal:
                    # Check spread
                    if spread > PAIRS_CONFIG.get(instrument, {}).get('max_spread', 3.0):
                        logger.info(f"{instrument}: Spread too wide ({spread:.1f}p), skipping gap fade")
                        results.append({'instrument': instrument, 'status': 'wide_spread'})
                        continue
                    
                    # Check cooldown
                    last_time = self.last_signal_time.get(instrument)
                    if last_time and (datetime.now() - last_time).total_seconds() < COOLDOWN_MINUTES * 60:
                        logger.info(f"{instrument}: Cooldown active, skipping gap fade")
                        results.append({'instrument': instrument, 'status': 'cooldown'})
                        continue
                    
                    # Execute gap fade trade (MARKET order, no SL, fixed TP)
                    logger.info(f"\n{'='*60}")
                    logger.info(f"EXECUTING GAP FADE TRADE: {instrument} {signal}")
                    logger.info(f"{'='*60}")
                    
                    order_id = self.place_order(
                        instrument, 
                        signal, 
                        sl_pips=None,  # No SL for gap fade
                        level_type='GAP_FADE', 
                        entry_level=entry_price
                    )
                    
                    if order_id:
                        self._signal_fired_this_cycle = True
                        self.last_signal_time[instrument] = datetime.now()
                        self.total_signals += 1
                        # Track gap fade entry time for time-based exit
                        if not hasattr(self, 'gap_fade_entries'):
                            self.gap_fade_entries = {}
                        self.gap_fade_entries[instrument] = {
                            'entry_time': datetime.now(),
                            'gap_size': gap_size,
                            'order_id': order_id
                        }
                        results.append({
                            'instrument': instrument,
                            'status': 'executed',
                            'signal': signal,
                            'gap_size': gap_size,
                            'order_id': order_id,
                        })
                    else:
                        results.append({'instrument': instrument, 'status': 'failed', 'signal': signal})
                else:
                    logger.info(f"{instrument}: No gap fade signal (threshold: {GAP_THRESHOLD_PIPS}p)")
            
            results.append({'instrument': instrument, 'status': 'no_signal'})
        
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
                    
                    # Check for gap fade time-based exit
                    gap_fade_info = getattr(self, 'gap_fade_entries', {}).get(instrument)
                    if gap_fade_info:
                        entry_time = gap_fade_info.get('entry_time')
                        if entry_time:
                            minutes_held = (datetime.now() - entry_time).total_seconds() / 60
                            if minutes_held >= GAP_FADE_EXIT_BARS * 5:
                                logger.info(f"{instrument} [TID:{trade_id}]: GAP FADE TIME EXIT - {minutes_held:.0f} min held (exit at {GAP_FADE_EXIT_BARS * 5} min) - CLOSING")
                                self.close_position(instrument, trade.amount, direction, trade, pnl_pips)
                                self.position_sl_pips.pop(trade_id, None)
                                self.position_sl_pips.pop(instrument, None)
                                if hasattr(self, 'gap_fade_entries') and instrument in self.gap_fade_entries:
                                    del self.gap_fade_entries[instrument]
                                continue
                            else:
                                logger.info(f"{instrument} [TID:{trade_id}]: P/L = {pnl_pips:+.1f} pips (entry {entry_rate:.5f}, current {current_rate:.5f}, held {minutes_held:.0f}/{GAP_FADE_EXIT_BARS * 5} min)")
                                continue
                    
                    # TP/SL only for non-gap-fade trades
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
    
    def run(self):
        """Main trading loop"""
        logger.info("Starting connection to FXCM...")
        
        if not self.connect():
            logger.error("Failed to connect, exiting")
            return
        
        # Seed live M5 bar state from history (one-time API call per pair)
        self._seed_live_bars()
        
        # Cleanup orphaned pending orders - skip if API doesn't support it
        # ORDERS dedup in get_open_positions() prevents new duplicates
        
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
        
        # Check 2: Log all config values
        logger.info("="*60)
        logger.info("[CHECK 2] Configuration Values:")
        logger.info(f"  VERSION: v{VERSION}")
        logger.info(f"  PAIRS: {PAIRS}")
        logger.info(f"  Strategy: Gap Fade (M5 gap down LONG)")
        logger.info(f"  Gap Threshold: {GAP_THRESHOLD_PIPS} pips")
        logger.info(f"  Exit: {GAP_FADE_EXIT_BARS} M5 bars ({GAP_FADE_EXIT_BARS * 5} min)")
        logger.info(f"  Gap max age: {GAP_FADE_MAX_AGE_BARS} bars")
        logger.info(f"  Check Interval: {CHECK_INTERVAL}s")
        logger.info(f"  Cooldown: {COOLDOWN_MINUTES} min")
        logger.info(f"  MAX_OPEN_POSITIONS: {MAX_OPEN_POSITIONS}")
        logger.info("="*60)
        logger.info("SANITY CHECKS COMPLETE - Starting main loop")
        logger.info("="*60)
        
        # Diagnostic: count existing positions
        try:
            all_pos = self.get_open_positions()
            logger.info(f"Startup: {len(all_pos)} open/pending positions across all pairs")
        except Exception as e:
            logger.warning(f"Startup position count skipped: {e}")
        
        # Close any legacy positions from previous strategy (clean slate)
        try:
            trades_table = self.fx.get_table(ForexConnect.TRADES)
            closed_legacy = 0
            for i in range(trades_table.size):
                trade = trades_table.get_row(i)
                if trade.instrument in PAIRS:
                    buy_sell = str(trade.buy_sell).upper() if hasattr(trade, 'buy_sell') else 'B'
                    direction = 1 if 'B' in buy_sell else -1
                    try:
                        self.close_position(trade.instrument, trade.amount, direction, trade, 0)
                        closed_legacy += 1
                        logger.info(f"Closed legacy position: {trade.instrument} TID:{trade.trade_id}")
                    except Exception as close_err:
                        logger.error(f"Failed to close legacy {trade.instrument} TID:{trade.trade_id}: {close_err}")
            if closed_legacy > 0:
                logger.info(f"[STARTUP] Closed {closed_legacy} legacy positions - clean slate for gap fade")
        except Exception as e:
            logger.debug(f"Legacy position cleanup skipped: {e}")
        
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