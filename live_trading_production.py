#!/usr/bin/env python3
"""
LIVE TRADING — Session-Open Breakout v4.2 (Tier 4)
=====================================================
Tier 1: Streaming feed, cap re-entries, dynamic threshold
Tier 2: Multi-strategy fusion (swing retest bonus, NY close short)
Tier 3: Continuous bar-triggered evaluation
Tier 4: Logistic regression replaces hand-tuned confidence scoring

Pairs: EUR/JPY, GBP/JPY, AUD/JPY (3 JPY pairs)
Sessions: Tokyo (0-9), London (7-16), NY (13-22) UTC
Reference: session-open price, breakout 2p, SL 16p, TP 19p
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

PAIRS = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY']
SESSIONS = {
    'TOKYO':  {'start': 0,  'end': 9,  'exit': 9},
    'LONDON': {'start': 7,  'end': 16, 'exit': 16},
    'NY':     {'start': 13, 'end': 22, 'exit': 22},
}
ENTRY_PIPS = 2
SL_PIPS = 16
TP_PIPS = 19
PIP_MULT = 0.01
LOT_SIZE = 1.0
TRADE_AMOUNT = int(LOT_SIZE * 100000)
ENTRY_BARS = 6
PULLBACK_PIPS = 5
REENTRY_BREAK_PIPS = 5
MAX_REENTRIES = 3
COOL_MAX_LOSSES = 5
COOL_BARS = 12
PIP_VALUE = 10
CHECK_INTERVAL = 1
MAX_ERROR_RETRIES = 5

USER_ID = os.environ.get('FXCM_USER_ID', 'D103537483')
PASSWORD = os.environ.get('FXCM_PASSWORD', 'gUy7p')
URL = os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp')
CONNECTION = os.environ.get('FXCM_CONNECTION', 'Demo')
SESSION_ID = os.environ.get('FXCM_SESSION', 'Session1')
PIN = os.environ.get('FXCM_PIN', '')

SCORE_FALLBACK = 0.65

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
        self.dynamic_thresholds = {}
        self.last_scores = {}
        self.regime_sessions = {}
        self.m5_cache = {}
        self.m1_bid = {}
        self.m1_ask = {}
        self.m1_ticks = {}
        self.m1_bars = {}
        self._last_m1_minute = {}
        self._offer_listener = None
        self._last_bar_id = None
        self._last_regime_refresh = None
        self.session_states = {}  # Tier 2: session state for each pair+session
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

    def _has_fxcm_position(self, pair):
        """Check if FXCM has any open position for this pair."""
        try:
            trades = self.fx.get_table(ForexConnect.TRADES)
            for i in range(trades.size):
                tr = trades.get_row(i)
                if tr.instrument == pair:
                    return True
        except Exception:
            pass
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
                    sl = entry - SL_PIPS * PIP_MULT
                    tp = entry + TP_PIPS * PIP_MULT
                else:
                    sl = entry + SL_PIPS * PIP_MULT
                    tp = entry - TP_PIPS * PIP_MULT
                # Use trade_id as key to avoid conflicts
                pos_key = f"FXCM_{tr.trade_id}"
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
        try:
            offers = self.fx.get_table(ForexConnect.OFFERS)
            self._offer_listener = TickListener(self)
            offers.subscribe(self._offer_listener)
            logger.info("Streaming started")
        except Exception as e:
            logger.warning(f"Streaming not available: {e}")

    def _stop_streaming(self):
        try:
            if self._offer_listener:
                offers = self.fx.get_table(ForexConnect.OFFERS)
                offers.unsubscribe(self._offer_listener)
        except Exception:
            pass

    def _accumulate_m1_tick(self, pair, bid):
        now = datetime.utcnow()
        minute = now.minute
        last_min = self._last_m1_minute.get(pair)
        if last_min is not None and minute != last_min:
            ticks = self.m1_ticks.get(pair, [])
            if len(ticks) >= 2:
                bar = {
                    'high': max(ticks), 'low': min(ticks),
                    'open': ticks[0], 'close': ticks[-1],
                }
                if pair not in self.m1_bars:
                    self.m1_bars[pair] = []
                self.m1_bars[pair].append(bar)
                if len(self.m1_bars[pair]) > 5:
                    self.m1_bars[pair] = self.m1_bars[pair][-5:]
            self.m1_ticks[pair] = []
        self._last_m1_minute[pair] = minute
        if pair not in self.m1_ticks:
            self.m1_ticks[pair] = []
        self.m1_ticks[pair].append(bid)

    def _check_m1_confirmed(self, pair, direction):
        if pair not in self.m1_bars or len(self.m1_bars[pair]) < 3:
            return False
        bars = self.m1_bars[pair][-3:]
        if direction == 'LONG':
            return all(b['close'] > b['open'] for b in bars)
        else:
            return all(b['close'] < b['open'] for b in bars)

    def get_offer(self, pair):
        try:
            offers = self.fx.get_table(ForexConnect.OFFERS)
            for i in range(offers.size):
                row = offers.get_row(i)
                if str(row.get_cell(1)) == pair:  # instrument column
                    return row
        except Exception:
            pass
        return self.offers.get(pair)

    def get_prices(self):
        prices = {}
        for pair in PAIRS:
            bid = self.m1_bid.get(pair)
            ask = self.m1_ask.get(pair)
            if bid and ask:
                prices[pair] = {'bid': bid, 'ask': ask}
            else:
                offer = self.get_offer(pair)
                if offer:
                    try:
                        prices[pair] = {
                            'bid': float(offer.get_cell(3)),  # bid column
                            'ask': float(offer.get_cell(4)),  # ask column
                        }
                    except Exception:
                        pass
        if not prices:
            offer = self.get_offer(PAIRS[0])
            if offer:
                try:
                    mid = (float(offer.get_cell(3)) + float(offer.get_cell(4))) / 2
                    for pair in PAIRS:
                        prices[pair] = {'bid': mid - 0.001, 'ask': mid + 0.001}
                except Exception:
                    pass
        return prices or None

    def _open_fxcm_position(self, pair, direction, entry_price, sl_price, tp_price, amount=None):
        if amount is None:
            try:
                from src.analysis.confidence import size_multiplier
                mult = size_multiplier(self.last_scores.get(pair, SCORE_FALLBACK))
                amount = max(int(TRADE_AMOUNT * mult), 1000)
            except Exception:
                amount = TRADE_AMOUNT
        try:
            offer = self.get_offer(pair)
            if not offer:
                logger.error(f"OPEN ORDER FAILED: no offer for {pair}")
                return None
            accounts = self.fx.get_table(ForexConnect.ACCOUNTS)
            if accounts.size == 0:
                logger.error("OPEN ORDER FAILED: no account")
                return None
            account = accounts.get_row(0)
            buy_sell = fxcorepy.Constants.BUY if direction == 'LONG' else fxcorepy.Constants.SELL
            # Use MARKET_OPEN with RATE, RATE_STOP, RATE_LIMIT (matching live_swing_break.py)
            request = self.fx.create_order_request(
                command=fxcorepy.Constants.Commands.CREATE_ORDER,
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
            order_id = response.order_id if response else None
            logger.info(f"ORDER {'BUY' if direction == 'LONG' else 'SELL'} {pair} "
                        f"@{entry_price:.5f} SL={sl_price:.5f} TP={tp_price:.5f} "
                        f"amt={amount} id={order_id}")
            return order_id
        except Exception as e:
            logger.error(f"OPEN ORDER FAILED {pair}: {e}")
            return None

    def _close_fxcm_position(self, pair, pos_key, prices):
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
                # For closing a LONG position, we SELL. For closing a SHORT position, we BUY.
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

    def is_trading_day(self, dt):
        return dt.weekday() != 5

    def get_active_session(self, now):
        hour = now.hour
        for name, sess in SESSIONS.items():
            if sess['start'] <= hour < sess['end']:
                return name
        return None

    def should_start_session(self, now, session_name):
        sess = SESSIONS[session_name]
        return (self.is_trading_day(now) and
                now.hour == sess['start'] and
                now.minute < 2 and
                self.session_dates.get(session_name) != now.date())

    def should_close_session(self, now, session_name):
        sess = SESSIONS[session_name]
        return now.hour >= sess['exit']

    def start_session(self, prices, session_name):
        self.session_dates[session_name] = datetime.utcnow().date()
        # Calculate the correct open time based on session start time
        now = datetime.utcnow()
        sess = SESSIONS[session_name]
        open_time = datetime(now.year, now.month, now.day, sess['start'], 0, 0)
        # If the session started yesterday (e.g., TOKYO starts at 0:00), adjust
        if now.hour < sess['start']:
            open_time = open_time - timedelta(days=1)
        self.open_time[session_name] = open_time
        for pair in PAIRS:
            key = f"{pair}_{session_name}"
            price = prices.get(pair)
            if price:
                bid = price['bid']
                ask = price['ask']
                ref = (bid + ask) / 2
                logger.info(f"SESSION {session_name} {pair}: ref={ref:.5f} bid={bid:.5f} ask={ask:.5f}")
                # Reset session state for new session
                self.session_states[key] = {'first_entry': False, 'pulled_back': False,
                                             'reentry_count': 0, 'direction': None, 'open_price': ref}

    def _compute_session_regime(self, prices, session_name):
        for pair in PAIRS:
            try:
                from src.core.data import fetch_fxcm_data
                df = fetch_fxcm_data(self.fx, pair, 'M5', days=1)
                if df is not None and len(df) >= 30:
                    regime = self.regime_filter.predict(df, pair)
                    self.regime_sessions[(pair, session_name)] = regime
                    if len(df) >= 50:
                        self.m5_cache[pair] = df.tail(50)
                    action = 'SKIP' if not self.regime_filter.is_allowed(regime) else 'ALLOW'
                    logger.info(f"REGIME {pair} {session_name}: R{regime} -- {action}")
            except Exception:
                pass

    def _swing_retest_bonus(self, pair, direction):
        """Return +0.03 probability boost if swing retest pattern detected (Tier 2)."""
        m5 = self.m5_cache.get(pair)
        if m5 is None or len(m5) < 30:
            return 0.0
        highs = m5['High'].values
        lows = m5['Low'].values
        n = len(m5)
        is_high = np.zeros(n, dtype=bool)
        is_low = np.zeros(n, dtype=bool)
        for i in range(1, n - 1):
            if highs[i] > highs[i-1] and highs[i] > highs[i+1]:
                is_high[i] = True
            if lows[i] < lows[i-1] and lows[i] < lows[i+1]:
                is_low[i] = True
        if n >= 2 and highs[n-1] > highs[n-2]:
            is_high[n-1] = True
        if n >= 2 and lows[n-1] < lows[n-2]:
            is_low[n-1] = True
        pip_m = PIP_MULT
        lookahead = 200
        if direction == 'SHORT':
            for sw_p in np.where(is_high)[0]:
                if sw_p >= n - 1:
                    continue
                sw_v = highs[sw_p]
                end = min(sw_p + lookahead + 1, n)
                running_min = sw_v
                for bi in range(sw_p + 1, end):
                    running_min = min(running_min, lows[bi])
                    pullback = (sw_v - running_min) / pip_m
                    if pullback >= 5:
                        dist = (highs[bi] - sw_v) / pip_m
                        if -2.0 < dist < 5.0 and bi == n - 1:
                            return 0.03
                        break
        if direction == 'LONG':
            for sw_p in np.where(is_low)[0]:
                if sw_p >= n - 1:
                    continue
                sw_v = lows[sw_p]
                end = min(sw_p + lookahead + 1, n)
                running_max = sw_v
                for bi in range(sw_p + 1, end):
                    running_max = max(running_max, highs[bi])
                    pullback = (running_max - sw_v) / pip_m
                    if pullback >= 5:
                        dist = (sw_v - lows[bi]) / pip_m
                        if -2.0 < dist < 5.0 and bi == n - 1:
                            return 0.03
                        break
        return 0.0

    def _check_ny_close_short(self, prices, now, session_name):
        """NY close short override (Tier 2)."""
        if session_name != 'NY':
            return
        for pair in PAIRS:
            key = f"{pair}_{session_name}"
            pos_key = f"{pair}_{session_name}"
            if pos_key in self.positions:
                continue
            # Check if FXCM already has an open position for this pair
            if self._has_fxcm_position(pair):
                logger.info(f"SKIP NY CLOSE SHORT {pair}: position already exists on FXCM")
                continue
            regime = self.regime_sessions.get((pair, session_name), 0)
            if regime not in (0, 3):
                continue
            if now.hour < 20:
                continue
            price = prices.get(pair)
            if not price:
                continue
            entry = price['bid']
            sl = entry + 8 * PIP_MULT
            tp = entry - 10 * PIP_MULT
            try:
                from src.analysis.confidence import compute_score
                m5 = self.m5_cache.get(pair)
                if m5 is not None and len(m5) >= 30:
                    from src.analysis.features import build_feature_vector
                    pair_id = PAIRS.index(pair)
                    feats, _ = build_feature_vector(m5, pair_id)
                    feat_row = feats[-1]
                    if not np.any(np.isnan(feat_row)):
                        prob = compute_score(feat_row)
                        if prob < 0.55:
                            continue
            except Exception:
                pass
            amount = TRADE_AMOUNT
            # Enhanced logging: NY close short entry decision
            logger.info(f"NY_CLOSE_DECISION pair={pair} direction=SHORT entry={entry:.5f} "
                        f"sl={sl:.5f} tp={tp:.5f} fxcm_positions={self._has_fxcm_position(pair)}")
            order_id = self._open_fxcm_position(pair, 'SHORT', entry, sl, tp, amount)
            self.positions[pos_key] = {
                'pair': pair, 'direction': 'SHORT', 'entry': entry,
                'sl': sl, 'tp': tp, 'amount': amount,
                'order_id': order_id, 'session': session_name,
                'time': datetime.utcnow().isoformat(), 'type': 'NY_CLOSE',
            }
            # Enhanced logging: order result
            status = 'OK' if order_id else 'FAILED'
            logger.info(f"ORDER_RESULT pair={pair} direction=SHORT entry={entry:.5f} "
                        f"sl={sl:.5f} tp={tp:.5f} order_id={order_id} status={status}")
            logger.info(f"NY CLOSE SHORT {pair} @{entry:.5f} SL={sl:.5f} TP={tp:.5f}")

    def _compute_confidence_score(self, pair, session_name, direction='LONG'):
        """Compute P(win) using logistic regression (Tier 4).
        Returns (prob, enter_bool, threshold_used).
        """
        try:
            from src.analysis.confidence import compute_score
        except Exception:
            return SCORE_FALLBACK, True, self.dynamic_thresholds.get(pair, 0.65)
        th = self.dynamic_thresholds.get(pair, 0.65)
        m5_df = self.m5_cache.get(pair)
        if m5_df is None or len(m5_df) < 50:
            try:
                from src.core.data import fetch_fxcm_data
                m5_df = fetch_fxcm_data(self.fx, pair, 'M5', days=1)
                if m5_df is not None and len(m5_df) >= 50:
                    self.m5_cache[pair] = m5_df.tail(50)
            except Exception:
                pass
        if m5_df is None or len(m5_df) < 30:
            logger.warning(f"CONFIDENCE {pair}: insufficient M5 data ({len(m5_df) if m5_df is not None else 0})")
            self.last_scores[pair] = SCORE_FALLBACK
            return SCORE_FALLBACK, True, th
        try:
            from src.analysis.features import build_feature_vector
            pair_id = PAIRS.index(pair)
            feats, _ = build_feature_vector(m5_df, pair_id)
            feat_row = feats[-1]
            if np.any(np.isnan(feat_row)):
                self.last_scores[pair] = SCORE_FALLBACK
                return SCORE_FALLBACK, True, th
            prob = compute_score(feat_row)
            prob += self._swing_retest_bonus(pair, direction)
            self.last_scores[pair] = prob
            enter = prob >= th
            return prob, enter, th
        except Exception as e:
            logger.warning(f"CONFIDENCE {pair} error: {e}")
            self.last_scores[pair] = SCORE_FALLBACK
            return SCORE_FALLBACK, True, th

    def _compute_regime_check(self, pair, session_name):
        regime = self.regime_sessions.get((pair, session_name), 0)
        if regime == 2:
            return False, 'R2_SKIP'
        if self.regime_filter is not None and not self.regime_filter.is_allowed(regime):
            return False, f'R{regime}_SKIP'
        return True, f'R{regime}_ALLOW'

    def check_entries(self, prices, now, session_name):
        if self.is_trading_day(now) and now.weekday() == 5:
            return
        self._check_ny_close_short(prices, now, session_name)
        for pair in PAIRS:
            pos_key = f"{pair}_{session_name}"
            if pos_key in self.positions:
                continue
            if pair in self.cool_until and now < self.cool_until[pair]:
                continue
            ok, reason = self._compute_regime_check(pair, session_name)
            if not ok:
                continue
            ref = self.open_time.get(session_name)
            if ref is None:
                continue
            price = prices.get(pair)
            if not price:
                continue
            bid = price['bid']
            ask = price['ask']
            session_state = self._get_session_state(pair, session_name)
            if session_state is None:
                continue
            ref_price = session_state.get('open_price', 0)
            if not ref_price:
                continue
            # Use current bid/ask prices directly for breakout detection
            # This is simpler and more reliable than using price_bars (which requires historical data)
            # For breakout detection, we check if current price has moved beyond the session open
            # high_pips: how much bid is ABOVE ref_price (positive if bid > ref_price)
            # low_pips: how much ask is BELOW ref_price (positive if ask < ref_price)
            high_pips = (bid - ref_price) / PIP_MULT
            low_pips = (ref_price - ask) / PIP_MULT
            direction = None
            entry_price = None
            bars_since_open = int((now - ref).total_seconds() / 300)
            in_entry_window = bars_since_open <= ENTRY_BARS
            logger.info(f"{pair} {session_name}: ref_price={ref_price:.5f}, bid={bid:.5f}, ask={ask:.5f}, high_pips={high_pips:.1f}, low_pips={low_pips:.1f}, bars_since_open={bars_since_open}, in_entry_window={in_entry_window}, first_entry={session_state['first_entry']}")
            if not session_state['first_entry']:
                if in_entry_window and high_pips >= ENTRY_PIPS:
                    direction = 'LONG'
                    entry_price = ask  # Buy at ask price
                elif in_entry_window and low_pips >= ENTRY_PIPS:
                    direction = 'SHORT'
                    entry_price = bid  # Sell at bid price
                elif not in_entry_window and high_pips >= ENTRY_PIPS:
                    # Allow entry even after entry window if breakout occurs
                    direction = 'LONG'
                    entry_price = ask  # Buy at ask price
                elif not in_entry_window and low_pips >= ENTRY_PIPS:
                    # Allow entry even after entry window if breakout occurs
                    direction = 'SHORT'
                    entry_price = bid  # Sell at bid price
            elif session_state['first_entry'] and session_state['reentry_count'] < MAX_REENTRIES:
                if session_state['direction'] == 'LONG':
                    dist_below = (ref_price - ask) / PIP_MULT
                    if not session_state['pulled_back'] and dist_below <= PULLBACK_PIPS:
                        self._set_session_state(pair, session_name, 'pulled_back', True)
                    elif session_state['pulled_back'] and high_pips >= REENTRY_BREAK_PIPS:
                        direction = 'LONG'
                        entry_price = ask  # Buy at ask price
                else:
                    dist_above = (bid - ref_price) / PIP_MULT
                    if not session_state['pulled_back'] and dist_above <= PULLBACK_PIPS:
                        self._set_session_state(pair, session_name, 'pulled_back', True)
                    elif session_state['pulled_back'] and low_pips >= REENTRY_BREAK_PIPS:
                        direction = 'SHORT'
                        entry_price = bid  # Sell at bid price
            if direction is None:
                continue
            prob, should_enter, th = self._compute_confidence_score(pair, session_name, direction)
            if not should_enter:
                logger.info(f"SKIP {pair} {session_name} {direction} prob={prob:.3f} < th={th}")
                continue
            # Check if FXCM already has an open position for this pair
            if self._has_fxcm_position(pair):
                logger.info(f"SKIP {pair} {session_name} {direction}: position already exists on FXCM")
                continue
            if direction == 'LONG':
                sl = entry_price - SL_PIPS * PIP_MULT
                tp = entry_price + TP_PIPS * PIP_MULT
            else:
                sl = entry_price + SL_PIPS * PIP_MULT
                tp = entry_price - TP_PIPS * PIP_MULT
            amount = TRADE_AMOUNT
            # Enhanced logging: entry decision
            logger.info(f"ENTRY_DECISION pair={pair} session={session_name} direction={direction} "
                        f"ref_price={ref_price:.5f} bid={bid:.5f} ask={ask:.5f} "
                        f"high_pips={high_pips:.1f} low_pips={low_pips:.1f} "
                        f"prob={prob:.3f} threshold={th:.3f} "
                        f"fxcm_positions={self._has_fxcm_position(pair)}")
            order_id = self._open_fxcm_position(pair, direction, entry_price, sl, tp, amount)
            pos_key = f"{pair}_{session_name}"
            entry_type = 'INITIAL' if not session_state['first_entry'] else 'REENTRY'
            self.positions[pos_key] = {
                'pair': pair, 'direction': direction, 'entry': entry_price,
                'sl': sl, 'tp': tp, 'amount': amount,
                'order_id': order_id, 'session': session_name,
                'time': datetime.utcnow().isoformat(), 'type': entry_type,
                'prob': prob,
            }
            if entry_type == 'INITIAL':
                self._set_session_state(pair, session_name, 'first_entry', True)
                self._set_session_state(pair, session_name, 'direction', direction)
            else:
                self._set_session_state(pair, session_name, 'reentry_count',
                                        session_state['reentry_count'] + 1)
                self._set_session_state(pair, session_name, 'pulled_back', False)
            # Enhanced logging: order result
            status = 'OK' if order_id else 'FAILED'
            logger.info(f"ORDER_RESULT pair={pair} direction={direction} entry={entry_price:.5f} "
                        f"sl={sl:.5f} tp={tp:.5f} order_id={order_id} status={status}")
            logger.info(f"ENTRY {entry_type} {pair} {session_name} {direction} "
                        f"@{entry_price:.5f} prob={prob:.3f} th={th}")

    def _get_session_state(self, pair, session_name):
        key = f"{pair}_{session_name}"
        return self.session_states.get(key)

    def _set_session_state(self, pair, session_name, attr, value):
        key = f"{pair}_{session_name}"
        if key not in self.session_states:
            self.session_states[key] = {'first_entry': False, 'pulled_back': False,
                                         'reentry_count': 0, 'direction': None, 'open_price': 0}
        self.session_states[key][attr] = value

    def _refresh_regimes(self, prices, now):
        """Tier 3: refresh regime + M5 cache for all active pairs (~30 min)."""
        if self.regime_filter is None:
            return
        active_session = self.get_active_session(now)
        if not active_session:
            return
        for pair in PAIRS:
            try:
                from src.core.data import fetch_fxcm_data
                df = fetch_fxcm_data(self.fx, pair, 'M5', days=1)
                if df is not None and len(df) >= 30:
                    regime = self.regime_filter.predict(df, pair)
                    self.regime_sessions[(pair, active_session)] = regime
                    if len(df) >= 50:
                        self.m5_cache[pair] = df.tail(50)
                    logger.info(f"REGIME REFRESH {pair} {active_session}: R{regime}")
            except Exception:
                pass

    def check_exits(self, prices):
        for pos_key in list(self.positions.keys()):
            pos = self.positions[pos_key]
            pair = pos['pair']
            price = prices.get(pair)
            if not price:
                continue
            bid = price['bid']
            ask = price['ask']
            direction = pos['direction']
            sl = pos['sl']
            tp = pos['tp']
            entry = pos['entry']
            hit_sl = (direction == 'LONG' and bid <= sl) or (direction == 'SHORT' and ask >= sl)
            hit_tp = (direction == 'LONG' and ask >= tp) or (direction == 'SHORT' and bid <= tp)
            if hit_sl or hit_tp:
                exit_price = sl if hit_sl else tp
                pnl_pips = (exit_price - entry) / PIP_MULT if direction == 'LONG' else (entry - exit_price) / PIP_MULT
                pnl_usd = pnl_pips * PIP_VALUE
                outcome = 'TP' if hit_tp else 'SL'
                # Enhanced logging: exit decision
                logger.info(f"EXIT_DECISION pair={pair} direction={direction} outcome={outcome} "
                            f"entry={entry:.5f} exit={exit_price:.5f} "
                            f"sl={sl:.5f} tp={tp:.5f} "
                            f"pnl_pips={pnl_pips:+.1f} pnl_usd={pnl_usd:+.2f}")
                if self._close_fxcm_position(pair, pos_key, prices):
                    self._log_trade(pos, exit_price, outcome, pnl_pips, pnl_usd)
                    del self.positions[pos_key]
                    if pnl_pips <= 0:
                        self.consec_losses[pair] = self.consec_losses.get(pair, 0) + 1
                        if self.consec_losses[pair] >= COOL_MAX_LOSSES:
                            self.cool_until[pair] = datetime.utcnow() + timedelta(minutes=COOL_BARS * 5)
                            logger.info(f"COOL-DOWN {pair}: {self.consec_losses[pair]} consecutive losses -- "
                                        f"skipping {COOL_BARS * 5}min")
                            self.consec_losses[pair] = 0
                        if self.consec_losses[pair] >= 3:
                            old = self.dynamic_thresholds.get(pair, 0.65)
                            self.dynamic_thresholds[pair] = max(0.55, old - 0.05)
                            if old != self.dynamic_thresholds[pair]:
                                logger.info(f"THRESHOLD {pair}: {old:.2f} -> {self.dynamic_thresholds[pair]:.2f} "
                                            f"({self.consec_losses[pair]} consecutive losses)")
                    else:
                        self.consec_losses[pair] = 0
                        old = self.dynamic_thresholds.get(pair, 0.65)
                        self.dynamic_thresholds[pair] = 0.65
                        if old != 0.65:
                            logger.info(f"THRESHOLD {pair}: {old:.2f} -> 0.65 (win resets)")
                    logger.info(f"EXIT {outcome} {pair} {direction} pnl={pnl_pips:+.1f}p")

    def _log_trade(self, pos, exit_price, outcome, pnl_pips, pnl_usd):
        trade = {
            'time': pos.get('time', datetime.utcnow().isoformat()),
            'instrument': pos['pair'],
            'direction': pos['direction'],
            'entry_price': pos['entry'],
            'exit_price': exit_price,
            'sl_price': pos['sl'],
            'tp_price': pos['tp'],
            'pnl_pips': round(pnl_pips, 1),
            'pnl_usd': round(pnl_usd, 2),
            'outcome': outcome,
            'session': pos.get('session', ''),
            'entry_type': pos.get('type', ''),
            'prob': pos.get('prob', 0),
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

    def force_close_session(self, prices, session_name):
        for pos_key in list(self.positions.keys()):
            if session_name in pos_key:
                pos = self.positions[pos_key]
                pair = pos['pair']
                price = prices.get(pair)
                if not price:
                    continue
                exit_price = (price['bid'] + price['ask']) / 2
                pnl = (exit_price - pos['entry']) / PIP_MULT if pos['direction'] == 'LONG' else (pos['entry'] - exit_price) / PIP_MULT
                pnl_usd = pnl * PIP_VALUE
                if self._close_fxcm_position(pair, pos_key, prices):
                    self._log_trade(pos, exit_price, 'SESSION_CLOSE', pnl, pnl_usd)
                    del self.positions[pos_key]
                    logger.info(f"SESSION CLOSE {pair} {pos['direction']} pnl={pnl:+.1f}p")

    def report(self):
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
        if not self.connect():
            logger.error("Connection failed, exiting")
            return
        try:
            logger.info("--- LIVE TRADING ENGINE STARTED (Tier 4) ---")
            self.last_report = datetime.utcnow()
            self.session_states = {}
            # Check if any sessions are already open when starting
            now = datetime.utcnow()
            logger.info(f"Startup time: {now}")
            prices = self.get_prices()
            if prices:
                logger.info(f"Prices available at startup: {len(prices)} pairs")
                for session_name in SESSIONS:
                    sess = SESSIONS[session_name]
                    logger.info(f"Checking {session_name}: start={sess['start']}, end={sess['end']}, now.hour={now.hour}")
                    if sess['start'] <= now.hour < sess['end']:
                        if session_name not in self.open_time:
                            logger.info(f"Session {session_name} already open at startup")
                            self.start_session(prices, session_name)
                        else:
                            logger.info(f"Session {session_name} already open (tracked)")
            else:
                logger.info("No prices available at startup")
            while self.is_running:
                try:
                    now = datetime.utcnow()
                    bar_id = int(now.timestamp() / 300)
                    logger.info(f"Main loop: now={now}, bar_id={bar_id}, is_trading_day={self.is_trading_day(now)}")
                    if self.is_trading_day(now):
                        prices = self.get_prices()
                        logger.info(f"Prices: {prices is not None}")
                        if prices:
                            if self._last_bar_id is None or bar_id != self._last_bar_id:
                                self._last_bar_id = bar_id
                                logger.info(f"New bar: {bar_id}")
                                if self._last_regime_refresh is None or (now - self._last_regime_refresh).total_seconds() >= 1800:
                                    self._refresh_regimes(prices, now)
                                    self._last_regime_refresh = now
                                for session_name in SESSIONS:
                                    if self.should_start_session(now, session_name):
                                        logger.info(f"SESSION OPEN DETECTED: {session_name} at {now}")
                                        self.start_session(prices, session_name)
                                    if session_name in self.open_time:
                                        logger.info(f"Checking entries for {session_name}")
                                        self.check_entries(prices, now, session_name)
                            for session_name in SESSIONS:
                                if self.should_close_session(now, session_name):
                                    if any(session_name in k for k in self.positions):
                                        self.force_close_session(prices, session_name)
                            self.check_exits(prices)
                    if (now - self.last_report).total_seconds() >= 3600:
                        self.report()
                        self.last_report = now
                    time.sleep(CHECK_INTERVAL)
                    self.error_count = 0
                except KeyboardInterrupt:
                    break
                except Exception as e:
                    self.error_count += 1
                    logger.error(f"Error ({self.error_count}/{MAX_ERROR_RETRIES}): {e}")
                    import traceback; traceback.print_exc()
                    if self.error_count >= MAX_ERROR_RETRIES:
                        logger.critical("Max errors, shutting down")
                        break
                    time.sleep(60)
        finally:
            if self.positions:
                logger.info("Closing remaining positions...")
                prices = self.get_prices()
                if prices:
                    for session_name in SESSIONS:
                        self.force_close_session(prices, session_name)
            self.report()
            self.disconnect()

def main():
    trader = SessionOpenBreakTrader()
    trader.run()

if __name__ == '__main__':
    main()
