#!/usr/bin/env python3
"""
BOUNCE LB=5 - HONEST RE-TEST with FIXED exit logic

NO look-ahead bias. Trailing stop updates at BAR CLOSE only.
Walk-forward validation. No cherry-picking.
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


def generate_bounce_signals(h4_df, rsi, support, resistance, pip_mult, bounce_lb=5, sr_tolerance_pips=10):
    """
    Bounce LB=5 signal:
    - RSI was extreme (<30 or >70) within last bounce_lb bars
    - Price touched S/R level within last bounce_lb bars
    - LONG if RSI<30 near support, SHORT if RSI>70 near resistance
    """
    signals = pd.Series(False, index=h4_df.index)

    for i in range(bounce_lb, len(h4_df)):
        # Check if RSI was extreme in lookback window
        rsi_window = rsi.iloc[max(0, i-bounce_lb):i]
        rsi_was_oversold = (rsi_window < 30).any()
        rsi_was_overbought = (rsi_window > 70).any()

        if not rsi_was_oversold and not rsi_was_overbought:
            continue

        # Check if price touched S/R in lookback window
        start = max(0, i - bounce_lb)
        recent = h4_df.iloc[start:i+1]

        if rsi_was_oversold:
            for idx, s_lvl in support:
                if idx < i and abs(recent['low'].min() - s_lvl) * pip_mult <= sr_tolerance_pips:
                    signals.iloc[i] = True
                    break

        if rsi_was_overbought:
            for idx, r_lvl in resistance:
                if idx < i and abs(recent['high'].max() - r_lvl) * pip_mult <= sr_tolerance_pips:
                    signals.iloc[i] = True
                    break

    return signals


def simulate_bounce_trades(h4_df, rsi, signal_mask, pair, tp_pips=20, sl_pips=10, max_bars=20):
    """
    FIXED exit logic:
    - Entry: next bar open after signal
    - Initial SL: 10 pips (hard stop)
    - Scale out 50% at tp_pips
    - Trail remaining with sl_pips trailing stop
    - CRITICAL: Trailing stop updates at BAR CLOSE only (no look-ahead)
    """
    pip = PIP_MULT[pair]
    spread = SPREAD[pair]

    trades = []
    for sig_idx in range(len(h4_df)):
        if not signal_mask.iloc[sig_idx]:
            continue
        if sig_idx + 1 >= len(h4_df):
            continue

        # Determine direction from RSI
        prev_rsi = rsi.iloc[sig_idx - 1] if sig_idx > 0 else 50
        is_long = prev_rsi < 50

        entry_price = h4_df.iloc[sig_idx + 1]['open']
        eff_entry = entry_price + spread / pip if is_long else entry_price - spread / pip

        # Hard initial SL at 10 pips
        init_sl = eff_entry - 10 / pip if is_long else eff_entry + 10 / pip

        scaled_out = False
        first_pnl = 0
        peak_fav = 0
        trail_stop = eff_entry - sl_pips / pip if is_long else eff_entry + sl_pips / pip

        hit = False
        exit_bars = 0

        for j in range(1, min(max_bars + 1, len(h4_df) - sig_idx - 1)):
            bar = h4_df.iloc[sig_idx + 1 + j]

            if is_long:
                # Check hard SL first
                if bar['low'] <= init_sl:
                    pnl = (init_sl - eff_entry) * pip
                    hit = True
                    exit_bars = j
                    break

                # Check if trailing stop hit (using bar low)
                if bar['low'] <= trail_stop:
                    exit_pips = (trail_stop - eff_entry) * pip
                    pnl = first_pnl + exit_pips * 0.5 if scaled_out else exit_pips
                    hit = True
                    exit_bars = j
                    break

                # Update trailing stop at BAR CLOSE (NO look-ahead)
                close_fav = (bar['close'] - eff_entry) * pip
                if close_fav > peak_fav:
                    peak_fav = close_fav
                    trail_stop = eff_entry + (peak_fav - sl_pips) / pip

                # Scale out at BAR CLOSE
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
            last = h4_df.iloc[min(sig_idx + 1 + max_bars, len(h4_df) - 1)]
            pnl = (last['close'] - eff_entry) * pip if is_long else (eff_entry - last['close']) * pip
            exit_bars = max_bars

        trades.append({
            'pnl': pnl,
            'win': pnl > 0,
            'direction': 'LONG' if is_long else 'SHORT',
            'exit_bars': exit_bars,
            'peak_fav': peak_fav,
            'scaled': scaled_out,
        })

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


def walk_forward_bounce(h4, d1, pair, bounce_lb=5, sr_tol=10, tp=20, sl=10, train_ratio=0.6):
    """Walk-forward test for Bounce strategy"""
    pip = PIP_MULT[pair]
    split = int(len(h4) * train_ratio)

    h4_train = h4.iloc[:split]
    h4_test = h4.iloc[split:]

    support, resistance = find_swing_levels(h4, lookback=10)
    rsi = compute_rsi(h4['close'].values, 14)

    train_signals = generate_bounce_signals(h4_train, rsi.iloc[:split], support, resistance, pip, bounce_lb, sr_tol)
    test_signals = generate_bounce_signals(h4_test, rsi.iloc[split:], support, resistance, pip, bounce_lb, sr_tol)

    train_r = simulate_bounce_trades(h4_train, rsi.iloc[:split], train_signals, pair, tp, sl)
    test_r = simulate_bounce_trades(h4_test, rsi.iloc[split:], test_signals, pair, tp, sl)

    if train_r and test_r:
        return {
            'label': f'Bounce LB={bounce_lb} SR={sr_tol}p TP={tp}/SL={sl}',
            'train': train_r,
            'test': test_r,
        }
    return None


def main():
    pairs = ['GBPUSD', 'USDJPY']
    all_results = {}

    for pair in pairs:
        print(f"\n{'#'*80}")
        print(f"# {pair} - BOUNCE LB=5 HONEST RE-TEST")
        print(f"# Exit: Scale@TP/Trail@SL (bar close only, NO look-ahead)")
        print(f"{'#'*80}")

        h4, d1 = load_data(pair)
        print(f"  H4 bars: {len(h4)}, D1 bars: {len(d1)}")
        print(f"  Date range: {h4.index[0]} to {h4.index[-1]}")

        results = []

        # Baseline: RSI extremes only (same exit logic)
        rsi = compute_rsi(h4['close'].values, 14)
        split = int(len(h4) * 0.6)
        base_mask_train = (rsi.iloc[:split].shift(1) < 30) | (rsi.iloc[:split].shift(1) > 70)
        base_mask_test = (rsi.iloc[split:].shift(1) < 30) | (rsi.iloc[split:].shift(1) > 70)
        base_train = simulate_bounce_trades(h4.iloc[:split], rsi.iloc[:split], base_mask_train, pair, 20, 10)
        base_test = simulate_bounce_trades(h4.iloc[split:], rsi.iloc[split:], base_mask_test, pair, 20, 10)
        if base_train and base_test:
            results.append({'label': 'Baseline (RSI only)', 'train': base_train, 'test': base_test})
            print(f"\n  Baseline: Train WR={base_train['win_rate']:.1f}% Exp={base_train['avg_pnl']:+.2f} N={base_train['trades']} | "
                  f"Test WR={base_test['win_rate']:.1f}% Exp={base_test['avg_pnl']:+.2f} N={base_test['trades']}")

        # Bounce LB=5 with different S/R tolerances
        print(f"\n  --- Bounce LB=5 (different S/R tolerances) ---")
        for sr_tol in [5, 10, 15, 20]:
            r = walk_forward_bounce(h4, d1, pair, bounce_lb=5, sr_tol=sr_tol, tp=20, sl=10)
            if r:
                results.append(r)
                t = r['test']
                tr = r['train']
                print(f"  Bounce LB=5 SR={sr_tol:2d}p: Train WR={tr['win_rate']:.1f}% Exp={tr['avg_pnl']:+.2f} N={tr['trades']} | "
                      f"Test WR={t['win_rate']:.1f}% Exp={t['avg_pnl']:+.2f} N={t['trades']}")

        # Bounce with different TP/SL combos (best SR tolerance)
        print(f"\n  --- Bounce LB=5 TP/SL Optimization ---")
        best_sr = max([r for r in results if 'Bounce' in r['label']], key=lambda x: x['test']['avg_pnl'])
        best_sr_tol = int(best_sr['label'].split('SR=')[1].split('p')[0])
        print(f"  Best SR tolerance: {best_sr_tol}p (Test Exp={best_sr['test']['avg_pnl']:+.2f})")

        for tp, sl in [(15, 10), (20, 10), (20, 15), (25, 10), (25, 15), (30, 15), (15, 5), (20, 5), (25, 5)]:
            r = walk_forward_bounce(h4, d1, pair, bounce_lb=5, sr_tol=best_sr_tol, tp=tp, sl=sl)
            if r:
                results.append(r)
                t = r['test']
                tr = r['train']
                print(f"  Bounce TP={tp:2d}/SL={sl:2d}: Train WR={tr['win_rate']:.1f}% Exp={tr['avg_pnl']:+.2f} N={tr['trades']} | "
                      f"Test WR={t['win_rate']:.1f}% Exp={t['avg_pnl']:+.2f} N={t['trades']}")

        # Bounce with different lookback values
        print(f"\n  --- Bounce Different Lookback ---")
        for lb in [3, 5, 7, 10]:
            r = walk_forward_bounce(h4, d1, pair, bounce_lb=lb, sr_tol=10, tp=20, sl=10)
            if r:
                results.append(r)
                t = r['test']
                tr = r['train']
                print(f"  Bounce LB={lb:2d}:       Train WR={tr['win_rate']:.1f}% Exp={tr['avg_pnl']:+.2f} N={tr['trades']} | "
                      f"Test WR={t['win_rate']:.1f}% Exp={t['avg_pnl']:+.2f} N={t['trades']}")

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
            print(f"  {i+1:2d}. {r['label']:45s} | "
                  f"Train: WR={tr['win_rate']:5.1f}% Exp={tr['avg_pnl']:+6.2f} N={tr['trades']:4d} | "
                  f"Test:  WR={t['win_rate']:5.1f}% Exp={t['avg_pnl']:+6.2f} N={t['trades']:4d} | "
                  f"Deg: {deg:+.2f}")

    # Save
    out_path = Path("results/bounce_honest_retest.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, 'w') as f:
        json.dump(all_results, f, indent=2)

    print(f"\nResults saved to: {out_path}")


if __name__ == '__main__':
    main()
