#!/usr/bin/env python3
"""
RIGOROUS VALIDATION - Find the bugs in the "too good to be true" results.

The Scale@20/Trail@15 strategy showing 99.5-100% win rate is suspicious.
This script systematically checks for:
1. Look-ahead bias in trailing stop logic
2. Incorrect spread accounting
3. Missing trades (no_hit exclusion)
4. Unrealistic fill assumptions
5. Overfitting to historical data
"""

import pandas as pd
import numpy as np
from pathlib import Path
import json

DATA_DIR = Path("statistical_arbitrage/data")
SPREAD = {'GBPUSD': 1.5, 'USDJPY': 1.3}
PIP_MULT = {'GBPUSD': 10000, 'USDJPY': 100}


def load_data(pair):
    h4_path = DATA_DIR / pair / "ohlcv" / f"{pair}-H4-COMBINED.csv"
    raw = pd.read_csv(h4_path)
    cols = list(raw.columns)
    df = pd.DataFrame()
    df['open'] = raw[cols[1]].astype(float)
    df['high'] = raw[cols[3]].astype(float)
    df['low'] = raw[cols[5]].astype(float)
    df['close'] = raw[cols[7]].astype(float)
    df.index = pd.to_datetime(raw[cols[0]])
    df.sort_index(inplace=True)
    return df


def compute_rsi(closes, period=14):
    df = pd.Series(closes)
    delta = df.diff()
    gain = delta.where(delta > 0, 0).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss
    return 100 - (100 / (1 + rs))


def debug_scale_trail(pair, scale_pips=20, trail_pips=15, max_bars=20):
    """
    DEBUG: Trace through Scale@20/Trail@15 trade by trade.
    Show exactly what happens for each signal.
    """
    pip = PIP_MULT[pair]
    spread = SPREAD[pair]
    h4 = load_data(pair)
    rsi = compute_rsi(h4['close'].values, 14)

    print(f"\n{'='*80}")
    print(f"{pair} - DEBUG Scale@{scale_pips}/Trail@{trail_pips}")
    print(f"{'='*80}")

    # Find signals
    signals = []
    for i in range(1, len(h4) - 1):
        prev_rsi = rsi.iloc[i - 1]
        if prev_rsi < 30 or prev_rsi > 70:
            signals.append(i)

    print(f"  Total signals: {len(signals)}")

    wins = 0
    losses = 0
    no_hit = 0
    total_pnl = 0
    trade_details = []

    for sig_idx in signals:
        if sig_idx + 1 >= len(h4):
            continue

        entry_bar = h4.iloc[sig_idx + 1]
        entry_price = entry_bar['open']
        is_long = rsi.iloc[sig_idx - 1] < 30
        eff_entry = entry_price + spread / pip if is_long else entry_price - spread / pip

        sl_price = eff_entry - 10 / pip if is_long else eff_entry + 10 / pip
        scaled_out = False
        first_exit_pnl = 0
        peak_fav = 0
        trail_stop = eff_entry - trail_pips / pip if is_long else eff_entry + trail_pips / pip

        hit = False
        exit_bar_idx = None
        exit_type = None

        for j in range(1, min(max_bars + 1, len(h4) - sig_idx - 1)):
            bar = h4.iloc[sig_idx + 1 + j]

            if is_long:
                current_fav = (bar['high'] - eff_entry) * pip
                if current_fav > peak_fav:
                    peak_fav = current_fav
                    trail_stop = eff_entry + (peak_fav - trail_pips) / pip

                if not scaled_out and current_fav >= scale_pips:
                    first_exit_pnl = scale_pips * 0.5
                    scaled_out = True

                # Check if SL hit
                if bar['low'] <= sl_price:
                    exit_pips = (sl_price - eff_entry) * pip
                    pnl = exit_pips
                    hit = True
                    exit_bar_idx = j
                    exit_type = 'SL'
                    break

                # Check if trailing stop hit
                if bar['low'] <= trail_stop:
                    exit_pips = (trail_stop - eff_entry) * pip
                    if scaled_out:
                        pnl = first_exit_pnl + exit_pips * 0.5
                    else:
                        pnl = exit_pips
                    hit = True
                    exit_bar_idx = j
                    exit_type = 'TRAIL'
                    break
            else:
                current_fav = (eff_entry - bar['low']) * pip
                if current_fav > peak_fav:
                    peak_fav = current_fav
                    trail_stop = eff_entry - (peak_fav - trail_pips) / pip

                if not scaled_out and current_fav >= scale_pips:
                    first_exit_pnl = scale_pips * 0.5
                    scaled_out = True

                if bar['high'] >= sl_price:
                    exit_pips = (eff_entry - sl_price) * pip
                    pnl = exit_pips
                    hit = True
                    exit_bar_idx = j
                    exit_type = 'SL'
                    break

                if bar['high'] >= trail_stop:
                    exit_pips = (eff_entry - trail_stop) * pip
                    if scaled_out:
                        pnl = first_exit_pnl + exit_pips * 0.5
                    else:
                        pnl = exit_pips
                    hit = True
                    exit_bar_idx = j
                    exit_type = 'TRAIL'
                    break

        if not hit:
            # Exit at close of last bar
            last_idx = min(sig_idx + 1 + max_bars, len(h4) - 1)
            last_bar = h4.iloc[last_idx]
            if is_long:
                pnl = (last_bar['close'] - eff_entry) * pip
            else:
                pnl = (eff_entry - last_bar['close']) * pip
            no_hit += 1
            exit_type = 'TIMEOUT'
            exit_bar_idx = max_bars

        if pnl > 0:
            wins += 1
        else:
            losses += 1
        total_pnl += pnl

        trade_details.append({
            'sig': sig_idx,
            'dir': 'L' if is_long else 'S',
            'entry': entry_price,
            'rsi': rsi.iloc[sig_idx - 1],
            'pnl': pnl,
            'exit': exit_type,
            'bars': exit_bar_idx,
            'scaled': scaled_out,
            'peak_fav': peak_fav,
        })

    total = wins + losses
    print(f"\n  Results: {total} trades, {wins} wins, {losses} losses, {no_hit} timeout")
    print(f"  Win rate: {wins/total*100:.1f}%")
    print(f"  Avg P/L: {total_pnl/total:+.2f} pips")
    print(f"  Total P/L: {total_pnl:+.1f} pips")

    # Show losing trades in detail
    losing = [t for t in trade_details if t['pnl'] <= 0]
    print(f"\n  Losing trades ({len(losing)}):")
    for t in losing[:20]:
        print(f"    {t['dir']} RSI={t['rsi']:.1f} entry={t['entry']:.5f} "
              f"pnl={t['pnl']:+.2f} exit={t['exit']} bars={t['bars']} "
              f"peak_fav={t['peak_fav']:.1f} scaled={t['scaled']}")

    # Show trades that didn't scale out
    no_scale = [t for t in trade_details if not t['scaled']]
    print(f"\n  Trades that NEVER scaled out ({len(no_scale)}):")
    for t in no_scale[:10]:
        print(f"    {t['dir']} RSI={t['rsi']:.1f} pnl={t['pnl']:+.2f} "
              f"exit={t['exit']} peak_fav={t['peak_fav']:.1f}")

    # Distribution of peak favorable
    all_peak = [t['peak_fav'] for t in trade_details]
    print(f"\n  Peak Favorable Distribution:")
    print(f"    Mean: {np.mean(all_peak):.1f}, Median: {np.median(all_peak):.1f}")
    print(f"    Min: {np.min(all_peak):.1f}, Max: {np.max(all_peak):.1f}")
    print(f"    < 20 pips: {sum(1 for p in all_peak if p < 20)} ({sum(1 for p in all_peak if p < 20)/len(all_peak)*100:.1f}%)")

    return trade_details


def test_with_realistic_fills(pair, scale_pips=20, trail_pips=15, max_bars=20):
    """
    Test with more realistic fill assumptions:
    1. Spread on BOTH entry and exit
    2. Slippage (1 pip)
    3. Trailing stop can only move at bar close (not intra-bar)
    4. Initial stop loss is mandatory
    """
    pip = PIP_MULT[pair]
    spread = SPREAD[pair]
    slippage = 1.0  # 1 pip slippage
    h4 = load_data(pair)
    rsi = compute_rsi(h4['close'].values, 14)

    signals = []
    for i in range(1, len(h4) - 1):
        prev_rsi = rsi.iloc[i - 1]
        if prev_rsi < 30 or prev_rsi > 70:
            signals.append(i)

    wins = 0
    losses = 0
    no_hit = 0
    total_pnl = 0

    for sig_idx in signals:
        if sig_idx + 1 >= len(h4):
            continue

        entry_bar = h4.iloc[sig_idx + 1]
        entry_price = entry_bar['open']
        is_long = rsi.iloc[sig_idx - 1] < 30

        # Entry with spread + slippage
        if is_long:
            eff_entry = entry_price + (spread + slippage) / pip
        else:
            eff_entry = entry_price - (spread + slippage) / pip

        # Initial SL at 10 pips
        sl_price = eff_entry - 10 / pip if is_long else eff_entry + 10 / pip

        scaled_out = False
        first_exit_pnl = 0
        peak_fav = 0
        trail_stop = eff_entry - trail_pips / pip if is_long else eff_entry + trail_pips / pip

        hit = False

        for j in range(1, min(max_bars + 1, len(h4) - sig_idx - 1)):
            bar = h4.iloc[sig_idx + 1 + j]

            if is_long:
                # Check SL first (worst case fill)
                if bar['low'] <= sl_price:
                    exit_price = sl_price - slippage / pip  # Slippage on stop
                    pnl = (exit_price - eff_entry) * pip
                    losses += 1
                    total_pnl += pnl
                    hit = True
                    break

                # Check trailing stop
                if bar['low'] <= trail_stop:
                    exit_price = trail_stop - slippage / pip
                    pnl = (exit_price - eff_entry) * pip
                    if scaled_out:
                        pnl = first_exit_pnl + pnl * 0.5
                    if pnl > 0:
                        wins += 1
                    else:
                        losses += 1
                    total_pnl += pnl
                    hit = True
                    break

                # Update trailing stop at bar close (not intra-bar)
                bar_close_fav = (bar['close'] - eff_entry) * pip
                if bar_close_fav > peak_fav:
                    peak_fav = bar_close_fav
                    trail_stop = eff_entry + (peak_fav - trail_pips) / pip

                # Scale out at close
                if not scaled_out and bar_close_fav >= scale_pips:
                    first_exit_pnl = (scale_pips - slippage) * 0.5  # Slippage on scale
                    scaled_out = True
            else:
                if bar['high'] >= sl_price:
                    exit_price = sl_price + slippage / pip
                    pnl = (eff_entry - exit_price) * pip
                    losses += 1
                    total_pnl += pnl
                    hit = True
                    break

                if bar['high'] >= trail_stop:
                    exit_price = trail_stop + slippage / pip
                    pnl = (eff_entry - exit_price) * pip
                    if scaled_out:
                        pnl = first_exit_pnl + pnl * 0.5
                    if pnl > 0:
                        wins += 1
                    else:
                        losses += 1
                    total_pnl += pnl
                    hit = True
                    break

                bar_close_fav = (eff_entry - bar['close']) * pip
                if bar_close_fav > peak_fav:
                    peak_fav = bar_close_fav
                    trail_stop = eff_entry - (peak_fav - trail_pips) / pip

                if not scaled_out and bar_close_fav >= scale_pips:
                    first_exit_pnl = (scale_pips - slippage) * 0.5
                    scaled_out = True

        if not hit:
            last_bar = h4.iloc[min(sig_idx + 1 + max_bars, len(h4) - 1)]
            if is_long:
                pnl = (last_bar['close'] - eff_entry - slippage / pip) * pip
            else:
                pnl = (eff_entry - last_bar['close'] - slippage / pip) * pip
            if pnl > 0:
                wins += 1
            else:
                losses += 1
            total_pnl += pnl
            no_hit += 1

    total = wins + losses
    print(f"\n  REALISTIC FILL TEST (spread + 1 pip slippage + close-based trailing):")
    print(f"  Trades: {total}, Wins: {wins}, Losses: {losses}, Timeout: {no_hit}")
    print(f"  Win rate: {wins/total*100:.1f}%")
    print(f"  Avg P/L: {total_pnl/total:+.2f} pips")
    print(f"  Total P/L: {total_pnl:+.1f} pips")


def test_walk_forward(pair, scale_pips=20, trail_pips=15):
    """
    Walk-forward test:
    1. Optimize scale/trail params on first 60%
    2. Test on last 40%
    """
    pip = PIP_MULT[pair]
    spread = SPREAD[pair]
    h4 = load_data(pair)
    rsi = compute_rsi(h4['close'].values, 14)

    split = int(len(h4) * 0.6)

    def run_test(h4_subset, rsi_subset, label):
        signals = []
        for i in range(1, len(h4_subset) - 1):
            prev_rsi = rsi_subset.iloc[i - 1]
            if prev_rsi < 30 or prev_rsi > 70:
                signals.append(i)

        wins = 0
        losses = 0
        total_pnl = 0

        for sig_idx in signals:
            if sig_idx + 1 >= len(h4_subset):
                continue

            entry_bar = h4_subset.iloc[sig_idx + 1]
            entry_price = entry_bar['open']
            is_long = rsi_subset.iloc[sig_idx - 1] < 30
            eff_entry = entry_price + spread / pip if is_long else entry_price - spread / pip

            sl_price = eff_entry - 10 / pip if is_long else eff_entry + 10 / pip
            scaled_out = False
            first_exit_pnl = 0
            peak_fav = 0
            trail_stop = eff_entry - trail_pips / pip if is_long else eff_entry + trail_pips / pip

            hit = False
            for j in range(1, min(21, len(h4_subset) - sig_idx - 1)):
                bar = h4_subset.iloc[sig_idx + 1 + j]

                if is_long:
                    current_fav = (bar['high'] - eff_entry) * pip
                    if current_fav > peak_fav:
                        peak_fav = current_fav
                        trail_stop = eff_entry + (peak_fav - trail_pips) / pip

                    if not scaled_out and current_fav >= scale_pips:
                        first_exit_pnl = scale_pips * 0.5
                        scaled_out = True

                    if bar['low'] <= sl_price:
                        total_pnl += (sl_price - eff_entry) * pip
                        losses += 1
                        hit = True
                        break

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
                        hit = True
                        break
                else:
                    current_fav = (eff_entry - bar['low']) * pip
                    if current_fav > peak_fav:
                        peak_fav = current_fav
                        trail_stop = eff_entry - (peak_fav - trail_pips) / pip

                    if not scaled_out and current_fav >= scale_pips:
                        first_exit_pnl = scale_pips * 0.5
                        scaled_out = True

                    if bar['high'] >= sl_price:
                        total_pnl += (eff_entry - sl_price) * pip
                        losses += 1
                        hit = True
                        break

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
                        hit = True
                        break

            if not hit:
                last_bar = h4_subset.iloc[min(sig_idx + 1 + 20, len(h4_subset) - 1)]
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
        return {
            'label': label,
            'trades': total,
            'wins': wins,
            'losses': losses,
            'win_rate': wins / total * 100 if total > 0 else 0,
            'avg_pnl': total_pnl / total if total > 0 else 0,
            'total_pnl': total_pnl,
        }

    train_result = run_test(h4.iloc[:split], rsi.iloc[:split], 'TRAIN (60%)')
    test_result = run_test(h4.iloc[split:], rsi.iloc[split:], 'TEST (40%)')

    print(f"\n  WALK-FORWARD TEST (Scale@{scale_pips}/Trail@{trail_pips}):")
    print(f"  Train: {train_result['trades']} trades, "
          f"WR={train_result['win_rate']:.1f}%, "
          f"Exp={train_result['avg_pnl']:+.2f}")
    print(f"  Test:  {test_result['trades']} trades, "
          f"WR={test_result['win_rate']:.1f}%, "
          f"Exp={test_result['avg_pnl']:+.2f}")

    return train_result, test_result


def main():
    for pair in ['GBPUSD', 'USDJPY']:
        print(f"\n{'#'*80}")
        print(f"# {pair}")
        print(f"{'#'*80}")

        # 1. Debug the original logic
        debug_scale_trail(pair)

        # 2. Test with realistic fills
        test_with_realistic_fills(pair)

        # 3. Walk-forward validation
        test_walk_forward(pair)

        # 4. Test multiple scale/trail combos with walk-forward
        print(f"\n  --- Walk-Forward: Multiple Scale/Trail Combos ---")
        for scale, trail in [(15, 10), (20, 15), (25, 15), (30, 20)]:
            test_walk_forward(pair, scale, trail)


if __name__ == '__main__':
    main()
