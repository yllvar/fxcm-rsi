#!/usr/bin/env python3
"""Validate offset recommendations with 3 independent methods:
1. Split-sample: first 30d vs last 30d
2. H1-based simulation (different granularity)
3. Bootstrap resampling
"""
import os, sys, json
from datetime import datetime, timedelta
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from forexconnect import ForexConnect

PAIRS = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY']
TOTAL_DAYS = 60
SL_PIPS = 20; TP_PIPS = 20
EVENT_WINDOW_BARS = 60
BREAKOUT_CONF_PIPS = {'EUR/JPY': 1.5, 'GBP/JPY': 1.5, 'AUD/JPY': 5.0}
PIP_MULT = 0.01
SPREAD_PIPS = 2.5  # not used in fill logic, just for reference

# Offsets to validate: proposed vs current
OFFSETS = [-3.0, -2.0, -1.0, 0.0, 1.0, 2.0, 3.0, 5.0]
CURRENT = 1.25

OUTPUT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                          'results', 'entry_analysis')
os.makedirs(OUTPUT_DIR, exist_ok=True)


def swing_points(df, noise_pips=2.0, pip_mult=0.01):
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
        hist = fx.get_history(instrument=instrument, timeframe=tf, date_from=date_from, date_to=date_to)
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


def fetch_range(fx, instrument, tf, date_from, date_to):
    """Fetch data for a specific date range."""
    return fetch_single(fx, instrument, tf, date_from, date_to)


def resample_tf(m1, minutes):
    return m1.resample(f'{minutes}min', closed='left', label='left').agg(
        {'Open':'first','High':'max','Low':'min','Close':'last'}).dropna()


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


# ==== H1-BASED EVENT EXTRACTION (alternative method) ====
def extract_events_h1(df_h1, pair):
    """Extract BO events directly from H1 data (no M1/M15)."""
    bp = BREAKOUT_CONF_PIPS[pair] * PIP_MULT
    sw = swing_points(df_h1, noise_pips=2.0)
    events = []
    for i in range(2, len(df_h1)):
        t = df_h1.index[i]
        prev_swing = sw.iloc[:i]
        sh = prev_swing[prev_swing['IsSwingHigh']]['rec_high']
        sl = prev_swing[prev_swing['IsSwingLow']]['rec_low']
        last_sh = sh.iloc[-1] if len(sh) > 0 else None
        last_sl = sl.iloc[-1] if len(sl) > 0 else None
        row = df_h1.iloc[i]
        direction = None; level = None
        if last_sh is not None and pd.notna(last_sh) and row['High'] > last_sh + bp:
            direction = 'long'; level = last_sh
        elif last_sl is not None and pd.notna(last_sl) and row['Low'] < last_sl - bp:
            direction = 'short'; level = last_sl
        if direction is not None:
            we = min(i + 20, len(df_h1) - 1)  # 20 H1 bars = ~20 hours window
            events.append({'direction': direction, 'swing_level': float(level),
                           'breakout_idx': i, 'window': (i, we), '_pair': pair})
    return events


def simulate_events(m1, events, pair, offset_pips):
    """Simulate LIMIT at given offset. Same as test_entry_offsets.py."""
    pm = PIP_MULT
    offset = offset_pips * pm

    results = []
    for evt in events:
        direction = evt['direction']; level = evt['swing_level']
        start, end = evt['window']

        if direction == 'long':
            limit_price = level + offset
            fill_level = limit_price
            sl = limit_price - SL_PIPS * pm
            tp = limit_price + TP_PIPS * pm
        else:
            limit_price = level - offset
            fill_level = limit_price
            sl = limit_price + SL_PIPS * pm
            tp = limit_price - TP_PIPS * pm

        fill_idx = None
        for j in range(start, end + 1):
            row = m1.iloc[j]
            if direction == 'long' and row['Low'] <= fill_level:
                fill_idx = j; break
            if direction == 'short' and row['High'] >= fill_level:
                fill_idx = j; break
        if fill_idx is None: continue

        mae = 0.0; resolved = False
        for j in range(fill_idx, end + 1):
            row = m1.iloc[j]
            if direction == 'long':
                cur_mae = (limit_price - row['Low']) / pm
                if cur_mae > mae: mae = cur_mae
                if row['Low'] <= sl:
                    results.append({'won': False, 'pnl': -SL_PIPS, 'mae': mae, 'timeout': False})
                    resolved = True; break
                if row['High'] >= tp:
                    results.append({'won': True, 'pnl': TP_PIPS, 'mae': mae, 'timeout': False})
                    resolved = True; break
            else:
                cur_mae = (row['High'] - limit_price) / pm
                if cur_mae > mae: mae = cur_mae
                if row['High'] >= sl:
                    results.append({'won': False, 'pnl': -SL_PIPS, 'mae': mae, 'timeout': False})
                    resolved = True; break
                if row['Low'] <= tp:
                    results.append({'won': True, 'pnl': TP_PIPS, 'mae': mae, 'timeout': False})
                    resolved = True; break

        if not resolved:
            last = m1.iloc[end]
            pnl = ((last['Close'] - limit_price) if direction == 'long'
                   else (limit_price - last['Close'])) / pm
            pnl = max(min(pnl, TP_PIPS), -SL_PIPS)
            results.append({'won': pnl > 0, 'pnl': pnl, 'mae': mae, 'timeout': True})

    if not results:
        return {'filled': 0, 'fill_rate': 0, 'trades': 0, 'ev_pips': 0, 'wr': 0}

    pnls = np.array([r['pnl'] for r in results])
    wins = [r for r in results if r['won']]
    return {
        'filled': len(results),
        'fill_rate': round(len(results)/len(events)*100, 1),
        'wins': len(wins), 'losses': len([r for r in results if not r['won'] and not r['timeout']]),
        'timeouts': len([r for r in results if r['timeout']]),
        'wr': round(len(wins)/len(results)*100, 1),
        'total_pips': round(float(np.sum(pnls)), 1),
        'ev_pips': round(float(np.mean(pnls)), 2),
        'avg_mae': round(float(np.mean([r['mae'] for r in results])), 1),
    }


# ========================
# VALIDATION 1: SPLIT-SAMPLE
# ========================
def validate_split(fx, pair):
    """Run first 30d and last 30d separately."""
    print(f'\n  --- SPLIT-SAMPLE: {pair} ---')

    now = datetime.now()
    mid = now - timedelta(days=30)

    # Fetch full 60d data
    full = fetch_range(fx, pair, 'm1', now - timedelta(days=TOTAL_DAYS), now)
    if full is None or len(full) < 1000: return None

    m15_full = resample_tf(full, 15)
    sw_full = swing_points(m15_full, noise_pips=2.0)

    # Split by date
    first_mask = full.index < mid
    last_mask = full.index >= mid

    splits = {
        'first_30d': (full[first_mask], m15_full[m15_full.index < mid]),
        'last_30d': (full[last_mask], m15_full[m15_full.index >= mid]),
    }

    results = {}
    for name, (m1_part, m15_part) in splits.items():
        if len(m1_part) < 500: continue
        events = extract_events(m1_part, m15_part, pair)
        if len(events) < 5: continue
        print(f'    {name}: {len(m1_part)} bars, {len(events)} events')
        offsets_results = {}
        for off in OFFSETS + [CURRENT]:
            label = f'{off}p' if isinstance(off, float) else f'cur({off})'
            sim = simulate_events(m1_part, events, pair, off)
            offsets_results[off] = sim
            print(f'      offset={label}: filled={sim["filled"]} ({sim["fill_rate"]}%) WR={sim["wr"]}% EV={sim["ev_pips"]:+.1f}p')
        results[name] = {'events': len(events), 'bars': len(m1_part), 'offsets': offsets_results}

    return results


# ========================
# VALIDATION 2: H1-BASED
# ========================
def validate_h1(fx, pair):
    """Use H1 data with H1 swings (completely different methodology)."""
    print(f'\n  --- H1-BASED: {pair} ---')

    df_h1 = fetch_range(fx, pair, 'H1', datetime.now() - timedelta(days=TOTAL_DAYS), datetime.now())
    if df_h1 is None or len(df_h1) < 100: return None

    events = extract_events_h1(df_h1, pair)
    print(f'    {len(df_h1)} H1 bars, {len(events)} events')
    if len(events) < 5: return None

    results = {}
    for off in OFFSETS + [CURRENT]:
        label = f'{off}p' if isinstance(off, float) else f'cur({off})'
        sim = simulate_events(df_h1, events, pair, off)
        results[off] = sim
        print(f'      offset={label}: filled={sim["filled"]} ({sim["fill_rate"]}%) WR={sim["wr"]}% EV={sim["ev_pips"]:+.1f}p')

    return {'bars': len(df_h1), 'events': len(events), 'offsets': results}


# ========================
# VALIDATION 3: BOOTSTRAP
# ========================
def validate_bootstrap(fx, pair, n_iter=5):
    """
    Bootstrap: take random 70% subsamples of the event set,
    run simulation on each, check if optimal offset is consistent.
    """
    print(f'\n  --- BOOTSTRAP: {pair} ---')

    m1 = fetch_range(fx, pair, 'm1', datetime.now() - timedelta(days=TOTAL_DAYS), datetime.now())
    if m1 is None or len(m1) < 1000: return None

    m15 = resample_tf(m1, 15)
    sw = swing_points(m15, noise_pips=2.0)
    all_events = extract_events(m1, sw, pair)
    if len(all_events) < 20: return None
    print(f'    {len(all_events)} total events, {n_iter} bootstrap iterations')

    best_offsets = []
    for it in range(n_iter):
        np.random.seed(it * 42)
        n_sample = int(len(all_events) * 0.7)
        indices = np.random.choice(len(all_events), n_sample, replace=False)
        sample = [all_events[i] for i in indices]

        best_ev = -999; best_off = None
        for off in OFFSETS:
            sim = simulate_events(m1, sample, pair, off)
            if sim['filled'] >= 5 and sim['ev_pips'] > best_ev:
                best_ev = sim['ev_pips']
                best_off = off
        # Also check current
        sim = simulate_events(m1, sample, pair, CURRENT)
        if sim['filled'] >= 5 and sim['ev_pips'] > best_ev:
            best_ev = sim['ev_pips']
            best_off = CURRENT
        best_offsets.append((best_off, best_ev))
        print(f'      iter {it}: best offset={best_off}p, EV={best_ev:+.1f}p')

    # Summary
    best_counts = {}
    for off, ev in best_offsets:
        label = f'{off}p' if isinstance(off, float) else f'cur({off})'
        best_counts[label] = best_counts.get(label, 0) + 1
    print(f'    Best offset frequency: {best_counts}')

    return {'total_events': len(all_events), 'iterations': n_iter,
            'best_offsets': best_offsets, 'best_counts': best_counts}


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
        all_results[pair] = {}

        # Validation 1: Split-sample
        split = validate_split(fx, pair)
        if split: all_results[pair]['split_sample'] = split

        # Validation 2: H1-based
        h1 = validate_h1(fx, pair)
        if h1: all_results[pair]['h1_based'] = h1

        # Validation 3: Bootstrap
        boot = validate_bootstrap(fx, pair, n_iter=10)
        if boot: all_results[pair]['bootstrap'] = boot

    fx.logout()

    # Save
    report_path = os.path.join(OUTPUT_DIR, 'offset_validation_report.json')
    with open(report_path, 'w') as f:
        json.dump(all_results, f, indent=2, default=str)
    print(f'\nReport: {report_path}')

    # Summary
    print('\n' + '=' * 80)
    print('VALIDATION SUMMARY')
    print('=' * 80)

    for pair in PAIRS:
        if pair not in all_results:
            print(f'\n{pair}: NO DATA'); continue
        r = all_results[pair]

        print(f'\n{"="*50}')
        print(f'  {pair}')
        print(f'  {"="*50}')

        # Split-sample comparison
        if 'split_sample' in r:
            print(f'\n  SPLIT-SAMPLE (proposed vs current EV):')
            for period in ['first_30d', 'last_30d']:
                if period not in r['split_sample']: continue
                s = r['split_sample'][period]
                cur_ev = s['offsets'].get(CURRENT, {}).get('ev_pips', 0)
                rec_off = -1.0 if pair != 'AUD/JPY' else 3.0
                rec_ev = s['offsets'].get(rec_off, {}).get('ev_pips', 0)
                print(f'    {period}: current={cur_ev:+.1f}p recommended({rec_off:+.0f}p)={rec_ev:+.1f}p')

        # H1-based
        if 'h1_based' in r:
            h = r['h1_based']['offsets']
            print(f'\n  H1-BASED:')
            cur_ev = h.get(CURRENT, {}).get('ev_pips', 0)
            rec_off = -1.0 if pair != 'AUD/JPY' else 3.0
            rec_ev = h.get(rec_off, {}).get('ev_pips', 0)
            print(f'    current={cur_ev:+.1f}p recommended({rec_off:+.0f}p)={rec_ev:+.1f}p  (n_events={r["h1_based"]["events"]})')

        # Bootstrap
        if 'bootstrap' in r:
            bc = r['bootstrap'].get('best_counts', {})
            print(f'\n  BOOTSTRAP (best offset frequency over {r["bootstrap"]["iterations"]} iterations):')
            for k, v in sorted(bc.items(), key=lambda x: -x[1]):
                print(f'    {k}: {v}/{r["bootstrap"]["iterations"]}')


if __name__ == '__main__':
    main()
