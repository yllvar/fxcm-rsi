#!/usr/bin/env python3
"""
Gap Fade Sensitivity Analysis
Tests different gap thresholds, exit strategies, and R:R combinations.
Validates edge across all parameter spaces.
"""
import sys, os, time
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'backtest'))

from engine.data_loader import load_pair_m5

PAIRS = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY']
SPREAD = 2.5

def load_all_m5():
    data = {}
    for pair in PAIRS:
        df = load_pair_m5(pair)
        if df is None: continue
        df['datetime'] = pd.to_datetime(df['datetime'])
        df = df.set_index('datetime').sort_index()
        data[pair] = df
    starts = [d.index.min() for d in data.values()]
    ends = [d.index.max() for d in data.values()]
    cs, ce = max(starts), min(ends)
    for p in data: data[p] = data[p].loc[cs:ce]
    return data

def test_gap_fade(data, gap_thresh, exit_bars, direction='down_only', stop_pips=None):
    """Test gap fade with specific parameters."""
    trades = []
    for pair in data:
        df = data[pair]; pm_val = 0.01 if 'JPY' in pair else 0.0001
        opens = df['Open'].values; closes = df['Close'].values; times = df.index
        for i in range(1, len(df)):
            gap = (opens[i] - closes[i-1]) / pm_val
            if abs(gap) < gap_thresh: continue
            if direction == 'down_only' and gap >= 0: continue
            if direction == 'up_only' and gap <= 0: continue
            d = 1 if gap < 0 else -1
            entry = closes[i]
            ei = min(i+exit_bars, len(df)-1)
            if stop_pips:
                    hit_stop = False
                    pnl = 0.0
                    for j in range(i+1, ei+1):
                        if d == 1:
                            low = df['Low'].iloc[j]
                            if (entry - low)/pm_val >= stop_pips:
                                pnl = -stop_pips - SPREAD/2
                                hit_stop = True
                                break
                        else:
                            high = df['High'].iloc[j]
                            if (high - entry)/pm_val >= stop_pips:
                                pnl = -stop_pips - SPREAD/2
                                hit_stop = True
                                break
                    if not hit_stop:
                        pnl = d*(closes[ei]-entry)/pm_val - SPREAD
            else:
                pnl = d*(closes[ei]-entry)/pm_val - SPREAD
            trades.append({'pnl': round(pnl,2), 'pair': pair, 'time': str(times[i])})
    return trades

def analyze(trades, label):
    if not trades: return None
    pnls = np.array([t['pnl'] for t in trades])
    wr = np.mean(pnls > 0) * 100
    total = np.sum(pnls)
    avg = np.mean(pnls)
    std = np.std(pnls)
    n = len(pnls)
    pf = np.sum(pnls[pnls>0]) / abs(np.sum(pnls[pnls<0])) if np.sum(pnls[pnls<0]) != 0 else 99.9
    edge = wr - (100 / (1 + 1))  # vs 50% baseline
    # Sharpe-like
    sharpe = avg / std * np.sqrt(252) if std > 0 else 0

    # Quarterly
    qs = {}
    for t in trades:
        dt = pd.Timestamp(t['time'])
        q = f"{dt.year}Q{(dt.month-1)//3+1}"
        if q not in qs: qs[q] = []
        qs[q].append(t['pnl'])
    q_profits = [np.sum(np.array(v)) > 0 for v in qs.values()]
    q_pct = np.mean(q_profits) * 100

    # Walk-forward (4 folds)
    wf_pnls = []
    pair_list = list(set(t['pair'] for t in trades))
    for pair in pair_list:
        pt = [t['pnl'] for t in trades if t['pair'] == pair]
        if len(pt) >= 4:
            fs = len(pt) // 4
            for fold in range(4):
                s, e = fold*fs, min((fold+1)*fs, len(pt))
                wf_pnls.append(np.sum(np.array(pt[s:e])))
    wf_pct = np.mean(np.array(wf_pnls) > 0) * 100 if wf_pnls else 0

    return {
        'label': label, 'n': n, 'wr': round(wr,1), 'total': round(total,1),
        'avg': round(avg,2), 'pf': round(min(pf,99.9),2), 'edge': round(edge,1),
        'sharpe': round(sharpe,2), 'q_pct': round(q_pct,1), 'wf_pct': round(wf_pct,1)
    }

print('='*100)
print('GAP FADE SENSITIVITY ANALYSIS')
print('='*100)
print('Loading M5 data...')
data = load_all_m5()
print(f'Loaded: {len(data)} pairs')

# PART 1: Gap threshold sensitivity
print('\n' + '='*100)
print('PART 1: GAP THRESHOLD (down gaps only, 12-bar exit)')
print('='*100)
print(f'{"Thresh":>8} {"Trades":>7} {"WR%":>6} {"P/L":>10} {"PF":>6} {"Edge":>6} {"Sharpe":>7} {"Q%":>5} {"WF%":>5}')
print('-'*70)
for thresh in [3, 4, 5, 6, 7, 8, 10, 12, 15]:
    trades = test_gap_fade(data, thresh, 12, 'down_only')
    r = analyze(trades, f'thresh={thresh}')
    if r:
        print(f'{thresh:>8} {r["n"]:>7} {r["wr"]:>5.1f}% {r["total"]:>+9.1f}p {r["pf"]:>5.2f} {r["edge"]:>+5.1f}pp {r["sharpe"]:>7.2f} {r["q_pct"]:>4.1f}% {r["wf_pct"]:>4.1f}%')

# PART 2: Exit timing sensitivity
print('\n' + '='*100)
print('PART 2: EXIT TIMING (gap>=5, down only)')
print('='*100)
print(f'{"Bars":>6} {"Min":>5} {"Trades":>7} {"WR%":>6} {"P/L":>10} {"PF":>6} {"Edge":>6} {"Sharpe":>7} {"Q%":>5} {"WF%":>5}')
print('-'*75)
for bars in [6, 8, 10, 12, 15, 18, 24, 36, 48]:
    trades = test_gap_fade(data, 5, bars, 'down_only')
    r = analyze(trades, f'bars={bars}')
    if r:
        print(f'{bars:>6} {bars//5:>4}m {r["n"]:>7} {r["wr"]:>5.1f}% {r["total"]:>+9.1f}p {r["pf"]:>5.2f} {r["edge"]:>+5.1f}pp {r["sharpe"]:>7.2f} {r["q_pct"]:>4.1f}% {r["wf_pct"]:>4.1f}%')

# PART 3: Direction (down only vs up only vs both)
print('\n' + '='*100)
print('PART 3: DIRECTION (gap>=5, 12-bar exit)')
print('='*100)
for direction in ['down_only', 'up_only', 'both']:
    trades = test_gap_fade(data, 5, 12, direction)
    r = analyze(trades, direction)
    if r:
        print(f'  {direction:>12}: {r["n"]} trades, WR={r["wr"]}%, P/L={r["total"]:+.1f}p, PF={r["pf"]}, Edge={r["edge"]:+.1f}pp')

# PART 4: Stop loss sensitivity
print('\n' + '='*100)
print('PART 4: STOP LOSS (gap>=5, down only, 12-bar exit)')
print('='*100)
print(f'{"SL":>6} {"Trades":>7} {"WR%":>6} {"P/L":>10} {"PF":>6} {"Edge":>6} {"Sharpe":>7}')
print('-'*60)
for sl in [None, 5, 8, 10, 12, 15, 20]:
    trades = test_gap_fade(data, 5, 12, 'down_only', stop_pips=sl)
    r = analyze(trades, f'sl={sl}')
    if r:
        sl_str = f'{sl}p' if sl else 'None'
        print(f'{sl_str:>6} {r["n"]:>7} {r["wr"]:>5.1f}% {r["total"]:>+9.1f}p {r["pf"]:>5.2f} {r["edge"]:>+5.1f}pp {r["sharpe"]:>7.2f}')

# PART 5: Best combo - threshold x exit
print('\n' + '='*100)
print('PART 5: THRESHOLD x EXIT MATRIX (down only)')
print('='*100)
print(f'{"":>8}', end='')
for bars in [6, 10, 12, 15, 24]:
    print(f' {"B="+str(bars):>8}', end='')
print()
print('-'*60)
for thresh in [3, 5, 7, 10]:
    print(f'{"G="+str(thresh):>8}', end='')
    for bars in [6, 10, 12, 15, 24]:
        trades = test_gap_fade(data, thresh, bars, 'down_only')
        r = analyze(trades, '')
        if r:
            print(f' {r["total"]:>+7.0f}p', end='')
        else:
            print(f' {"N/A":>8}', end='')
    print()

# PART 6: Per-threshold per-pair breakdown (best threshold)
print('\n' + '='*100)
print('PART 6: PER-PAIR BREAKDOWN (gap>=5, 12-bar exit, down only)')
print('='*100)
for pair in PAIRS:
    sub = {pair: data[pair]}
    trades = test_gap_fade(sub, 5, 12, 'down_only')
    r = analyze(trades, pair)
    if r:
        print(f'  {pair:>10}: {r["n"]} trades, WR={r["wr"]}%, P/L={r["total"]:+.1f}p, PF={r["pf"]}, Edge={r["edge"]:+.1f}pp, Sharpe={r["sharpe"]}')

# PART 7: Time-of-day distribution
print('\n' + '='*100)
print('PART 7: TIME OF DAY (gap>=5, down only, 12-bar exit)')
print('='*100)
trades = test_gap_fade(data, 5, 12, 'down_only')
hour_stats = {}
for t in trades:
    h = pd.Timestamp(t['time']).hour
    if h not in hour_stats: hour_stats[h] = []
    hour_stats[h].append(t['pnl'])
print(f'{"Hour":>6} {"Trades":>7} {"WR%":>6} {"P/L":>10} {"Avg":>8}')
print('-'*40)
for h in sorted(hour_stats.keys()):
    p = np.array(hour_stats[h])
    print(f'{h:>5}UTC {len(p):>7} {np.mean(p>0)*100:>5.1f}% {np.sum(p):>+9.1f}p {np.mean(p):>+7.2f}p')

print('\n' + '='*100)
print('DONE')
print('='*100)
