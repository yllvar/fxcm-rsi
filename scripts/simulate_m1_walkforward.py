#!/usr/bin/env python3
"""
M1 Walk-Forward Simulation - DI Filter Validation + Mid-Bar Timing

Compares Scenario A (v6.10, no DI filter) vs Scenario B (v6.11, DI filter ON).
Both use v6.12 mid-bar signal detection (no minute gate).

Process:
  1. Fetches M1, H1, H4 data for 30 trading days per pair
  2. Walks forward M1-by-M1 through each pair's data
  3. Fires BO signals when price crosses swing levels mid-bar
  4. Models LIMIT fills, TP/SL exits (exact bot v6.12 logic)
  5. Re-runs with and without DI filter
  6. Produces full signal log JSON + summary

Output: results/m1_simulation_<timestamp>.json
"""

import os, sys, json, time
from datetime import datetime, timedelta
from collections import defaultdict

import pandas as pd
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from forexconnect import ForexConnect

# --- Config (exact copies from live_trading_production.py) -------------

PAIRS = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY']
TRADING_DAYS = 30
WARMUP_DAYS_H4 = 45
WARMUP_DAYS_H1 = 35

PAIRS_CONFIG = {
    'EUR/JPY': {'pip_mult': 0.01, 'max_spread': 3.0, 'breakout_conf_pips': 1.5},
    'GBP/JPY': {'pip_mult': 0.01, 'max_spread': 3.0, 'breakout_conf_pips': 1.5},
    'AUD/JPY': {'pip_mult': 0.01, 'max_spread': 3.0, 'breakout_conf_pips': 5.0},
}

SL_PIPS = 20
TP_PIPS = 20
MEAN_REVERSION_THRESHOLD = 35.0
ADX_PERIOD = 14
RSI_PERIOD = 14
TREND_BAR_COUNT = 6
SWING_LOOKBACK = 20
LIMIT_EXPIRY_HOURS = 2

OUTPUT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'results')
os.makedirs(OUTPUT_DIR, exist_ok=True)


# --- Exact Indicator Functions from bot -------------------------------

def calc_rsi(df, period=14):
    delta = df['Close'].diff()
    gain = delta.where(delta > 0, 0).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    df['RSI'] = 100 - (100 / (1 + gain / loss))
    return df


def calc_adx(df, period=14):
    high, low, close = df['High'], df['Low'], df['Close']
    plus_dm = high.diff()
    minus_dm = -low.diff()
    plus_dm = plus_dm.where(plus_dm > 0, 0)
    minus_dm = minus_dm.where(minus_dm > 0, 0)
    tr1 = high - low
    tr2 = abs(high - close.shift())
    tr3 = abs(low - close.shift())
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    atr = tr.rolling(window=period).mean()
    plus_di = 100 * (plus_dm.rolling(window=period).mean() / atr.replace(0, np.nan))
    minus_di = 100 * (minus_dm.rolling(window=period).mean() / atr.replace(0, np.nan))
    plus_di = plus_di.replace([np.inf, -np.inf], np.nan)
    minus_di = minus_di.replace([np.inf, -np.inf], np.nan)
    dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di)
    df['ADX'] = dx.rolling(window=period).mean()
    df['DI+'] = plus_di
    df['DI-'] = minus_di
    return df


def swing_points(df):
    df = df.copy()
    df['IsSwingHigh'] = False
    df['IsSwingLow'] = False
    df['SwingHigh'] = np.nan
    df['SwingLow'] = np.nan
    for i in range(1, len(df) - 1):
        if df['High'].iloc[i] > df['High'].iloc[i-1] and df['High'].iloc[i] > df['High'].iloc[i+1]:
            df.iloc[i, df.columns.get_loc('IsSwingHigh')] = True
            df.iloc[i, df.columns.get_loc('SwingHigh')] = df['High'].iloc[i]
        if df['Low'].iloc[i] < df['Low'].iloc[i-1] and df['Low'].iloc[i] < df['Low'].iloc[i+1]:
            df.iloc[i, df.columns.get_loc('IsSwingLow')] = True
            df.iloc[i, df.columns.get_loc('SwingLow')] = df['Low'].iloc[i]
    return df


def nearest_swing(df, stype='high', price=None):
    if price is None:
        return None
    recent = df.tail(SWING_LOOKBACK)
    col = 'SwingHigh' if stype == 'high' else 'SwingLow'
    flag = 'IsSwingHigh' if stype == 'high' else 'IsSwingLow'
    swings = recent[recent[flag] == True]
    if len(swings) == 0:
        return None
    distances = abs(swings[col] - price)
    return swings.loc[distances.idxmin(), col]


def recent_swing(df, stype='high'):
    col = 'SwingHigh' if stype == 'high' else 'SwingLow'
    flag = 'IsSwingHigh' if stype == 'high' else 'IsSwingLow'
    swings = df[df[flag] == True]
    if len(swings) > 0:
        return swings.iloc[-1][col]
    return None


# --- Data Fetching -----------------------------------------------------

def fetch(fx, instrument, tf, days):
    now = datetime.now()
    hist = fx.get_history(instrument=instrument, timeframe=tf,
                          date_from=now - timedelta(days=days), date_to=now)
    if hist is None or len(hist) == 0:
        return None
    df = pd.DataFrame(hist)
    df['datetime'] = pd.to_datetime(df['Date'])
    df.set_index('datetime', inplace=True)
    df = df.sort_index()
    oldcols = {str(c): c for c in df.columns}
    for std in ['Open', 'High', 'Low', 'Close']:
        bidc = 'Bid' + std
        askc = 'Ask' + std
        if bidc in oldcols:
            df[std] = df[bidc]
        if askc in oldcols:
            df['Ask' + std] = df[askc]
    return df


def fetch_all(fx):
    data = {}
    for pair in PAIRS:
        print(f"  {pair}: fetch M1 ({TRADING_DAYS}d)...")
        m1 = fetch(fx, pair, 'm1', TRADING_DAYS + 5)
        print(f"  {pair}: fetch H1 ({WARMUP_DAYS_H1}d)...")
        h1 = fetch(fx, pair, 'H1', WARMUP_DAYS_H1)
        print(f"  {pair}: fetch H4 ({WARMUP_DAYS_H4}d)...")
        h4 = fetch(fx, pair, 'H4', WARMUP_DAYS_H4)
        data[pair] = {'M1': m1, 'H1': h1, 'H4': h4}
        m1c = len(m1) if m1 is not None else 0
        h1c = len(h1) if h1 is not None else 0
        h4c = len(h4) if h4 is not None else 0
        print(f"    M1:{m1c} H1:{h1c} H4:{h4c}")
    return data


# --- Simulator ---------------------------------------------------------

class Sim:
    def __init__(self, pair, m1, h1, h4, use_di_filter, label):
        self.pair = pair
        self.m1 = m1
        self.use_di_filter = use_di_filter
        self.label = label

        cfg = PAIRS_CONFIG.get(pair, {})
        self.pip = cfg.get('pip_mult', 0.01)
        self.bc = cfg.get('breakout_conf_pips', 1.5)

        print(f"    [{label}] Pre-compute H1...")
        self.h1 = self._prep_h1(h1)
        print(f"    [{label}] Pre-compute H4...")
        self.h4 = self._prep_h4(h4)

        self.current_time = None
        self.processed_bars = set()
        self.limits = []
        self.positions = []
        self.signals = []

        self.n_signals = 0
        self.n_filled = 0
        self.n_filtered = 0
        self.n_wins = 0
        self.n_losses = 0
        self.total_pips = 0
        self.midbar_times = []

    def _prep_h1(self, raw_h1):
        if raw_h1 is None or len(raw_h1) < 30:
            return None
        df = raw_h1.copy()
        df = calc_rsi(df, RSI_PERIOD)
        df = swing_points(df)

        nearest_h = []
        nearest_l = []
        recent_h = []
        recent_l = []
        for i in range(len(df)):
            chunk = df.iloc[:i+1]
            pt = chunk['Close'].iloc[-1]
            nearest_h.append(nearest_swing(chunk, 'high', pt))
            nearest_l.append(nearest_swing(chunk, 'low', pt))
            recent_h.append(recent_swing(chunk, 'high'))
            recent_l.append(recent_swing(chunk, 'low'))
        df['near_high'] = nearest_h
        df['near_low'] = nearest_l
        df['rec_high'] = recent_h
        df['rec_low'] = recent_l

        uptrends = []
        downtrends = []
        for i in range(len(df)):
            if i < TREND_BAR_COUNT:
                uptrends.append(False)
                downtrends.append(False)
                continue
            chunk = df.iloc[i-TREND_BAR_COUNT+1:i+1]
            closes = chunk['Close'].values
            if len(closes) == TREND_BAR_COUNT:
                above = sum(1 for c in closes[1:] if c > closes[0])
                uptrends.append(above >= 4)
                downtrends.append(above <= 2)
            else:
                uptrends.append(False)
                downtrends.append(False)
        df['uptrend'] = uptrends
        df['downtrend'] = downtrends
        return df

    def _prep_h4(self, raw_h4):
        if raw_h4 is None or len(raw_h4) < 20:
            return None
        df = raw_h4.copy()
        df = calc_adx(df, ADX_PERIOD)
        return df

    def _h1_at(self, m1_time):
        if self.h1 is None:
            return None
        completed = self.h1[self.h1.index <= m1_time]
        if len(completed) < TREND_BAR_COUNT + 5:
            return None
        return completed.iloc[-1]

    def _h4_di_at(self, m1_time):
        if self.h4 is None:
            return None, None, False
        completed = self.h4[self.h4.index <= m1_time]
        if len(completed) < 2:
            return None, None, False
        latest = completed.iloc[-1]
        dp = latest.get('DI+', np.nan)
        dn = latest.get('DI-', np.nan)
        if pd.isna(dp) or pd.isna(dn) or dp == 0 or dn == 0:
            return dp, dn, False
        return dp, dn, True

    def _bar_key(self, t):
        return int(t.timestamp() // 3600)

    def _place_limit(self, sig_type, swing_level, bid, ask):
        spread = ask - bid
        buf = max(self.pip * 0.5, spread * 0.5)
        entry = swing_level + buf if sig_type == 'BO_LONG' else swing_level - buf
        return {
            'type': sig_type, 'swing': swing_level, 'entry': entry,
            'placed': self.current_time,
            'expiry_h1': self._bar_key(self.current_time) + LIMIT_EXPIRY_HOURS,
            'filled': False,
        }

    def _fill_check(self, lim, row):
        bid = row.get('Bid', row.get('Close', 0))
        ask = row.get('Ask', row.get('Close', 0))
        if bid == 0:
            bid = row.get('BidClose', row.get('Close', 0))
        if ask == 0:
            ask = row.get('AskClose', row.get('Close', 0))
        e = lim['entry']
        if lim['type'] == 'BO_SHORT':
            if ask <= e:
                lim['filled'] = True
                lim['fill_price'] = ask
                lim['fill_time'] = self.current_time
                return True
        else:
            if bid >= e:
                lim['filled'] = True
                lim['fill_price'] = bid
                lim['fill_time'] = self.current_time
                return True
        return False

    def _tp_sl_check(self, pos, row):
        bid = row.get('Bid', row.get('Close', 0))
        ask = row.get('Ask', row.get('Close', 0))
        if bid == 0:
            bid = row.get('BidClose', row.get('Close', 0))
        if ask == 0:
            ask = row.get('AskClose', row.get('Close', 0))
        f = pos['fill_price']
        if pos['type'] == 'BO_SHORT':
            tp = f - TP_PIPS * self.pip
            sl = f + SL_PIPS * self.pip
            if bid <= tp:
                return 'TP', 'WIN', TP_PIPS
            if ask >= sl:
                return 'SL', 'LOSS', -SL_PIPS
        else:
            tp = f + TP_PIPS * self.pip
            sl = f - SL_PIPS * self.pip
            if bid >= tp:
                return 'TP', 'WIN', TP_PIPS
            if ask <= sl:
                return 'SL', 'LOSS', -SL_PIPS
        return None, None, 0

    def _check_bo(self, row, h1r, dp, dn, dv):
        if h1r is None:
            return []
        bid = row.get('Bid', row.get('Close', 0))
        if bid == 0:
            bid = row.get('BidClose', row.get('Close', 0))
        nh = h1r.get('near_high')
        nl = h1r.get('near_low')
        if nh is None or nl is None:
            return []

        h4_bull = dv and dp > dn
        rsi = h1r.get('RSI', 50)
        ut = h1r.get('uptrend', False)
        dt = h1r.get('downtrend', False)
        out = []

        # ALWAYS generate candidate signals (regardless of DI filter).
        # DI filter is checked in run() to separate blocked vs allowed.
        # This ensures both scenarios produce identical candidate sets.
        if nl is not None and not ut and bid < nl:
            dist = abs(bid - nl) / self.pip
            if dist >= self.bc and dist <= MEAN_REVERSION_THRESHOLD:
                if not pd.isna(rsi) and rsi < 60:
                    sig = {
                        't': str(self.current_time), 'pair': self.pair,
                        'type': 'BO_SHORT', 'entry_type': 'LIMIT',
                        'swing': nl, 'swing_t': 'low',
                        'price': float(bid), 'dist': round(dist, 2),
                        'rsi': round(rsi, 1), 'dp': round(dp, 2) if dp else None,
                        'dn': round(dn, 2) if dn else None, 'dv': dv,
                        'h4_bull': h4_bull,
                        'blocked': self.use_di_filter and dv and h4_bull,
                        'h1_ut': ut, 'h1_dt': dt,
                    }
                    out.append(sig)

        if nh is not None and not dt and bid > nh:
            dist = abs(bid - nh) / self.pip
            if dist >= self.bc and dist <= MEAN_REVERSION_THRESHOLD:
                if not pd.isna(rsi) and rsi > 40:
                    sig = {
                        't': str(self.current_time), 'pair': self.pair,
                        'type': 'BO_LONG', 'entry_type': 'LIMIT',
                        'swing': nh, 'swing_t': 'high',
                        'price': float(bid), 'dist': round(dist, 2),
                        'rsi': round(rsi, 1), 'dp': round(dp, 2) if dp else None,
                        'dn': round(dn, 2) if dn else None, 'dv': dv,
                        'h4_bull': h4_bull,
                        'blocked': self.use_di_filter and dv and not h4_bull,
                        'h1_ut': ut, 'h1_dt': dt,
                    }
                    out.append(sig)
        return out

    def run(self):
        print(f"  [{self.label}] Running...", flush=True)
        n = len(self.m1)
        rpt = max(1, n // 10)

        for idx, (t, row) in enumerate(self.m1.iterrows()):
            self.current_time = t
            bkey = self._bar_key(t)

            if idx > 0 and idx % rpt == 0:
                print(f"    [{self.label}] {idx*100//n}%", flush=True)

            h1r = self._h1_at(t)
            dp, dn, dv = self._h4_di_at(t)

            newsigs = self._check_bo(row, h1r, dp, dn, dv)
            for s in newsigs:
                dedup = f"{self.pair}_{bkey}"
                if dedup in self.processed_bars:
                    s['bar_dedup'] = True
                    s['outcome'] = None
                    self.signals.append(s)
                    continue
                self.processed_bars.add(dedup)
                self.n_signals += 1
                s['bar_dedup'] = False

                if s['blocked']:
                    self.n_filtered += 1
                    s['filled'] = False
                    s['outcome'] = 'FILTERED'
                    s['pips'] = 0
                    self.signals.append(s)
                    continue

                bid = row.get('Bid', row.get('Close', 0))
                ask = row.get('Ask', row.get('Close', 0))
                if bid == 0:
                    bid = row.get('BidClose', row.get('Close', 0))
                if ask == 0:
                    ask = row.get('AskClose', row.get('Close', 0))

                lim = self._place_limit(s['type'], s['swing'], bid, ask)
                s['entry'] = lim['entry']
                s['limit_t'] = str(t)
                self.limits.append((lim, s, idx))
                self.signals.append(s)

            keep = []
            for lim, s, pidx in self.limits:
                if self._fill_check(lim, row):
                    s['filled'] = True
                    s['fill_price'] = lim['fill_price']
                    s['fill_time'] = str(lim['fill_time'])
                    self.n_filled += 1
                    self.positions.append({
                        'type': s['type'],
                        'fill_price': lim['fill_price'],
                        'fill_time': lim['fill_time'],
                        'signal': s,
                    })
                else:
                    bk = self._bar_key(t)
                    if bk > lim['expiry_h1']:
                        s['filled'] = False
                        s['outcome'] = 'EXPIRED'
                        s['pips'] = 0
                    else:
                        keep.append((lim, s, pidx))
            self.limits = keep

            keep_pos = []
            for pos in self.positions:
                outcome, result, pips = self._tp_sl_check(pos, row)
                if outcome:
                    sg = pos['signal']
                    sg['filled'] = True
                    sg['outcome'] = outcome
                    sg['result'] = result
                    sg['pips'] = pips
                    self.total_pips += pips
                    if result == 'WIN':
                        self.n_wins += 1
                    else:
                        self.n_losses += 1
                else:
                    keep_pos.append(pos)
            self.positions = keep_pos

        for pos in self.positions:
            pos['signal']['outcome'] = 'OPEN_AT_END'
            pos['signal']['result'] = 'OPEN'
            pos['signal']['pips'] = 0
        for lim, s, _ in self.limits:
            if s.get('outcome') is None:
                s['outcome'] = 'UNFILLED_AT_END'
                s['pips'] = 0

        n_closed = self.n_wins + self.n_losses
        return {
            'scenario': self.label,
            'pair': self.pair,
            'signals': self.n_signals,
            'filtered': self.n_filtered,
            'filled': self.n_filled,
            'closed': n_closed,
            'wins': self.n_wins,
            'losses': self.n_losses,
            'total_pips': self.total_pips,
            'win_rate': round(self.n_wins / max(n_closed, 1) * 100, 1),
            'avg_pips': round(self.total_pips / max(n_closed, 1), 2),
        }


# --- Analysis Functions -----------------------------------------------

def analyze_di_filter(all_sig_a, all_sig_b):
    a_lookup = {}
    for sig in all_sig_a:
        if 't' not in sig:
            continue
        t = sig['t']
        if len(t) < 13:
            continue
        hour_bucket = t[:13]
        key = (sig.get('pair', ''), hour_bucket, sig.get('type', ''))
        a_lookup[key] = sig

    blocked = []
    for sig in all_sig_b:
        if not sig.get('blocked'):
            continue
        t = sig.get('t', '')
        hour_bucket = t[:13] if len(t) >= 13 else ''
        key = (sig.get('pair', ''), hour_bucket, sig.get('type', ''))
        counterpart = a_lookup.get(key)

        if counterpart:
            blocked.append({
                'timestamp': sig.get('t'),
                'pair': sig.get('pair'),
                'type': sig.get('type'),
                'di_plus': sig.get('dp'),
                'di_minus': sig.get('dn'),
                'distance': sig.get('dist'),
                'a_outcome': counterpart.get('outcome'),
                'a_result': counterpart.get('result'),
                'a_pips': counterpart.get('pips', 0),
            })
        else:
            blocked.append({
                'timestamp': sig.get('t'),
                'pair': sig.get('pair'),
                'type': sig.get('type'),
                'di_plus': sig.get('dp'),
                'di_minus': sig.get('dn'),
                'distance': sig.get('dist'),
                'a_outcome': 'NO_MATCH',
                'a_result': None,
                'a_pips': 0,
            })
    return blocked


# --- Main -------------------------------------------------------------

def print_table(rows, headers):
    cols = len(headers)
    widths = [len(h) for h in headers]
    for r in rows:
        for i in range(cols):
            widths[i] = max(widths[i], len(str(r[i])))
    fmt = '  '.join('{:<' + str(w) + '}' for w in widths)
    print(fmt.format(*headers))
    print('  '.join('-' * w for w in widths))
    for r in rows:
        print(fmt.format(*[str(x) for x in r]))
    print()


def main():
    print("=" * 70)
    print("M1 WALK-FORWARD SIMULATION")
    print("=" * 70)
    print(f"Pairs: {PAIRS}")
    print(f"Trading days: {TRADING_DAYS}")
    print(f"SL: {SL_PIPS}p TP: {TP_PIPS}p")
    print(f"Scenario A: DI filter OFF (v6.10 baseline)")
    print(f"Scenario B: DI filter ON  (v6.11)")
    print(f"Both: mid-bar v6.12, LIMIT entry, spread buffer")
    print()

    fx = ForexConnect()
    fx.login(
        user_id=os.environ.get('FXCM_USER_ID'),
        password=os.environ.get('FXCM_PASSWORD'),
        url=os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp'),
        connection=os.environ.get('FXCM_CONNECTION', 'Demo'),
    )
    print("Connected.")

    print("\nFetching data...")
    data = fetch_all(fx)
    fx.logout()
    print("Fetch complete.\n")

    combined_a = {'signals': 0, 'filtered': 0, 'filled': 0, 'closed': 0,
                  'wins': 0, 'losses': 0, 'total_pips': 0}
    combined_b = dict(combined_a)
    all_sig_a = []
    all_sig_b = []

    for pair in PAIRS:
        m1 = data[pair]['M1']
        h1 = data[pair]['H1']
        h4 = data[pair]['H4']
        if m1 is None or h1 is None or h4 is None:
            print(f"SKIP {pair}: missing data")
            continue

        print(f"\n{'=' * 60}")
        print(f"{pair}")
        print(f"{'=' * 60}")
        print(f"  M1: {len(m1)} ({m1.index[0]} -> {m1.index[-1]})")
        print(f"  H1: {len(h1)}")
        print(f"  H4: {len(h4)}")

        sa = Sim(pair, m1, h1, h4, use_di_filter=False, label='A-v610')
        ma = sa.run()
        sig_a = sa.signals
        all_sig_a.extend(sig_a)

        sb = Sim(pair, m1, h1, h4, use_di_filter=True, label='B-v611')
        mb = sb.run()
        sig_b = sb.signals
        all_sig_b.extend(sig_b)

        for k in ['signals', 'filtered', 'filled', 'closed', 'wins', 'losses']:
            combined_a[k] += ma.get(k, 0)
            combined_b[k] += mb.get(k, 0)
        combined_a['total_pips'] += ma.get('total_pips', 0)
        combined_b['total_pips'] += mb.get('total_pips', 0)

        print(f"\n  {pair} Results:")
        print_table(
            [(ma['scenario'], ma['signals'], ma['filtered'], ma['closed'],
              ma['wins'], ma['losses'], ma['total_pips'], f"{ma['win_rate']}%", ma['avg_pips']),
             (mb['scenario'], mb['signals'], mb['filtered'], mb['closed'],
              mb['wins'], mb['losses'], mb['total_pips'], f"{mb['win_rate']}%", mb['avg_pips'])],
            ['Scenario', 'Signals', 'Filtered', 'Closed', 'W', 'L', 'Pips', 'WR', 'AvgPip']
        )

    combined_a['win_rate'] = round(combined_a['wins'] / max(combined_a['closed'], 1) * 100, 1)
    combined_a['avg_pips'] = round(combined_a['total_pips'] / max(combined_a['closed'], 1), 2)
    combined_b['win_rate'] = round(combined_b['wins'] / max(combined_b['closed'], 1) * 100, 1)
    combined_b['avg_pips'] = round(combined_b['total_pips'] / max(combined_b['closed'], 1), 2)

    print(f"\n{'=' * 70}")
    print("COMBINED RESULTS (all pairs)")
    print(f"{'=' * 70}")
    print_table(
        [('A (no DI filter)', combined_a['signals'], combined_a['filtered'],
          combined_a['closed'], combined_a['wins'], combined_a['losses'],
          combined_a['total_pips'], f"{combined_a['win_rate']}%", combined_a['avg_pips']),
         ('B (DI filter)', combined_b['signals'], combined_b['filtered'],
          combined_b['closed'], combined_b['wins'], combined_b['losses'],
          combined_b['total_pips'], f"{combined_b['win_rate']}%", combined_b['avg_pips']),
         ('Delta (B-A)', '', '', '',
          combined_b['wins']-combined_a['wins'], combined_b['losses']-combined_a['losses'],
          combined_b['total_pips']-combined_a['total_pips'],
          f"{combined_b['win_rate']-combined_a['win_rate']:+.1f}%",
          f"{combined_b['avg_pips']-combined_a['avg_pips']:+.2f}")],
        ['Scenario', 'Signals', 'Filtered', 'Closed', 'W', 'L', 'Pips', 'WR', 'AvgPip']
    )

    print(f"\n{'=' * 70}")
    print("DI FILTER IMPACT ANALYSIS")
    print(f"{'=' * 70}")
    blocked = analyze_di_filter(all_sig_a, all_sig_b)
    if blocked:
        b_wins = sum(1 for b in blocked if b['a_result'] == 'WIN')
        b_losses = sum(1 for b in blocked if b['a_result'] == 'LOSS')
        b_open = sum(1 for b in blocked if b['a_result'] is None)
        b_pips = sum(b['a_pips'] for b in blocked if b['a_result'] is not None)
        closed_blocked = b_wins + b_losses
        print(f"  Blocked by DI filter: {len(blocked)}")
        print(f"  Would have won:  {b_wins} ({round(b_wins/max(closed_blocked,1)*100,1)}%)")
        print(f"  Would have lost: {b_losses} ({round(b_losses/max(closed_blocked,1)*100,1)}%)")
        print(f"  Would have earned: {b_pips:+d} pips")

        if b_wins > 0:
            print(f"\n  FALSE POSITIVES (filter blocked a WINNER): {b_wins}")
            bad_filtered = [b for b in blocked if b['a_result'] == 'WIN']
            for b in bad_filtered[:5]:
                print(f"    {b['timestamp']} {b['pair']} {b['type']} "
                      f"DI+={b['di_plus']} DI-={b['di_minus']} dist={b['distance']}")

        if b_losses > 0:
            print(f"\n  CORRECT BLOCKS (filter blocked a LOSER): {b_losses}")
            good_filtered = [b for b in blocked if b['a_result'] == 'LOSS']
            for b in good_filtered[:5]:
                print(f"    {b['timestamp']} {b['pair']} {b['type']} "
                      f"DI+={b['di_plus']} DI-={b['di_minus']} dist={b['distance']}")
    else:
        print("  No signals were blocked by DI filter in this simulation period.")

    # Mid-bar timing analysis
    print(f"\n{'=' * 70}")
    print("MID-BAR SIGNAL TIMING ANALYSIS")
    print(f"{'=' * 70}")
    minutes_of_bar = []
    for sig in all_sig_a:
        t = sig.get('t', '')
        if not t:
            continue
        try:
            dt = datetime.fromisoformat(t)
            minutes_of_bar.append(dt.minute)
        except (ValueError, AttributeError):
            continue

    if minutes_of_bar:
        pct_before_50 = sum(1 for m in minutes_of_bar if m < 50) / len(minutes_of_bar) * 100
        print(f"  Total BO signals: {len(minutes_of_bar)}")
        print(f"  Fired before minute 50 (mid-bar): {sum(1 for m in minutes_of_bar if m < 50)} ({pct_before_50:.1f}%)")
        print(f"  Fired at minute 50-59 (old gate block): {sum(1 for m in minutes_of_bar if m >= 50)}")
        print(f"  Average minute of bar: {sum(minutes_of_bar)/len(minutes_of_bar):.1f}")

        early = sum(1 for m in minutes_of_bar if m <= 15)
        mid = sum(1 for m in minutes_of_bar if 15 < m <= 30)
        late = sum(1 for m in minutes_of_bar if m > 30)
        print(f"  Minute 0-15: {early} | Minute 16-30: {mid} | Minute 31-59: {late}")

    # Save full results
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    output = {
        'config': {
            'pairs': PAIRS,
            'trading_days': TRADING_DAYS,
            'sl_pips': SL_PIPS,
            'tp_pips': TP_PIPS,
        },
        'metrics': {
            'A': combined_a,
            'B': combined_b,
        },
        'di_filter_impact': blocked,
        'signals_a': all_sig_a,
        'signals_b': all_sig_b,
    }
    outpath = os.path.join(OUTPUT_DIR, f'm1_simulation_{timestamp}.json')
    with open(outpath, 'w') as f:
        json.dump(output, f, indent=2, default=str)
    print(f"\nFull results saved to: {outpath}")


if __name__ == '__main__':
    main()
