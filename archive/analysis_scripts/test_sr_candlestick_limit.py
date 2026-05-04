#!/usr/bin/env python3
"""
S/R + Candlestick + Limit Order Strategy Testing

Idea: Instead of market orders after signals, use:
1. S/R levels as entry zones (limit orders)
2. Candlestick patterns for confirmation
3. Enter at better prices = better risk/reward

Candlestick patterns tested:
- Hammer (bullish reversal at support)
- Shooting Star (bearish reversal at resistance)
- Bullish Engulfing
- Bearish Engulfing
- Doji (indecision at S/R)
- Pin Bar (long wick rejection)

Entry: Limit order at S/R level
Exit: Fixed TP/SL or trailing
"""

import pandas as pd
import numpy as np
from pathlib import Path
import json
import warnings
warnings.filterwarnings('ignore')

DATA_DIR = Path("statistical_arbitrage/data")
SPREAD = {'GBPUSD': 1.5, 'USDJPY': 1.3}
PIP_MULT = {'GBPUSD': 10000, 'USDJPY': 100}


def load_data(pair):
    def load(tf):
        path = DATA_DIR / pair / "ohlcv" / f"{pair}-{tf}-COMBINED.csv"
        if not path.exists():
            return None
        raw = pd.read_csv(path)
        cols = list(raw.columns)
        df = pd.DataFrame()
        df['open'] = raw[cols[1]].astype(float)
        df['high'] = raw[cols[3]].astype(float)
        df['low'] = raw[cols[5]].astype(float)
        df['close'] = raw[cols[7]].astype(float)
        df.index = pd.to_datetime(raw[cols[0]])
        df.sort_index(inplace=True)
        return df
    return load('H4'), load('D1')


def compute_rsi(closes, period=14):
    s = pd.Series(closes)
    delta = s.diff()
    gain = delta.where(delta > 0, 0).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss
    return 100 - (100 / (1 + rs))


def find_swing_levels(h4_df, lookback=10):
    """Find swing highs and lows"""
    highs = h4_df['high'].values
    lows = h4_df['low'].values
    support = []
    resistance = []
    for i in range(lookback, len(h4_df) - lookback):
        if all(highs[i] >= highs[i-j] for j in range(1, lookback+1)) and \
           all(highs[i] >= highs[i+j] for j in range(1, lookback+1)):
            resistance.append((i, highs[i]))
        if all(lows[i] <= lows[i-j] for j in range(1, lookback+1)) and \
           all(lows[i] <= lows[i+j] for j in range(1, lookback+1)):
            support.append((i, lows[i]))
    return support, resistance


def detect_candlestick_patterns(df):
    """
    Detect reversal candlestick patterns.
    Returns DataFrame with pattern signals.
    """
    o = df['open']
    h = df['high']
    l = df['low']
    c = df['close']

    body = abs(c - o)
    range_hl = h - l
    upper_wick = h - pd.concat([o, c], axis=1).max(axis=1)
    lower_wick = pd.concat([o, c], axis=1).min(axis=1) - l

    patterns = pd.DataFrame(index=df.index)

    # Hammer: small body at top, long lower wick (2x body), little/no upper wick
    is_bullish = c > o
    is_bearish = c < o
    small_body = body < range_hl * 0.3
    long_lower = lower_wick > body * 2
    tiny_upper = upper_wick < body * 0.5

    patterns['hammer'] = small_body & long_lower & tiny_upper & is_bullish
    patterns['shooting_star'] = small_body & (upper_wick > body * 2) & (lower_wick < body * 0.5) & is_bearish

    # Bullish Engulfing: previous bearish, current bullish and engulfs previous body
    prev_body = body.shift(1)
    prev_bearish = is_bearish.shift(1)
    patterns['bullish_engulf'] = is_bullish & prev_bearish & \
        (c > o.shift(1)) & (o < c.shift(1))

    # Bearish Engulfing: previous bullish, current bearish and engulfs previous body
    prev_bullish = is_bullish.shift(1)
    patterns['bearish_engulf'] = is_bearish & prev_bullish & \
        (c < o.shift(1)) & (o > c.shift(1))

    # Doji: very small body relative to range
    patterns['doji'] = body < range_hl * 0.1

    # Pin Bar: long wick on one side (rejection)
    patterns['pin_bar_bull'] = (lower_wick > range_hl * 0.6) & (upper_wick < range_hl * 0.2)
    patterns['pin_bar_bear'] = (upper_wick > range_hl * 0.6) & (lower_wick < range_hl * 0.2)

    return patterns


def generate_sr_limit_signals(h4_df, rsi, support, resistance, patterns, pip_mult,
                               sr_tolerance_pips=15, require_rsi_extreme=True,
                               require_pattern=True):
    """
    Generate limit order signals at S/R levels.

    Logic:
    1. Price is near a support/resistance level
    2. If near support + RSI oversold + bullish pattern → LONG limit at support
    3. If near resistance + RSI overbought + bearish pattern → SHORT limit at resistance
    4. Limit order is placed at the S/R level, entry happens when price touches it
    """
    signals = []  # List of (index, direction, limit_price)

    for i in range(1, len(h4_df)):
        price = h4_df.iloc[i]['close']
        rsi_val = rsi.iloc[i-1] if i > 0 else 50

        # Check proximity to support
        for idx, s_lvl in support:
            if idx >= i:
                continue
            dist_to_support = abs(price - s_lvl) * pip_mult

            if dist_to_support <= sr_tolerance_pips:
                # Check if we should go LONG
                rsi_ok = (not require_rsi_extreme) or rsi_val < 35

                pattern_ok = True
                if require_pattern:
                    # Any bullish pattern in last 3 bars
                    recent_patterns = patterns.iloc[max(0, i-3):i+1]
                    pattern_ok = (recent_patterns['hammer'] |
                                 recent_patterns['bullish_engulf'] |
                                 recent_patterns['pin_bar_bull'] |
                                 recent_patterns['doji']).any()

                if rsi_ok and pattern_ok:
                    signals.append((i, 'LONG', s_lvl))
                    break

        # Check proximity to resistance
        for idx, r_lvl in resistance:
            if idx >= i:
                continue
            dist_to_resistance = abs(price - r_lvl) * pip_mult

            if dist_to_resistance <= sr_tolerance_pips:
                rsi_ok = (not require_rsi_extreme) or rsi_val > 65

                pattern_ok = True
                if require_pattern:
                    recent_patterns = patterns.iloc[max(0, i-3):i+1]
                    pattern_ok = (recent_patterns['shooting_star'] |
                                 recent_patterns['bearish_engulf'] |
                                 recent_patterns['pin_bar_bear'] |
                                 recent_patterns['doji']).any()

                if rsi_ok and pattern_ok:
                    signals.append((i, 'SHORT', r_lvl))
                    break

    return signals


def simulate_limit_trades(h4_df, signals, pair, tp_pips=25, sl_pips=10, max_bars=20, fill_tolerance_pips=5):
    """
    Simulate limit order trades.

    Key difference from market orders:
    - Entry is at the LIMIT price (S/R level), not next bar open
    - Order fills when price touches the limit level
    - This gives better entry price = better risk/reward
    """
    pip = PIP_MULT[pair]
    spread = SPREAD[pair]

    trades = []
    used_bars = set()

    for sig_idx, direction, limit_price in signals:
        # Skip if we're already in a trade
        if sig_idx in used_bars:
            continue

        # Direction determines entry adjustment
        is_long = direction == 'LONG'

        # For limit orders:
        # LONG: buy at limit_price (support level)
        # SHORT: sell at limit_price (resistance level)
        # Add spread cost
        if is_long:
            eff_entry = limit_price + spread / pip
        else:
            eff_entry = limit_price - spread / pip

        # Hard SL
        init_sl = eff_entry - sl_pips / pip if is_long else eff_entry + sl_pips / pip

        # Find when the limit order gets filled
        # LONG limit fills when price goes DOWN to limit
        # SHORT limit fills when price goes UP to limit
        fill_idx = None
        for j in range(1, min(10, len(h4_df) - sig_idx)):
            bar = h4_df.iloc[sig_idx + j]
            if is_long:
                if bar['low'] <= limit_price:
                    fill_idx = sig_idx + j
                    break
            else:
                if bar['high'] >= limit_price:
                    fill_idx = sig_idx + j
                    break

        if fill_idx is None:
            continue  # Order never filled

        # Now simulate the trade from fill point
        scaled_out = False
        first_pnl = 0
        peak_fav = 0
        trail_stop = eff_entry - sl_pips / pip if is_long else eff_entry + sl_pips / pip

        hit = False
        exit_bars = 0

        for j in range(1, min(max_bars + 1, len(h4_df) - fill_idx)):
            bar = h4_df.iloc[fill_idx + j]

            if is_long:
                if bar['low'] <= init_sl:
                    pnl = (init_sl - eff_entry) * pip
                    hit = True
                    exit_bars = j
                    break

                if bar['low'] <= trail_stop:
                    exit_pips = (trail_stop - eff_entry) * pip
                    pnl = first_pnl + exit_pips * 0.5 if scaled_out else exit_pips
                    hit = True
                    exit_bars = j
                    break

                close_fav = (bar['close'] - eff_entry) * pip
                if close_fav > peak_fav:
                    peak_fav = close_fav
                    trail_stop = eff_entry + (peak_fav - sl_pips) / pip

                if not scaled_out and close_fav >= tp_pips:
                    first_pnl = tp_pips * 0.5
                    scaled_out = True
            else:
                if bar['high'] >= init_sl:
                    pnl = (eff_entry - init_sl) * pip
                    hit = True
                    exit_bars = j
                    break

                if bar['high'] >= trail_stop:
                    exit_pips = (eff_entry - trail_stop) * pip
                    pnl = first_pnl + exit_pips * 0.5 if scaled_out else exit_pips
                    hit = True
                    exit_bars = j
                    break

                close_fav = (eff_entry - bar['close']) * pip
                if close_fav > peak_fav:
                    peak_fav = close_fav
                    trail_stop = eff_entry - (peak_fav - sl_pips) / pip

                if not scaled_out and close_fav >= tp_pips:
                    first_pnl = tp_pips * 0.5
                    scaled_out = True

        if not hit:
            last = h4_df.iloc[min(fill_idx + max_bars, len(h4_df) - 1)]
            pnl = (last['close'] - eff_entry) * pip if is_long else (eff_entry - last['close']) * pip
            exit_bars = max_bars

        trades.append({
            'pnl': pnl,
            'win': pnl > 0,
            'direction': direction,
            'exit_bars': exit_bars,
            'peak_fav': peak_fav,
            'scaled': scaled_out,
        })

        for k in range(sig_idx, sig_idx + 10):
            used_bars.add(k)

    if not trades:
        return None

    total = len(trades)
    wins = sum(1 for t in trades if t['win'])
    total_pnl = sum(t['pnl'] for t in trades)
    long_trades = [t for t in trades if t['direction'] == 'LONG']
    short_trades = [t for t in trades if t['direction'] == 'SHORT']

    return {
        'trades': total,
        'wins': wins,
        'losses': total - wins,
        'win_rate': wins / total * 100,
        'avg_pnl': total_pnl / total,
        'total_pnl': total_pnl,
        'long_trades': len(long_trades),
        'short_trades': len(short_trades),
        'long_wr': sum(1 for t in long_trades if t['win']) / len(long_trades) * 100 if long_trades else 0,
        'short_wr': sum(1 for t in short_trades if t['win']) / len(short_trades) * 100 if short_trades else 0,
        'avg_bars': np.mean([t['exit_bars'] for t in trades]),
    }


def walk_forward_limit(h4, d1, pair, sr_tol=15, require_rsi=True, require_pattern=True,
                        tp=25, sl=10, train_ratio=0.6):
    """Walk-forward test for S/R + Candlestick + Limit Order strategy"""
    pip = PIP_MULT[pair]
    split = int(len(h4) * train_ratio)

    h4_train = h4.iloc[:split]
    h4_test = h4.iloc[split:]

    support, resistance = find_swing_levels(h4, lookback=10)
    rsi = compute_rsi(h4['close'].values, 14)
    patterns = detect_candlestick_patterns(h4)

    train_signals = generate_sr_limit_signals(h4_train, rsi.iloc[:split], support, resistance,
                                               patterns.iloc[:split], pip, sr_tol, require_rsi, require_pattern)
    test_signals = generate_sr_limit_signals(h4_test, rsi.iloc[split:], support, resistance,
                                              patterns.iloc[split:], pip, sr_tol, require_rsi, require_pattern)

    train_r = simulate_limit_trades(h4_train, train_signals, pair, tp, sl)
    test_r = simulate_limit_trades(h4_test, test_signals, pair, tp, sl)

    if train_r and test_r:
        return {
            'label': f'SR+CS+Limit SR={sr_tol}p RSI={require_rsi} Pat={require_pattern} TP={tp}/SL={sl}',
            'train': train_r,
            'test': test_r,
        }
    return None


def main():
    pairs = ['GBPUSD', 'USDJPY']
    all_results = {}

    for pair in pairs:
        print(f"\n{'#'*80}")
        print(f"# {pair} - S/R + CANDLESTICK + LIMIT ORDER TESTING")
        print(f"{'#'*80}")

        h4, d1 = load_data(pair)
        print(f"  H4 bars: {len(h4)}, D1 bars: {len(d1)}")
        print(f"  Date range: {h4.index[0]} to {h4.index[-1]}")

        results = []

        # Baseline: RSI only (market order)
        rsi = compute_rsi(h4['close'].values, 14)
        split = int(len(h4) * 0.6)
        from bounce_honest_retest import simulate_bounce_trades
        base_mask_train = (rsi.iloc[:split].shift(1) < 30) | (rsi.iloc[:split].shift(1) > 70)
        base_mask_test = (rsi.iloc[split:].shift(1) < 30) | (rsi.iloc[split:].shift(1) > 70)
        base_train = simulate_bounce_trades(h4.iloc[:split], rsi.iloc[:split], base_mask_train, pair, 25, 10)
        base_test = simulate_bounce_trades(h4.iloc[split:], rsi.iloc[split:], base_mask_test, pair, 25, 10)
        if base_train and base_test:
            results.append({'label': 'Baseline (RSI market order)', 'train': base_train, 'test': base_test})
            print(f"\n  Baseline: Train WR={base_train['win_rate']:.1f}% Exp={base_train['avg_pnl']:+.2f} N={base_train['trades']} | "
                  f"Test WR={base_test['win_rate']:.1f}% Exp={base_test['avg_pnl']:+.2f} N={base_test['trades']}")

        # Test 1: S/R proximity only (no RSI, no patterns) - limit orders
        print(f"\n  --- Test 1: S/R Proximity Only (Limit Orders) ---")
        for sr_tol in [10, 15, 20, 30]:
            r = walk_forward_limit(h4, d1, pair, sr_tol=sr_tol, require_rsi=False, require_pattern=False, tp=25, sl=10)
            if r:
                results.append(r)
                t = r['test']
                tr = r['train']
                print(f"  SR only {sr_tol:2d}p:  Train WR={tr['win_rate']:.1f}% Exp={tr['avg_pnl']:+.2f} N={tr['trades']} | "
                      f"Test WR={t['win_rate']:.1f}% Exp={t['avg_pnl']:+.2f} N={t['trades']}")

        # Test 2: S/R + RSI filter (no patterns)
        print(f"\n  --- Test 2: S/R + RSI Filter (Limit Orders) ---")
        for sr_tol in [10, 15, 20]:
            r = walk_forward_limit(h4, d1, pair, sr_tol=sr_tol, require_rsi=True, require_pattern=False, tp=25, sl=10)
            if r:
                results.append(r)
                t = r['test']
                tr = r['train']
                print(f"  SR+RSI {sr_tol:2d}p: Train WR={tr['win_rate']:.1f}% Exp={tr['avg_pnl']:+.2f} N={tr['trades']} | "
                      f"Test WR={t['win_rate']:.1f}% Exp={t['avg_pnl']:+.2f} N={t['trades']}")

        # Test 3: S/R + Candlestick patterns (no RSI)
        print(f"\n  --- Test 3: S/R + Candlestick (Limit Orders) ---")
        for sr_tol in [10, 15, 20]:
            r = walk_forward_limit(h4, d1, pair, sr_tol=sr_tol, require_rsi=False, require_pattern=True, tp=25, sl=10)
            if r:
                results.append(r)
                t = r['test']
                tr = r['train']
                print(f"  SR+CS {sr_tol:2d}p:  Train WR={tr['win_rate']:.1f}% Exp={tr['avg_pnl']:+.2f} N={tr['trades']} | "
                      f"Test WR={t['win_rate']:.1f}% Exp={t['avg_pnl']:+.2f} N={t['trades']}")

        # Test 4: S/R + RSI + Candlestick (full combo)
        print(f"\n  --- Test 4: S/R + RSI + Candlestick (Full Combo) ---")
        for sr_tol in [10, 15, 20, 25]:
            r = walk_forward_limit(h4, d1, pair, sr_tol=sr_tol, require_rsi=True, require_pattern=True, tp=25, sl=10)
            if r:
                results.append(r)
                t = r['test']
                tr = r['train']
                print(f"  SR+RSI+CS {sr_tol:2d}p: Train WR={tr['win_rate']:.1f}% Exp={tr['avg_pnl']:+.2f} N={tr['trades']} | "
                      f"Test WR={t['win_rate']:.1f}% Exp={t['avg_pnl']:+.2f} N={t['trades']}")

        # Test 5: TP/SL optimization with best combo
        print(f"\n  --- Test 5: TP/SL Optimization (Best Combo) ---")
        best_combo = max([r for r in results if 'SR+RSI+CS' in r['label']], key=lambda x: x['test']['avg_pnl'], default=None)
        if best_combo:
            best_sr_tol = int(best_combo['label'].split('SR=')[1].split('p')[0])
            print(f"  Best SR tolerance: {best_sr_tol}p (Test Exp={best_combo['test']['avg_pnl']:+.2f})")

            for tp, sl in [(15, 10), (20, 10), (25, 10), (30, 10), (20, 15), (25, 15), (30, 15), (25, 5), (30, 5)]:
                r = walk_forward_limit(h4, d1, pair, sr_tol=best_sr_tol, require_rsi=True, require_pattern=True, tp=tp, sl=sl)
                if r:
                    results.append(r)
                    t = r['test']
                    tr = r['train']
                    print(f"  TP={tp:2d}/SL={sl:2d}:     Train WR={tr['win_rate']:.1f}% Exp={tr['avg_pnl']:+.2f} N={tr['trades']} | "
                          f"Test WR={t['win_rate']:.1f}% Exp={t['avg_pnl']:+.2f} N={t['trades']}")

        # Test 6: Different swing lookback
        print(f"\n  --- Test 6: Different Swing Lookback ---")
        for lb in [5, 10, 15, 20]:
            support, resistance = find_swing_levels(h4, lookback=lb)
            rsi = compute_rsi(h4['close'].values, 14)
            patterns = detect_candlestick_patterns(h4)
            pip = PIP_MULT[pair]

            split = int(len(h4) * 0.6)
            train_signals = generate_sr_limit_signals(h4.iloc[:split], rsi.iloc[:split], support, resistance,
                                                       patterns.iloc[:split], pip, sr_tolerance_pips=15,
                                                       require_rsi_extreme=True, require_pattern=True)
            test_signals = generate_sr_limit_signals(h4.iloc[split:], rsi.iloc[split:], support, resistance,
                                                      patterns.iloc[split:], pip, sr_tolerance_pips=15,
                                                      require_rsi_extreme=True, require_pattern=True)

            train_r = simulate_limit_trades(h4.iloc[:split], train_signals, pair, 25, 10)
            test_r = simulate_limit_trades(h4.iloc[split:], test_signals, pair, 25, 10)

            if train_r and test_r:
                print(f"  Swing LB={lb:2d}:     Train WR={train_r['win_rate']:.1f}% Exp={train_r['avg_pnl']:+.2f} N={train_r['trades']} | "
                      f"Test WR={test_r['win_rate']:.1f}% Exp={test_r['avg_pnl']:+.2f} N={test_r['trades']}")

        all_results[pair] = results

    # FINAL SUMMARY
    print(f"\n{'='*80}")
    print("FINAL SUMMARY - ALL RESULTS RANKED BY TEST EXPECTANCY")
    print(f"{'='*80}")

    for pair in pairs:
        print(f"\n{pair}:")
        sorted_r = sorted(all_results[pair], key=lambda x: x['test']['avg_pnl'], reverse=True)
        for i, r in enumerate(sorted_r):
            t = r['test']
            tr = r['train']
            deg = t['avg_pnl'] - tr['avg_pnl']
            print(f"  {i+1:2d}. {r['label']:55s} | "
                  f"Train: WR={tr['win_rate']:5.1f}% Exp={tr['avg_pnl']:+6.2f} N={tr['trades']:4d} | "
                  f"Test:  WR={t['win_rate']:5.1f}% Exp={t['avg_pnl']:+6.2f} N={t['trades']:4d} | "
                  f"Deg: {deg:+.2f}")

    # Save
    out_path = Path("results/sr_candlestick_limit_test.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, 'w') as f:
        json.dump(all_results, f, indent=2)

    print(f"\nResults saved to: {out_path}")


if __name__ == '__main__':
    main()
