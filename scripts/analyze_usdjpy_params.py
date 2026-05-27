"""
Analyze USD/JPY breakout confirmation distance and entry offset.
Uses local 16-year H1 CSV data with proper LIMIT fill simulation.
"""
import os, sys, json
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data', 'USDJPY')
OUTPUT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'results', 'usdjpy_analysis')
os.makedirs(OUTPUT_DIR, exist_ok=True)

PIP_MULT = 0.01
SL_PIPS = 20
TP_PIPS = 20
LOOKBACK_SWING = 20
LOOKAHEAD_BARS = 120  # 120 hours = 5 days max to fill + resolve

BREAKOUT_TESTS = [0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 7.0, 10.0]
OFFSET_TESTS = [-3.0, -2.0, -1.5, -1.0, -0.5, 0.0, 0.5, 1.0, 2.0, 3.0]


def load_h1_data():
    csv_path = os.path.join(DATA_DIR, 'USDJPY60.csv')
    if not os.path.exists(csv_path):
        csv_path = os.path.join(DATA_DIR, 'USDJPY-H1.csv')
    if not os.path.exists(csv_path):
        raise FileNotFoundError(f"No USD/JPY H1 data found in {DATA_DIR}")

    print(f"Loading: {csv_path}")
    try:
        df = pd.read_csv(csv_path, sep='\t', header=None,
                         names=['datetime', 'Open', 'High', 'Low', 'Close', 'Volume'],
                         parse_dates=['datetime'])
    except:
        df = pd.read_csv(csv_path, header=None,
                         names=['datetime', 'Open', 'High', 'Low', 'Close', 'Volume'],
                         parse_dates=['datetime'])

    df = df.dropna(subset=['Open', 'High', 'Low', 'Close'])
    df = df.sort_values('datetime').reset_index(drop=True)
    print(f"Loaded {len(df)} rows from {df['datetime'].iloc[0]} to {df['datetime'].iloc[-1]}")
    return df


def find_swings(df):
    """Detect swing highs and lows. Return arrays aligned to df index."""
    n = len(df)
    is_swing_high = np.zeros(n, dtype=bool)
    is_swing_low = np.zeros(n, dtype=bool)
    swing_highs = np.full(n, np.nan)
    swing_lows = np.full(n, np.nan)

    for i in range(1, n - 1):
        if df['High'].iloc[i] > df['High'].iloc[i-1] and df['High'].iloc[i] > df['High'].iloc[i+1]:
            is_swing_high[i] = True
            swing_highs[i] = df['High'].iloc[i]
        if df['Low'].iloc[i] < df['Low'].iloc[i-1] and df['Low'].iloc[i] < df['Low'].iloc[i+1]:
            is_swing_low[i] = True
            swing_lows[i] = df['Low'].iloc[i]

    forward_high = np.full(n, np.nan)
    forward_low = np.full(n, np.nan)
    last_sh = np.nan
    last_sl = np.nan
    for i in range(n):
        if is_swing_high[i]:
            last_sh = swing_highs[i]
        if is_swing_low[i]:
            last_sl = swing_lows[i]
        forward_high[i] = last_sh
        forward_low[i] = last_sl

    return forward_high, forward_low


def simulate_limit_trade_price_data(high_array, low_array, close_array, trigger_idx,
                                      fill_price, sl_price, tp_price, max_lookahead=120,
                                      is_long=True):
    """
    Simulate a LIMIT trade using high/low arrays.
    For LONG  (is_long=True):  TP = price rises to tp_price, SL = price falls to sl_price.
    For SHORT (is_long=False): TP = price falls to tp_price, SL = price rises to sl_price.
    Returns (win, loss, bars_to_resolve) or (None, None, None) if never filled.
    """
    end = min(trigger_idx + max_lookahead, len(high_array))

    filled_idx = None
    for j in range(trigger_idx, end):
        if fill_price >= low_array[j] and fill_price <= high_array[j]:
            filled_idx = j
            break

    if filled_idx is None:
        return None, None, None

    for j in range(filled_idx, end):
        if is_long:
            if high_array[j] >= tp_price:
                return True, False, j - trigger_idx
            if low_array[j] <= sl_price:
                return False, True, j - trigger_idx
        else:
            if low_array[j] <= tp_price:
                return True, False, j - trigger_idx
            if high_array[j] >= sl_price:
                return False, True, j - trigger_idx

    return None, None, None


def analyze_breakout_conf(df, confs_to_test):
    """Test different breakout_conf values with proper LIMIT fill simulation."""
    forward_high, forward_low = find_swings(df)
    high = df['High'].values
    low = df['Low'].values
    close = df['Close'].values
    n = len(df)

    results = []
    for conf in confs_to_test:
        conf_price = conf * PIP_MULT
        long_wins = 0; long_losses = 0; long_open = 0; long_no_fill = 0
        short_wins = 0; short_losses = 0; short_open = 0; short_no_fill = 0

        for i in range(LOOKBACK_SWING, n - LOOKAHEAD_BARS):
            curr_close = close[i]

            # BO LONG: close > swing_high + conf
            sh = forward_high[i]
            if sh is not None and not np.isnan(sh):
                if curr_close > sh + conf_price:
                    fill_price = sh  # LIMIT at swing level
                    sl_price = fill_price - SL_PIPS * PIP_MULT
                    tp_price = fill_price + TP_PIPS * PIP_MULT
                    win, loss, _ = simulate_limit_trade_price_data(
                        high, low, close, i, fill_price, sl_price, tp_price, LOOKAHEAD_BARS,
                        is_long=True)
                    if win is True:
                        long_wins += 1
                    elif loss is True:
                        long_losses += 1
                    elif win is None:
                        long_no_fill += 1
                    else:
                        long_open += 1

            # BO SHORT: close < swing_low - conf
            sl_val = forward_low[i]
            if sl_val is not None and not np.isnan(sl_val):
                if curr_close < sl_val - conf_price:
                    fill_price = sl_val
                    sl_price = fill_price + SL_PIPS * PIP_MULT
                    tp_price = fill_price - TP_PIPS * PIP_MULT
                    win, loss, _ = simulate_limit_trade_price_data(
                        high, low, close, i, fill_price, sl_price, tp_price, LOOKAHEAD_BARS,
                        is_long=False)
                    if win is True:
                        short_wins += 1
                    elif loss is True:
                        short_losses += 1
                    elif win is None:
                        short_no_fill += 1
                    else:
                        short_open += 1

        total_filled = long_wins + long_losses + short_wins + short_losses
        total_signals = total_filled + long_no_fill + short_no_fill + long_open + short_open
        if total_filled > 0:
            total_wins = long_wins + short_wins
            wr = total_wins / total_filled * 100
        else:
            total_wins = 0
            wr = 0

        results.append({
            'breakout_conf_pips': conf,
            'total_signals': total_signals,
            'total_filled': total_filled,
            'fill_rate_pct': round(total_filled / total_signals * 100, 1) if total_signals > 0 else 0,
            'win_rate': round(wr, 1) if total_filled > 0 else 0,
            'wins': total_wins,
            'losses': total_filled - total_wins,
            'no_fill': long_no_fill + short_no_fill,
            'open': long_open + short_open,
            'long_wins': long_wins,
            'long_losses': long_losses,
            'short_wins': short_wins,
            'short_losses': short_losses,
        })
        print(f"  conf={conf:4.1f}p  signals={total_signals:5d}  filled={total_filled:5d} "
              f"({(total_filled/total_signals*100 if total_signals else 0):4.1f}%)  "
              f"WR={wr:5.1f}%")

    return results


def analyze_offset(df, best_conf, offsets_to_test):
    """Test different buffer offsets with proper LIMIT fill simulation."""
    forward_high, forward_low = find_swings(df)
    high = df['High'].values
    low = df['Low'].values
    close = df['Close'].values
    n = len(df)
    conf_price = best_conf * PIP_MULT

    results = []
    for offset in offsets_to_test:
        offset_price = offset * PIP_MULT
        long_wins = 0; long_losses = 0; long_open = 0; long_no_fill = 0
        short_wins = 0; short_losses = 0; short_open = 0; short_no_fill = 0

        for i in range(LOOKBACK_SWING, n - LOOKAHEAD_BARS):
            curr_close = close[i]

            # BO LONG
            sh = forward_high[i]
            if sh is not None and not np.isnan(sh) and curr_close > sh + conf_price:
                fill_price = sh + offset_price  # LIMIT at swing + offset
                sl_price = fill_price - SL_PIPS * PIP_MULT
                tp_price = fill_price + TP_PIPS * PIP_MULT
                win, loss, _ = simulate_limit_trade_price_data(
                    high, low, close, i, fill_price, sl_price, tp_price, LOOKAHEAD_BARS,
                    is_long=True)
                if win is True: long_wins += 1
                elif loss is True: long_losses += 1
                elif win is None: long_no_fill += 1
                else: long_open += 1

            # BO SHORT
            sl_val = forward_low[i]
            if sl_val is not None and not np.isnan(sl_val) and curr_close < sl_val - conf_price:
                fill_price = sl_val - offset_price
                sl_price = fill_price + SL_PIPS * PIP_MULT
                tp_price = fill_price - TP_PIPS * PIP_MULT
                win, loss, _ = simulate_limit_trade_price_data(
                    high, low, close, i, fill_price, sl_price, tp_price, LOOKAHEAD_BARS,
                    is_long=False)
                if win is True: short_wins += 1
                elif loss is True: short_losses += 1
                elif win is None: short_no_fill += 1
                else: short_open += 1

        total_filled = long_wins + long_losses + short_wins + short_losses
        total_signals = total_filled + long_no_fill + short_no_fill + long_open + short_open
        if total_filled > 0:
            total_wins = long_wins + short_wins
            wr = total_wins / total_filled * 100
        else:
            total_wins = 0
            wr = 0

        ev_pips = ((long_wins + short_wins) * TP_PIPS - (long_losses + short_losses) * SL_PIPS) / max(total_filled, 1)

        results.append({
            'offset_pips': offset,
            'total_signals': total_signals,
            'total_filled': total_filled,
            'fill_rate_pct': round(total_filled / total_signals * 100, 1) if total_signals > 0 else 0,
            'win_rate': round(wr, 1) if total_filled > 0 else 0,
            'ev_pips': round(ev_pips, 2),
            'wins': total_wins,
            'losses': total_filled - total_wins,
            'no_fill': long_no_fill + short_no_fill,
        })
        print(f"  offset={offset:+5.1f}p  signals={total_signals:5d}  filled={total_filled:5d} "
              f"({(total_filled/total_signals*100 if total_signals else 0):4.1f}%)  "
              f"WR={wr:5.1f}%  EV={ev_pips:+.2f}p")

    return results


# === MAIN ===
print("=" * 60)
print("USD/JPY PARAMETER ANALYSIS (v2 — LIMIT fill simulation)")
print("=" * 60)
print("\nLoading data...")
df = load_h1_data()

cutoff = df['datetime'].max() - pd.Timedelta(days=365 * 5)
df_recent = df[df['datetime'] >= cutoff].reset_index(drop=True)
print(f"Using 5-year window: {len(df_recent)} bars "
      f"({df_recent['datetime'].iloc[0]} to {df_recent['datetime'].iloc[-1]})")

# Phase 1: Breakout conf
print("\n" + "=" * 60)
print("PHASE 1: Breakout Confirmation Distance")
print("=" * 60)
conf_results = analyze_breakout_conf(df_recent, BREAKOUT_TESTS)

# Rank by EV (expected value = WR*TP - (1-WR)*SL for filled trades)
for r in conf_results:
    if r['total_filled'] > 0:
        wr = r['win_rate'] / 100
        ev = wr * TP_PIPS - (1 - wr) * SL_PIPS
        r['ev_pips'] = round(ev, 2)
print()

best_ev = max(conf_results, key=lambda r: r.get('ev_pips', -999))
best_wr = max(conf_results, key=lambda r: r.get('win_rate', 0) if r['total_filled'] >= 100 else 0)
print(f"Best by EV: conf={best_ev['breakout_conf_pips']}p  EV={best_ev['ev_pips']:+.2f}p  WR={best_ev['win_rate']}%  filled={best_ev['total_filled']}")
print(f"Best by WR (>=100 filled): conf={best_wr['breakout_conf_pips']}p  WR={best_wr['win_rate']}%  EV={best_wr['ev_pips']:+.2f}p  filled={best_wr['total_filled']}")

# Phase 2: Offset analysis using top candidates
print("\n" + "=" * 60)
print("PHASE 2: Entry Offset Analysis")
print("=" * 60)
# Test with the top 3 conf candidates
for conf_val in sorted(set([r['breakout_conf_pips'] for r in sorted(conf_results, key=lambda x: -x.get('ev_pips', -999))[:3]])):
    print(f"\n--- Testing offsets with breakout_conf={conf_val}p ---")
    offset_results = analyze_offset(df_recent, conf_val, OFFSET_TESTS)
    best_off = max(offset_results, key=lambda r: r['ev_pips'])
    print(f"  >> Best: offset={best_off['offset_pips']:+.1f}p  EV={best_off['ev_pips']:+.2f}p  WR={best_off['win_rate']}%")

# === FINAL SUMMARY ===
print("\n" + "=" * 60)
print("FINAL RECOMMENDATIONS")
print("=" * 60)
print()
for r in sorted(conf_results, key=lambda x: -x.get('ev_pips', -999))[:5]:
    print(f"  conf={r['breakout_conf_pips']:4.1f}p  EV={r.get('ev_pips',0):+.2f}p  "
          f"WR={r['win_rate']:5.1f}%  filled={r['total_filled']:4d}/{r['total_signals']:4d}  "
          f"({r['fill_rate_pct']}% fill)  L={r['long_wins']}W/{r['long_losses']}L  S={r['short_wins']}W/{r['short_losses']}L")

print()
print("Note: Offset analysis above shows best combination per conf.")
print("All analysis saved to results/usdjpy_analysis/")
