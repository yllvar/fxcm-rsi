#!/usr/bin/env python3
"""reanalyze_with_limit.py — Re-run full analysis with LIMIT entry, 2.5p spread, 60 days."""

import os, sys, json
from datetime import datetime, timedelta
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from forexconnect import ForexConnect
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

PAIRS = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY']
TRADING_DAYS = 60  
SL_PIPS = 20; TP_PIPS = 20
EVENT_WINDOW_BARS = 60
PRE_EVENT_BARS = 15
BREAKOUT_CONF_PIPS = {'EUR/JPY': 1.5, 'GBP/JPY': 1.5, 'AUD/JPY': 5.0}
PIP_MULT = 0.01
SPREAD_PIPS = 2.5
BUFFER_PIPS = max(0.5, SPREAD_PIPS / 2)  # = 1.25
RETEST_WINDOWS = list(range(1, 11))

# For long: limit_price = swing_high + BUFFER_PIPS, fills when Bid <= swing_high + BUFFER_PIPS - SPREAD_PIPS
# For short: limit_price = swing_low - BUFFER_PIPS, fills when Bid >= swing_low - BUFFER_PIPS
LONG_FILL_OFFSET_PIPS = BUFFER_PIPS - SPREAD_PIPS  # = -1.25 (below swing high)
SHORT_FILL_OFFSET_PIPS = -BUFFER_PIPS  # = -1.25 (below swing low, fills when Bid rises to this level)
# But for short, the fill_bid_level = swing_low - BUFFER_PIPS
# We check if High >= swing_low - BUFFER_PIPS

OUTPUT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                          'results', 'entry_analysis')
CHARTS_DIR = os.path.join(OUTPUT_DIR, 'charts')
os.makedirs(CHARTS_DIR, exist_ok=True)


def swing_points(df, noise_pips=None, pip_mult=0.01):
    df = df.copy()
    df['IsSwingHigh'] = False; df['IsSwingLow'] = False
    df['SwingHigh'] = np.nan; df['SwingLow'] = np.nan
    for i in range(1, len(df)-1):
        if df['High'].iloc[i] > df['High'].iloc[i-1] and df['High'].iloc[i] > df['High'].iloc[i+1]:
            df.iloc[i, df.columns.get_loc('IsSwingHigh')] = True
            df.iloc[i, df.columns.get_loc('SwingHigh')] = df['High'].iloc[i]
        if df['Low'].iloc[i] < df['Low'].iloc[i-1] and df['Low'].iloc[i] < df['Low'].iloc[i+1]:
            df.iloc[i, df.columns.get_loc('IsSwingLow')] = True
            df.iloc[i, df.columns.get_loc('SwingLow')] = df['Low'].iloc[i]
    if noise_pips is not None:
        n = noise_pips * pip_mult
        for i in range(1, len(df)-1):
            if df['IsSwingHigh'].iloc[i] and df['IsSwingHigh'].iloc[i-1] and abs(df['SwingHigh'].iloc[i]-df['SwingHigh'].iloc[i-1]) < n:
                df.iloc[i, df.columns.get_loc('IsSwingHigh')] = False; df.iloc[i, df.columns.get_loc('SwingHigh')] = np.nan
            if df['IsSwingLow'].iloc[i] and df['IsSwingLow'].iloc[i-1] and abs(df['SwingLow'].iloc[i]-df['SwingLow'].iloc[i-1]) < n:
                df.iloc[i, df.columns.get_loc('IsSwingLow')] = False; df.iloc[i, df.columns.get_loc('SwingLow')] = np.nan
    rh, rl = [], []
    for i in range(len(df)):
        ch = df.iloc[:i+1]; sh = ch[ch['IsSwingHigh']==True]; sl = ch[ch['IsSwingLow']==True]
        rh.append(sh.iloc[-1]['SwingHigh'] if len(sh)>0 else None)
        rl.append(sl.iloc[-1]['SwingLow'] if len(sl)>0 else None)
    df['rec_high'] = rh; df['rec_low'] = rl
    return df


def fetch_single(fx, instrument, tf, date_from, date_to):
    try:
        hist = fx.get_history(instrument=instrument, timeframe=tf,
                              date_from=date_from, date_to=date_to)
        if hist is None or len(hist) == 0: return None
        df = pd.DataFrame(hist)
        df['datetime'] = pd.to_datetime(df['Date'])
        df.set_index('datetime', inplace=True)
        df = df.sort_index()
        for std in ['Open','High','Low','Close']:
            bc = 'Bid'+std
            if bc in df.columns: df[std]=df[bc]
        return df
    except Exception as e:
        print(f'    fetch failed: {e}')
        return None


def fetch(fx, instrument, tf, days):
    """Fetch data, try full range first, fall back to daily chunks."""
    now = datetime.now()
    # Try full fetch first
    df = fetch_single(fx, instrument, tf, now - timedelta(days=days), now)
    if df is not None and len(df) > 100:
        print(f'    Full fetch OK: {len(df)} bars', end=' ')
        return df

    print(f'    Full fetch failed, chunking daily...', end=' ')
    chunks = []
    for d in range(days, 0, -1):
        start = now - timedelta(days=d)
        end = now - timedelta(days=d-1)
        chunk = fetch_single(fx, instrument, tf, start, end)
        if chunk is not None and len(chunk) > 0:
            chunks.append(chunk)
    if not chunks: return None
    combined = pd.concat(chunks)
    combined = combined[~combined.index.duplicated(keep='first')]
    combined = combined.sort_index()
    print(f'{len(combined)} bars from {len(chunks)} chunks')
    return combined

def resample_tf(m1, minutes):
    return m1.resample(f'{minutes}min',closed='left',label='left').agg({'Open':'first','High':'max','Low':'min','Close':'last'}).dropna()


def extract_events(m1, m15_swing, pair):
    bp = BREAKOUT_CONF_PIPS[pair] * PIP_MULT
    events = []; i = 0
    while i < len(m1):
        t = m1.index[i]
        mi = np.searchsorted(m15_swing.index, t, side='right') - 1
        if mi < 0 or mi >= len(m15_swing): i += 1; continue
        r = m15_swing.iloc[mi]; ch = r.get('rec_high'); cl = r.get('rec_low')
        if pd.isna(ch) and pd.isna(cl): i += 1; continue
        row = m1.iloc[i]; direction = None; level = None
        if ch is not None and row['High'] > ch + bp: direction = 'long'; level = ch
        elif cl is not None and row['Low'] < cl - bp: direction = 'short'; level = cl
        if direction is not None:
            we = min(i + EVENT_WINDOW_BARS, len(m1) - 1)
            events.append({'direction': direction, 'swing_level': float(level),
                           'breakout_idx': i, 'window': (i, we), '_pair': pair})
            i = we + 1
        else: i += 1
    return events


def compute_atr(m1, idx, period=20):
    if idx < period: return None
    ranges = [m1.iloc[j]['High'] - m1.iloc[j]['Low'] for j in range(idx - period, idx)]
    return float(np.mean(ranges)) / PIP_MULT if ranges else None


def simulate_limit_trades(m1, events, pair):
    """Simulate LIMIT entry with 2.5p spread."""
    pm = PIP_MULT
    bp = BREAKOUT_CONF_PIPS[pair] * pm
    buffer_pips = BUFFER_PIPS * pm
    sprd_pips = SPREAD_PIPS * pm

    results = []
    unfilled_count = 0
    filled_count = 0

    for evt in events:
        direction = evt['direction']; level = evt['swing_level']
        start, end = evt['window']

        # LIMIT order level and fill condition
        if direction == 'long':
            limit_price = level + buffer_pips  # = swing_high + 1.25p
            fill_bid_level = level + buffer_pips - sprd_pips  # = swing_high - 1.25p
            sl_price = limit_price - SL_PIPS * pm
            tp_price = limit_price + TP_PIPS * pm
        else:
            limit_price = level - buffer_pips  # = swing_low - 1.25p
            fill_bid_level = level - buffer_pips  # = swing_low - 1.25p (fills when Bid >= this)
            sl_price = limit_price + SL_PIPS * pm
            tp_price = limit_price - TP_PIPS * pm

        entry_price = limit_price  # actual fill price = limit order price

        # Scan for fill
        fill_idx = None
        for j in range(start, end + 1):
            row = m1.iloc[j]
            if direction == 'long' and row['Low'] <= fill_bid_level:
                fill_idx = j; break
            if direction == 'short' and row['High'] >= fill_bid_level:
                fill_idx = j; break

        if fill_idx is None:
            unfilled_count += 1
            continue

        filled_count += 1

        # Simulate trade from fill
        mae = 0.0; resolved = False; won = False
        for j in range(fill_idx, end + 1):
            row = m1.iloc[j]
            if direction == 'long':
                cur_mae = (entry_price - row['Low']) / pm
                if cur_mae > mae: mae = cur_mae
                if row['Low'] <= sl_price:
                    results.append({'won': False, 'pnl': -SL_PIPS, 'mae': mae, 'resolved': True, 'timeout': False})
                    resolved = True; break
                if row['High'] >= tp_price:
                    results.append({'won': True, 'pnl': TP_PIPS, 'mae': mae, 'resolved': True, 'timeout': False})
                    resolved = True; break
            else:
                cur_mae = (row['High'] - entry_price) / pm
                if cur_mae > mae: mae = cur_mae
                if row['High'] >= sl_price:
                    results.append({'won': False, 'pnl': -SL_PIPS, 'mae': mae, 'resolved': True, 'timeout': False})
                    resolved = True; break
                if row['Low'] <= tp_price:
                    results.append({'won': True, 'pnl': TP_PIPS, 'mae': mae, 'resolved': True, 'timeout': False})
                    resolved = True; break

        if not resolved:  # timeout
            last = m1.iloc[end]
            if direction == 'long':
                pnl = (last['Close'] - entry_price) / pm
            else:
                pnl = (entry_price - last['Close']) / pm
            pnl = max(min(pnl, TP_PIPS), -SL_PIPS)
            results.append({'won': pnl > 0, 'pnl': pnl, 'mae': mae, 'resolved': False, 'timeout': True})

    if not results:
        return {'total_signals': len(events), 'filled': 0, 'unfilled': unfilled_count, 'fill_rate': 0}

    arr = np.array([r['pnl'] for r in results])
    wins = [r for r in results if r['won']]
    resolved_wins = [r for r in results if r['won'] and r['resolved']]
    losses = [r for r in results if not r['won'] and r['resolved']]
    timeouts = [r for r in results if r['timeout']]
    mae_arr = np.array([r['mae'] for r in results])

    return {
        'total_signals': len(events), 'filled': len(results), 'unfilled': unfilled_count,
        'fill_rate': round(len(results) / len(events) * 100, 1) if len(events) > 0 else 0,
        'trades': len(results), 'wins': len(wins), 'losses': len(losses), 'timeouts': len(timeouts),
        'wr': round(len(wins) / len(results) * 100, 1) if results else 0,
        'total_pips': round(float(np.sum(arr)), 1), 'ev_pips': round(float(np.mean(arr)), 2),
        'avg_mae': round(float(np.mean(mae_arr)), 1),
        'avg_timeout_pips': round(float(np.mean([t['pnl'] for t in timeouts])), 1) if timeouts else 0,
    }

def run_pair(fx, pair):
    print(f'  Fetching {TRADING_DAYS}d data...', flush=True)
    m1 = fetch(fx, pair, 'm1', TRADING_DAYS)
    if m1 is None or len(m1) < 1000:
        print(f'  SKIP {pair}: insufficient data')
        return None

    m15 = resample_tf(m1, 15)
    sw = swing_points(m15, noise_pips=2.0)

    print(f'  Extracting events...', flush=True)
    events = extract_events(m1, sw, pair)
    print(f'    {len(events)} events', flush=True)
    if len(events) < 10: return None

    # Baseline: all events, LIMIT entry
    print(f'  Baseline LIMIT simulation...', flush=True)
    base = simulate_limit_trades(m1, events, pair)

    # ATR vol filter
    print(f'  ATR vol filter...', flush=True)
    atr_buckets = {'low': [], 'med': [], 'high': []}
    for evt in events:
        atr = compute_atr(m1, evt['breakout_idx'], 20)
        if atr is not None: evt['pre_atr'] = atr
    atrs = np.array([e['pre_atr'] for e in events if 'pre_atr' in e])
    if len(atrs) >= 10:
        p33, p67 = np.percentile(atrs, 33), np.percentile(atrs, 67)
        for evt in events:
            if 'pre_atr' not in evt: continue
            if evt['pre_atr'] <= p33: atr_buckets['low'].append(evt)
            elif evt['pre_atr'] <= p67: atr_buckets['med'].append(evt)
            else: atr_buckets['high'].append(evt)
    vol_results = {}
    for bname, evts in atr_buckets.items():
        if len(evts) >= 5:
            sim = simulate_limit_trades(m1, evts, pair)
            vol_results[bname] = {'n_events': len(evts), **sim}

    # Retest depth analysis (identical to investigate_retest_window.py)
    print(f'  Retest depth analysis...', flush=True)
    pm = PIP_MULT
    for evt in events:
        d = evt['direction']; l = evt['swing_level']; s, e = evt['window']
        pk = m1.iloc[s]['High'] if d == 'long' else m1.iloc[s]['Low']
        for j in range(s, min(s + 15, e) + 1):
            r = m1.iloc[j]
            if d == 'long' and r['High'] > pk: pk = r['High']
            elif d == 'short' and r['Low'] < pk: pk = r['Low']
        bd = abs(pk - l) / pm if pk != l else 0.1
        evt['breakout_dist'] = bd
        evt['retest_depths'] = {}
        for w in RETEST_WINDOWS:
            le = min(min(s+15, e) + w, e)
            md = bd
            for j in range(min(s+15, e), le + 1):
                r = m1.iloc[j]
                dist = (r['Low'] - l) / pm if d == 'long' else (l - r['High']) / pm
                if dist < md: md = dist
            evt['retest_depths'][w] = round(bd - md, 1)

    # Build depth buckets at best window (W4 as midpoint)
    best_w = 4
    depth_bins = list(range(0, 22, 2)) + [999]
    retest_results = {}
    for bi in range(len(depth_bins) - 1):
        lo, hi = depth_bins[bi], depth_bins[bi + 1]
        label = f'{lo}-{hi}p' if hi < 999 else f'{lo}+p'
        binned = [e for e in events if lo <= e['retest_depths'][best_w] < hi]
        if len(binned) < 3: continue
        sim = simulate_limit_trades(m1, binned, pair)
        retest_results[label] = {'n_events': len(binned), **sim}

    # Print summary
    print(f'\n  --- LIMIT Baseline ---')
    print(f'  Signals: {base["total_signals"]} | Filled: {base["filled"]} ({base["fill_rate"]}%) | Unfilled: {base["unfilled"]}')
    print(f'  WR: {base["wr"]}% | EV: {base["ev_pips"]:+.1f}p | Total: {base["total_pips"]:+.0f}p | MAE: {base["avg_mae"]:+.1f}p')

    if vol_results:
        print(f'  --- Volatility Buckets (p33={p33:.1f}p, p67={p67:.1f}p) ---')
        for bname, bd in sorted(vol_results.items()):
            print(f'  {bname}: n_sig={bd["n_events"]} filled={bd["filled"]} ({bd["fill_rate"]}%) WR={bd["wr"]}% EV={bd["ev_pips"]:+.1f}p')

    print(f'  --- Retest Depth (W={best_w}) ---')
    for lab in sorted(retest_results.keys()):
        bd = retest_results[lab]
        print(f'  {lab}: n_sig={bd["n_events"]} filled={bd["filled"]} ({bd["fill_rate"]}%) WR={bd["wr"]}% EV={bd["ev_pips"]:+.1f}p')

    return {
        'data_bars': len(m1), 'events': len(events),
        'baseline': base, 'volatility': vol_results, 'retest_depth': retest_results,
        'atr_thresholds': {'p33': round(p33, 1), 'p67': round(p67, 1)} if len(atrs) >= 10 else {},
    }


def main():
    env_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '.env')
    if os.path.exists(env_path):
        with open(env_path) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#'):
                    k, _, v = line.partition('='); os.environ[k.strip()] = v.strip()
    fx = ForexConnect()
    fx.login(user_id=os.environ.get('FXCM_USER_ID'), password=os.environ.get('FXCM_PASSWORD'),
             url=os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp'),
             connection=os.environ.get('FXCM_CONNECTION', 'Demo'))
    print('Connected.')

    all_results = {}
    for pair in PAIRS:
        print(f'\n{pair}:', flush=True)
        res = run_pair(fx, pair)
        if res: all_results[pair] = res

    fx.logout(); print('\nDisconnected.')

    report_path = os.path.join(OUTPUT_DIR, 'limit_analysis_report.json')
    with open(report_path, 'w') as f:
        json.dump(all_results, f, indent=2, default=str)
    print(f'\nReport: {report_path}')

    print('\n' + '=' * 70)
    print('LIMIT ANALYSIS SUMMARY (2.5p spread, 60d data)')
    print('=' * 70)
    for pair in PAIRS:
        if pair not in all_results: continue
        r = all_results[pair]
        b = r['baseline']
        print(f'\n{pair} ({r["data_bars"]} bars, {r["events"]} events):')
        print(f'  LIMIT: {b["filled"]}/{b["total_signals"]} filled ({b["fill_rate"]}%) | WR={b["wr"]}% EV={b["ev_pips"]:+.1f}p MAE={b["avg_mae"]:.1f}p')
        if b.get('timeouts', 0) > 0:
            print(f'         timeouts={b["timeouts"]} avg_timeout={b.get("avg_timeout_pips",0):+.1f}p')
        if 'volatility' in r and r['volatility']:
            v = r['volatility']
            print(f'  VOL: low={v.get("low",{}).get("wr","-")}% med={v.get("med",{}).get("wr","-")}% high={v.get("high",{}).get("wr","-")}%')
            print(f'       low_ev={v.get("low",{}).get("ev_pips","-"):+} p med_ev={v.get("med",{}).get("ev_pips","-"):+} p high_ev={v.get("high",{}).get("ev_pips","-"):+} p')
        if 'retest_depth' in r and r['retest_depth']:
            print(f'  RETEST (best cells with n>=5):')
            for lab in sorted(r['retest_depth'].keys()):
                rd = r['retest_depth'][lab]
                if rd['filled'] >= 5:
                    print(f'    {lab}: n_sig={rd["n_events"]} filled={rd["filled"]} WR={rd["wr"]}% EV={rd["ev_pips"]:+.1f}p')

if __name__ == '__main__':
    main()
