#!/usr/bin/env python3
"""Test different LIMIT entry offsets: ±1p, ±2p, ±3p, ±5p.
Reuses event extraction from reanalyze_with_limit.py but varies entry offset.
SL fixed at 20p from entry for all offsets."""
import os, sys, json
from datetime import datetime, timedelta
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from forexconnect import ForexConnect

PAIRS = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY']
TRADING_DAYS = 60
SL_PIPS = 20; TP_PIPS = 20
EVENT_WINDOW_BARS = 60
BREAKOUT_CONF_PIPS = {'EUR/JPY': 1.5, 'GBP/JPY': 1.5, 'AUD/JPY': 5.0}
PIP_MULT = 0.01
SPREAD_PIPS = 2.5

# Offsets to test: distance from swing level in pips
# Current base: 1.25p above swing_high (LONG) or below swing_low (SHORT)
OFFSETS = [-5.0, -3.0, -2.0, -1.0, 0.0, 1.0, 2.0, 3.0, 5.0]
CURRENT_OFFSET = 1.25  # current behavior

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


def fetch(fx, instrument, tf, days):
    now = datetime.now()
    df = fetch_single(fx, instrument, tf, now - timedelta(days=days), now)
    if df is not None and len(df) > 100:
        print(f'    Full fetch OK: {len(df)} bars', end=' ')
        return df
    print(f'    Full fetch failed, chunking...', end=' ')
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
    print(f'{len(combined)} bars')
    return combined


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


def simulate_offset(m1, events, pair, offset_pips):
    """
    Simulate LIMIT entry with given offset from swing level.
    offset_pips: 
      LONG:  limit_price = swing_high + offset  (negative = below swing)
      SHORT: limit_price = swing_low - offset   (negative = above swing)
    SRD: 2.5p, offset applied after spread adjustment.
    """
    pm = PIP_MULT
    sprd = SPREAD_PIPS * pm
    offset = offset_pips * pm

    results = []
    for evt in events:
        direction = evt['direction']; level = evt['swing_level']
        start, end = evt['window']

        if direction == 'long':
            # LIMIT BUY at swing_high + offset
            # Fills when Bid <= limit_price (price drops to or below limit)
            limit_price = level + offset
            fill_bid_level = limit_price  # fills when Low <= this
            sl = limit_price - SL_PIPS * pm
            tp = limit_price + TP_PIPS * pm
        else:
            # LIMIT SELL at swing_low - offset
            # Fills when Ask >= limit_price (price rises to or above limit)
            limit_price = level - offset
            # For SHORT, fill when High >= limit_price
            fill_bid_level = limit_price
            sl = limit_price + SL_PIPS * pm
            tp = limit_price - TP_PIPS * pm

        # Scan for fill
        fill_idx = None
        for j in range(start, end + 1):
            row = m1.iloc[j]
            if direction == 'long' and row['Low'] <= fill_bid_level:
                fill_idx = j; break
            if direction == 'short' and row['High'] >= fill_bid_level:
                fill_idx = j; break

        if fill_idx is None:
            continue

        # Simulate trade from fill
        mae = 0.0; resolved = False; won = False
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

        if not resolved:  # timeout
            last = m1.iloc[end]
            pnl = ((last['Close'] - limit_price) if direction == 'long'
                   else (limit_price - last['Close'])) / pm
            pnl = max(min(pnl, TP_PIPS), -SL_PIPS)
            results.append({'won': pnl > 0, 'pnl': pnl, 'mae': mae, 'timeout': True})

    if not results:
        return {'filled': 0, 'fill_rate': 0, 'trades': 0}

    pnls = np.array([r['pnl'] for r in results])
    wins = [r for r in results if r['won']]
    losses = [r for r in results if not r['won'] and not r['timeout']]
    timeouts = [r for r in results if r['timeout']]
    maes = np.array([r['mae'] for r in results])

    return {
        'filled': len(results),
        'fill_rate': round(len(results) / len(events) * 100, 1) if events else 0,
        'wins': len(wins),
        'losses': len(losses),
        'timeouts': len(timeouts),
        'wr': round(len(wins) / len(results) * 100, 1) if results else 0,
        'total_pips': round(float(np.sum(pnls)), 1),
        'ev_pips': round(float(np.mean(pnls)), 2),
        'avg_mae': round(float(np.mean(maes)), 1),
        'avg_timeout_pips': round(float(np.mean([t['pnl'] for t in timeouts])), 1) if timeouts else 0,
    }


def run_pair(fx, pair):
    print(f'\n  {"="*50}')
    print(f'  {pair}')
    print(f'  {"="*50}')

    m1 = fetch(fx, pair, 'm1', TRADING_DAYS)
    if m1 is None or len(m1) < 1000:
        print(f'  SKIP: insufficient data'); return None

    m15 = resample_tf(m1, 15)
    sw = swing_points(m15, noise_pips=2.0)
    events = extract_events(m1, sw, pair)
    print(f'  Events: {len(events)}')
    if len(events) < 10: return None

    results = {}
    for offset in OFFSETS:
        sim = simulate_offset(m1, events, pair, offset)
        results[offset] = sim
        print(f'  offset={offset:+.1f}p: filled={sim["filled"]} ({sim["fill_rate"]}%) '
              f'WR={sim["wr"]}% EV={sim["ev_pips"]:+.1f}p MAE={sim["avg_mae"]:.1f}p'
              f' to={sim["timeouts"]}')

    # Also run current reference (1.25p)
    cur = simulate_offset(m1, events, pair, CURRENT_OFFSET)
    results['current'] = cur
    print(f'  offset=current({CURRENT_OFFSET:+.1f}p): filled={cur["filled"]} ({cur["fill_rate"]}%) '
          f'WR={cur["wr"]}% EV={cur["ev_pips"]:+.1f}p MAE={cur["avg_mae"]:.1f}p'
          f' to={cur["timeouts"]}')

    return {'data_bars': len(m1), 'events': len(events), 'results': results}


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
        res = run_pair(fx, pair)
        if res: all_results[pair] = res

    fx.logout()

    # Save
    report_path = os.path.join(OUTPUT_DIR, 'offset_analysis_report.json')
    with open(report_path, 'w') as f:
        json.dump(all_results, f, indent=2, default=str)
    print(f'\nReport saved: {report_path}')

    # Summary table
    print('\n' + '=' * 80)
    print('OFFSET ANALYSIS SUMMARY (60d M1 data, 2.5p spread, SL=20p)')
    print('=' * 80)
    header = f"{'Pair':<12} {'Offset':<10} {'Filled':<8} {'Fill%':<8} {'WR%':<8} {'EV(p)':<10} {'MAE(p)':<8} {'TO':<6}"
    print(header)
    print('-' * 80)
    for pair in PAIRS:
        if pair not in all_results: continue
        r = all_results[pair]
        for offset in list(OFFSETS) + ['current']:
            s = r['results'][offset]
            off_str = f'{offset}p' if isinstance(offset, float) else f'cur({offset})'
            print(f"{pair:<12} {off_str:<10} {s['filled']:<8} {s['fill_rate']:<8} {s['wr']:<8} {s['ev_pips']:<10.1f} {s['avg_mae']:<8.1f} {s['timeouts']:<6}")


if __name__ == '__main__':
    main()
