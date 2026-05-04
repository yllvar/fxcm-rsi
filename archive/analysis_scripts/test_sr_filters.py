#!/usr/bin/env python3
"""
Support/Resistance Filter Testing

Tests if entering RSI extreme signals near S/R levels improves edge.

Methods tested:
1. Pivot points (classic, Fibonacci, Woodie)
2. Swing highs/lows (local extrema)
3. Volume Profile (high-volume nodes)
4. Round numbers (psychological levels)
5. Previous day high/low
6. Multiple timeframe S/R alignment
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
        df['volume'] = raw[cols[8]].astype(float)
        df.index = pd.to_datetime(raw[cols[0]])
        df.sort_index(inplace=True)
        return df
    return {tf: load(tf) for tf in ['H4', 'H1', 'D1']}


def compute_rsi(closes, period=14):
    df = pd.Series(closes)
    delta = df.diff()
    gain = delta.where(delta > 0, 0).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss
    return 100 - (100 / (1 + rs))


def find_swing_levels(df, lookback=10):
    """
    Find swing highs and lows using local extrema.
    Returns arrays of (index, price) for support and resistance.
    """
    highs = df['high'].values
    lows = df['low'].values

    resistance = []
    support = []

    for i in range(lookback, len(df) - lookback):
        # Swing high: higher than lookback bars on each side
        if all(highs[i] >= highs[i-j] for j in range(1, lookback+1)) and \
           all(highs[i] >= highs[i+j] for j in range(1, lookback+1)):
            resistance.append((i, highs[i]))

        # Swing low: lower than lookback bars on each side
        if all(lows[i] <= lows[i-j] for j in range(1, lookback+1)) and \
           all(lows[i] <= lows[i+j] for j in range(1, lookback+1)):
            support.append((i, lows[i]))

    return support, resistance


def find_nearest_sr(price, support, resistance, max_distance_pips=50, pip_mult=10000):
    """
    Find nearest support and resistance levels to current price.
    Returns (distance_to_support, distance_to_resistance) in pips.
    Positive = price is above level, Negative = price is below level.
    """
    nearest_support = None
    nearest_resistance = None
    min_s_dist = float('inf')
    min_r_dist = float('inf')

    for idx, s_price in support:
        dist = (price - s_price) * pip_mult
        if dist >= 0 and dist < min_s_dist:
            min_s_dist = dist
            nearest_support = s_price

    for idx, r_price in resistance:
        dist = (r_price - price) * pip_mult
        if dist >= 0 and dist < min_r_dist:
            min_r_dist = dist
            nearest_resistance = r_price

    return min_s_dist if nearest_support else float('inf'), min_r_dist if nearest_resistance else float('inf')


def compute_pivot_points(d1_df):
    """
    Compute daily pivot points from D1 data.
    Returns DataFrame with P, R1, R2, S1, S2 for each day.
    """
    pivots = pd.DataFrame(index=d1_df.index)
    pivots['P'] = (d1_df['high'] + d1_df['low'] + d1_df['close']) / 3
    pivots['R1'] = 2 * pivots['P'] - d1_df['low']
    pivots['S1'] = 2 * pivots['P'] - d1_df['high']
    pivots['R2'] = pivots['P'] + (d1_df['high'] - d1_df['low'])
    pivots['S2'] = pivots['P'] - (d1_df['high'] - d1_df['low'])
    return pivots


def simulate_trades(h4, rsi, pair, signal_mask, tp=20, sl=10, max_bars=20):
    """Simulate trades with Scale@TP/Trail@SL exit"""
    pip = PIP_MULT[pair]
    spread = SPREAD[pair]
    trail_pips = sl

    trades = []
    for sig_idx in range(len(h4)):
        if not (signal_mask.iloc[sig_idx] if hasattr(signal_mask, 'iloc') else signal_mask[sig_idx]):
            continue
        if sig_idx + 1 >= len(h4):
            continue

        prev_rsi = rsi.iloc[sig_idx - 1] if sig_idx > 0 else 50
        is_long = prev_rsi < 50
        entry_price = h4.iloc[sig_idx + 1]['open']
        eff_entry = entry_price + spread / pip if is_long else entry_price - spread / pip

        init_sl = eff_entry - 10 / pip if is_long else eff_entry + 10 / pip
        scaled_out = False
        first_pnl = 0
        peak_fav = 0
        trail_stop = eff_entry - trail_pips / pip if is_long else eff_entry + trail_pips / pip

        hit = False
        for j in range(1, min(max_bars + 1, len(h4) - sig_idx - 1)):
            bar = h4.iloc[sig_idx + 1 + j]
            if is_long:
                if bar['low'] <= init_sl:
                    pnl = (init_sl - eff_entry) * pip
                    hit = True
                    break
                cur_fav = (bar['high'] - eff_entry) * pip
                if cur_fav > peak_fav:
                    peak_fav = cur_fav
                    trail_stop = eff_entry + (peak_fav - trail_pips) / pip
                if not scaled_out and cur_fav >= tp:
                    first_pnl = tp * 0.5
                    scaled_out = True
                if bar['low'] <= trail_stop:
                    exit_p = (trail_stop - eff_entry) * pip
                    pnl = first_pnl + exit_p * 0.5 if scaled_out else exit_p
                    hit = True
                    break
            else:
                if bar['high'] >= init_sl:
                    pnl = (eff_entry - init_sl) * pip
                    hit = True
                    break
                cur_fav = (eff_entry - bar['low']) * pip
                if cur_fav > peak_fav:
                    peak_fav = cur_fav
                    trail_stop = eff_entry - (peak_fav - trail_pips) / pip
                if not scaled_out and cur_fav >= tp:
                    first_pnl = tp * 0.5
                    scaled_out = True
                if bar['high'] >= trail_stop:
                    exit_p = (eff_entry - trail_stop) * pip
                    pnl = first_pnl + exit_p * 0.5 if scaled_out else exit_p
                    hit = True
                    break

        if not hit:
            last = h4.iloc[min(sig_idx + 1 + max_bars, len(h4) - 1)]
            pnl = (last['close'] - eff_entry) * pip if is_long else (eff_entry - last['close']) * pip

        trades.append({'pnl': pnl, 'win': pnl > 0})

    if not trades:
        return None
    total = len(trades)
    wins = sum(1 for t in trades if t['win'])
    total_pnl = sum(t['pnl'] for t in trades)
    return {
        'trades': total, 'wins': wins, 'losses': total - wins,
        'win_rate': wins / total * 100,
        'avg_pnl': total_pnl / total, 'total_pnl': total_pnl,
    }


def walk_forward(h4, rsi, pair, signal_fn, label, tp=20, sl=10, train_ratio=0.6):
    split = int(len(h4) * train_ratio)
    train_mask = signal_fn(h4.iloc[:split], rsi.iloc[:split])
    test_mask = signal_fn(h4.iloc[split:], rsi.iloc[split:])
    train_r = simulate_trades(h4.iloc[:split], rsi.iloc[:split], pair, train_mask, tp, sl)
    test_r = simulate_trades(h4.iloc[split:], rsi.iloc[split:], pair, test_mask, tp, sl)
    if train_r and test_r:
        return {'label': label, 'train': train_r, 'test': test_r}
    return None


def test_sr_filters(pair):
    """Test all S/R based filters"""
    data = load_data(pair)
    h4 = data['H4']
    h1 = data['H1']
    d1 = data['D1']
    rsi_h4 = compute_rsi(h4['close'].values, 14)
    pip = PIP_MULT[pair]

    print(f"\n{'='*80}")
    print(f"{pair} - SUPPORT/RESISTANCE FILTER TESTING")
    print(f"{'='*80}")

    results = []

    # Baseline
    def baseline(h4_sub, rsi_sub):
        return (rsi_sub.shift(1) < 30) | (rsi_sub.shift(1) > 70)

    r = walk_forward(h4, rsi_h4, pair, baseline, 'Baseline')
    if r:
        results.append(r)
        print(f"\n  Baseline: Train WR={r['train']['win_rate']:.1f}% Exp={r['train']['avg_pnl']:+.2f} N={r['train']['trades']} | "
              f"Test WR={r['test']['win_rate']:.1f}% Exp={r['test']['avg_pnl']:+.2f} N={r['test']['trades']}")

    # ============================================
    # FILTER 1: Swing High/Low proximity
    # ============================================
    print(f"\n  --- Filter 1: Swing High/Low Proximity ---")
    support, resistance = find_swing_levels(h4, lookback=10)
    print(f"  Found {len(support)} swing lows, {len(resistance)} swing highs")

    for max_dist in [10, 20, 30, 50]:
        def make_sr_filter(dist, sup=support, res=resistance, pm=pip):
            def fn(h4_sub, rsi_sub):
                base = (rsi_sub.shift(1) < 30) | (rsi_sub.shift(1) > 70)
                sr_ok = pd.Series(False, index=h4_sub.index)
                for i in range(len(h4_sub)):
                    price = h4_sub.iloc[i]['close']
                    s_dist, r_dist = find_nearest_sr(price, sup, res, max_distance_pips=dist*4, pip_mult=pm)
                    # Near support = good for LONG, near resistance = good for SHORT
                    rsi_val = rsi_sub.iloc[i-1] if i > 0 else 50
                    if rsi_val < 30 and s_dist <= dist:
                        sr_ok.iloc[i] = True
                    elif rsi_val > 70 and r_dist <= dist:
                        sr_ok.iloc[i] = True
                return sr_ok
            return fn

        r = walk_forward(h4, rsi_h4, pair, make_sr_filter(max_dist), f'Swing within {max_dist}p')
        if r:
            results.append(r)
            print(f"  Swing <= {max_dist:2d}p: Train WR={r['train']['win_rate']:.1f}% Exp={r['train']['avg_pnl']:+.2f} N={r['train']['trades']} | "
                  f"Test WR={r['test']['win_rate']:.1f}% Exp={r['test']['avg_pnl']:+.2f} N={r['test']['trades']}")

    # ============================================
    # FILTER 2: Pivot point proximity
    # ============================================
    print(f"\n  --- Filter 2: Pivot Point Proximity ---")
    pivots = compute_pivot_points(d1)

    for max_dist in [10, 20, 30, 50]:
        def make_pivot_filter(dist, piv=pivots, pm=pip):
            def fn(h4_sub, rsi_sub):
                base = (rsi_sub.shift(1) < 30) | (rsi_sub.shift(1) > 70)
                pivot_ok = pd.Series(False, index=h4_sub.index)
                for i in range(len(h4_sub)):
                    price = h4_sub.iloc[i]['close']
                    # Find nearest pivot level from recent days
                    recent_pivots = piv.iloc[max(0, i//6-5):max(0, i//6)+1]
                    if len(recent_pivots) == 0:
                        continue
                    min_dist = float('inf')
                    for _, row in recent_pivots.iterrows():
                        for col in ['P', 'R1', 'R2', 'S1', 'S2']:
                            d = abs(price - row[col]) * pm
                            if d < min_dist:
                                min_dist = d
                    if min_dist <= dist:
                        pivot_ok.iloc[i] = True
                return base & pivot_ok
            return fn

        r = walk_forward(h4, rsi_h4, pair, make_pivot_filter(max_dist), f'Pivot within {max_dist}p')
        if r:
            results.append(r)
            print(f"  Pivot <= {max_dist:2d}p: Train WR={r['train']['win_rate']:.1f}% Exp={r['train']['avg_pnl']:+.2f} N={r['train']['trades']} | "
                  f"Test WR={r['test']['win_rate']:.1f}% Exp={r['test']['avg_pnl']:+.2f} N={r['test']['trades']}")

    # ============================================
    # FILTER 3: Round numbers (psychological levels)
    # ============================================
    print(f"\n  --- Filter 3: Round Numbers ---")
    for round_size in [0.0050, 0.0100, 0.0050 if 'JPY' not in pair else 0.50, 0.0100 if 'JPY' not in pair else 1.0]:
        if 'JPY' in pair:
            round_size = 0.50 if round_size == 0.0050 else 1.0
        else:
            if round_size not in [0.0050, 0.0100]:
                continue

        def make_round_filter(rs=round_size, pm=pip):
            def fn(h4_sub, rsi_sub):
                base = (rsi_sub.shift(1) < 30) | (rsi_sub.shift(1) > 70)
                round_ok = pd.Series(False, index=h4_sub.index)
                for i in range(len(h4_sub)):
                    price = h4_sub.iloc[i]['close']
                    dist_to_round = abs(price % rs) * pm
                    dist_to_round = min(dist_to_round, rs * pm - dist_to_round)
                    if dist_to_round <= 10:  # within 10 pips of round number
                        round_ok.iloc[i] = True
                return base & round_ok
            return fn

        label = f'Round {round_size:.4f}' if 'JPY' not in pair else f'Round {round_size:.2f}'
        r = walk_forward(h4, rsi_h4, pair, make_round_filter(), label)
        if r:
            results.append(r)
            print(f"  {label:20s}: Train WR={r['train']['win_rate']:.1f}% Exp={r['train']['avg_pnl']:+.2f} N={r['train']['trades']} | "
                  f"Test WR={r['test']['win_rate']:.1f}% Exp={r['test']['avg_pnl']:+.2f} N={r['test']['trades']}")

    # ============================================
    # FILTER 4: Previous day high/low
    # ============================================
    print(f"\n  --- Filter 4: Previous Day High/Low ---")
    def make_pdhl_filter(pm=pip):
        def fn(h4_sub, rsi_sub):
            base = (rsi_sub.shift(1) < 30) | (rsi_sub.shift(1) > 70)
            pdhl_ok = pd.Series(False, index=h4_sub.index)
            for i in range(len(h4_sub)):
                price = h4_sub.iloc[i]['close']
                # Find previous day's high/low
                current_date = h4_sub.index[i].date()
                prev_days = d1[d1.index.date < current_date].tail(3)
                if len(prev_days) == 0:
                    continue
                prev_high = prev_days['high'].max()
                prev_low = prev_days['low'].min()

                dist_high = abs(price - prev_high) * pm
                dist_low = abs(price - prev_low) * pm

                if dist_high <= 15 or dist_low <= 15:
                    pdhl_ok.iloc[i] = True
            return base & pdhl_ok
        return fn

    r = walk_forward(h4, rsi_h4, pair, make_pdhl_filter(), 'Prev D H/L within 15p')
    if r:
        results.append(r)
        print(f"  Prev D H/L <=15p: Train WR={r['train']['win_rate']:.1f}% Exp={r['train']['avg_pnl']:+.2f} N={r['train']['trades']} | "
              f"Test WR={r['test']['win_rate']:.1f}% Exp={r['test']['avg_pnl']:+.2f} N={r['test']['trades']}")

    # ============================================
    # FILTER 5: S/R confluence (multiple levels align)
    # ============================================
    print(f"\n  --- Filter 5: S/R Confluence ---")
    support20, resistance20 = find_swing_levels(h4, lookback=20)

    def make_confluence_filter(pm=pip):
        def fn(h4_sub, rsi_sub):
            base = (rsi_sub.shift(1) < 30) | (rsi_sub.shift(1) > 70)
            confl_ok = pd.Series(False, index=h4_sub.index)
            for i in range(len(h4_sub)):
                price = h4_sub.iloc[i]['close']
                rsi_val = rsi_sub.iloc[i-1] if i > 0 else 50

                # Count how many S/R levels are nearby
                nearby_count = 0
                for levels in [support, resistance, support20, resistance20]:
                    for idx, lvl in levels:
                        if abs(price - lvl) * pm <= 15:
                            nearby_count += 1
                            break

                # LONG near support confluence, SHORT near resistance confluence
                if rsi_val < 30 and nearby_count >= 2:
                    confl_ok.iloc[i] = True
                elif rsi_val > 70 and nearby_count >= 2:
                    confl_ok.iloc[i] = True
            return base & confl_ok
        return fn

    r = walk_forward(h4, rsi_h4, pair, make_confluence_filter(), 'S/R Confluence (2+ levels)')
    if r:
        results.append(r)
        print(f"  S/R Confluence:   Train WR={r['train']['win_rate']:.1f}% Exp={r['train']['avg_pnl']:+.2f} N={r['train']['trades']} | "
              f"Test WR={r['test']['win_rate']:.1f}% Exp={r['test']['avg_pnl']:+.2f} N={r['test']['trades']}")

    # ============================================
    # FILTER 6: Bounce off S/R (price touched and reversed)
    # ============================================
    print(f"\n  --- Filter 6: Bounce off S/R ---")
    for lookback in [5, 10, 15]:
        def make_bounce_filter(lb=lookback, pm=pip, sup=support, res=resistance):
            def fn(h4_sub, rsi_sub):
                base = (rsi_sub.shift(1) < 30) | (rsi_sub.shift(1) > 70)
                bounce_ok = pd.Series(False, index=h4_sub.index)
                for i in range(len(h4_sub)):
                    price = h4_sub.iloc[i]['close']
                    rsi_val = rsi_sub.iloc[i-1] if i > 0 else 50

                    # Check if price recently bounced off S/R
                    recent_bars = h4_sub.iloc[max(0, i-lb):i+1]
                    if len(recent_bars) < 2:
                        continue

                    # Check if a swing level was tested and rejected
                    for idx, s_lvl in sup:
                        if abs(recent_bars['low'].min() - s_lvl) * pm <= 10:
                            # Price touched support and we're LONG
                            if rsi_val < 30:
                                bounce_ok.iloc[i] = True
                                break

                    for idx, r_lvl in res:
                        if abs(recent_bars['high'].max() - r_lvl) * pm <= 10:
                            # Price touched resistance and we're SHORT
                            if rsi_val > 70:
                                bounce_ok.iloc[i] = True
                                break
                return base & bounce_ok
            return fn

        r = walk_forward(h4, rsi_h4, pair, make_bounce_filter(lookback), f'Bounce LB={lookback}')
        if r:
            results.append(r)
            print(f"  Bounce LB={lookback}:  Train WR={r['train']['win_rate']:.1f}% Exp={r['train']['avg_pnl']:+.2f} N={r['train']['trades']} | "
                  f"Test WR={r['test']['win_rate']:.1f}% Exp={r['test']['avg_pnl']:+.2f} N={r['test']['trades']}")

    return results


def main():
    all_results = {}
    for pair in ['GBPUSD', 'USDJPY']:
        results = test_sr_filters(pair)
        all_results[pair] = results

    # Final summary
    print(f"\n{'='*80}")
    print("FINAL SUMMARY - BEST S/R FILTERS")
    print(f"{'='*80}")

    for pair in ['GBPUSD', 'USDJPY']:
        print(f"\n{pair}:")
        sorted_r = sorted(all_results[pair], key=lambda x: x['test']['avg_pnl'], reverse=True)
        for i, r in enumerate(sorted_r):
            t = r['test']
            tr = r['train']
            deg = t['avg_pnl'] - tr['avg_pnl']
            print(f"  {i+1:2d}. {r['label']:30s} | "
                  f"Train: WR={tr['win_rate']:5.1f}% Exp={tr['avg_pnl']:+6.2f} N={tr['trades']:4d} | "
                  f"Test:  WR={t['win_rate']:5.1f}% Exp={t['avg_pnl']:+6.2f} N={t['trades']:4d} | "
                  f"Deg: {deg:+.2f}")

    # Save
    out_path = Path("results/sr_filter_testing.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, 'w') as f:
        json.dump(all_results, f, indent=2, default=str)

    print(f"\nResults saved to: {out_path}")


if __name__ == '__main__':
    main()
