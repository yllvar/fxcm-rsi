#!/usr/bin/env python3
"""
FIXED: Support/Resistance Filter Testing + Combined Filter Testing

All index alignment bugs fixed. Tests:
1. Swing High/Low proximity (fixed)
2. Pivot Point proximity (fixed)
3. Round Numbers (fixed)
4. Previous Day High/Low (fixed)
5. S/R Confluence (fixed)
6. Bounce off S/R (fixed)
7. Combined: 3 consec RSI + Swing ≤ 10p
8. Combined: 3 consec RSI + Pivot proximity
9. Combined: 3 consec RSI + Prev Day H/L

Walk-forward validation on ALL tests.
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
    """Load all timeframes, return aligned DataFrames"""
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

    h4 = load('H4')
    d1 = load('D1')
    return h4, d1


def compute_rsi(closes, period=14):
    s = pd.Series(closes)
    delta = s.diff()
    gain = delta.where(delta > 0, 0).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss
    return 100 - (100 / (1 + rs))


def compute_atr(df, period=14):
    high, low, close = df['high'], df['low'], df['close']
    tr = pd.concat([high - low, abs(high - close.shift(1)), abs(low - close.shift(1))], axis=1).max(axis=1)
    return tr.rolling(window=period).mean()


def simulate_trades(h4, rsi, pair, signal_mask, tp=20, sl=10, max_bars=20):
    """
    Simulate trades with Scale@TP/Trail@SL exit.
    CRITICAL: No look-ahead bias. Trailing stop updates at bar close only.
    """
    pip = PIP_MULT[pair]
    spread = SPREAD[pair]
    trail_pips = sl

    trades = []
    for sig_idx in range(len(h4)):
        if not signal_mask.iloc[sig_idx]:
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
                # Check SL first
                if bar['low'] <= init_sl:
                    pnl = (init_sl - eff_entry) * pip
                    hit = True
                    break
                # Check trailing stop hit
                if bar['low'] <= trail_stop:
                    exit_p = (trail_stop - eff_entry) * pip
                    pnl = first_pnl + exit_p * 0.5 if scaled_out else exit_p
                    hit = True
                    break
                # Update trailing stop at BAR CLOSE (no look-ahead)
                cur_fav_close = (bar['close'] - eff_entry) * pip
                if cur_fav_close > peak_fav:
                    peak_fav = cur_fav_close
                    trail_stop = eff_entry + (peak_fav - trail_pips) / pip
                # Scale out at bar close
                if not scaled_out and cur_fav_close >= tp:
                    first_pnl = tp * 0.5
                    scaled_out = True
            else:
                if bar['high'] >= init_sl:
                    pnl = (eff_entry - init_sl) * pip
                    hit = True
                    break
                if bar['high'] >= trail_stop:
                    exit_p = (eff_entry - trail_stop) * pip
                    pnl = first_pnl + exit_p * 0.5 if scaled_out else exit_p
                    hit = True
                    break
                cur_fav_close = (eff_entry - bar['close']) * pip
                if cur_fav_close > peak_fav:
                    peak_fav = cur_fav_close
                    trail_stop = eff_entry - (peak_fav - trail_pips) / pip
                if not scaled_out and cur_fav_close >= tp:
                    first_pnl = tp * 0.5
                    scaled_out = True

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
    """Walk-forward: optimize on train, validate on test"""
    split = int(len(h4) * train_ratio)
    train_mask = signal_fn(h4.iloc[:split], rsi.iloc[:split])
    test_mask = signal_fn(h4.iloc[split:], rsi.iloc[split:])
    train_r = simulate_trades(h4.iloc[:split], rsi.iloc[:split], pair, train_mask, tp, sl)
    test_r = simulate_trades(h4.iloc[split:], rsi.iloc[split:], pair, test_mask, tp, sl)
    if train_r and test_r:
        return {'label': label, 'train': train_r, 'test': test_r}
    return None


def find_swing_levels(h4_df, lookback=10):
    """Find swing highs and lows. Returns lists of (index_position, price)."""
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


def test_all_filters(pair):
    """Test all S/R filters + combined filters"""
    h4, d1 = load_data(pair)
    rsi_h4 = compute_rsi(h4['close'].values, 14)
    pip = PIP_MULT[pair]
    spread = SPREAD[pair]

    print(f"\n{'='*80}")
    print(f"{pair} - COMPLETE FILTER TESTING")
    print(f"{'='*80}")
    print(f"  H4 bars: {len(h4)}, D1 bars: {len(d1)}")
    print(f"  Date range: {h4.index[0]} to {h4.index[-1]}")

    results = []

    # ===== BASELINE =====
    def baseline(h4_sub, rsi_sub):
        return (rsi_sub.shift(1) < 30) | (rsi_sub.shift(1) > 70)

    r = walk_forward(h4, rsi_h4, pair, baseline, 'Baseline')
    if r:
        results.append(r)
        print(f"\n  Baseline: Train WR={r['train']['win_rate']:.1f}% Exp={r['train']['avg_pnl']:+.2f} N={r['train']['trades']} | "
              f"Test WR={r['test']['win_rate']:.1f}% Exp={r['test']['avg_pnl']:+.2f} N={r['test']['trades']}")

    # ===== FILTER 1: 3 Consecutive RSI (from previous test) =====
    def consec_3(h4_sub, rsi_sub):
        bl = pd.Series(False, index=h4_sub.index)
        bs = pd.Series(False, index=h4_sub.index)
        for i in range(3, len(rsi_sub)):
            if all(rsi_sub.iloc[i-j] < 30 for j in range(1, 4)):
                bl.iloc[i] = True
            if all(rsi_sub.iloc[i-j] > 70 for j in range(1, 4)):
                bs.iloc[i] = True
        return bl | bs

    r = walk_forward(h4, rsi_h4, pair, consec_3, '3 consec RSI')
    if r:
        results.append(r)
        print(f"  3 consec RSI:   Train WR={r['train']['win_rate']:.1f}% Exp={r['train']['avg_pnl']:+.2f} N={r['train']['trades']} | "
              f"Test WR={r['test']['win_rate']:.1f}% Exp={r['test']['avg_pnl']:+.2f} N={r['test']['trades']}")

    # ===== FILTER 2: Swing High/Low Proximity =====
    print(f"\n  --- Swing High/Low ---")
    support, resistance = find_swing_levels(h4, lookback=10)
    print(f"  Found {len(support)} swing lows, {len(resistance)} swing highs")

    for max_dist in [10, 20, 30]:
        def make_sr(dist, sup=support, res=resistance, pm=pip):
            def fn(h4_sub, rsi_sub):
                sr_ok = pd.Series(False, index=h4_sub.index)
                # Map h4_sub indices back to original h4 indices
                orig_indices = h4.index.get_indexer(h4_sub.index)
                for local_i in range(len(h4_sub)):
                    orig_i = orig_indices[local_i]
                    if orig_i < 0:
                        continue
                    price = h4_sub.iloc[local_i]['close']
                    rsi_val = rsi_sub.iloc[local_i - 1] if local_i > 0 else 50
                    # Find nearest support/resistance from levels BEFORE this bar
                    nearby_sup = [p for idx, p in sup if idx < orig_i]
                    nearby_res = [p for idx, p in res if idx < orig_i]
                    min_s = min((abs(price - p) * pm for p in nearby_sup), default=float('inf'))
                    min_r = min((abs(price - p) * pm for p in nearby_res), default=float('inf'))
                    if rsi_val < 30 and min_s <= dist:
                        sr_ok.iloc[local_i] = True
                    elif rsi_val > 70 and min_r <= dist:
                        sr_ok.iloc[local_i] = True
                return sr_ok
            return fn

        r = walk_forward(h4, rsi_h4, pair, make_sr(max_dist), f'Swing <= {max_dist}p')
        if r:
            results.append(r)
            print(f"  Swing <= {max_dist:2d}p: Train WR={r['train']['win_rate']:.1f}% Exp={r['train']['avg_pnl']:+.2f} N={r['train']['trades']} | "
                  f"Test WR={r['test']['win_rate']:.1f}% Exp={r['test']['avg_pnl']:+.2f} N={r['test']['trades']}")

    # ===== FILTER 3: Pivot Point Proximity =====
    print(f"\n  --- Pivot Points ---")
    pivots = pd.DataFrame(index=d1.index)
    pivots['P'] = (d1['high'] + d1['low'] + d1['close']) / 3
    pivots['R1'] = 2 * pivots['P'] - d1['low']
    pivots['S1'] = 2 * pivots['P'] - d1['high']
    pivots['R2'] = pivots['P'] + (d1['high'] - d1['low'])
    pivots['S2'] = pivots['P'] - (d1['high'] - d1['low'])

    for max_dist in [20, 30, 50]:
        def make_pivot(dist, piv=pivots, pm=pip):
            def fn(h4_sub, rsi_sub):
                pivot_ok = pd.Series(False, index=h4_sub.index)
                for local_i in range(len(h4_sub)):
                    price = h4_sub.iloc[local_i]['close']
                    bar_time = h4_sub.index[local_i]
                    # Get pivots from previous days
                    prev_pivots = piv[piv.index < bar_time].tail(3)
                    if len(prev_pivots) == 0:
                        continue
                    min_dist = float('inf')
                    for _, row in prev_pivots.iterrows():
                        for col in ['P', 'R1', 'R2', 'S1', 'S2']:
                            d = abs(price - row[col]) * pm
                            if d < min_dist:
                                min_dist = d
                    if min_dist <= dist:
                        pivot_ok.iloc[local_i] = True
                base = (rsi_sub.shift(1) < 30) | (rsi_sub.shift(1) > 70)
                return base & pivot_ok
            return fn

        r = walk_forward(h4, rsi_h4, pair, make_pivot(max_dist), f'Pivot <= {max_dist}p')
        if r:
            results.append(r)
            print(f"  Pivot <= {max_dist:2d}p: Train WR={r['train']['win_rate']:.1f}% Exp={r['train']['avg_pnl']:+.2f} N={r['train']['trades']} | "
                  f"Test WR={r['test']['win_rate']:.1f}% Exp={r['test']['avg_pnl']:+.2f} N={r['test']['trades']}")

    # ===== FILTER 4: Round Numbers =====
    print(f"\n  --- Round Numbers ---")
    if 'JPY' in pair:
        round_levels = [round(x * 0.5, 1) for x in range(250, 350)]  # 125.0, 125.5, 126.0, ...
    else:
        round_levels = [round(x * 0.005, 3) for x in range(200, 300)]  # 1.000, 1.005, ...

    def make_round(pm=pip, levels=round_levels):
        def fn(h4_sub, rsi_sub):
            round_ok = pd.Series(False, index=h4_sub.index)
            for local_i in range(len(h4_sub)):
                price = h4_sub.iloc[local_i]['close']
                min_dist = min((abs(price - lvl) * pm for lvl in levels), default=float('inf'))
                if min_dist <= 10:  # within 10 pips
                    round_ok.iloc[local_i] = True
            base = (rsi_sub.shift(1) < 30) | (rsi_sub.shift(1) > 70)
            return base & round_ok
        return fn

    r = walk_forward(h4, rsi_h4, pair, make_round(), 'Round Numbers')
    if r:
        results.append(r)
        print(f"  Round Numbers:  Train WR={r['train']['win_rate']:.1f}% Exp={r['train']['avg_pnl']:+.2f} N={r['train']['trades']} | "
              f"Test WR={r['test']['win_rate']:.1f}% Exp={r['test']['avg_pnl']:+.2f} N={r['test']['trades']}")

    # ===== FILTER 5: Previous Day High/Low =====
    print(f"\n  --- Previous Day H/L ---")
    def make_pdhl(pm=pip, d1_df=d1):
        def fn(h4_sub, rsi_sub):
            pdhl_ok = pd.Series(False, index=h4_sub.index)
            for local_i in range(len(h4_sub)):
                price = h4_sub.iloc[local_i]['close']
                bar_time = h4_sub.index[local_i]
                prev_days = d1_df[d1_df.index < bar_time].tail(3)
                if len(prev_days) == 0:
                    continue
                prev_high = prev_days['high'].max()
                prev_low = prev_days['low'].min()
                dist_h = abs(price - prev_high) * pm
                dist_l = abs(price - prev_low) * pm
                if dist_h <= 15 or dist_l <= 15:
                    pdhl_ok.iloc[local_i] = True
            base = (rsi_sub.shift(1) < 30) | (rsi_sub.shift(1) > 70)
            return base & pdhl_ok
        return fn

    r = walk_forward(h4, rsi_h4, pair, make_pdhl(), 'Prev D H/L <= 15p')
    if r:
        results.append(r)
        print(f"  Prev D H/L:     Train WR={r['train']['win_rate']:.1f}% Exp={r['train']['avg_pnl']:+.2f} N={r['train']['trades']} | "
              f"Test WR={r['test']['win_rate']:.1f}% Exp={r['test']['avg_pnl']:+.2f} N={r['test']['trades']}")

    # ===== FILTER 6: S/R Confluence =====
    print(f"\n  --- S/R Confluence ---")
    support20, resistance20 = find_swing_levels(h4, lookback=20)

    def make_confluence(pm=pip, sup=support, res=resistance, sup20=support20, res20=resistance20):
        def fn(h4_sub, rsi_sub):
            confl_ok = pd.Series(False, index=h4_sub.index)
            orig_indices = h4.index.get_indexer(h4_sub.index)
            for local_i in range(len(h4_sub)):
                orig_i = orig_indices[local_i]
                if orig_i < 0:
                    continue
                price = h4_sub.iloc[local_i]['close']
                rsi_val = rsi_sub.iloc[local_i - 1] if local_i > 0 else 50
                nearby = 0
                for levels in [sup, res, sup20, res20]:
                    for idx, lvl in levels:
                        if idx < orig_i and abs(price - lvl) * pm <= 15:
                            nearby += 1
                            break
                if rsi_val < 30 and nearby >= 2:
                    confl_ok.iloc[local_i] = True
                elif rsi_val > 70 and nearby >= 2:
                    confl_ok.iloc[local_i] = True
            return confl_ok
        return fn

    r = walk_forward(h4, rsi_h4, pair, make_confluence(), 'S/R Confluence 2+')
    if r:
        results.append(r)
        print(f"  S/R Confluence: Train WR={r['train']['win_rate']:.1f}% Exp={r['train']['avg_pnl']:+.2f} N={r['train']['trades']} | "
              f"Test WR={r['test']['win_rate']:.1f}% Exp={r['test']['avg_pnl']:+.2f} N={r['test']['trades']}")

    # ===== FILTER 7: Bounce off S/R =====
    print(f"\n  --- Bounce off S/R ---")
    for lb in [5, 10]:
        def make_bounce(lb=lb, pm=pip, sup=support, res=resistance):
            def fn(h4_sub, rsi_sub):
                bounce_ok = pd.Series(False, index=h4_sub.index)
                for local_i in range(len(h4_sub)):
                    price = h4_sub.iloc[local_i]['close']
                    rsi_val = rsi_sub.iloc[local_i - 1] if local_i > 0 else 50
                    start = max(0, local_i - lb)
                    recent = h4_sub.iloc[start:local_i + 1]
                    if len(recent) < 2:
                        continue
                    for idx, s_lvl in sup:
                        if abs(recent['low'].min() - s_lvl) * pm <= 10 and rsi_val < 30:
                            bounce_ok.iloc[local_i] = True
                            break
                    for idx, r_lvl in res:
                        if abs(recent['high'].max() - r_lvl) * pm <= 10 and rsi_val > 70:
                            bounce_ok.iloc[local_i] = True
                            break
                return bounce_ok
            return fn

        r = walk_forward(h4, rsi_h4, pair, make_bounce(lb), f'Bounce LB={lb}')
        if r:
            results.append(r)
            print(f"  Bounce LB={lb}:   Train WR={r['train']['win_rate']:.1f}% Exp={r['train']['avg_pnl']:+.2f} N={r['train']['trades']} | "
                  f"Test WR={r['test']['win_rate']:.1f}% Exp={r['test']['avg_pnl']:+.2f} N={r['test']['trades']}")

    # ===== COMBINED FILTERS =====
    print(f"\n  --- Combined Filters ---")

    # Combo 1: 3 consec RSI + Swing <= 10p
    def combo_consec_swing(h4_sub, rsi_sub):
        m1 = consec_3(h4_sub, rsi_sub)
        m2 = make_sr(10)(h4_sub, rsi_sub)
        return m1 | m2  # OR: either condition triggers

    r = walk_forward(h4, rsi_h4, pair, combo_consec_swing, '3 consec OR Swing<=10p')
    if r:
        results.append(r)
        print(f"  3c OR Swing10:  Train WR={r['train']['win_rate']:.1f}% Exp={r['train']['avg_pnl']:+.2f} N={r['train']['trades']} | "
              f"Test WR={r['test']['win_rate']:.1f}% Exp={r['test']['avg_pnl']:+.2f} N={r['test']['trades']}")

    # Combo 2: 3 consec RSI + Swing <= 10p (AND)
    def combo_consec_swing_and(h4_sub, rsi_sub):
        m1 = consec_3(h4_sub, rsi_sub)
        m2 = make_sr(10)(h4_sub, rsi_sub)
        return m1 & m2  # AND: both must be true

    r = walk_forward(h4, rsi_h4, pair, combo_consec_swing_and, '3 consec AND Swing<=10p')
    if r:
        results.append(r)
        print(f"  3c AND Swing10: Train WR={r['train']['win_rate']:.1f}% Exp={r['train']['avg_pnl']:+.2f} N={r['train']['trades']} | "
              f"Test WR={r['test']['win_rate']:.1f}% Exp={r['test']['avg_pnl']:+.2f} N={r['test']['trades']}")

    # Combo 3: 3 consec RSI + Pivot <= 30p
    def combo_consec_pivot(h4_sub, rsi_sub):
        m1 = consec_3(h4_sub, rsi_sub)
        m2 = make_pivot(30)(h4_sub, rsi_sub)
        return m1 | m2

    r = walk_forward(h4, rsi_h4, pair, combo_consec_pivot, '3 consec OR Pivot<=30p')
    if r:
        results.append(r)
        print(f"  3c OR Pivot30:  Train WR={r['train']['win_rate']:.1f}% Exp={r['train']['avg_pnl']:+.2f} N={r['train']['trades']} | "
              f"Test WR={r['test']['win_rate']:.1f}% Exp={r['test']['avg_pnl']:+.2f} N={r['test']['trades']}")

    # Combo 4: 3 consec RSI + Prev Day H/L
    def combo_consec_pdhl(h4_sub, rsi_sub):
        m1 = consec_3(h4_sub, rsi_sub)
        m2 = make_pdhl()(h4_sub, rsi_sub)
        return m1 | m2

    r = walk_forward(h4, rsi_h4, pair, combo_consec_pdhl, '3 consec OR PrevD H/L')
    if r:
        results.append(r)
        print(f"  3c OR PrevDHL:  Train WR={r['train']['win_rate']:.1f}% Exp={r['train']['avg_pnl']:+.2f} N={r['train']['trades']} | "
              f"Test WR={r['test']['win_rate']:.1f}% Exp={r['test']['avg_pnl']:+.2f} N={r['test']['trades']}")

    # Combo 5: 3 consec RSI + Swing <= 10p + Pivot <= 30p
    def combo_triple(h4_sub, rsi_sub):
        m1 = consec_3(h4_sub, rsi_sub)
        m2 = make_sr(10)(h4_sub, rsi_sub)
        m3 = make_pivot(30)(h4_sub, rsi_sub)
        return m1 | m2 | m3

    r = walk_forward(h4, rsi_h4, pair, combo_triple, '3c OR Swing10 OR Pivot30')
    if r:
        results.append(r)
        print(f"  3c OR Sw10 OR P30: Train WR={r['train']['win_rate']:.1f}% Exp={r['train']['avg_pnl']:+.2f} N={r['train']['trades']} | "
              f"Test WR={r['test']['win_rate']:.1f}% Exp={r['test']['avg_pnl']:+.2f} N={r['test']['trades']}")

    return results


def main():
    all_results = {}
    for pair in ['GBPUSD', 'USDJPY']:
        results = test_all_filters(pair)
        all_results[pair] = results

    # ===== FINAL SUMMARY =====
    print(f"\n{'='*80}")
    print("FINAL SUMMARY - ALL FILTERS RANKED BY TEST EXPECTANCY")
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

    # Cross-pair comparison
    print(f"\n{'='*80}")
    print("CROSS-PAIR COMPARISON - Best Filters")
    print(f"{'='*80}")
    print(f"\n  {'Filter':30s} | {'GBP/USD Test':20s} | {'USD/JPY Test':20s}")
    print(f"  {'-'*75}")

    gbp_labels = {r['label']: r for r in all_results['GBPUSD']}
    usd_labels = {r['label']: r for r in all_results['USDJPY']}

    all_labels = sorted(set(list(gbp_labels.keys()) + list(usd_labels.keys())),
                       key=lambda x: gbp_labels[x]['test']['avg_pnl'] + usd_labels.get(x, {}).get('avg_pnl', 0),
                       reverse=True)

    for label in all_labels:
        gbp = gbp_labels.get(label, {})
        usd = usd_labels.get(label, {})
        gbp_exp = f"Exp={gbp.get('avg_pnl', 0):+.2f} N={gbp.get('trades', 0):4d}" if gbp else 'N/A'
        usd_exp = f"Exp={usd.get('avg_pnl', 0):+.2f} N={usd.get('trades', 0):4d}" if usd else 'N/A'
        print(f"  {label:30s} | {gbp_exp:20s} | {usd_exp:20s}")

    # Save
    out_path = Path("results/complete_filter_testing.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, 'w') as f:
        json.dump(all_results, f, indent=2, default=str)

    print(f"\nResults saved to: {out_path}")


if __name__ == '__main__':
    main()
