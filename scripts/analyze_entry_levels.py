#!/usr/bin/env python3
"""analyze_entry_levels.py -- Entry level analysis: find optimal offset past swing level."""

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

OUTPUT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'results', 'entry_analysis')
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
    df['datetime'] = pd.to_datetime(df['Date'])
    df.set_index('datetime', inplace=True)
    df = df.sort_index()
    for std in ['Open', 'High', 'Low', 'Close']:
        bid_col = 'Bid' + std
        if bid_col in df.columns:
            df[std] = df[bid_col]
    return df


def resample_tf(m1, minutes):
    ohlc = m1.resample(f'{minutes}min', closed='left', label='left').agg(
        {'Open': 'first', 'High': 'max', 'Low': 'min', 'Close': 'last'})
    return ohlc.dropna()


def extract_events(m1, m15_swing, pair):
    events = []
    bp = BREAKOUT_CONF_PIPS[pair] * PIP_MULT
    i = 0
    while i < len(m1):
        m1_time = m1.index[i]
        m15_idx = np.searchsorted(m15_swing.index, m1_time, side='right') - 1
        if m15_idx < 0 or m15_idx >= len(m15_swing):
            i += 1; continue
        sw_row = m15_swing.iloc[m15_idx]
        current_high = sw_row.get('rec_high')
        current_low = sw_row.get('rec_low')
        if pd.isna(current_high) and pd.isna(current_low):
            i += 1; continue

        m1_bar = m1.iloc[i]
        direction = None; level = None
        if current_high is not None and m1_bar['High'] > current_high + bp:
            direction = 'long'; level = current_high
        elif current_low is not None and m1_bar['Low'] < current_low - bp:
            direction = 'short'; level = current_low

        if direction is not None and level is not None:
            window_end = min(i + EVENT_WINDOW_BARS, len(m1) - 1)
            events.append({
                'direction': direction,
                'swing_level': float(level),
                'breakout_idx': i,
                'breakout_time': str(m1_time),
                'window': (i, window_end),
            })
            i = window_end + 1
        else:
            i += 1
    return events


def run_offset_sweep(m1, events, pair):
    pm = PIP_MULT; bp = BREAKOUT_CONF_PIPS[pair] * pm
    offsets = np.arange(OFFSET_MIN, OFFSET_MAX + OFFSET_STEP, OFFSET_STEP)
    sweep = {int(round(o)): {'qualifying': 0, 'trades': 0, 'wins': 0, 'pips': 0.0,
                              'mae_sum': 0.0, 'mae_list': []} for o in offsets}

    for evt in events:
        direction = evt['direction']; level = evt['swing_level']
        start, end = evt['window']

        for offset in offsets:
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

            oidx = int(round(offset))
            sweep[oidx]['qualifying'] += 1
            mae = 0.0; resolved = False; won = False
            for j in range(entry_idx, end + 1):
                row = m1.iloc[j]
                if direction == 'long':
                    cur_mae = (entry - row['Low']) / pm
                    if cur_mae > mae: mae = cur_mae
                    if row['Low'] <= sl:
                        sweep[oidx]['trades'] += 1; sweep[oidx]['pips'] -= SL_PIPS
                        sweep[oidx]['mae_sum'] += mae; sweep[oidx]['mae_list'].append(mae)
                        resolved = True; break
                    if row['High'] >= tp:
                        sweep[oidx]['wins'] += 1; sweep[oidx]['trades'] += 1
                        sweep[oidx]['pips'] += TP_PIPS; sweep[oidx]['mae_sum'] += mae
                        sweep[oidx]['mae_list'].append(mae); resolved = True; break
                else:
                    cur_mae = (row['High'] - entry) / pm
                    if cur_mae > mae: mae = cur_mae
                    if row['High'] >= sl:
                        sweep[oidx]['trades'] += 1; sweep[oidx]['pips'] -= SL_PIPS
                        sweep[oidx]['mae_sum'] += mae; sweep[oidx]['mae_list'].append(mae)
                        resolved = True; break
                    if row['Low'] <= tp:
                        sweep[oidx]['wins'] += 1; sweep[oidx]['trades'] += 1
                        sweep[oidx]['pips'] += TP_PIPS; sweep[oidx]['mae_sum'] += mae
                        sweep[oidx]['mae_list'].append(mae); resolved = True; break

            if not resolved:
                # Timeout: count as loss, record MAE at window end
                last_bar = m1.iloc[end]
                if direction == 'long':
                    final_mae = (entry - last_bar['Low']) / pm
                else:
                    final_mae = (last_bar['High'] - entry) / pm
                # Only count as loss if we can measure the final position
                sweep[oidx]['trades'] += 1
                sweep[oidx]['pips'] -= SL_PIPS  # count as loss
                sweep[oidx]['mae_sum'] += mae  # worst MAE during window
                sweep[oidx]['mae_list'].append(mae)
    return sweep


def analyze_retest_depth(m1, events, pair):
    pm = PIP_MULT; bp = BREAKOUT_CONF_PIPS[pair] * pm
    retests = []
    for evt in events:
        direction = evt['direction']; level = evt['swing_level']
        start, end = evt['window']
        peak_price = m1.iloc[start]['High'] if direction == 'long' else m1.iloc[start]['Low']
        for j in range(start, min(start + 15, end + 1)):
            row = m1.iloc[j]
            if direction == 'long' and row['High'] > peak_price:
                peak_price = row['High']
            elif direction == 'short' and row['Low'] < peak_price:
                peak_price = row['Low']
        breakout_dist = abs(peak_price - level) / pm if peak_price != level else 0
        if breakout_dist == 0: continue

        min_retest_dist = breakout_dist
        for j in range(start, min(start + 30, end + 1)):
            row = m1.iloc[j]
            if direction == 'long': dist = (row['Low'] - level) / pm
            else: dist = (level - row['High']) / pm
            if dist < min_retest_dist: min_retest_dist = dist

        retest_depth = breakout_dist - min_retest_dist if min_retest_dist < breakout_dist else 0
        if retest_depth < 0.5: continue

        entry = level + bp if direction == 'long' else level - bp
        sl = entry - SL_PIPS * pm if direction == 'long' else entry + SL_PIPS * pm
        tp = entry + TP_PIPS * pm if direction == 'long' else entry - TP_PIPS * pm
        win = False; resolved = False
        for j in range(start, end + 1):
            row = m1.iloc[j]
            if direction == 'long':
                if row['Low'] <= sl: resolved = True; break
                if row['High'] >= tp: win = True; resolved = True; break
            else:
                if row['High'] >= sl: resolved = True; break
                if row['Low'] <= tp: win = True; resolved = True; break
        retests.append({'retest_depth': round(retest_depth, 1), 'won': win})

    buckets = {'<1p': 0, '1-2p': 0, '2-4p': 0, '4-7p': 0, '7-10p': 0, '>10p': 0}
    bucket_wins = {b: 0 for b in buckets}
    for r in retests:
        d = r['retest_depth']
        if d < 1: b = '<1p'
        elif d < 2: b = '1-2p'
        elif d < 4: b = '2-4p'
        elif d < 7: b = '4-7p'
        elif d < 10: b = '7-10p'
        else: b = '>10p'
        buckets[b] += 1
        if r['won']: bucket_wins[b] += 1
    return buckets, bucket_wins


def build_momentum_profile(m1, events):
    profiles = {'long': [], 'short': []}
    for evt in events:
        direction = evt['direction']; idx = evt['breakout_idx']
        start = max(0, idx - PRE_EVENT_BARS)
        end = min(len(m1) - 1, idx + EVENT_WINDOW_BARS)
        prices = []
        for j in range(start, end + 1):
            if direction == 'long': prices.append(m1.iloc[j]['High'])
            else: prices.append(m1.iloc[j]['Low'])
        profiles[direction].append(prices)

    result = {}
    for direction in ['long', 'short']:
        if not profiles[direction]: continue
        max_len = max(len(p) for p in profiles[direction])
        aligned = np.full((len(profiles[direction]), max_len), np.nan)
        for k, p in enumerate(profiles[direction]):
            aligned[k, :len(p)] = p
        avg = np.nanmean(aligned, axis=0)
        std = np.nanstd(aligned, axis=0)
        result[direction] = {
            'avg_prices': avg.tolist(), 'std_prices': std.tolist(),
            'n_events': len(profiles[direction]),
            'bars_before': PRE_EVENT_BARS, 'bars_after': EVENT_WINDOW_BARS,
        }
    return result


def generate_charts(sweep, retest_buckets, retest_wins, mae_profile, momentum, pair):
    offsets = sorted(sweep.keys())
    wr = [(sweep[o]['wins'] / sweep[o]['trades'] * 100) if sweep[o]['trades'] > 0 else 0 for o in offsets]
    qual = [sweep[o]['qualifying'] for o in offsets]
    trades = [sweep[o]['trades'] for o in offsets]
    pips = [sweep[o]['pips'] for o in offsets]

    fig, axes = plt.subplots(2, 2, figsize=(14, 10))
    fig.suptitle(f'{pair} - Entry Level Analysis', fontsize=14, fontweight='bold')

    # WR vs Offset
    ax = axes[0, 0]
    ax.plot(offsets, wr, 'o-', color='#2c3e50', linewidth=2, markersize=6)
    ax.axhline(50, color='gray', ls='--', alpha=0.5)
    ax.set_xlabel('Entry Offset (pips past swing level)')
    ax.set_ylabel('Win Rate (%)')
    ax.set_title('WR vs Entry Offset')
    ax.grid(True, alpha=0.3)
    # overlay qualifying event count
    ax2 = ax.twinx()
    ax2.bar(offsets, qual, alpha=0.15, color='steelblue')
    ax2.set_ylabel('Qualifying Events')

    # Qualifying vs Traded
    ax = axes[0, 1]
    ax.bar([o-0.15 for o in offsets], qual, width=0.3, label='Qualifying', alpha=0.7)
    ax.bar([o+0.15 for o in offsets], trades, width=0.3, label='Traded', alpha=0.7)
    ax.set_xlabel('Entry Offset (pips)')
    ax.set_ylabel('Count')
    ax.set_title('Events: Qualifying vs Traded')
    ax.legend()
    ax.grid(True, alpha=0.3)

    # MAE Profile
    ax = axes[1, 0]
    mae_offsets = sorted(mae_profile.keys())
    if mae_offsets:
        avg_mae = [mae_profile[o]['avg_mae'] for o in mae_offsets]
        med_mae = [mae_profile[o]['median_mae'] for o in mae_offsets]
        ax.plot(mae_offsets, avg_mae, 'o-', label='Mean MAE', color='#e74c3c')
        ax.plot(mae_offsets, med_mae, 's--', label='Median MAE', color='#c0392b')
        ax.axhline(SL_PIPS, color='red', ls='--', alpha=0.5, label='SL=20p')
    ax.set_xlabel('Entry Offset (pips)')
    ax.set_ylabel('MAE (pips)')
    ax.set_title('MAE vs Entry Offset')
    ax.legend()
    ax.grid(True, alpha=0.3)

    # Retest Depth WR
    ax = axes[1, 1]
    buckets = sorted(retest_buckets.keys())
    counts = [retest_buckets[b] for b in buckets]
    wr_vals = [(retest_wins[b] / retest_buckets[b] * 100) if retest_buckets[b] > 0 else 0 for b in buckets]
    colors = ['#2ecc71' if v >= 40 else '#e74c3c' for v in wr_vals]
    ax.bar(buckets, wr_vals, color=colors, alpha=0.8)
    ax.axhline(50, color='gray', ls='--', alpha=0.5)
    for i, (b, w) in enumerate(zip(buckets, wr_vals)):
        cnt = counts[i]
        if cnt > 0: ax.text(i, w + 1, f'n={cnt}', ha='center', fontsize=8)
    ax.set_xlabel('Retest Depth')
    ax.set_ylabel('Win Rate (%)')
    ax.set_title('WR by Retest Depth')
    ax.grid(True, alpha=0.3)

    plt.tight_layout()
    path = os.path.join(CHARTS_DIR, f'{pair.replace("/", "_")}_analysis.png')
    plt.savefig(path, dpi=150); plt.close()
    print(f'  Chart saved: {path}')


def run_pair(fx, pair):
    print(f'  Fetching data...', flush=True)
    m1 = fetch(fx, pair, 'm1', TRADING_DAYS + 5)
    if m1 is None or len(m1) < 1000:
        print(f'  SKIP {pair}: insufficient data ({len(m1) if m1 is not None else 0})')
        return None

    m15 = resample_tf(m1, 15)
    sw = swing_points(m15, noise_pips=2.0, pip_mult=PIP_MULT)

    print(f'  Extracting events...', flush=True)
    events = extract_events(m1, sw, pair)
    print(f'    Found {len(events)} events', flush=True)

    if len(events) < 5:
        print(f'  SKIP {pair}: too few events ({len(events)})')
        return None

    print(f'  Running offset sweep...', flush=True)
    sweeps = run_offset_sweep(m1, events, pair)

    print(f'  Analyzing retest depth...', flush=True)
    ret_b, ret_w = analyze_retest_depth(m1, events, pair)

    print(f'  Building MAE profile...', flush=True)
    mae_p = {}
    for o, d in sweeps.items():
        if d['trades'] > 0:
            arr = np.array(d['mae_list'])
            mae_p[o] = {
                'trades': d['trades'], 'wins': d['wins'],
                'avg_mae': float(np.mean(arr)), 'median_mae': float(np.median(arr)),
            }

    print(f'  Building momentum profile...', flush=True)
    momentum = build_momentum_profile(m1, events)

    print(f'  Generating charts...', flush=True)
    generate_charts(sweeps, ret_b, ret_w, mae_p, momentum, pair)

    result = {
        'pair': pair, 'events': len(events),
        'offset_sweep': {str(k): {
            'qualifying': v['qualifying'], 'trades': v['trades'],
            'wins': v['wins'], 'wr': round(v['wins']/v['trades']*100, 1) if v['trades']>0 else 0,
            'pips': v['pips'], 'avg_mae': round(v['mae_sum']/v['trades'], 1) if v['trades']>0 else 0,
        } for k, v in sweeps.items()},
        'retest': {b: {'events': ret_b[b], 'wins': ret_w[b],
                       'wr': round(ret_w[b]/ret_b[b]*100, 1) if ret_b[b]>0 else 0}
                   for b in ret_b},
        'mae_profile': {str(k): v for k, v in mae_p.items()},
        'momentum': {d: {'n_events': momentum[d]['n_events']} for d in momentum},
    }
    return result


def main():
    env_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '.env')
    if os.path.exists(env_path):
        with open(env_path) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#'):
                    k, _, v = line.partition('=')
                    os.environ[k.strip()] = v.strip()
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

    fx.logout()
    print('\nDisconnected.')

    report_path = os.path.join(OUTPUT_DIR, 'entry_analysis_report.json')
    with open(report_path, 'w') as f:
        json.dump(all_results, f, indent=2, default=str)
    print(f'Report saved: {report_path}')

    # Print summary
    print('\n' + '=' * 65)
    print(f'{"PAIR":<12} {"EVENTS":>7} {"BEST_OFFSET":>12} {"WR%":>6} {"Q_EVENTS":>9} {"T_OFFSET":>9} {"T_WR":>6}')
    print('-' * 65)
    for pair in PAIRS:
        if pair not in all_results: continue
        r = all_results[pair]
        best_offset = max(
            (int(k) for k, v in r['offset_sweep'].items() if v['trades'] >= 30),
            key=lambda o: r['offset_sweep'][str(o)]['wr'], default=None
        )
        total = r['offset_sweep'].get('0', {})
        t_wr = total.get('wr', 0)
        best_wr = r['offset_sweep'].get(str(best_offset), {}).get('wr', 0) if best_offset else 0
        best_q = r['offset_sweep'].get(str(best_offset), {}).get('qualifying', 0) if best_offset else 0
        print(f'{pair:<12} {r["events"]:>7} {str(best_offset or "-"):>12} {best_wr:>5.1f}% {best_q:>9} {"0":>9} {t_wr:>5.1f}%')
    print('=' * 65)


if __name__ == '__main__':
    main()
