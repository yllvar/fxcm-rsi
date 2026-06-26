#!/usr/bin/env python3
"""
LIVE TRADING - ORB-SHORT v9.0 (For Railway)
ORB-SHORT: Enter SHORT when H1 Close < PrevH1_Open - 0.7 * PrevH1_Range.
Backtested: 63/63 walk-forward windows positive, Sharpe 5.6-9.8 across 3 JPY pairs.
Per-pair SL/TP, skip hours 21-22 UTC.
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

# --- Constants ---
VERSION = "9.0"
CHECK_INTERVAL = 10
BAR_UPDATE_INTERVAL = 5
MAX_ERROR_RETRIES = 5
COOLDOWN_MINUTES = 30
MAX_OPEN_POSITIONS = 3
SCALE = 0.7
MAX_HOLD_HOURS = 15
SKIP_HOURS = [21, 22]

PAIRS_CONFIG = {
    'EUR/JPY': {
        'pip_mult': 0.01,
        'max_spread': 3.0,
        'sl_pips': 18.0,
        'tp_pips': 30.0,
    },
    'GBP/JPY': {
        'pip_mult': 0.01,
        'max_spread': 3.0,
        'sl_pips': 12.0,
        'tp_pips': 30.0,
    },
    'AUD/JPY': {
        'pip_mult': 0.01,
        'max_spread': 3.0,
        'sl_pips': 20.0,
        'tp_pips': 25.0,
    },
}

PAIRS = list(PAIRS_CONFIG.keys())

USER_ID = os.environ.get('FXCM_USER_ID', 'D103537483')
PASSWORD = os.environ.get('FXCM_PASSWORD', 'gUy7p')
URL = os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp')
CONNECTION = os.environ.get('FXCM_CONNECTION', 'Demo')


class RSILiveTrader:
    """
    ORB-SHORT v9.0: Enter SHORT when H1 Close < PrevH1_Open - 0.7 * PrevH1_Range.
    Builds H1 bars from live M5 bid stream. Checks signal at each H1 boundary.
    """

    def __init__(self):
        self.fx = None
        self.account = None
        self.last_signal_time = {}
        self.error_count = 0
        self.is_running = True
        self.start_time = datetime.now()
        self.last_report_time = datetime.now()

        # Stats
        self.total_checks = 0
        self.total_signals = 0
        self.total_trades = 0
        self.trade_history = []

        # M5 bar state (from live bid stream)
        self.live_bars = {}
        self.last_bar_update = {}

        # H1 bar state (built from M5 bars)
        self.h1_bars = {}

        # Track which H1 boundary was last checked per pair (avoid redundant signal checks)
        self._last_h1_signal_check = {}

        # Position tracking
        self.entries = {}

        # Signal handler
        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGTERM, self._signal_handler)

        logger.info("=" * 60)
        logger.info("ORB-SHORT v9.0 - H1 PrevBar Open-Range Breakdown")
        logger.info("=" * 60)
        try:
            import subprocess
            git_commit = subprocess.check_output(
                ['git', 'rev-parse', '--short', 'HEAD'],
                cwd=os.path.dirname(os.path.abspath(__file__))
            ).decode().strip()
            git_status = subprocess.check_output(
                ['git', 'status', '--porcelain'],
                cwd=os.path.dirname(os.path.abspath(__file__))
            ).decode().strip()
            is_dirty = "DIRTY" if git_status else "CLEAN"
        except Exception:
            git_commit = "UNKNOWN"
            is_dirty = "UNKNOWN"

        file_hash = hashlib.md5(open(__file__, 'rb').read()).hexdigest()[:8]
        deploy_ts = datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')

        logger.info(f"DEPLOY: git={git_commit} ({is_dirty}) md5={file_hash} time={deploy_ts}")
        logger.info(f"User: {USER_ID} | Connection: {CONNECTION}")
        logger.info(f"Pairs: {PAIRS} | Scale: {SCALE}")
        for p, c in PAIRS_CONFIG.items():
            logger.info(f"  {p}: SL={c['sl_pips']}p TP={c['tp_pips']}p")
        logger.info(f"Cooldown: {COOLDOWN_MINUTES}min | Max Hold: {MAX_HOLD_HOURS}h")
        logger.info(f"Skip Hours: {SKIP_HOURS} UTC")
        logger.info("=" * 60)

    def _signal_handler(self, sig, frame):
        logger.info(f"Received signal {sig}, shutting down...")
        self.is_running = False

    def connect(self):
        try:
            self.fx = ForexConnect()
            self.fx.login(user_id=USER_ID, password=PASSWORD, url=URL, connection=CONNECTION)
            logger.info("Connected to FXCM")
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
        if self.fx:
            try:
                self.fx.logout()
            except Exception as e:
                logger.warning(f"Logout error: {e}")
            self.fx = None
            logger.info("Disconnected from FXCM")

    def get_offer(self, instrument):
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
        try:
            date_to = datetime.now()
            if hours:
                date_from = date_to - timedelta(hours=hours)
            else:
                date_from = date_to - timedelta(days=days)
            tf_lower = timeframe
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
        """One-time M5 history fetch to initialize bar state for each pair."""
        logger.info("[SEED] Initializing M5 bar state from history...")
        for pair in PAIRS:
            try:
                df = self.get_historical_data(pair, 'm5', hours=1)
                if df is None or len(df) < 2:
                    logger.error(f"[SEED] {pair}: insufficient history")
                    continue
                closes = df['Close'].values
                opens = df['Open'].values
                highs = df['High'].values
                lows = df['Low'].values
                bar_times = df.index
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
                logger.info(f"[SEED] {pair}: prev_close={closes[-2]:.5f} open={opens[-1]:.5f}")
            except Exception as e:
                logger.error(f"[SEED] Failed to seed {pair}: {e}")
        seeded = sum(1 for p in PAIRS if self.live_bars.get(p, {}).get('initialized'))
        logger.info(f"[SEED] Seeded {seeded}/{len(PAIRS)} pairs")
        return seeded > 0

    def _seed_h1_bars(self):
        """One-time H1 history fetch to initialize H1 bar state for each pair.
        Falls back to building H1 from M5 data if the H1 API fails.
        """
        logger.info("[SEED] Initializing H1 bar state from history...")
        for pair in PAIRS:
            try:
                df = self.get_historical_data(pair, 'H1', hours=3)
                if df is not None and len(df) >= 3:
                    prev_prev = df.iloc[-3]
                    prev = df.iloc[-2]
                    current = df.iloc[-1]
                    self.h1_bars[pair] = {
                        'prev_bar': {
                            'open': float(prev['Open']),
                            'high': float(prev['High']),
                            'low': float(prev['Low']),
                            'close': float(prev['Close']),
                        },
                        'prev_prev_bar': {
                            'open': float(prev_prev['Open']),
                            'high': float(prev_prev['High']),
                            'low': float(prev_prev['Low']),
                            'close': float(prev_prev['Close']),
                        },
                        'current': {
                            'open': float(current['Open']),
                            'high': float(current['High']),
                            'low': float(current['Low']),
                            'close': float(current['Close']),
                            'bar_start': df.index[-1],
                        },
                        'signal_checked_at': df.index[-2],
                        'initialized': True,
                    }
                    logger.info(
                        f"[SEED] {pair} (H1 API): prev_O={prev['Open']:.5f} "
                        f"prevprev_O={prev_prev['Open']:.5f} "
                        f"prev_range={prev['High'] - prev['Low']:.5f}"
                    )
                    continue

                # Fallback: build H1 from M5 data
                logger.info(f"[SEED] {pair}: H1 API unavailable, building from M5 data...")
                df_m5 = self.get_historical_data(pair, 'm5', hours=3)
                if df_m5 is None or len(df_m5) < 36:
                    logger.error(f"[SEED] {pair}: insufficient M5 data for H1 fallback")
                    continue

                # Aggregate 12 M5 bars into 1 H1 bar
                h1_bars_list = []
                for i in range(0, len(df_m5) - 11, 12):
                    chunk = df_m5.iloc[i:i + 12]
                    h1_bars_list.append({
                        'open': float(chunk['Open'].iloc[0]),
                        'high': float(chunk['High'].max()),
                        'low': float(chunk['Low'].min()),
                        'close': float(chunk['Close'].iloc[-1]),
                        'bar_start': chunk.index[0],
                    })

                if len(h1_bars_list) < 3:
                    logger.error(f"[SEED] {pair}: not enough M5-derived H1 bars ({len(h1_bars_list)})")
                    continue

                prev_prev = h1_bars_list[-3]
                prev = h1_bars_list[-2]
                current = h1_bars_list[-1]
                self.h1_bars[pair] = {
                    'prev_bar': {
                        'open': prev['open'],
                        'high': prev['high'],
                        'low': prev['low'],
                        'close': prev['close'],
                    },
                    'prev_prev_bar': {
                        'open': prev_prev['open'],
                        'high': prev_prev['high'],
                        'low': prev_prev['low'],
                        'close': prev_prev['close'],
                    },
                    'current': {
                        'open': current['open'],
                        'high': current['high'],
                        'low': current['low'],
                        'close': current['close'],
                        'bar_start': current['bar_start'],
                    },
                    'signal_checked_at': prev['bar_start'],
                    'initialized': True,
                }
                logger.info(
                    f"[SEED] {pair} (M5 fallback): prev_O={prev['open']:.5f} "
                    f"prevprev_O={prev_prev['open']:.5f} "
                    f"prev_range={prev['high'] - prev['low']:.5f}"
                )
            except Exception as e:
                logger.error(f"[SEED] Failed to seed H1 for {pair}: {e}")
        seeded = sum(1 for p in PAIRS if self.h1_bars.get(p, {}).get('initialized'))
        logger.info(f"[SEED] H1 seeded {seeded}/{len(PAIRS)} pairs")
        return seeded > 0

    def _update_live_bars(self, instrument, bid):
        """Update local M5 bar state from live Bid stream."""
        if instrument not in self.live_bars or not self.live_bars[instrument].get('initialized'):
            return False
        bars = self.live_bars[instrument]
        now = datetime.utcnow()
        bar_boundary = now.replace(minute=(now.minute // 5) * 5, second=0, microsecond=0)
        if bar_boundary != bars['bar_start']:
            bars['prev_close'] = bars['close']
            bars['open'] = bid
            bars['high'] = bid
            bars['low'] = bid
            bars['bar_start'] = bar_boundary
            bars['bar_count'] += 1
            logger.info(
                f"{instrument}: [M5] new bar at {bar_boundary.strftime('%H:%M')} "
                f"prev_close={bars['prev_close']:.5f} open={bid:.5f}"
            )
        else:
            bars['high'] = max(bars['high'], bid)
            bars['low'] = min(bars['low'], bid)
        bars['close'] = bid
        self.last_bar_update[instrument] = now
        return True

    def _update_h1_bars(self, instrument):
        """Update H1 bar state from M5 bar stream. Detects H1 boundaries."""
        if instrument not in self.live_bars or not self.live_bars[instrument].get('initialized'):
            return
        if instrument not in self.h1_bars or not self.h1_bars[instrument].get('initialized'):
            return

        bars = self.live_bars[instrument]
        h1 = self.h1_bars[instrument]
        now = datetime.utcnow()

        # Detect H1 boundary: minute=0 and at least 1 second past the boundary
        if now.minute == 0 and now.second < 2:
            # Check if we already processed this boundary
            h1_start = now.replace(second=0, microsecond=0)
            if h1['current'].get('bar_start') == h1_start:
                return
            # Check if current forming H1 bar is aligned with :00
            if bars.get('bar_start') and bars['bar_start'].minute == 0:
                # H1 boundary crossed: finalize current bar, shift
                h1['prev_prev_bar'] = dict(h1['prev_bar'])
                h1['prev_bar'] = dict(h1['current'])
                h1['current'] = {
                    'open': bars['close'],
                    'high': bars['close'],
                    'low': bars['close'],
                    'close': bars['close'],
                    'bar_start': h1_start,
                }
                h1['signal_checked_at'] = h1_start
                logger.info(
                    f"{instrument}: H1 boundary at {h1_start} -- "
                    f"prev_O={h1['prev_bar']['open']:.5f} "
                    f"prevprev_O={h1['prev_prev_bar']['open']:.5f} "
                    f"prev_range={h1['prev_bar']['high'] - h1['prev_bar']['low']:.5f}"
                )
        else:
            # Same H1 bar: update high/low/close
            h1['current']['high'] = max(h1['current']['high'], bars['close'])
            h1['current']['low'] = min(h1['current']['low'], bars['close'])
            h1['current']['close'] = bars['close']

    def detect_signal(self, instrument):
        """
        ORB-SHORT: Enter SHORT when H1 Close < PrevH1_Open - 0.7 * PrevH1_Range.
        Returns: ('SHORT', entry_price) or (None, None)
        """
        if instrument not in self.h1_bars or not self.h1_bars[instrument].get('initialized'):
            logger.info(f"{instrument}: [SIGNAL] H1 bar state NOT initialized >> cannot evaluate")
            return None, None

        h1 = self.h1_bars[instrument]
        prev = h1.get('prev_bar')
        prev_prev = h1.get('prev_prev_bar')

        if not prev or not prev_prev:
            logger.info(f"{instrument}: [SIGNAL] prev_bar or prev_prev_bar is None")
            return None, None

        prev_open = prev['open']
        prev_close = prev['close']
        prev_high = prev['high']
        prev_low = prev['low']
        prev_range = prev_high - prev_low
        entry_level = prev_open - prev_range * SCALE

        logger.info(
            f"{instrument}: [SIGNAL] prev_O={prev_open:.5f} prev_C={prev_close:.5f} "
            f"prev_H={prev_high:.5f} prev_L={prev_low:.5f} prev_range={prev_range:.5f} "
            f"entry_level={entry_level:.5f} (O-{SCALE}*R) "
            f"gap={prev_close - entry_level:+.5f}p"
        )

        if prev_close < entry_level:
            entry_hour = datetime.utcnow().hour
            logger.info(
                f"{instrument}: [SIGNAL] prev_C={prev_close:.5f} < entry_level={entry_level:.5f} "
                f"--> SIGNAL FIRED (entry_hour={entry_hour})"
            )
            if entry_hour in SKIP_HOURS:
                logger.info(f"{instrument}: [SIGNAL] hour {entry_hour} in skip list {SKIP_HOURS} >> rejected")
                return None, None

            offer = self.get_offer(instrument)
            if offer is None:
                logger.info(f"{instrument}: [SIGNAL] no offer available for entry")
                return None, None

            entry_price = offer.bid
            logger.info(
                f"{instrument}: *** ORB-SHORT ENTRY *** "
                f"bid={entry_price:.5f} SL={entry_price + PAIRS_CONFIG[instrument]['sl_pips'] * PAIRS_CONFIG[instrument]['pip_mult']:.5f} "
                f"TP={entry_price - PAIRS_CONFIG[instrument]['tp_pips'] * PAIRS_CONFIG[instrument]['pip_mult']:.5f}"
            )
            return 'SHORT', entry_price

        logger.info(f"{instrument}: [SIGNAL] no signal >> prev_C={prev_close:.5f} >= entry_level={entry_level:.5f}")
        return None, None

    def get_open_positions(self, instrument=None):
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
                    })
            return positions
        except Exception as e:
            logger.error(f"Error getting positions: {e}")
            return []

    def place_order(self, instrument, direction, entry_price=None):
        """Place MARKET order with per-pair SL/TP."""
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

            amount = 100000
            pip_mult = PAIRS_CONFIG[instrument]['pip_mult']
            sl_pips = PAIRS_CONFIG[instrument]['sl_pips']
            tp_pips = PAIRS_CONFIG[instrument]['tp_pips']

            # Safety: cancel existing pending orders for this instrument
            try:
                orders = self.fx.get_table(ForexConnect.ORDERS)
                if orders.size > 0:
                    cols = orders.get_row(0).columns
                    col_names = [cols.get(i).id for i in range(cols.size)]
                    oid_idx = col_names.index('order_id')
                    offer_idx = col_names.index('offer_id')
                    cancelled = 0
                    for j in range(orders.size):
                        o = orders.get_row(j)
                        if str(o.get_cell(offer_idx)) == str(offer.offer_id):
                            cancel_req = self.fx.create_order_request(
                                command=fxcorepy.Constants.Commands.DELETE_ORDER,
                                order_type=fxcorepy.Constants.Orders.LIMIT,
                                OFFER_ID=str(offer.offer_id),
                                ACCOUNT_ID=account.account_id,
                                ORDER_ID=str(o.get_cell(oid_idx)),
                                AMOUNT=o.get_cell(col_names.index('amount')),
                                BUY_SELL=o.get_cell(col_names.index('buy_sell')),
                                RATE=o.get_cell(col_names.index('rate')),
                            )
                            self.fx.send_request(cancel_req)
                            cancelled += 1
                    if cancelled > 0:
                        logger.warning(f"[SAFETY] Cancelled {cancelled} orphan order(s) for {instrument}")
            except Exception as e:
                logger.warning(f"[SAFETY] Cleanup failed: {e}")

            # Compute SL/TP prices
            if entry_price is None:
                entry_price = offer.bid
            if direction == 'LONG':
                sl_price = entry_price - (sl_pips * pip_mult)
                tp_price = entry_price + (tp_pips * pip_mult)
                buy_sell = fxcorepy.Constants.BUY
            else:
                sl_price = entry_price + (sl_pips * pip_mult)
                tp_price = entry_price - (tp_pips * pip_mult)
                buy_sell = fxcorepy.Constants.SELL

            logger.info(f"{'=' * 60}")
            logger.info(f"MARKET ORDER: {instrument} {direction}")
            logger.info(f"  Entry: {entry_price:.5f} | SL: {sl_price:.5f} ({sl_pips}p) | TP: {tp_price:.5f} ({tp_pips}p)")
            logger.info(f"  Amount: {amount} units")
            logger.info(f"{'=' * 60}")

            request = self.fx.create_order_request(
                order_type=fxcorepy.Constants.Orders.MARKET_OPEN,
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
                    'sl_price': sl_price,
                    'tp_price': tp_price,
                    'sl_pips': sl_pips,
                    'tp_pips': tp_pips,
                    'amount': amount,
                    'order_id': response.order_id,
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
                logger.warning(f"[WARN] {instrument}: Trading blocked by account")
            else:
                logger.error(f"Order FAILED: {instrument} {direction}")
                import traceback
                traceback.print_exc()
            return None

    def check_signals(self):
        """Check ORB-SHORT signal on all pairs. Only evaluates at H1 boundaries."""
        results = []
        self._check_cycle_count = getattr(self, '_check_cycle_count', 0) + 1

        all_positions = self.get_open_positions()
        pos_count = len(all_positions)
        if pos_count >= MAX_OPEN_POSITIONS:
            logger.info(f"[STATUS] Max positions reached ({MAX_OPEN_POSITIONS}), skipping signal check")
            return results

        for pair in PAIRS:
            offer = self.get_offer(pair)
            if offer is None:
                results.append({'instrument': pair, 'status': 'no_offer'})
                continue

            spread = (offer.ask - offer.bid) * 100
            max_spread = PAIRS_CONFIG[pair]['max_spread']
            if spread > max_spread:
                logger.info(f"{pair}: [STATUS] SPREAD {spread:.1f}p > {max_spread}p SKIP")
                results.append({'instrument': pair, 'status': 'wide_spread'})
                continue

            positions = self.get_open_positions(pair)
            if len(positions) > 0:
                pos = positions[0]
                logger.info(f"{pair}: [STATUS] HAS POSITION {pos['direction']} TID:{pos['trade_id']}")
                results.append({'instrument': pair, 'status': 'has_position'})
                continue

            # Only evaluate signal at H1 boundaries (when signal_checked_at changes)
            h1 = self.h1_bars.get(pair, {})
            last_checked = self._last_h1_signal_check.get(pair)
            current_checked = h1.get('signal_checked_at')
            if current_checked is None or current_checked == last_checked:
                results.append({'instrument': pair, 'status': 'no_h1_update'})
                continue

            sig, entry_price = self.detect_signal(pair)
            self._last_h1_signal_check[pair] = current_checked

            if sig is None:
                results.append({'instrument': pair, 'status': 'no_signal'})
                continue

            # Cooldown check
            last_time = self.last_signal_time.get(pair)
            if last_time and (datetime.now() - last_time).total_seconds() < COOLDOWN_MINUTES * 60:
                remaining = COOLDOWN_MINUTES - (datetime.now() - last_time).total_seconds() / 60
                logger.info(f"{pair}: [STATUS] COOLDOWN active ({remaining:.0f}min remaining)")
                results.append({'instrument': pair, 'status': 'cooldown'})
                continue

            logger.info(f"[EXEC] ORB-SHORT: {pair}")
            order_id = self.place_order(pair, sig, entry_price=entry_price)

            if order_id:
                self.last_signal_time[pair] = datetime.now()
                self.total_signals += 1
                self.entries[pair] = {
                    'entry_time': datetime.now(),
                    'direction': sig,
                    'order_id': order_id,
                }
                results.append({
                    'instrument': pair,
                    'status': 'executed',
                    'signal': sig,
                    'order_id': order_id,
                })
            else:
                results.append({'instrument': pair, 'status': 'failed'})

        return results

    def _save_trade(self, trade_record):
        trade_file = f"results/trade_{datetime.now().strftime('%Y%m%d')}.jsonl"
        with open(trade_file, 'a') as f:
            f.write(json.dumps(trade_record) + '\n')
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

    def manage_positions(self):
        """Monitor positions: time-based exit after MAX_HOLD_HOURS."""
        try:
            trades = self.fx.get_table(ForexConnect.TRADES)
            if trades.size == 0:
                logger.info("[POS] No open trades")
                return
            open_offers = self.fx.get_table(ForexConnect.OFFERS)
            accounts = self.fx.get_table(ForexConnect.ACCOUNTS)
            account = accounts.get_row(0) if accounts.size > 0 else None
            if not account:
                return

            logger.info(f"[POS] {trades.size} open trade(s) >> checking time-based exit")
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

                    offer = None
                    for j in range(open_offers.size):
                        o = open_offers.get_row(j)
                        if o.instrument == instrument:
                            offer = o
                            break
                    if not offer:
                        logger.info(f"{instrument} [TID:{trade_id}]: offer not found >> cannot monitor")
                        continue

                    current_rate = offer.bid if direction > 0 else offer.ask
                    pip_mult = PAIRS_CONFIG.get(instrument, {}).get('pip_mult', 0.0001)
                    pnl_pips = (current_rate - entry_rate) / pip_mult * direction

                    # Time-based exit
                    entry_info = self.entries.get(instrument)
                    if entry_info:
                        entry_time = entry_info.get('entry_time')
                        if entry_time:
                            minutes_held = (datetime.now() - entry_time).total_seconds() / 60
                            max_hold_minutes = MAX_HOLD_HOURS * 60
                            if minutes_held >= max_hold_minutes:
                                logger.info(
                                    f"{instrument} [TID:{trade_id}]: TIME EXIT triggered "
                                    f"{minutes_held:.0f}min >= {max_hold_minutes}min"
                                )
                                self.close_position(instrument, trade.amount, direction, trade, pnl_pips)
                                del self.entries[instrument]
                                continue
                            else:
                                logger.info(
                                    f"{instrument} [TID:{trade_id}]: P/L={pnl_pips:+.1f}p "
                                    f"held={minutes_held:.0f}/{max_hold_minutes}min "
                                    f"entry={entry_rate:.5f} current={current_rate:.5f}"
                                )
                                continue
                    else:
                        logger.info(
                            f"{instrument} [TID:{trade_id}]: P/L={pnl_pips:+.1f}p "
                            f"entry={entry_rate:.5f} current={current_rate:.5f} "
                            f"(no entry_info >> cannot track time exit)"
                        )

                except Exception as trade_err:
                    logger.error(f"Error managing trade {trade_id}: {trade_err}")
                    continue
        except Exception as e:
            logger.error(f"Error managing positions: {e}")

    def close_position(self, instrument, amount, direction, trade, pnl_pips=0):
        """Close a position using FXCM close trade API."""
        try:
            accounts_table = self.fx.get_table(ForexConnect.ACCOUNTS)
            account = accounts_table.get_row(0) if accounts_table.size > 0 else None
            if not account:
                logger.error(f"{instrument}: No account found")
                return

            offer = self.get_offer(instrument)
            if not offer:
                logger.error(f"{instrument}: Offer not found")
                return

            trade_id = trade.get_cell(0)
            buy = fxcorepy.Constants.BUY
            sell = fxcorepy.Constants.SELL
            buy_sell = sell if trade.buy_sell == buy else buy

            request = self.fx.create_order_request(
                order_type=fxcorepy.Constants.Orders.TRUE_MARKET_CLOSE,
                OFFER_ID=offer.offer_id,
                ACCOUNT_ID=account.account_id,
                BUY_SELL=buy_sell,
                AMOUNT=amount,
                TRADE_ID=trade_id
            )
            if request is None:
                logger.error(f"{instrument}: Cannot create close request")
                return

            resp = self.fx.send_request(request)
            if resp and resp.order_id:
                logger.info(f"{instrument}: Close sent: {resp.order_id}, P/L={pnl_pips:+.1f}p")
                self.trade_history.append({
                    'timestamp': datetime.now().isoformat(),
                    'instrument': instrument,
                    'action': 'CLOSE',
                    'trade_id': str(trade_id),
                    'pnl_pips': round(pnl_pips, 1),
                })
                with open('results/trade_history.json', 'w') as f:
                    json.dump(self.trade_history, f, indent=2)
                self.last_signal_time[instrument] = datetime.now()
            else:
                logger.warning(f"{instrument}: Close response empty")
        except Exception as e:
            logger.error(f"{instrument}: Error closing position: {e}")

    def _periodic_report(self):
        accounts_table = self.fx.get_table(ForexConnect.ACCOUNTS)
        account = accounts_table.get_row(0) if accounts_table.size > 0 else None
        logger.info(f"\n{'=' * 60}")
        logger.info("PERIODIC REPORT")
        logger.info(f"  Uptime: {(datetime.now() - self.start_time).total_seconds() / 3600:.1f}h")
        logger.info(f"  Checks: {self.total_checks} | Signals: {self.total_signals} | Trades: {self.total_trades}")
        if account:
            logger.info(f"  Balance: ${account.balance:,.2f} | Equity: ${account.equity:,.2f}")
        logger.info(f"  Open: {len(self.get_open_positions())}")
        logger.info(f"{'=' * 60}")

    def _final_report(self):
        accounts_table = self.fx.get_table(ForexConnect.ACCOUNTS) if self.fx else None
        account = accounts_table.get_row(0) if accounts_table and accounts_table.size > 0 else None
        report = {
            'timestamp': datetime.now().isoformat(),
            'duration_hours': (datetime.now() - self.start_time).total_seconds() / 3600,
            'total_checks': self.total_checks,
            'total_signals': self.total_signals,
            'total_trades': self.total_trades,
            'final_balance': float(account.balance) if account else 0,
            'final_equity': float(account.equity) if account else 0,
            'trade_history': self.trade_history,
        }
        with open('results/final_report.json', 'w') as f:
            json.dump(report, f, indent=2)
        logger.info(f"{'=' * 60}")
        logger.info("LIVE TRADING STOPPED")
        logger.info(f"  Duration: {report['duration_hours']:.1f}h")
        logger.info(f"  Trades: {report['total_trades']}")
        logger.info(f"  Balance: ${report['final_balance']:,.2f}")
        logger.info(f"{'=' * 60}")

    def run(self):
        logger.info("Starting connection to FXCM...")
        if not self.connect():
            logger.error("Failed to connect, exiting")
            return

        self._seed_live_bars()
        self._seed_h1_bars()

        # Startup sanity checks
        logger.info("=" * 60)
        logger.info("STARTUP SANITY CHECKS")
        for pair in PAIRS:
            offer = self.get_offer(pair)
            if offer is None:
                logger.error(f"[FAIL] {pair}: Cannot fetch offer")
            else:
                logger.info(f"[PASS] {pair}: Bid={offer.bid:.5f} Ask={offer.ask:.5f}")
        logger.info("STARTUP COMPLETE")
        logger.info("=" * 60)

        try:
            while self.is_running:
                try:
                    now = datetime.now()
                    self.total_checks += 1

                    # Heartbeat every 60 cycles (~10 min)
                    if self.total_checks % 60 == 0:
                        uptime_h = (now - self.start_time).total_seconds() / 3600
                        pos_count = len(self.get_open_positions())
                        last_signal = max(self.last_signal_time.values(), default=None)
                        last_signal_ago = f"{(now - last_signal).total_seconds() / 60:.0f}min ago" if last_signal else "none"
                        logger.info(
                            f"[HEARTBEAT] cycle={self.total_checks} uptime={uptime_h:.1f}h "
                            f"positions={pos_count} trades={self.total_trades} "
                            f"signals={self.total_signals} last_signal={last_signal_ago}"
                        )

                    # Update M5 bars from live bid stream
                    for pair in PAIRS:
                        offer = self.get_offer(pair)
                        if offer:
                            self._update_live_bars(pair, offer.bid)
                            self._update_h1_bars(pair)

                    # Check signals
                    self.check_signals()

                    # Manage positions
                    self.manage_positions()

                    # Periodic report
                    if (datetime.now() - self.last_report_time).total_seconds() >= 3600:
                        self._periodic_report()
                        self.last_report_time = datetime.now()

                    time.sleep(CHECK_INTERVAL)
                    self.error_count = 0

                except KeyboardInterrupt:
                    logger.info("Keyboard interrupt, shutting down")
                    break
                except Exception as e:
                    self.error_count += 1
                    logger.error(f"Error in main loop ({self.error_count}/{MAX_ERROR_RETRIES}): {e}")
                    import traceback
                    traceback.print_exc()
                    if self.error_count >= MAX_ERROR_RETRIES:
                        logger.critical(f"Max errors ({MAX_ERROR_RETRIES}) reached, shutting down")
                        break
                    time.sleep(60)
        finally:
            self._final_report()
            self.disconnect()


def main():
    trader = RSILiveTrader()
    trader.run()


if __name__ == "__main__":
    main()
