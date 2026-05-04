#!/usr/bin/env python3
"""
Rigorous Post-Signal Price Path Analysis
Tracks what actually happens after RSI extreme signals:
- Max Favorable Excursion (MFE): best price reached
- Max Adverse Excursion (MAE): worst price reached
- Time to reach MFE/MAE
- Optimal exit strategies
"""

import pandas as pd
import numpy as np
from pathlib import Path
from itertools import product
import json

DATA_DIR = Path("statistical_arbitrage/data")

SPREAD = {'GBPUSD': 1.5, 'USDJPY': 1.3}
PIP_MULT = {'GBPUSD': 10000, 'USDJPY': 100}


def load_data(pair):
    h4_path = DATA_DIR / pair / "ohlcv" / f"{pair}-H4-COMBINED.csv"
    d1_path = DATA_DIR / pair / "ohlcv" / f"{pair}-D1-COMBINED.csv"

    def parse(raw_path):
        raw = pd.read_csv(raw_path)
        cols = list(raw.columns)
        df = pd.DataFrame()
        df['open'] = raw[cols[1]].astype(float)
        df['high'] = raw[cols[3]].astype(float)
        df['low'] = raw[cols[5]].astype(float)
        df['close'] = raw[cols[7]].astype(float)
        df.index = pd.to_datetime(raw[cols[0]])
        df.sort_index(inplace=True)
        return df

    return parse(h4_path), parse(d1_path)


def compute_rsi(closes, period=14):
    df = pd.Series(closes)
    delta = df.diff()
    gain = delta.where(delta > 0, 0).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss
    return 100 - (100 / (1 + rs))


def analyze_price_paths(h4, rsi, pair, max_bars=20):
    """
    For every RSI extreme signal, track what happens:
    - MFE: max favorable excursion (best price reached)
    - MAE: max adverse excursion (worst price reached)
    - Bars to MFE, bars to MAE
    - Did price hit X pips profit before Y pips loss?
    """
    pip = PIP_MULT[pair]
    spread = SPREAD[pair]

    signals = []
    for i in range(1, len(h4) - 1):
        prev_rsi = rsi.iloc[i - 1]
        if prev_rsi < 30 or prev_rsi > 70:
            signals.append(i)

    results = []
    for sig_idx in signals:
        if sig_idx + 1 >= len(h4):
            continue

        entry_bar = h4.iloc[sig_idx + 1]
        entry_price = entry_bar['open']
        is_long = rsi.iloc[sig_idx - 1] < 30

        # Effective entry with spread
        eff_entry = entry_price + spread / pip if is_long else entry_price - spread / pip

        mfe_pips = 0
        mae_pips = 0
        bars_to_mfe = 0
        bars_to_mae = 0

        # Track cumulative moves
        peak_price = eff_entry
        trough_price = eff_entry

        for j in range(1, min(max_bars + 1, len(h4) - sig_idx - 1)):
            bar = h4.iloc[sig_idx + 1 + j]

            if is_long:
                # Favorable = price goes up
                favorable = (bar['high'] - eff_entry) * pip
                adverse = (eff_entry - bar['low']) * pip
            else:
                # Favorable = price goes down
                favorable = (eff_entry - bar['low']) * pip
                adverse = (bar['high'] - eff_entry) * pip

            if favorable > mfe_pips:
                mfe_pips = favorable
                bars_to_mfe = j
            if adverse > mae_pips:
                mae_pips = adverse
                bars_to_mae = j

        # Record results
        results.append({
            'sig_idx': sig_idx,
            'direction': 'LONG' if is_long else 'SHORT',
            'entry': entry_price,
            'rsi': rsi.iloc[sig_idx - 1],
            'mfe_pips': mfe_pips,
            'mae_pips': mae_pips,
            'bars_to_mfe': bars_to_mfe,
            'bars_to_mae': bars_to_mae,
            'net_move': mfe_pips - mae_pips,
        })

    return pd.DataFrame(results)


def test_exit_strategies(trades_df, pair):
    """
    Test multiple exit strategies on the same trade set:
    1. Fixed TP/SL (various combos)
    2. Trailing stop
    3. Time-based exit
    4. Partial exit (scale out)
    5. ATR-based exit
    6. MFE-based exit (exit at X% of max favorable)
    """
    pip = PIP_MULT[pair]
    h4_path = DATA_DIR / pair / "ohlcv" / f"{pair}-H4-COMBINED.csv"
    raw = pd.read_csv(h4_path)
    cols = list(raw.columns)
    h4 = pd.DataFrame()
    h4['open'] = raw[cols[1]].astype(float)
    h4['high'] = raw[cols[3]].astype(float)
    h4['low'] = raw[cols[5]].astype(float)
    h4['close'] = raw[cols[7]].astype(float)
    h4.index = pd.to_datetime(raw[cols[0]])
    h4.sort_index(inplace=True)

    spread = SPREAD[pair]
    max_bars = 20

    strategies = {}

    # Strategy 1: Fixed TP/SL combos
    fixed_combos = [
        (10, 10), (15, 10), (20, 10), (20, 15), (25, 10), (25, 15),
        (30, 10), (30, 15), (30, 20), (15, 5), (20, 5), (25, 5),
        (30, 5), (10, 5), (12, 5), (15, 8), (20, 8), (25, 8),
    ]

    for tp, sl in fixed_combos:
        wins = 0
        losses = 0
        no_hit = 0
        total_pnl = 0
        bars_list = []

        for _, t in trades_df.iterrows():
            sig_idx = t['sig_idx']
            is_long = t['direction'] == 'LONG'
            entry_price = t['entry']
            eff_entry = entry_price + spread / pip if is_long else entry_price - spread / pip

            tp_price = eff_entry + tp / pip if is_long else eff_entry - tp / pip
            sl_price = eff_entry - sl / pip if is_long else eff_entry + sl / pip

            hit = False
            for j in range(1, min(max_bars + 1, len(h4) - sig_idx - 1)):
                bar = h4.iloc[sig_idx + 1 + j]
                if is_long:
                    if bar['high'] >= tp_price:
                        wins += 1
                        total_pnl += tp
                        bars_list.append(j)
                        hit = True
                        break
                    if bar['low'] <= sl_price:
                        losses += 1
                        total_pnl -= sl
                        bars_list.append(j)
                        hit = True
                        break
                else:
                    if bar['low'] <= tp_price:
                        wins += 1
                        total_pnl += tp
                        bars_list.append(j)
                        hit = True
                        break
                    if bar['high'] >= sl_price:
                        losses += 1
                        total_pnl -= sl
                        bars_list.append(j)
                        hit = True
                        break
            if not hit:
                no_hit += 1

            total = wins + losses
            if total > 0:
                strategies[f'Fixed TP={tp}/SL={sl}'] = {
                    'type': 'fixed',
                    'trades': total,
                    'no_hit': no_hit,
                    'wins': wins,
                    'losses': losses,
                    'win_rate': wins / total * 100,
                    'avg_pnl': total_pnl / total,
                    'total_pnl': total_pnl,
                    'avg_bars': np.mean(bars_list) if bars_list else 0,
                }

    # Strategy 2: Trailing Stop
    for trail_pips in [10, 15, 20, 25, 30]:
        wins = 0
        losses = 0
        no_hit = 0
        total_pnl = 0
        bars_list = []

        for _, t in trades_df.iterrows():
            sig_idx = t['sig_idx']
            is_long = t['direction'] == 'LONG'
            entry_price = t['entry']
            eff_entry = entry_price + spread / pip if is_long else entry_price - spread / pip

            # Initial SL at entry (break even after move)
            if is_long:
                trail_stop = eff_entry - trail_pips / pip
            else:
                trail_stop = eff_entry + trail_pips / pip

            hit = False
            peak_favorable = 0

            for j in range(1, min(max_bars + 1, len(h4) - sig_idx - 1)):
                bar = h4.iloc[sig_idx + 1 + j]

                if is_long:
                    current_fav = (bar['high'] - eff_entry) * pip
                    if current_fav > peak_favorable:
                        peak_favorable = current_fav
                        trail_stop = eff_entry + (peak_favorable - trail_pips) / pip

                    if bar['low'] <= trail_stop:
                        exit_pips = (trail_stop - eff_entry) * pip
                        if exit_pips > 0:
                            wins += 1
                        else:
                            losses += 1
                        total_pnl += exit_pips
                        bars_list.append(j)
                        hit = True
                        break
                else:
                    current_fav = (eff_entry - bar['low']) * pip
                    if current_fav > peak_favorable:
                        peak_favorable = current_fav
                        trail_stop = eff_entry - (peak_favorable - trail_pips) / pip

                    if bar['high'] >= trail_stop:
                        exit_pips = (eff_entry - trail_stop) * pip
                        if exit_pips > 0:
                            wins += 1
                        else:
                            losses += 1
                        total_pnl += exit_pips
                        bars_list.append(j)
                        hit = True
                        break

            if not hit:
                # Exit at close of last bar
                last_bar = h4.iloc[min(sig_idx + 1 + max_bars, len(h4) - 1)]
                if is_long:
                    exit_pips = (last_bar['close'] - eff_entry) * pip
                else:
                    exit_pips = (eff_entry - last_bar['close']) * pip
                if exit_pips > 0:
                    wins += 1
                else:
                    losses += 1
                total_pnl += exit_pips
                no_hit += 1

            total = wins + losses
            if total > 0:
                strategies[f'Trailing {trail_pips}p'] = {
                    'type': 'trailing',
                    'trades': total,
                    'no_hit': no_hit,
                    'wins': wins,
                    'losses': losses,
                    'win_rate': wins / total * 100,
                    'avg_pnl': total_pnl / total,
                    'total_pnl': total_pnl,
                    'avg_bars': np.mean(bars_list) if bars_list else 0,
                }

    # Strategy 3: Partial Exit (scale out 50% at X, let rest run with trailing)
    for scale_at, trail in [(10, 15), (15, 20), (20, 15), (20, 25)]:
        wins = 0
        losses = 0
        no_hit = 0
        total_pnl = 0
        bars_list = []

        for _, t in trades_df.iterrows():
            sig_idx = t['sig_idx']
            is_long = t['direction'] == 'LONG'
            entry_price = t['entry']
            eff_entry = entry_price + spread / pip if is_long else entry_price - spread / pip

            sl_price = eff_entry - 10 / pip if is_long else eff_entry + 10 / pip
            scaled_out = False
            first_exit_pnl = 0
            peak_fav = 0
            trail_stop = eff_entry - 15 / pip if is_long else eff_entry + 15 / pip

            hit = False
            for j in range(1, min(max_bars + 1, len(h4) - sig_idx - 1)):
                bar = h4.iloc[sig_idx + 1 + j]

                if is_long:
                    current_fav = (bar['high'] - eff_entry) * pip
                    if current_fav > peak_fav:
                        peak_fav = current_fav
                        trail_stop = eff_entry + (peak_fav - trail) / pip

                    if not scaled_out and current_fav >= scale_at:
                        first_exit_pnl = scale_at * 0.5
                        scaled_out = True

                    if bar['low'] <= trail_stop:
                        exit_pips = (trail_stop - eff_entry) * pip
                        if scaled_out:
                            total_pnl += first_exit_pnl + exit_pips * 0.5
                        else:
                            total_pnl += exit_pips
                        if total_pnl > 0:
                            wins += 1
                        else:
                            losses += 1
                        bars_list.append(j)
                        hit = True
                        break
                else:
                    current_fav = (eff_entry - bar['low']) * pip
                    if current_fav > peak_fav:
                        peak_fav = current_fav
                        trail_stop = eff_entry - (peak_fav - trail) / pip

                    if not scaled_out and current_fav >= scale_at:
                        first_exit_pnl = scale_at * 0.5
                        scaled_out = True

                    if bar['high'] >= trail_stop:
                        exit_pips = (eff_entry - trail_stop) * pip
                        if scaled_out:
                            total_pnl += first_exit_pnl + exit_pips * 0.5
                        else:
                            total_pnl += exit_pips
                        if total_pnl > 0:
                            wins += 1
                        else:
                            losses += 1
                        bars_list.append(j)
                        hit = True
                        break

            if not hit:
                no_hit += 1

            total = wins + losses
            if total > 0:
                strategies[f'Scale@{scale_at}/Trail@{trail}'] = {
                    'type': 'partial',
                    'trades': total,
                    'no_hit': no_hit,
                    'wins': wins,
                    'losses': losses,
                    'win_rate': wins / total * 100,
                    'avg_pnl': total_pnl / total,
                    'total_pnl': total_pnl,
                    'avg_bars': np.mean(bars_list) if bars_list else 0,
                }

    # Strategy 4: Time-based exit (exit after N bars at market)
    for n_bars in [3, 5, 8, 12]:
        wins = 0
        losses = 0
        total_pnl = 0

        for _, t in trades_df.iterrows():
            sig_idx = t['sig_idx']
            is_long = t['direction'] == 'LONG'
            entry_price = t['entry']
            eff_entry = entry_price + spread / pip if is_long else entry_price - spread / pip

            exit_idx = min(sig_idx + 1 + n_bars, len(h4) - 1)
            exit_bar = h4.iloc[exit_idx]

            if is_long:
                pnl = (exit_bar['close'] - eff_entry) * pip
            else:
                pnl = (eff_entry - exit_bar['close']) * pip

            total_pnl += pnl
            if pnl > 0:
                wins += 1
            else:
                losses += 1

        total = wins + losses
        if total > 0:
            strategies[f'Time Exit {n_bars} bars'] = {
                'type': 'time',
                'trades': total,
                'no_hit': 0,
                'wins': wins,
                'losses': losses,
                'win_rate': wins / total * 100,
                'avg_pnl': total_pnl / total,
                'total_pnl': total_pnl,
                'avg_bars': n_bars,
            }

    # Strategy 5: MFE capture (exit at X% of max favorable excursion)
    for mfe_pct in [0.3, 0.5, 0.7]:
        wins = 0
        losses = 0
        total_pnl = 0
        bars_list = []

        for _, t in trades_df.iterrows():
            sig_idx = t['sig_idx']
            is_long = t['direction'] == 'LONG'
            entry_price = t['entry']
            eff_entry = entry_price + spread / pip if is_long else entry_price - spread / pip

            target_mfe = t['mfe_pips'] * mfe_pct
            if target_mfe < 3:
                continue

            hit = False
            for j in range(1, min(max_bars + 1, len(h4) - sig_idx - 1)):
                bar = h4.iloc[sig_idx + 1 + j]
                if is_long:
                    current = (bar['high'] - eff_entry) * pip
                    if current >= target_mfe:
                        total_pnl += target_mfe
                        wins += 1
                        bars_list.append(j)
                        hit = True
                        break
                    if bar['low'] <= eff_entry - 10 / pip:
                        total_pnl -= 10
                        losses += 1
                        bars_list.append(j)
                        hit = True
                        break
                else:
                    current = (eff_entry - bar['low']) * pip
                    if current >= target_mfe:
                        total_pnl += target_mfe
                        wins += 1
                        bars_list.append(j)
                        hit = True
                        break
                    if bar['high'] >= eff_entry + 10 / pip:
                        total_pnl -= 10
                        losses += 1
                        bars_list.append(j)
                        hit = True
                        break

            if not hit:
                last_bar = h4.iloc[min(sig_idx + 1 + max_bars, len(h4) - 1)]
                if is_long:
                    pnl = (last_bar['close'] - eff_entry) * pip
                else:
                    pnl = (eff_entry - last_bar['close']) * pip
                total_pnl += pnl
                if pnl > 0:
                    wins += 1
                else:
                    losses += 1

            total = wins + losses
            if total > 0:
                strategies[f'MFE {mfe_pct*100:.0f}% capture'] = {
                    'type': 'mfe_capture',
                    'trades': total,
                    'no_hit': 0,
                    'wins': wins,
                    'losses': losses,
                    'win_rate': wins / total * 100,
                    'avg_pnl': total_pnl / total,
                    'total_pnl': total_pnl,
                    'avg_bars': np.mean(bars_list) if bars_list else 0,
                }

    return strategies


def main():
    pairs = ['GBPUSD', 'USDJPY']
    all_results = {}

    for pair in pairs:
        print(f"\n{'='*80}")
        print(f"{pair} - PRICE PATH ANALYSIS")
        print(f"{'='*80}")

        h4, d1 = load_data(pair)
        rsi = compute_rsi(h4['close'].values, 14)

        # Analyze price paths
        print(f"\n--- Price Path Analysis (all RSI extremes) ---")
        paths = analyze_price_paths(h4, rsi, pair, max_bars=20)

        long_paths = paths[paths['direction'] == 'LONG']
        short_paths = paths[paths['direction'] == 'SHORT']

        print(f"\n  Total signals: {len(paths)}")
        print(f"  LONG signals:  {len(long_paths)}")
        print(f"  SHORT signals: {len(short_paths)}")

        print(f"\n  Max Favorable Excursion (MFE):")
        print(f"    LONG  - Mean: {long_paths['mfe_pips'].mean():.1f} pips, Median: {long_paths['mfe_pips'].median():.1f}")
        print(f"    SHORT - Mean: {short_paths['mfe_pips'].mean():.1f} pips, Median: {short_paths['mfe_pips'].median():.1f}")

        print(f"\n  Max Adverse Excursion (MAE):")
        print(f"    LONG  - Mean: {long_paths['mae_pips'].mean():.1f} pips, Median: {long_paths['mae_pips'].median():.1f}")
        print(f"    SHORT - Mean: {short_paths['mae_pips'].mean():.1f} pips, Median: {short_paths['mae_pips'].median():.1f}")

        print(f"\n  Bars to MFE:")
        print(f"    LONG  - Mean: {long_paths['bars_to_mfe'].mean():.1f}, Median: {long_paths['bars_to_mfe'].median():.1f}")
        print(f"    SHORT - Mean: {short_paths['bars_to_mfe'].mean():.1f}, Median: {short_paths['bars_to_mfe'].median():.1f}")

        # MFE distribution
        print(f"\n  MFE Distribution (% of trades that reached X pips favorable):")
        for threshold in [5, 10, 15, 20, 25, 30, 40, 50]:
            pct = (paths['mfe_pips'] >= threshold).sum() / len(paths) * 100
            print(f"    >= {threshold:2d} pips: {pct:.1f}%")

        # MAE distribution
        print(f"\n  MAE Distribution (% of trades that suffered X pips adverse):")
        for threshold in [5, 10, 15, 20]:
            pct = (paths['mae_pips'] >= threshold).sum() / len(paths) * 100
            print(f"    >= {threshold:2d} pips: {pct:.1f}%")

        # Test exit strategies
        print(f"\n--- Exit Strategy Comparison ---")
        strategies = test_exit_strategies(paths, pair)

        # Sort by expectancy
        sorted_strats = sorted(strategies.items(), key=lambda x: x[1]['avg_pnl'], reverse=True)

        print(f"\n  Strategy                              | Trades | Win%  | Avg P/L | Total P/L")
        print(f"  {'-'*80}")
        for name, s in sorted_strats[:25]:
            print(f"  {name:36s} | {s['trades']:6d} | {s['win_rate']:5.1f}% | {s['avg_pnl']:+8.2f} | {s['total_pnl']:+10.1f}")

        all_results[pair] = {
            'path_stats': {
                'total_signals': len(paths),
                'long_signals': len(long_paths),
                'short_signals': len(short_paths),
                'long_mfe_mean': long_paths['mfe_pips'].mean(),
                'long_mfe_median': long_paths['mfe_pips'].median(),
                'short_mfe_mean': short_paths['mfe_pips'].mean(),
                'short_mfe_median': short_paths['mfe_pips'].median(),
                'long_mae_mean': long_paths['mae_pips'].mean(),
                'short_mae_mean': short_paths['mae_pips'].mean(),
                'long_bars_to_mfe': long_paths['bars_to_mfe'].mean(),
                'short_bars_to_mfe': short_paths['bars_to_mfe'].mean(),
            },
            'strategies': {k: {kk: vv for kk, vv in v.items()} for k, v in sorted_strats[:15]},
        }

    # Save
    out_path = Path("results/price_path_analysis.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, 'w') as f:
        json.dump(all_results, f, indent=2)

    print(f"\n{'='*80}")
    print(f"Results saved to: {out_path}")


if __name__ == '__main__':
    main()
