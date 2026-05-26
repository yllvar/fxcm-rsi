#!/usr/bin/env python3
"""investigate_retest_window.py -- Retest depth matrix for windows 1-10 bars."""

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
EVENT_WINDOW_BARS = 60
PRE_EVENT_BARS = 15
BREAKOUT_CONF_PIPS = {'EUR/JPY': 1.5, 'GBP/JPY': 1.5, 'AUD/JPY': 5.0}
PIP_MULT = 0.01
RETEST_WINDOWS = list(range(1, 11))
DEPTH_BINS = list(range(0, 22, 2)) + [999]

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

def fetch(fx, instrument, tf, days):
    now = datetime.now()
    hist = fx.get_history(instrument=instrument, timeframe=tf,
                          date_from=now-timedelta(days=days), date_to=now)
    if hist is None or len(hist)==0: return None
    df = pd.DataFrame(hist)
    df['datetime'] = pd.to_datetime(df['Date']); df.set_index('datetime', inplace=True); df=df.sort_index()
    for std in ['Open','High','Low','Close']:
        bc = 'Bid'+std
        if bc in df.columns: df[std]=df[bc]
    return df

def resample_tf(m1, minutes):
    return m1.resample(f'{minutes}min',closed='left',label='left').agg({'Open':'first','High':'max','Low':'min','Close':'last'}).dropna()

def extract_events(m1, m15_swing, pair):
    bp = BREAKOUT_CONF_PIPS[pair]*PIP_MULT; events=[]; i=0
    while i < len(m1):
        t = m1.index[i]
        mi = np.searchsorted(m15_swing.index,t,side='right')-1
        if mi<0 or mi>=len(m15_swing): i+=1; continue
        r = m15_swing.iloc[mi]; ch=r.get('rec_high'); cl=r.get('rec_low')
        if pd.isna(ch) and pd.isna(cl): i+=1; continue
        row=m1.iloc[i]; direction=None; level=None
        if ch is not None and row['High']>ch+bp: direction='long'; level=ch
        elif cl is not None and row['Low']<cl-bp: direction='short'; level=cl
        if direction is not None:
            we=min(i+EVENT_WINDOW_BARS,len(m1)-1)
            events.append({'direction':direction,'swing_level':float(level),'breakout_idx':i,'window':(i,we)})
            i=we+1
        else: i+=1
    return events

def simulate_trade(m1, entry_idx, end, direction, entry, sl, tp, pm):
    mae=0.0
    for j in range(entry_idx, end+1):
        row=m1.iloc[j]
        if direction=='long':
            cur=(entry-row['Low'])/pm
            if cur>mae: mae=cur
            if row['Low']<=sl: return True,False,sl,mae
            if row['High']>=tp: return True,True,tp,mae
        else:
            cur=(row['High']-entry)/pm
            if cur>mae: mae=cur
            if row['High']>=sl: return True,False,sl,mae
            if row['Low']<=tp: return True,True,tp,mae
    last=m1.iloc[end]
    return False,False,last['Close'],mae

def run_offset0(m1, events, pair):
    pm=PIP_MULT; bp=BREAKOUT_CONF_PIPS[pair]*pm
    trades=[]
    for evt in events:
        d=evt['direction']; l=evt['swing_level']; s,e=evt['window']
        if d=='long': entry=l+bp; sl=entry-SL_PIPS*pm; tp=entry+TP_PIPS*pm
        else: entry=l-bp; sl=entry+SL_PIPS*pm; tp=entry-TP_PIPS*pm
        entry_reached=False; ei=None
        for j in range(s,e+1):
            row=m1.iloc[j]
            if d=='long' and row['High']>=entry: entry_reached=True; ei=j; break
            if d=='short' and row['Low']<=entry: entry_reached=True; ei=j; break
        if not entry_reached: continue
        resolved,won,exit_p,mae=simulate_trade(m1,ei,e,d,entry,sl,tp,pm)
        pnl=(exit_p-entry)/pm if d=='long' else (entry-exit_p)/pm
        pnl=max(min(pnl,TP_PIPS),-SL_PIPS)
        trades.append({'won':won,'pnl':pnl,'resolved':resolved,'mae':mae})
    if not trades: return {}
    arr=np.array([t['pnl'] for t in trades])
    return {
        'n':len(trades),'wr':round(np.mean([t['won'] for t in trades])*100,1),
        'ev':round(float(np.mean(arr)),2),'total':round(float(np.sum(arr)),1),
    }

def measure_retest_depths(m1, events):
    """For each event, measure retest depth at each window 1-10."""
    pm = PIP_MULT
    for evt in events:
        d = evt['direction']; l = evt['swing_level']; s, e = evt['window']
        # Find peak (max excursion) within first 15 bars
        pk_idx = s; pk_price = m1.iloc[s]['High'] if d == 'long' else m1.iloc[s]['Low']
        look_end = min(s + 15, e)
        for j in range(s, look_end + 1):
            row = m1.iloc[j]
            if d == 'long' and row['High'] > pk_price:
                pk_price = row['High']; pk_idx = j
            elif d == 'short' and row['Low'] < pk_price:
                pk_price = row['Low']; pk_idx = j
        breakout_dist = abs(pk_price - l) / pm if pk_price != l else 0
        if breakout_dist == 0: breakout_dist = 0.1

        depths = {}
        for w in RETEST_WINDOWS:
            l_end = min(pk_idx + w, e)
            min_dist = breakout_dist
            for j in range(pk_idx, l_end + 1):
                row = m1.iloc[j]
                if d == 'long': dist = (row['Low'] - l) / pm
                else: dist = (l - row['High']) / pm
                if dist < min_dist: min_dist = dist
            depths[w] = round(breakout_dist - min_dist, 1)
        evt['breakout_dist'] = breakout_dist
        evt['retest_depths'] = depths
    return events

def build_window_depth_matrix(events):
    """Build matrix: rows=windows, cols=depth_buckets, cells=(n_events, WR, EV)."""
    matrix = {}
    for w in RETEST_WINDOWS:
        matrix[w] = {}
        for bi in range(len(DEPTH_BINS) - 1):
            lo = DEPTH_BINS[bi]; hi = DEPTH_BINS[bi + 1]
            label = f'{lo}-{hi}p' if hi < 999 else f'{lo}+p'
            matrix[w][label] = {'events': []}

    for evt in events:
        for w in RETEST_WINDOWS:
            d = evt['retest_depths'][w]
            for bi in range(len(DEPTH_BINS) - 1):
                lo = DEPTH_BINS[bi]; hi = DEPTH_BINS[bi + 1]
                label = f'{lo}-{hi}p' if hi < 999 else f'{lo}+p'
                if lo <= d < hi:
                    matrix[w][label]['events'].append(evt)
                    break
    return matrix

def fill_matrix_with_results(m1, matrix, pair):
    """Run offset 0 simulation for each (window, depth) cell."""
    result = {}
    for w in RETEST_WINDOWS:
        result[w] = {}
        for label in sorted(matrix[w].keys()):
            evts = matrix[w][label]['events']
            if len(evts) < 3:
                result[w][label] = {'n': len(evts), 'wr': 0, 'ev': 0, 'total': 0}
                continue
            stats = run_offset0(m1, evts, pair)
            result[w][label] = {
                'n': len(evts),
                'wr': stats.get('wr', 0),
                'ev': stats.get('ev', 0),
                'total': stats.get('total', 0),
            }
    return result

def generate_heatmap(result, pair):
    windows = sorted(result.keys())
    labels = sorted(result[windows[0]].keys())

    # Extract data for heatmap
    n_events = [[result[w][l]['n'] for l in labels] for w in windows]
    wr_vals = [[result[w][l]['wr'] for l in labels] for w in windows]
    ev_vals = [[result[w][l]['ev'] for l in labels] for w in windows]

    fig, axes = plt.subplots(1, 3, figsize=(18, 6))
    fig.suptitle(f'{pair} — Retest Window × Depth Matrix', fontsize=14, fontweight='bold')

    titles = ['# Events', 'Win Rate (%)', 'EV (pips)']
    data_maps = [n_events, wr_vals, ev_vals]
    cmaps = ['Blues', 'RdYlGn', 'RdYlGn']

    for ax, data, title, cmap in zip(axes, data_maps, titles, cmaps):
        im = ax.imshow(data, aspect='auto', cmap=cmap)
        ax.set_xticks(range(len(labels)))
        ax.set_xticklabels(labels, rotation=45, ha='right', fontsize=8)
        ax.set_yticks(range(len(windows)))
        ax.set_yticklabels([f'{w}b' for w in windows], fontsize=8)
        ax.set_xlabel('Retest Depth')
        ax.set_ylabel('Window (bars)')
        ax.set_title(title)
        plt.colorbar(im, ax=ax)
        for i in range(len(windows)):
            for j in range(len(labels)):
                v = data[i][j]
                if v != 0:
                    text = f'{v:.0f}' if title == '# Events' else f'{v:.1f}'
                    ax.text(j, i, text, ha='center', va='center', fontsize=7,
                            color='white' if abs(v) > np.percentile(np.abs(data), 60) else 'black')

    plt.tight_layout()
    path = os.path.join(CHARTS_DIR, f'{pair.replace("/", "_")}_retest_heatmap.png')
    plt.savefig(path, dpi=150); plt.close()
    print(f'  Heatmap: {path}')

    # Depth curve per window
    fig, ax = plt.subplots(figsize=(10, 6))
    colors = plt.cm.viridis(np.linspace(0, 1, len(windows)))
    for i, w in enumerate(windows):
        xs = []; ys = []; ns = []
        for label in labels:
            cell = result[w][label]
            if cell['n'] >= 3:
                if '+' in label:
                    lo = float(label.split('+')[0])
                else:
                    lo = float(label.split('-')[0])
                xs.append(lo + 1)
                ys.append(cell['wr'])
                ns.append(cell['n'])
        if xs:
            ax.plot(xs, ys, 'o-', color=colors[i], label=f'{w}b', linewidth=1.5, markersize=4)
    ax.axhline(50, color='gray', ls='--', alpha=0.5)
    ax.set_xlabel('Retest Depth (pips)')
    ax.set_ylabel('Win Rate (%)')
    ax.set_title(f'{pair} — WR vs Retest Depth by Window Size')
    ax.legend(bbox_to_anchor=(1.05, 1), loc='upper left', fontsize=8)
    ax.grid(True, alpha=0.3)
    plt.tight_layout()
    path2 = os.path.join(CHARTS_DIR, f'{pair.replace("/", "_")}_retest_depth_curves.png')
    plt.savefig(path2, dpi=150); plt.close()
    print(f'  Depth curves: {path2}')

def print_summary(result, pair):
    windows = sorted(result.keys())
    labels = sorted(result[windows[0]].keys())
    print(f'\n  === {pair} Retest Window × Depth Matrix ===')
    print(f'  {"Win":>4}', end='')
    for l in labels:
        print(f' {l:>8}', end='')
    print()
    for w in windows:
        print(f'  W{w:>2}:', end='')
        for l in labels:
            cell = result[w][l]
            if cell['n'] >= 3:
                print(f' {cell["wr"]:>5.1f}%', end='')
            else:
                print(f' {".":>6}', end='')
        print()
    print(f'\n  {"#Ev":>4}', end='')
    for l in labels:
        print(f' {l:>8}', end='')
    print()
    for w in windows:
        print(f'  W{w:>2}:', end='')
        for l in labels:
            cell = result[w][l]
            print(f' {cell["n"]:>6}', end='')
        print()
    print(f'\n  {"EV ":>4}', end='')
    for l in labels:
        print(f' {l:>8}', end='')
    print()
    for w in windows:
        print(f'  W{w:>2}:', end='')
        for l in labels:
            cell = result[w][l]
            if cell['n'] >= 3:
                print(f' {cell["ev"]:>+5.1f}', end='')
            else:
                print(f' {".":>6}', end='')
        print()

    # Best cell by EV
    best_w = None; best_l = None; best_ev = -999
    for w in windows:
        for l in labels:
            cell = result[w][l]
            if cell['n'] >= 5 and cell['ev'] > best_ev:
                best_ev = cell['ev']; best_w = w; best_l = l
    wr_at_best = result[best_w][best_l]['wr'] if best_w else 0
    n_at_best = result[best_w][best_l]['n'] if best_w else 0
    print(f'\n  Best cell: window={best_w}b depth={best_l} n={n_at_best} WR={wr_at_best:.1f}% EV={best_ev:+.1f}p')
    return {'best_window': best_w, 'best_depth': best_l, 'best_ev': best_ev}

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
    all_best_cells = {}
    for pair in PAIRS:
        print(f'\n{pair}:', flush=True)
        print(f'  Fetching data...', flush=True)
        m1 = fetch(fx, pair, 'm1', TRADING_DAYS + 5)
        if m1 is None or len(m1) < 1000:
            print(f'  SKIP {pair}'); continue
        m15 = resample_tf(m1, 15)
        sw = swing_points(m15, noise_pips=2.0)
        print(f'  Extracting events...', flush=True)
        events = extract_events(m1, sw, pair)
        print(f'    {len(events)} events', flush=True)
        if len(events) < 10: continue

        print(f'  Measuring retest depths...', flush=True)
        events = measure_retest_depths(m1, events)

        print(f'  Building matrix...', flush=True)
        matrix = build_window_depth_matrix(events)

        print(f'  Computing offset 0 results...', flush=True)
        result = fill_matrix_with_results(m1, matrix, pair)

        print(f'  Generating charts...', flush=True)
        generate_heatmap(result, pair)

        best_cell = print_summary(result, pair)

        all_results[pair] = result
        all_best_cells[pair] = best_cell

    fx.logout(); print('\nDisconnected.')

    report_path = os.path.join(OUTPUT_DIR, 'retest_window_investigation.json')
    with open(report_path, 'w') as f:
        json.dump(all_results, f, indent=2, default=str)
    print(f'Report: {report_path}')

    print('\n' + '=' * 60)
    print('BEST CELLS PER PAIR')
    print('=' * 60)
    for pair in PAIRS:
        if pair not in all_best_cells: continue
        c = all_best_cells[pair]
        n = all_results[pair][c['best_window']][c['best_depth']]['n'] if c['best_window'] and c['best_depth'] in all_results[pair][c['best_window']] else 0
        wr = all_results[pair][c['best_window']][c['best_depth']]['wr'] if c['best_window'] and c['best_depth'] in all_results[pair][c['best_window']] else 0
        print(f'{pair}: window={c["best_window"]}b depth={c["best_depth"]} n={n} WR={wr:.1f}% EV={c["best_ev"]:+.1f}p')

if __name__ == '__main__':
    main()
