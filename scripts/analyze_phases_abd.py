#!/usr/bin/env python3
"""analyze_phases_abd.py -- Phases A, B, D: True EV, Retest+Offset, Vol-Adaptive Entry."""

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
TRADING_DAYS = 30
SL_PIPS = 20; TP_PIPS = 20
OFFSET_MIN = 0; OFFSET_MAX = 20; OFFSET_STEP = 1.0
EVENT_WINDOW_BARS = 60
PRE_EVENT_BARS = 15

BREAKOUT_CONF_PIPS = {'EUR/JPY': 1.5, 'GBP/JPY': 1.5, 'AUD/JPY': 5.0}
PIP_MULT = 0.01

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
        ch = df.iloc[:i+1]; sh = ch[ch['IsSwingHigh'] == True]; sl = ch[ch['IsSwingLow'] == True]
        rh.append(sh.iloc[-1]['SwingHigh'] if len(sh) > 0 else None)
        rl.append(sl.iloc[-1]['SwingLow'] if len(sl) > 0 else None)
    df['rec_high'] = rh; df['rec_low'] = rl
    return df


def fetch(fx, instrument, tf, days):
    now = datetime.now()
    hist = fx.get_history(instrument=instrument, timeframe=tf,
                          date_from=now - timedelta(days=days), date_to=now)
    if hist is None or len(hist) == 0: return None
    df = pd.DataFrame(hist)
    df['datetime'] = pd.to_datetime(df['Date']); df.set_index('datetime', inplace=True)
    df = df.sort_index()
    for std in ['Open', 'High', 'Low', 'Close']:
        bid_col = 'Bid' + std
        if bid_col in df.columns: df[std] = df[bid_col]
    return df


def resample_tf(m1, minutes):
    ohlc = m1.resample(f'{minutes}min', closed='left', label='left').agg(
        {'Open': 'first', 'High': 'max', 'Low': 'min', 'Close': 'last'})
    return ohlc.dropna()


def extract_events(m1, m15_swing, pair):
    bp = BREAKOUT_CONF_PIPS[pair] * PIP_MULT
    events = []; i = 0
    while i < len(m1):
        m1_time = m1.index[i]
        m15_idx = np.searchsorted(m15_swing.index, m1_time, side='right') - 1
        if m15_idx < 0 or m15_idx >= len(m15_swing): i += 1; continue
        sw_row = m15_swing.iloc[m15_idx]
        ch = sw_row.get('rec_high'); cl = sw_row.get('rec_low')
        if pd.isna(ch) and pd.isna(cl): i += 1; continue
        row = m1.iloc[i]; direction = None; level = None
        if ch is not None and row['High'] > ch + bp: direction = 'long'; level = ch
        elif cl is not None and row['Low'] < cl - bp: direction = 'short'; level = cl
        if direction is not None:
            we = min(i + EVENT_WINDOW_BARS, len(m1) - 1)
            events.append({'direction': direction, 'swing_level': float(level),
                           'breakout_idx': i, 'window': (i, we)})
            i = we + 1
        else: i += 1
    return events

def simulate_trade(m1, entry_idx, window_end, direction, entry, sl, tp, pm):
    """Simulate one trade. Returns (resolved, won, exit_price, mae)"""
    mae = 0.0
    for j in range(entry_idx, window_end + 1):
        row = m1.iloc[j]
        if direction == 'long':
            cur = (entry - row['Low']) / pm
            if cur > mae: mae = cur
            if row['Low'] <= sl:
                return True, False, sl, mae
            if row['High'] >= tp:
                return True, True, tp, mae
        else:
            cur = (row['High'] - entry) / pm
            if cur > mae: mae = cur
            if row['High'] >= sl:
                return True, False, sl, mae
            if row['Low'] <= tp:
                return True, True, tp, mae
    # Timeout: use end-of-window price for actual P&L
    last = m1.iloc[window_end]
    if direction == 'long':
        exit_price = last['Close']
    else:
        exit_price = last['Close']
    return False, False, exit_price, mae


def run_offset_sweep(m1, events, pair):
    """Phase A: True EV by offset with proper timeout accounting."""
    pm = PIP_MULT; bp = BREAKOUT_CONF_PIPS[pair] * pm
    offsets = np.arange(OFFSET_MIN, OFFSET_MAX + OFFSET_STEP, OFFSET_STEP)
    result = {}

    for offset in offsets:
        trades = []; oidx = int(round(offset))
        for evt in events:
            direction = evt['direction']; level = evt['swing_level']
            start, end = evt['window']
            if direction == 'long':
                entry = level + offset * pm + bp
                sl = entry - SL_PIPS * pm; tp = entry + TP_PIPS * pm
            else:
                entry = level - offset * pm - bp
                sl = entry + SL_PIPS * pm; tp = entry - TP_PIPS * pm

            entry_reached = False; entry_idx = None
            for j in range(start, end + 1):
                row = m1.iloc[j]
                if direction == 'long' and row['High'] >= entry:
                    entry_reached = True; entry_idx = j; break
                if direction == 'short' and row['Low'] <= entry:
                    entry_reached = True; entry_idx = j; break
            if not entry_reached: continue

            resolved, won, exit_price, mae = simulate_trade(
                m1, entry_idx, end, direction, entry, sl, tp, pm)

            if direction == 'long':
                pnl_pips = (exit_price - entry) / pm
            else:
                pnl_pips = (entry - exit_price) / pm
            pnl_pips = max(min(pnl_pips, TP_PIPS), -SL_PIPS)

            trades.append({
                'won': won, 'resolved': resolved, 'exit': float(exit_price),
                'pnl': pnl_pips, 'mae': mae, 'timeout': not resolved,
            })

        if not trades: continue
        arr = np.array([t['pnl'] for t in trades])
        wins = [t for t in trades if t['won']]
        losses = [t for t in trades if not t['won'] and t['resolved']]
        timeouts = [t for t in trades if t['timeout']]
        win_pnls = [t['pnl'] for t in wins]
        loss_pnls = [t['pnl'] for t in losses]
        timeout_pnls = [t['pnl'] for t in timeouts]
        mae_arr = np.array([t['mae'] for t in trades])

        result[oidx] = {
            'qualifying': len(trades),
            'trades': len(trades),
            'wins': len(wins), 'losses': len(losses), 'timeouts': len(timeouts),
            'wr': round(len(wins) / len(trades) * 100, 1),
            'total_pips': round(float(np.sum(arr)), 1),
            'ev_pips': round(float(np.mean(arr)), 2),
            'avg_win_pips': round(float(np.mean(win_pnls)), 1) if win_pnls else 0,
            'avg_loss_pips': round(float(np.mean(loss_pnls)), 1) if loss_pnls else 0,
            'avg_timeout_pips': round(float(np.mean(timeout_pnls)), 1) if timeouts else 0,
            'median_pips': round(float(np.median(arr)), 1),
            'avg_mae': round(float(np.mean(mae_arr)), 1),
            'std_pips': round(float(np.std(arr)), 1),
            'pct_positive': round(float(np.sum(arr > 0) / len(arr) * 100), 1),
        }
    return result


def run_offset_sweep_for_events(m1, events_subset, pair):
    """Convenience: run offset sweep on a subset of events."""
    return run_offset_sweep(m1, events_subset, pair)


def find_retest_depth(m1, events):
    """For each event, measure retest depth across multiple window sizes.
    Returns augmented events list with retest data."""
    retest_windows = [5, 10, 15, 20, 25, 30, 40, 50, 60]
    augmented = []
    for evt in events:
        direction = evt['direction']; level = evt['swing_level']
        start, end = evt['window']; pm = PIP_MULT

        # Find peak within first 15 bars
        pk_idx = start
        pk_price = m1.iloc[start]['High'] if direction == 'long' else m1.iloc[start]['Low']
        for j in range(start, min(start + 15, end + 1)):
            row = m1.iloc[j]
            if direction == 'long' and row['High'] > pk_price:
                pk_price = row['High']; pk_idx = j
            elif direction == 'short' and row['Low'] < pk_price:
                pk_price = row['Low']; pk_idx = j
        breakout_dist = abs(pk_price - level) / pm if pk_price != level else 0

        # Measure min retest distance from peak for each window
        retests = {}
        for w in retest_windows:
            look_end = min(pk_idx + w, end)
            min_dist = breakout_dist
            for j in range(pk_idx, look_end + 1):
                row = m1.iloc[j]
                if direction == 'long': dist = (row['Low'] - level) / pm
                else: dist = (level - row['High']) / pm
                if dist < min_dist: min_dist = dist
            retests[w] = round(breakout_dist - min_dist, 1)

        a = evt.copy()
        a['peak_price'] = float(pk_price)
        a['breakout_dist'] = round(breakout_dist, 1)
        a['retest_by_window'] = retests
        augmented.append(a)
    return augmented


def phase_b_retest_analysis(m1, events):
    """Phase B: Find optimal retest window, then sweep offset per retest depth bucket (2p bins)."""
    events = find_retest_depth(m1, events)

    # B1: Find the retest window that gives best WR separation between retest vs no-retest
    retest_windows = [5, 10, 15, 20, 25, 30, 40, 50, 60]
    window_results = {}
    for w in retest_windows:
        has_retest = [e for e in events if e['retest_by_window'][w] >= 1.0]
        no_retest = [e for e in events if e['retest_by_window'][w] < 1.0]
        window_results[w] = {
            'has_retest': len(has_retest), 'no_retest': len(no_retest),
        }
        if has_retest:
            sw = run_offset_sweep(m1, has_retest, events[0].get('_pair', 'EUR/JPY'))
            if '0' in sw or 0 in sw:
                wr0 = sw.get(0, sw.get('0', {})).get('wr', 0)
                window_results[w]['wr_retest'] = wr0
            else:
                window_results[w]['wr_retest'] = 0
        else:
            window_results[w]['wr_retest'] = 0
        if no_retest:
            sw2 = run_offset_sweep(m1, no_retest, events[0].get('_pair', 'EUR/JPY'))
            wr0 = sw2.get(0, sw2.get('0', {})).get('wr', 0) if (0 in sw2 or '0' in sw2) else 0
            window_results[w]['wr_no_retest'] = wr0
        else:
            window_results[w]['wr_no_retest'] = 0

    # Find best window (max WR gap between retest and no-retest)
    best_w = max(retest_windows, key=lambda w: window_results[w].get('wr_retest', 0) - window_results[w].get('wr_no_retest', 0))

    # B2: Using best window, bucket by retest depth (2p bins) and run offset sweep per bucket
    depth_buckets = list(range(0, 22, 2))  # 0-2, 2-4, 4-6, ..., 20+
    bucket_results = {}
    for i in range(len(depth_buckets)):
        lo = depth_buckets[i]
        hi = depth_buckets[i + 1] if i + 1 < len(depth_buckets) else 999
        label = f'{lo}-{hi}p' if hi < 999 else f'{lo}+p'
        binned = [e for e in events if lo <= e['retest_by_window'][best_w] < hi]
        if not binned: continue
        sw = run_offset_sweep(m1, binned, events[0].get('_pair', 'EUR/JPY'))
        bucket_results[label] = {
            'count': len(binned),
            'offset_sweep': {str(k): v for k, v in sw.items()},
        }

    return {'best_retest_window': best_w, 'window_analysis': window_results, 'depth_buckets': bucket_results}

def compute_atr(m1, idx, period=20):
    """Compute ATR as avg(High-Low) over last `period` bars before idx."""
    if idx < period: return None
    ranges = []
    for j in range(idx - period, idx):
        row = m1.iloc[j]
        ranges.append(row['High'] - row['Low'])
    return float(np.mean(ranges)) / PIP_MULT if ranges else None


def phase_d_vol_analysis(m1, events, pair):
    """Phase D: Bucket events by pre-breakout M1 ATR(20), compare offset sweeps."""
    events_with_vol = []
    for evt in events:
        atr = compute_atr(m1, evt['breakout_idx'], 20)
        if atr is not None:
            e = dict(evt); e['pre_atr_pips'] = atr
            events_with_vol.append(e)

    if len(events_with_vol) < 10:
        return {'error': 'Too few events with ATR data'}

    atrs = np.array([e['pre_atr_pips'] for e in events_with_vol])
    lo_thresh = np.percentile(atrs, 33)
    hi_thresh = np.percentile(atrs, 67)

    buckets = {
        'low_vol': [e for e in events_with_vol if e['pre_atr_pips'] <= lo_thresh],
        'med_vol': [e for e in events_with_vol if lo_thresh < e['pre_atr_pips'] <= hi_thresh],
        'high_vol': [e for e in events_with_vol if e['pre_atr_pips'] > hi_thresh],
    }

    result = {
        'atr_stats': {
            'min': round(float(np.min(atrs)), 1),
            'max': round(float(np.max(atrs)), 1),
            'mean': round(float(np.mean(atrs)), 1),
            'median': round(float(np.median(atrs)), 1),
            'p33': round(float(lo_thresh), 1),
            'p67': round(float(hi_thresh), 1),
        },
        'buckets': {},
    }

    for bname, evts in buckets.items():
        if len(evts) < 5: continue
        sw = run_offset_sweep(m1, evts, pair)
        result['buckets'][bname] = {
            'count': len(evts),
            'offset_sweep': {str(k): v for k, v in sw.items()},
        }

    return result


def generate_charts(phase_a, phase_b, phase_d, pair):
    offsets = sorted(phase_a.keys())
    fig, axes = plt.subplots(2, 2, figsize=(16, 10))
    fig.suptitle(f'{pair} — Phases A/B/D Analysis', fontsize=14, fontweight='bold')

    # Phase A: WR + EV vs offset
    ax = axes[0, 0]
    ax2 = ax.twinx()
    wr = [phase_a[o]['wr'] for o in offsets]
    ev = [phase_a[o]['ev_pips'] for o in offsets]
    qual = [phase_a[o]['qualifying'] for o in offsets]
    l1 = ax.plot(offsets, wr, 'o-', color='#2c3e50', label='WR%', linewidth=2)
    l2 = ax2.plot(offsets, ev, 's--', color='#e74c3c', label='EV(pips)', linewidth=2)
    ax2.axhline(0, color='gray', ls=':', alpha=0.5)
    ax.set_xlabel('Offset (pips)'); ax.set_ylabel('Win Rate (%)')
    ax2.set_ylabel('EV (pips)')
    lns = l1 + l2; labs = [l.get_label() for l in lns]
    ax.legend(lns, labs)
    ax.grid(True, alpha=0.3)

    # Phase A: % positive trades (profitability ratio)
    ax = axes[0, 1]
    pct_pos = [phase_a[o]['pct_positive'] for o in offsets]
    bars = ax.bar(offsets, pct_pos, alpha=0.7, color='#3498db')
    ax.axhline(50, color='gray', ls='--', alpha=0.5)
    ax.set_xlabel('Offset (pips)'); ax.set_ylabel('% Profitable Trades')
    ax.set_title('Profitability Ratio by Offset')
    ax.grid(True, alpha=0.3)
    for i, (b, v) in enumerate(zip(bars, [phase_a[o]['total_pips'] for o in offsets])):
        color = '#2ecc71' if v > 0 else '#e74c3c'
        bars[i].set_color(color)

    # Phase B: best retest window
    ax = axes[1, 0]
    wa = phase_b['window_analysis']
    ws = sorted(wa.keys())
    wr_r = [wa[w].get('wr_retest', 0) for w in ws]
    wr_n = [wa[w].get('wr_no_retest', 0) for w in ws]
    gap = [wr_r[i] - wr_n[i] for i in range(len(ws))]
    ax.plot(ws, wr_r, 'o-', label='Has retest', color='#2ecc71')
    ax.plot(ws, wr_n, 's--', label='No retest', color='#e74c3c')
    ax.fill_between(ws, wr_n, wr_r, alpha=0.1, color='gray')
    ax.axvline(phase_b['best_retest_window'], color='orange', ls=':', alpha=0.7,
               label=f'Best: {phase_b["best_retest_window"]} bars')
    ax.set_xlabel('Retest Window (bars)'); ax.set_ylabel('WR at offset 0 (%)')
    ax.set_title('WR Separation by Retest Window')
    ax.legend(); ax.grid(True, alpha=0.3)

    # Phase D: WR curves by vol regime
    ax = axes[1, 1]
    if 'error' not in phase_d:
        colors = {'low_vol': '#3498db', 'med_vol': '#f39c12', 'high_vol': '#e74c3c'}
        for bname, bdata in phase_d['buckets'].items():
            sw = bdata['offset_sweep']
            os_ = sorted(sw.keys(), key=int)
            wr_ = [sw[o]['wr'] for o in os_]
            ax.plot([int(o) for o in os_], wr_, 'o-', label=f'{bname} (n={bdata["count"]})',
                    color=colors.get(bname, 'gray'), linewidth=2)
        ax.axhline(50, color='gray', ls='--', alpha=0.5)
        ax.set_xlabel('Offset (pips)'); ax.set_ylabel('Win Rate (%)')
        ax.set_title('WR by Volatility Regime')
        ax.legend(); ax.grid(True, alpha=0.3)

    plt.tight_layout()
    path = os.path.join(CHARTS_DIR, f'{pair.replace("/", "_")}_phases_abd.png')
    plt.savefig(path, dpi=150); plt.close()
    print(f'  Chart: {path}')


def print_summary(phase_a, phase_b, phase_d, pair):
    offsets = sorted(phase_a.keys())
    print(f'\n  === {pair} Phase A: True EV ===')
    print(f'  {"Off":>3} {"Qual":>5} {"WR%":>5} {"EVp":>6} {"TotP":>7} {"Wp":>5} {"Lp":>5} {"TOp":>5} {"%Pos":>5} {"MAE":>5}')
    for o in offsets:
        d = phase_a[o]
        print(f'  {o:>3} {d["qualifying"]:>5} {d["wr"]:>4.1f}% {d["ev_pips"]:>+5.1f} {d["total_pips"]:>+6.0f} {d["avg_win_pips"]:>4.1f} {d["avg_loss_pips"]:>4.1f} {d["avg_timeout_pips"]:>4.1f} {d["pct_positive"]:>4.1f}% {d["avg_mae"]:>4.1f}')

    best_ev = max(offsets, key=lambda o: phase_a[o]['ev_pips'])
    best_wr = max(offsets, key=lambda o: phase_a[o]['wr'])
    print(f'  Best EV: offset={best_ev}p EV={phase_a[best_ev]["ev_pips"]:+.1f}p WR={phase_a[best_ev]["wr"]}%')
    print(f'  Best WR: offset={best_wr}p WR={phase_a[best_wr]["wr"]}% EV={phase_a[best_wr]["ev_pips"]:+.1f}p')

    print(f'\n  === Phase B: Retest Analysis ===')
    bw = phase_b['best_retest_window']
    print(f'  Best retest window: {bw} bars')
    wa = phase_b['window_analysis']
    print(f'  Window analysis:')
    for w in [5, 10, 15, 20, 25, 30, 40, 50, 60]:
        if w in wa:
            print(f'    {w:>2} bars: retest={wa[w].get("has_retest",0)} events WR={wa[w].get("wr_retest",0):.1f}%  '
                  f'no-retest={wa[w].get("no_retest",0)} events WR={wa[w].get("wr_no_retest",0):.1f}%')

    print(f'  Depth bucket offset sweeps (best window={bw}bars):')
    for label, bd in sorted(phase_b['depth_buckets'].items()):
        sw = bd['offset_sweep']
        if not sw: continue
        os_ = sorted(sw.keys(), key=int)
        best_ev_d = max(os_, key=lambda o: sw[o]['ev_pips']) if os_ else 0
        bd_ev = sw.get(best_ev_d, {}).get('ev_pips', 0)
        bd_wr = sw.get(best_ev_d, {}).get('wr', 0)
        bd_ev0 = sw.get('0', sw.get(0, {})).get('ev_pips', 0)
        bd_wr0 = sw.get('0', sw.get(0, {})).get('wr', 0)
        print(f'    {label}: n={bd["count"]} offset0 WR={bd_wr0:.1f}% EV={bd_ev0:+.1f}  '
              f'best({best_ev_d}p) WR={bd_wr:.1f}% EV={bd_ev:+.1f}')

    print(f'\n  === Phase D: Vol-Adaptive ===')
    if 'error' not in phase_d:
        print(f'  ATR stats: min={phase_d["atr_stats"]["min"]}p '
              f'p33={phase_d["atr_stats"]["p33"]}p '
              f'median={phase_d["atr_stats"]["median"]}p '
              f'p67={phase_d["atr_stats"]["p67"]}p '
              f'max={phase_d["atr_stats"]["max"]}p')
        for bname, bd in phase_d['buckets'].items():
            sw = bd['offset_sweep']
            os_ = sorted(sw.keys(), key=int)
            best_ev_d = max(os_, key=lambda o: sw[o]['ev_pips']) if os_ else 0
            print(f'    {bname}: n={bd["count"]} best_offset={best_ev_d}p EV={sw.get(best_ev_d,{}).get("ev_pips",0):+.1f}p WR={sw.get(best_ev_d,{}).get("wr",0):.1f}%')
    else:
        print(f'    {phase_d["error"]}')

def run_pair(fx, pair):
    print(f'  Fetching data...', flush=True)
    m1 = fetch(fx, pair, 'm1', TRADING_DAYS + 5)
    if m1 is None or len(m1) < 1000:
        print(f'  SKIP {pair}: insufficient data')
        return None

    m15 = resample_tf(m1, 15)
    sw = swing_points(m15, noise_pips=2.0)

    print(f'  Extracting events...', flush=True)
    events = extract_events(m1, sw, pair)
    # Tag events with pair for retest analysis
    for e in events: e['_pair'] = pair
    print(f'    Found {len(events)} events', flush=True)

    if len(events) < 5: return None

    print(f'  Phase A: True EV offset sweep...', flush=True)
    phase_a = run_offset_sweep(m1, events, pair)

    print(f'  Phase B: Retest + adaptive offset...', flush=True)
    phase_b = phase_b_retest_analysis(m1, events)

    print(f'  Phase D: Volatility-adaptive entry...', flush=True)
    phase_d = phase_d_vol_analysis(m1, events, pair)

    print(f'  Generating charts...', flush=True)
    generate_charts(phase_a, phase_b, phase_d, pair)

    return {'phase_a': {str(k): v for k, v in phase_a.items()},
            'phase_b': phase_b,
            'phase_d': phase_d}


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

    report_path = os.path.join(OUTPUT_DIR, 'phases_abd_report.json')
    with open(report_path, 'w') as f:
        json.dump(all_results, f, indent=2, default=str)
    print(f'Report: {report_path}')

    print('\n' + '=' * 70)
    print('FINAL SUMMARY')
    print('=' * 70)
    for pair in PAIRS:
        if pair not in all_results: continue
        pa = all_results[pair]['phase_a']
        pb = all_results[pair]['phase_b']
        pd_ = all_results[pair]['phase_d']
        offsets = sorted(pa.keys(), key=int)
        best_ev = max(offsets, key=lambda o: pa[o]['ev_pips'])
        best_wr = max(offsets, key=lambda o: pa[o]['wr'])
        # find offset 0 EV
        ev0 = pa.get('0', pa.get(0, {})).get('ev_pips', 0)
        wr0 = pa.get('0', pa.get(0, {})).get('wr', 0)
        print(f'\n{pair}:')
        print(f'  Offset0: WR={wr0}% EV={ev0:+.1f}p')
        print(f'  Best EV: offset={best_ev}p EV={pa[best_ev]["ev_pips"]:+.1f}p WR={pa[best_ev]["wr"]}%')
        print(f'  Best WR: offset={best_wr}p WR={pa[best_wr]["wr"]}% EV={pa[best_wr]["ev_pips"]:+.1f}p')
        print(f'  Retest window: {pb["best_retest_window"]} bars')
        if 'error' not in pd_:
            print(f'  ATR p33/p67: {pd_["atr_stats"]["p33"]}/{pd_["atr_stats"]["p67"]}p')
        print(f'  Charts: {CHARTS_DIR}/{pair.replace("/", "_")}_phases_abd.png')

if __name__ == '__main__':
    main()
