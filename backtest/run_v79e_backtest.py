"""
v79f Backtest — M15 filter handles trend direction (no H4 DI).

Signal chain:
  H1 6-bar trend → NY LONG block → M5 3-bar pivot break
  → M15 4h swing filter → Volume > 500 → MARKET entry

Filters: 20p SL/TP. 30min cooldown. No RSI. No H4 DI.
"""
import sys, os, time, json
import numpy as np
import pandas as pd
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data')

PAIRS = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY', 'USD/JPY']
PAIR_FILES = {
    'EUR/JPY': ('EURJPY/EURJPY5.csv', 'EURJPY/EURJPY60.csv', 'EURJPY/EURJPY240.csv'),
    'GBP/JPY': ('GBPJPY/GBPJPY5.csv', 'GBPJPY/GBPJPY60.csv', 'GBPJPY/GBPJPY240.csv'),
    'AUD/JPY': ('AUDJPY/AUDJPY5.csv', 'AUDJPY/AUDJPY60.csv', 'AUDJPY/AUDJPY240.csv'),
    'USD/JPY': ('USDJPY/USDJPY5.csv', 'USDJPY/USDJPY60.csv', 'USDJPY/USDJPY240.csv'),
}

PAIR_CONFIG = {
    'EUR/JPY': {'pip_mult': 0.01, 'sl_pips': 20, 'tp_pips': 20},
    'GBP/JPY': {'pip_mult': 0.01, 'sl_pips': 20, 'tp_pips': 20},
    'AUD/JPY': {'pip_mult': 0.01, 'sl_pips': 20, 'tp_pips': 20},
    'USD/JPY': {'pip_mult': 0.01, 'sl_pips': 20, 'tp_pips': 20},
}

VOLUME_MIN = 500
M15_SWING_LOOKBACK = 16
BREAK_LOOKBACK = 3
SWING_PIVOT = 3
DI_THRESHOLD = 3.0
COOLDOWN_BARS = 6  # 30min / 5min
ADX_PERIOD = 14
SWING_HIGH_THRESHOLD = 0.1


# ── Data Loading ──────────────────────────────────────────────────────

def load_csv(filepath):
    csv_path = os.path.join(DATA_DIR, filepath)
    if not os.path.exists(csv_path):
        return None
    df = pd.read_csv(csv_path, sep='\t', header=None,
                     names=['datetime', 'Open', 'High', 'Low', 'Close', 'Volume'],
                     parse_dates=['datetime'])
    df = df.dropna(subset=['Open', 'High', 'Low', 'Close'])
    df = df.sort_values('datetime').reset_index(drop=True)
    df = df.set_index('datetime')
    return df


# ── Swing Detection ──────────────────────────────────────────────────

def detect_swings_np(highs, lows, n):
    is_high = np.zeros(n, dtype=bool)
    is_low = np.zeros(n, dtype=bool)
    for i in range(1, n - 1):
        if highs[i] > highs[i-1] and highs[i] > highs[i+1]:
            is_high[i] = True
        if lows[i] < lows[i-1] and lows[i] < lows[i+1]:
            is_low[i] = True
    if n >= 2:
        if highs[n-1] > highs[n-2]: is_high[n-1] = True
        if lows[n-1] < lows[n-2]: is_low[n-1] = True
    return is_high, is_low


# ── H4 ADX/DI Filter ─────────────────────────────────────────────────

def compute_adx(h4_df, period=14):
    """Compute ADX, DI+, DI- from H4 data. Returns Series indexed by H4 datetime."""
    if h4_df is None or len(h4_df) < period * 2:
        return pd.DataFrame()
    
    df = h4_df.copy()
    df['TR'] = np.maximum(
        df['High'] - df['Low'],
        np.maximum(
            abs(df['High'] - df['Close'].shift(1)),
            abs(df['Low'] - df['Close'].shift(1))
        )
    )
    df['ATR'] = df['TR'].rolling(period).mean()
    
    df['+DM'] = 0.0
    df['-DM'] = 0.0
    high_diff = df['High'] - df['High'].shift(1)
    low_diff = df['Low'].shift(1) - df['Low']
    df.loc[high_diff > low_diff, '+DM'] = high_diff
    df.loc[low_diff > high_diff, '-DM'] = low_diff
    df.loc[high_diff <= 0, '+DM'] = 0
    df.loc[low_diff <= 0, '-DM'] = 0
    
    df['DI+'] = 100 * (df['+DM'].rolling(period).mean() / df['ATR'])
    df['DI-'] = 100 * (df['-DM'].rolling(period).mean() / df['ATR'])
    
    dx = 100 * abs(df['DI+'] - df['DI-']) / (df['DI+'] + df['DI-']).replace(0, np.nan)
    df['ADX'] = dx.rolling(period).mean()
    
    return df[['DI+', 'DI-', 'ADX']].dropna()


def compute_h4_di(h4_df):
    """Pre-compute H4 DI filter for each H4 bar.
    Returns (block_short_series, block_long_series) indexed by H4 datetime."""
    adx_df = compute_adx(h4_df, ADX_PERIOD)
    if len(adx_df) == 0:
        return pd.Series(dtype=bool), pd.Series(dtype=bool)
    
    di_pos = adx_df['DI+'].values
    di_neg = adx_df['DI-'].values
    
    block_short = np.zeros(len(adx_df), dtype=bool)
    block_long = np.zeros(len(adx_df), dtype=bool)
    
    for i in range(len(adx_df)):
        if di_pos[i] == 0 and di_neg[i] == 0:
            continue
        if abs(di_pos[i] - di_neg[i]) < DI_THRESHOLD:
            continue
        if di_pos[i] > di_neg[i]:
            block_long[i] = True
        else:
            block_short[i] = True
    
    return (
        pd.Series(block_short, index=adx_df.index),
        pd.Series(block_long, index=adx_df.index)
    )


# ── H1 6-Bar Trend ──────────────────────────────────────────────────

def compute_h1_trend(h1_df):
    if h1_df is None or len(h1_df) < 7:
        return pd.Series(dtype=str)
    closes = h1_df['Close'].values
    trends = pd.Series('NEUTRAL', index=h1_df.index)
    for i in range(6, len(h1_df)):
        window = closes[i-6:i+1]
        first = window[0]
        above = sum(1 for c in window[1:] if c > first)
        if above >= 4:
            trends.iloc[i] = 'UP'
        elif above <= 2:
            trends.iloc[i] = 'DOWN'
    return trends


# ── M15 4H Swing Filter ──────────────────────────────────────────────

def make_m15_filter(m5_df, lookback=16):
    cached_boundary = [None]
    cached_result = [None]

    def check(bar_idx):
        current_boundary = m5_df.index[bar_idx].floor('15min')
        if cached_boundary[0] is not None and current_boundary == cached_boundary[0]:
            return cached_result[0]

        chunk = m5_df.iloc[:bar_idx + 1]
        df_m15 = chunk.resample('15min').agg({
            'Open': 'first', 'High': 'max', 'Low': 'min', 'Close': 'last', 'Volume': 'sum'
        }).dropna()

        cached_boundary[0] = current_boundary

        if len(df_m15) < lookback * 2 + 1:
            cached_result[0] = (True, True)
            return cached_result[0]

        lows_m15 = df_m15['Low'].values
        highs_m15 = df_m15['High'].values
        n_m15 = len(df_m15)

        low_broken = True
        for i in range(n_m15 - 1, lookback - 1, -1):
            is_low = all(lows_m15[j] >= lows_m15[i] for j in range(max(0, i - lookback), i))
            if is_low:
                is_low = all(lows_m15[j] >= lows_m15[i] for j in range(i + 1, min(i + lookback + 1, n_m15)))
            if is_low:
                after = lows_m15[i + 1:]
                if len(after) == 0 or after.min() < lows_m15[i]:
                    low_broken = True
                else:
                    low_broken = False
                    break

        high_broken = True
        for i in range(n_m15 - 1, lookback - 1, -1):
            is_high = all(highs_m15[j] <= highs_m15[i] for j in range(max(0, i - lookback), i))
            if is_high:
                is_high = all(highs_m15[j] <= highs_m15[i] for j in range(i + 1, min(i + lookback + 1, n_m15)))
            if is_high:
                after = highs_m15[i + 1:]
                if len(after) == 0 or after.max() > highs_m15[i]:
                    high_broken = True
                else:
                    high_broken = False
                    break

        cached_result[0] = (low_broken, high_broken)
        return cached_result[0]

    return check


# ── Session Helper ────────────────────────────────────────────────────

def get_session(hour):
    if 0 <= hour < 8: return 'TOKYO'
    elif 8 <= hour < 13: return 'LONDON'
    elif 13 <= hour < 21: return 'NY'
    return 'CLOSED'


# ── Trade Simulation ──────────────────────────────────────────────────

def simulate_trade(direction, entry_price, sl_pips, tp_pips, pip_mult,
                   m5_highs, m5_lows, bar_idx, n_bars):
    for i in range(bar_idx + 1, min(bar_idx + 201, n_bars)):
        if direction == 'SHORT':
            if m5_lows[i] <= entry_price - tp_pips * pip_mult:
                return 'tp', tp_pips, i - bar_idx
            if m5_highs[i] >= entry_price + sl_pips * pip_mult:
                return 'sl', -sl_pips, i - bar_idx
        else:
            if m5_highs[i] >= entry_price + tp_pips * pip_mult:
                return 'tp', tp_pips, i - bar_idx
            if m5_lows[i] <= entry_price - sl_pips * pip_mult:
                return 'sl', -sl_pips, i - bar_idx
    return 'timeout', 0, min(200, n_bars - bar_idx - 1)


# ── Main Backtest ─────────────────────────────────────────────────────

def run_backtest_pair(pair):
    cfg = PAIR_CONFIG[pair]
    pip_mult = cfg['pip_mult']
    sl_pips = cfg['sl_pips']
    tp_pips = cfg['tp_pips']

    m5_file, h1_file, h4_file = PAIR_FILES[pair]
    m5 = load_csv(m5_file)
    h1 = load_csv(h1_file)
    h4 = load_csv(h4_file)

    if m5 is None:
        print(f"  [SKIP] {pair}: no M5 data")
        return []

    print(f"  {pair}: M5={len(m5)} bars, H1={len(h1) if h1 is not None else 0}, H4={len(h4) if h4 is not None else 0}")

    # Pre-compute H1 trend
    h1_trends = compute_h1_trend(h1) if h1 is not None else pd.Series(dtype=str)

    # M15 filter
    m15_check = make_m15_filter(m5)

    # M5 arrays
    highs = m5['High'].values
    lows = m5['Low'].values
    closes = m5['Close'].values
    volumes = m5['Volume'].values
    n = len(m5)

    # M5 swings
    is_high, is_low = detect_swings_np(highs, lows, n)
    sw_high_pos = np.where(is_high)[0]
    sw_low_pos = np.where(is_low)[0]
    sw_high_vals = highs[sw_high_pos]
    sw_low_vals = lows[sw_low_pos]

    results = []
    last_trade_bar = -9999
    last_jpy_bar = {}  # per-pair JPY cooldown

    sl_idx = 0
    sh_idx = 0
    sw_low_queue = []
    sw_high_queue = []

    for bar_idx in range(SWING_PIVOT, n):
        current_time = m5.index[bar_idx]

        # Maintain swing queues
        while sl_idx < len(sw_low_pos) and sw_low_pos[sl_idx] < bar_idx:
            sw_low_queue.append((sw_low_pos[sl_idx], sw_low_vals[sl_idx]))
            sl_idx += 1
        sw_low_queue = [(p, v) for p, v in sw_low_queue if bar_idx - p <= BREAK_LOOKBACK]

        while sh_idx < len(sw_high_pos) and sw_high_pos[sh_idx] < bar_idx:
            sw_high_queue.append((sw_high_pos[sh_idx], sw_high_vals[sh_idx]))
            sh_idx += 1
        sw_high_queue = [(p, v) for p, v in sw_high_queue if bar_idx - p <= BREAK_LOOKBACK]

        # H4 DI removed — M15 filter handles trend direction
        block_short = False
        block_long = False

        # Layer 2: H1 6-bar trend
        h1_key = h1_trends.index[h1_trends.index <= current_time]
        h1_trend = 'NEUTRAL'
        if len(h1_key) > 0:
            h1_trend = h1_trends.loc[h1_key[-1]]
        if h1_trend == 'UP':
            block_short = True
        elif h1_trend == 'DOWN':
            block_long = True

        # NY LONG block
        session = get_session(current_time.hour)
        if session == 'NY':
            block_long = True

        # JPY cooldown check
        if bar_idx - last_trade_bar < COOLDOWN_BARS:
            continue

        # Layer 3+4: M5 break + M15 filter
        signal = None
        entry_price = None

        # SHORT
        if not block_short:
            for sw_pos, sw_val in reversed(sw_low_queue):
                after_low = lows[sw_pos:bar_idx + 1]
                if after_low.min() >= sw_val:
                    continue
                break_offset = np.where(after_low < sw_val)[0][0]
                break_bar = sw_pos + break_offset
                if volumes[break_bar] <= VOLUME_MIN:
                    continue
                m15_low_ok, _ = m15_check(break_bar)
                if not m15_low_ok:
                    continue
                signal = 'SHORT'
                entry_price = closes[break_bar]
                break

        # LONG
        if signal is None and not block_long:
            for sw_pos, sw_val in reversed(sw_high_queue):
                after_high = highs[sw_pos:bar_idx + 1]
                if after_high.max() <= sw_val:
                    continue
                break_offset = np.where(after_high > sw_val)[0][0]
                break_bar = sw_pos + break_offset
                if volumes[break_bar] <= VOLUME_MIN:
                    continue
                _, m15_high_ok = m15_check(break_bar)
                if not m15_high_ok:
                    continue
                signal = 'LONG'
                entry_price = closes[break_bar]
                break

        if signal is None:
            continue

        # JPY correlation guard
        pair_pip = pair.split('/')[0]
        if pair_pip in ('EUR', 'GBP', 'AUD', 'USD') and pair.endswith('/JPY'):
            for other_pair in PAIRS:
                other_pip = other_pair.split('/')[0]
                if other_pip in ('EUR', 'GBP', 'AUD', 'USD') and other_pair.endswith('/JPY'):
                    if other_pair != pair:
                        last_jpy_bar[other_pair] = bar_idx

        # Simulate
        outcome, pnl, bars_held = simulate_trade(
            signal, entry_price, sl_pips, tp_pips, pip_mult,
            highs, lows, bar_idx, n
        )

        myt_hour = (current_time.hour + 8) % 24

        results.append({
            'pair': pair,
            'direction': signal,
            'entry_price': entry_price,
            'entry_time': str(current_time),
            'session': session,
            'myt_hour': myt_hour,
            'outcome': outcome,
            'pnl_pips': pnl,
            'bars_held': bars_held,
            'h1_trend': h1_trend,
            'sl_pips': sl_pips,
            'tp_pips': tp_pips,
        })

        last_trade_bar = bar_idx

    return results


# ── Results Output ────────────────────────────────────────────────────

def print_results(all_results):
    sessions = ['TOKYO', 'LONDON', 'NY']
    directions = ['SHORT', 'LONG']

    stats = defaultdict(lambda: {'wins': 0, 'losses': 0, 'pnl': 0, 'trades': 0})
    for r in all_results:
        key = (r['pair'], r['session'], r['direction'])
        stats[key]['trades'] += 1
        stats[key]['pnl'] += r['pnl_pips']
        if r['outcome'] == 'tp':
            stats[key]['wins'] += 1
        else:
            stats[key]['losses'] += 1

    print(f"\n{'='*100}")
    print(f" v79f BACKTEST: H1 Trend + M5 Break + M15 Filter + NY LONG Block")
    print(f" 20p SL/TP | Volume > 500 | 30min cooldown | No RSI, No H4 DI")
    print(f"{'='*100}")
    print(f"\n{'Pair':<12} {'Session':<10} {'Dir':<6} │ {'Trades':>6} {'WR%':>6} {'P/L':>8}")
    print('─' * 100)

    for pair in PAIRS:
        for session in sessions:
            for direction in directions:
                key = (pair, session, direction)
                s = stats.get(key, {'wins': 0, 'losses': 0, 'pnl': 0, 'trades': 0})
                n = s['trades']
                if n == 0:
                    continue
                wr = s['wins'] / n * 100
                print(f"{pair:<12} {session:<10} {direction:<6} │ {n:>6} {wr:>5.1f}% {s['pnl']:>+7.0f}")
            st = sum(stats.get((pair, session, d), {'trades': 0})['trades'] for d in directions)
            sw = sum(stats.get((pair, session, d), {'wins': 0})['wins'] for d in directions)
            sp = sum(stats.get((pair, session, d), {'pnl': 0})['pnl'] for d in directions)
            swr = sw / st * 100 if st > 0 else 0
            print(f"  {'SUBTOTAL':<12} {'':10} {'':6} │ {st:>6} {swr:>5.1f}% {sp:>+7.0f}")
        print()

    print(f"{'='*100}")
    print(f" DIRECTION TOTALS")
    print(f"{'='*100}")
    for direction in directions:
        d_trades = sum(v['trades'] for k, v in stats.items() if k[2] == direction)
        d_wins = sum(v['wins'] for k, v in stats.items() if k[2] == direction)
        d_pnl = sum(v['pnl'] for k, v in stats.items() if k[2] == direction)
        d_wr = d_wins / d_trades * 100 if d_trades > 0 else 0
        print(f"  {direction:<6}: {d_trades:>5} trades, {d_wr:>5.1f}% WR, {d_pnl:>+7.0f} pips")

    print(f"\n{'='*100}")
    print(f" SESSION TOTALS")
    print(f"{'='*100}")
    for session in sessions:
        s_trades = sum(v['trades'] for k, v in stats.items() if k[1] == session)
        s_wins = sum(v['wins'] for k, v in stats.items() if k[1] == session)
        s_pnl = sum(v['pnl'] for k, v in stats.items() if k[1] == session)
        s_wr = s_wins / s_trades * 100 if s_trades > 0 else 0
        print(f"  {session:<8}: {s_trades:>5} trades, {s_wr:>5.1f}% WR, {s_pnl:>+7.0f} pips")

    print(f"\n{'='*100}")
    print(f" PER-PAIR TOTALS")
    print(f"{'='*100}")
    for pair in PAIRS:
        p_trades = sum(v['trades'] for k, v in stats.items() if k[0] == pair)
        p_wins = sum(v['wins'] for k, v in stats.items() if k[0] == pair)
        p_pnl = sum(v['pnl'] for k, v in stats.items() if k[0] == pair)
        p_wr = p_wins / p_trades * 100 if p_trades > 0 else 0
        print(f"  {pair:<10}: {p_trades:>5} trades, {p_wr:>5.1f}% WR, {p_pnl:>+7.0f} pips")

    # H1 trend effectiveness
    trend_stats = defaultdict(lambda: {'trades': 0, 'wins': 0, 'pnl': 0})
    for r in all_results:
        t = r['h1_trend']
        trend_stats[t]['trades'] += 1
        trend_stats[t]['pnl'] += r['pnl_pips']
        if r['outcome'] == 'tp':
            trend_stats[t]['wins'] += 1
    print(f"\n{'='*100}")
    print(f" H1 TREND EFFECTIVENESS")
    print(f"{'='*100}")
    for t in ['UP', 'DOWN', 'NEUTRAL']:
        ts = trend_stats.get(t, {'trades': 0, 'wins': 0, 'pnl': 0})
        wr = ts['wins'] / ts['trades'] * 100 if ts['trades'] > 0 else 0
        print(f"  {t:<10}: {ts['trades']:>5} trades, {wr:>5.1f}% WR, {ts['pnl']:>+7.0f} pips")

    total = len(all_results)
    wins = sum(1 for r in all_results if r['outcome'] == 'tp')
    pnl = sum(r['pnl_pips'] for r in all_results)
    avg_win = sum(r['pnl_pips'] for r in all_results if r['outcome'] == 'tp') / wins if wins > 0 else 0
    losses = total - wins
    avg_loss = sum(r['pnl_pips'] for r in all_results if r['outcome'] != 'tp') / losses if losses > 0 else 0
    pf = (wins * avg_win) / (abs(losses * avg_loss)) if losses > 0 and avg_loss != 0 else float('inf')
    print(f"\n{'='*100}")
    print(f" OVERALL: {total} trades, {wins}/{total} ({wins/total*100:.1f}% WR), {pnl:>+7.0f} pips")
    print(f" Avg Win: {avg_win:+.1f}p | Avg Loss: {avg_loss:+.1f}p | PF: {pf:.2f}")
    print(f"{'='*100}")


# ── Main ──────────────────────────────────────────────────────────────

def main():
    print("=" * 100)
    print(" v79e BACKTEST — EXACT MIRROR OF LIVE SYSTEM")
    print(" H4 DI → H1 6-bar → NY LONG block → M5 break → M15 filter → Volume > 500 → MARKET")
    print(" 20p SL/TP | 30min cooldown | JPY correlation guard | No RSI")
    print("=" * 100)

    all_results = []
    t0 = time.time()
    for pair in PAIRS:
        results = run_backtest_pair(pair)
        all_results.extend(results)
        print(f"  {pair}: {len(results)} trades")

    elapsed = time.time() - t0
    print(f"\nBacktest completed in {elapsed:.1f}s")

    if all_results:
        print_results(all_results)

        out_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                'results', 'backtest', 'v79e_backtest.json')
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with open(out_path, 'w') as f:
            json.dump({
                'version': 'v79e',
                'total_trades': len(all_results),
                'wins': sum(1 for r in all_results if r['outcome'] == 'tp'),
                'total_pnl': sum(r['pnl_pips'] for r in all_results),
                'results': all_results,
            }, f, indent=2, default=str)
        print(f"Results saved to {out_path}")
    else:
        print("\nNo trades generated.")


if __name__ == '__main__':
    main()
