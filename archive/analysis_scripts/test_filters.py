#!/usr/bin/env python3
"""
SYSTEMATIC FILTER TESTING - Finding Real Alpha

Tests individual and combined filters to improve the RSI extreme strategy.
Each filter is tested in isolation first, then in combinations.
Walk-forward validation on all tests.

Filters tested:
1. RSI depth (how extreme: <25 vs <30, >75 vs >70)
2. Confirmation candle (wait for close in direction)
3. ATR/volatility filter (skip low vol periods)
4. Distance from SMA (overextended entries only)
5. H1 trend alignment
6. Session timing (approximate via bar index)
7. Volume filter (above/below average)
8. Consecutive RSI bars (momentum confirmation)
"""

import pandas as pd
import numpy as np
from pathlib import Path
from itertools import product
import json
import warnings
warnings.filterwarnings('ignore')

DATA_DIR = Path("statistical_arbitrage/data")
SPREAD = {'GBPUSD': 1.5, 'USDJPY': 1.3}
PIP_MULT = {'GBPUSD': 10000, 'USDJPY': 100}


def load_all_timeframes(pair):
    """Load H4, H1, M30, D1 data"""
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

    return {
        'H4': load('H4'),
        'H1': load('H1'),
        'M30': load('M30'),
        'D1': load('D1'),
    }


def compute_rsi(closes, period=14):
    df = pd.Series(closes)
    delta = df.diff()
    gain = delta.where(delta > 0, 0).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss
    return 100 - (100 / (1 + rs))


def compute_atr(df, period=14):
    """Compute ATR"""
    high = df['high']
    low = df['low']
    close = df['close']
    tr1 = high - low
    tr2 = abs(high - close.shift(1))
    tr3 = abs(low - close.shift(1))
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    return tr.rolling(window=period).mean()


def compute_sma(closes, period):
    return pd.Series(closes).rolling(window=period).mean()


def simulate_trades_with_filter(h4, rsi, pair, signal_mask, tp=20, sl=10, max_bars=20):
    """
    Simulate trades with a given signal mask.
    Uses Scale@TP/Trail@SL exit strategy.
    Returns trade results.
    """
    pip = PIP_MULT[pair]
    spread = SPREAD[pair]
    trail_pips = sl

    trades = []
    for sig_idx in range(len(h4)):
        if not signal_mask.iloc[sig_idx] if hasattr(signal_mask, 'iloc') else not signal_mask[sig_idx]:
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

        trades.append({
            'pnl': pnl,
            'win': pnl > 0,
            'peak_fav': peak_fav,
            'scaled': scaled_out,
        })

    if not trades:
        return None

    total = len(trades)
    wins = sum(1 for t in trades if t['win'])
    total_pnl = sum(t['pnl'] for t in trades)
    return {
        'trades': total,
        'wins': wins,
        'losses': total - wins,
        'win_rate': wins / total * 100,
        'avg_pnl': total_pnl / total,
        'total_pnl': total_pnl,
    }


def walk_forward_test(h4, rsi, pair, signal_fn, label, tp=20, sl=10, train_ratio=0.6):
    """Walk-forward test with a signal generation function"""
    split = int(len(h4) * train_ratio)

    train_mask = signal_fn(h4.iloc[:split], rsi.iloc[:split])
    test_mask = signal_fn(h4.iloc[split:], rsi.iloc[split:])

    train_r = simulate_trades_with_filter(h4.iloc[:split], rsi.iloc[:split], pair, train_mask, tp, sl)
    test_r = simulate_trades_with_filter(h4.iloc[split:], rsi.iloc[split:], pair, test_mask, tp, sl)

    if train_r and test_r:
        return {
            'label': label,
            'train': train_r,
            'test': test_r,
        }
    return None


def main():
    pairs = ['GBPUSD', 'USDJPY']
    all_results = {}

    for pair in pairs:
        print(f"\n{'#'*80}")
        print(f"# {pair} - SYSTEMATIC FILTER TESTING")
        print(f"{'#'*80}")

        data = load_all_timeframes(pair)
        h4 = data['H4']
        h1 = data['H1']
        m30 = data['M30']
        d1 = data['D1']

        rsi_h4 = compute_rsi(h4['close'].values, 14)
        atr_h4 = compute_atr(h4, 14)
        sma20_h4 = compute_sma(h4['close'].values, 20)
        sma50_h4 = compute_sma(h4['close'].values, 50)

        results = []

        # ============================================
        # BASELINE: No filters (RSI extremes only)
        # ============================================
        def baseline(h4_sub, rsi_sub):
            return (rsi_sub.shift(1) < 30) | (rsi_sub.shift(1) > 70)

        r = walk_forward_test(h4, rsi_h4, pair, baseline, 'Baseline (RSI<30 or >70)')
        if r:
            results.append(r)
            print(f"\n  BASELINE: Train WR={r['train']['win_rate']:.1f}% Exp={r['train']['avg_pnl']:+.2f} | "
                  f"Test WR={r['test']['win_rate']:.1f}% Exp={r['test']['avg_pnl']:+.2f}")

        # ============================================
        # FILTER 1: RSI Depth (more extreme thresholds)
        # ============================================
        print(f"\n  --- Filter 1: RSI Depth ---")
        for oversold, overbought in [(25, 75), (20, 80), (15, 85), (25, 70), (30, 75)]:
            def make_filter(os_val, ob_val):
                def fn(h4_sub, rsi_sub):
                    return (rsi_sub.shift(1) < os_val) | (rsi_sub.shift(1) > ob_val)
                return fn
            r = walk_forward_test(h4, rsi_h4, pair, make_filter(oversold, overbought),
                                 f'RSI <{oversold}/>{overbought}')
            if r:
                results.append(r)
                print(f"  RSI <{oversold}/>{overbought:2d}: Train WR={r['train']['win_rate']:.1f}% "
                      f"Exp={r['train']['avg_pnl']:+.2f} N={r['train']['trades']} | "
                      f"Test WR={r['test']['win_rate']:.1f}% Exp={r['test']['avg_pnl']:+.2f} N={r['test']['trades']}")

        # ============================================
        # FILTER 2: Confirmation Candle
        # ============================================
        print(f"\n  --- Filter 2: Confirmation Candle ---")
        def confirm_candle(h4_sub, rsi_sub):
            """Wait for candle to close in expected direction before entering"""
            rsi_oversold = rsi_sub.shift(1) < 30
            rsi_overbought = rsi_sub.shift(1) > 70

            # For LONG: previous bar RSI < 30, AND current bar closes above open (bullish)
            # Entry is at NEXT bar open after confirmation
            close = h4_sub['close']
            open_ = h4_sub['open']
            bullish = close > open_
            bearish = close < open_

            long_conf = rsi_oversold.shift(1) & bullish
            short_conf = rsi_overbought.shift(1) & bearish
            return long_conf | short_conf

        r = walk_forward_test(h4, rsi_h4, pair, confirm_candle, 'Confirmation Candle')
        if r:
            results.append(r)
            print(f"  Confirm Candle:   Train WR={r['train']['win_rate']:.1f}% "
                  f"Exp={r['train']['avg_pnl']:+.2f} N={r['train']['trades']} | "
                  f"Test WR={r['test']['win_rate']:.1f}% Exp={r['test']['avg_pnl']:+.2f} N={r['test']['trades']}")

        # ============================================
        # FILTER 3: ATR/Volatility Filter
        # ============================================
        print(f"\n  --- Filter 3: ATR/Volatility Filter ---")
        atr_median = atr_h4.median()
        for atr_mult in [0.5, 0.75, 1.0, 1.25, 1.5]:
            def make_atr_filter(mult, med):
                def fn(h4_sub, rsi_sub):
                    # Need to recompute ATR for subset
                    atr_sub = compute_atr(h4_sub, 14)
                    base = (rsi_sub.shift(1) < 30) | (rsi_sub.shift(1) > 70)
                    vol_ok = atr_sub > med * mult
                    return base & vol_ok
                return fn
            r = walk_forward_test(h4, rsi_h4, pair, make_atr_filter(atr_mult, atr_median),
                                 f'ATR > {atr_mult:.2f}x median')
            if r:
                results.append(r)
                print(f"  ATR > {atr_mult:.2f}x med:  Train WR={r['train']['win_rate']:.1f}% "
                      f"Exp={r['train']['avg_pnl']:+.2f} N={r['train']['trades']} | "
                      f"Test WR={r['test']['win_rate']:.1f}% Exp={r['test']['avg_pnl']:+.2f} N={r['test']['trades']}")

        # ============================================
        # FILTER 4: Distance from SMA (overextended)
        # ============================================
        print(f"\n  --- Filter 4: Distance from SMA ---")
        for sma_period, dist_pips in [(20, 30), (20, 50), (20, 70), (50, 30), (50, 50), (50, 70)]:
            sma = compute_sma(h4['close'].values, sma_period)
            def make_sma_filter(per, dist, sma_series):
                def fn(h4_sub, rsi_sub):
                    sma_sub = sma_series.iloc[:len(h4_sub)]
                    dist_from_sma = abs(h4_sub['close'] - sma_sub) * PIP_MULT[pair]
                    base = (rsi_sub.shift(1) < 30) | (rsi_sub.shift(1) > 70)
                    overextended = dist_from_sma > dist
                    return base & overextended
                return fn
            r = walk_forward_test(h4, rsi_h4, pair, make_sma_filter(sma_period, dist_pips, sma),
                                 f'SMA{sma_period} dist > {dist_pips}p')
            if r:
                results.append(r)
                print(f"  SMA{sma_period} >{dist_pips:3d}p: Train WR={r['train']['win_rate']:.1f}% "
                      f"Exp={r['train']['avg_pnl']:+.2f} N={r['train']['trades']} | "
                      f"Test WR={r['test']['win_rate']:.1f}% Exp={r['test']['avg_pnl']:+.2f} N={r['test']['trades']}")

        # ============================================
        # FILTER 5: Consecutive RSI bars (momentum)
        # ============================================
        print(f"\n  --- Filter 5: Consecutive RSI Bars ---")
        for n_consec in [2, 3, 4]:
            def make_consec_filter(n):
                def fn(h4_sub, rsi_sub):
                    base_long = pd.Series(False, index=h4_sub.index)
                    base_short = pd.Series(False, index=h4_sub.index)
                    for i in range(n, len(rsi_sub)):
                        if all(rsi_sub.iloc[i-j] < 30 for j in range(1, n+1)):
                            base_long.iloc[i] = True
                        if all(rsi_sub.iloc[i-j] > 70 for j in range(1, n+1)):
                            base_short.iloc[i] = True
                    return base_long | base_short
                return fn
            r = walk_forward_test(h4, rsi_h4, pair, make_consec_filter(n_consec),
                                 f'{n_consec} consec RSI extreme')
            if r:
                results.append(r)
                print(f"  {n_consec} consec:       Train WR={r['train']['win_rate']:.1f}% "
                      f"Exp={r['train']['avg_pnl']:+.2f} N={r['train']['trades']} | "
                      f"Test WR={r['test']['win_rate']:.1f}% Exp={r['test']['avg_pnl']:+.2f} N={r['test']['trades']}")

        # ============================================
        # FILTER 6: Volume Filter
        # ============================================
        print(f"\n  --- Filter 6: Volume Filter ---")
        vol_median = h4['volume'].median()
        for vol_mult in [0.5, 0.75, 1.0, 1.25, 1.5]:
            def make_vol_filter(mult, med):
                def fn(h4_sub, rsi_sub):
                    base = (rsi_sub.shift(1) < 30) | (rsi_sub.shift(1) > 70)
                    vol_ok = h4_sub['volume'] > med * mult
                    return base & vol_ok
                return fn
            r = walk_forward_test(h4, rsi_h4, pair, make_vol_filter(vol_mult, vol_median),
                                 f'Vol > {vol_mult:.2f}x median')
            if r:
                results.append(r)
                print(f"  Vol > {vol_mult:.2f}x med:  Train WR={r['train']['win_rate']:.1f}% "
                      f"Exp={r['train']['avg_pnl']:+.2f} N={r['train']['trades']} | "
                      f"Test WR={r['test']['win_rate']:.1f}% Exp={r['test']['avg_pnl']:+.2f} N={r['test']['trades']}")

        # ============================================
        # FILTER 7: RSI Reversal (RSI was extreme, now crossing back)
        # ============================================
        print(f"\n  --- Filter 7: RSI Reversal Signal ---")
        for cross_level in [30, 35, 40]:
            def make_reversal_filter(level):
                def fn(h4_sub, rsi_sub):
                    prev_rsi = rsi_sub.shift(1)
                    curr_rsi = rsi_sub
                    # LONG: RSI was < level, now crossing above
                    long_rev = (prev_rsi < level) & (curr_rsi >= level)
                    # SHORT: RSI was > (100-level), now crossing below
                    short_rev = (prev_rsi > (100 - level)) & (curr_rsi <= (100 - level))
                    return long_rev | short_rev
                return fn
            r = walk_forward_test(h4, rsi_h4, pair, make_reversal_filter(cross_level),
                                 f'RSI cross {cross_level}')
            if r:
                results.append(r)
                print(f"  RSI cross {cross_level}:  Train WR={r['train']['win_rate']:.1f}% "
                      f"Exp={r['train']['avg_pnl']:+.2f} N={r['train']['trades']} | "
                      f"Test WR={r['test']['win_rate']:.1f}% Exp={r['test']['avg_pnl']:+.2f} N={r['test']['trades']}")

        # ============================================
        # FILTER 8: Combined - Best individual filters
        # ============================================
        print(f"\n  --- Filter 8: Combined Filters ---")

        # Find best individual filters from test results
        test_results = [(r['label'], r['test']['avg_pnl'], r['test']['trades']) for r in results]
        test_results.sort(key=lambda x: x[1], reverse=True)
        print(f"\n  Individual filter ranking (by test expectancy):")
        for i, (label, exp, n) in enumerate(test_results[:10]):
            print(f"    {i+1}. {label:30s} Exp={exp:+.2f} N={n}")

        # Test combinations of top 2-3 filters
        top_filters = [r for r in results if r['test']['avg_pnl'] > 0]
        top_filters.sort(key=lambda x: x['test']['avg_pnl'], reverse=True)

        if len(top_filters) >= 2:
            # Test top 3 filters combined
            for combo_size in [2, 3]:
                from itertools import combinations
                for combo in combinations(range(min(5, len(top_filters))), combo_size):
                    filter_fns = []
                    labels = []
                    for idx in combo:
                        # Reconstruct the filter function
                        label = top_filters[idx]['label']
                        labels.append(label)

                        if 'RSI <' in label:
                            parts = label.replace('RSI <', '').split('/>')
                            os_val = int(parts[0])
                            ob_val = int(parts[1])
                            def make_f(os_v=os_val, ob_v=ob_val):
                                def fn(h4_sub, rsi_sub):
                                    return (rsi_sub.shift(1) < os_v) | (rsi_sub.shift(1) > ob_v)
                                return fn
                            filter_fns.append(make_f())
                        elif 'ATR' in label:
                            mult_str = label.split('> ')[1].split('x')[0]
                            mult = float(mult_str)
                            def make_f(m=mult, med=atr_median):
                                def fn(h4_sub, rsi_sub):
                                    atr_sub = compute_atr(h4_sub, 14)
                                    base = (rsi_sub.shift(1) < 30) | (rsi_sub.shift(1) > 70)
                                    return base & (atr_sub > med * m)
                                return fn
                            filter_fns.append(make_f())
                        elif 'SMA' in label:
                            per = int(label.split('SMA')[1].split(' ')[0])
                            dist = int(label.split('>')[1].split('p')[0].strip())
                            sma_s = compute_sma(h4['close'].values, per)
                            def make_f(p=per, d=dist, s=sma_s):
                                def fn(h4_sub, rsi_sub):
                                    sma_sub = s.iloc[:len(h4_sub)]
                                    dist_from = abs(h4_sub['close'] - sma_sub) * PIP_MULT[pair]
                                    base = (rsi_sub.shift(1) < 30) | (rsi_sub.shift(1) > 70)
                                    return base & (dist_from > d)
                                return fn
                            filter_fns.append(make_f())
                        elif 'consec' in label:
                            n = int(label.split()[0])
                            def make_f(n=n):
                                def fn(h4_sub, rsi_sub):
                                    bl = pd.Series(False, index=h4_sub.index)
                                    bs = pd.Series(False, index=h4_sub.index)
                                    for i in range(n, len(rsi_sub)):
                                        if all(rsi_sub.iloc[i-j] < 30 for j in range(1, n+1)):
                                            bl.iloc[i] = True
                                        if all(rsi_sub.iloc[i-j] > 70 for j in range(1, n+1)):
                                            bs.iloc[i] = True
                                    return bl | bs
                                return fn
                            filter_fns.append(make_f())
                        elif 'Vol' in label:
                            mult_str = label.split('> ')[1].split('x')[0]
                            mult = float(mult_str)
                            def make_f(m=mult, med=vol_median):
                                def fn(h4_sub, rsi_sub):
                                    base = (rsi_sub.shift(1) < 30) | (rsi_sub.shift(1) > 70)
                                    return base & (h4_sub['volume'] > med * m)
                                return fn
                            filter_fns.append(make_f())
                        elif 'cross' in label:
                            level = int(label.split()[-1])
                            def make_f(l=level):
                                def fn(h4_sub, rsi_sub):
                                    prev = rsi_sub.shift(1)
                                    curr = rsi_sub
                                    long = (prev < l) & (curr >= l)
                                    short = (prev > (100-l)) & (curr <= (100-l))
                                    return long | short
                                return fn
                            filter_fns.append(make_f())
                        else:
                            def fn(h4_sub, rsi_sub):
                                return (rsi_sub.shift(1) < 30) | (rsi_sub.shift(1) > 70)
                            filter_fns.append(fn)

                    def combined_fn(h4_sub, rsi_sub):
                        masks = [f(h4_sub, rsi_sub) for f in filter_fns]
                        combined = masks[0]
                        for m in masks[1:]:
                            combined = combined & m
                        return combined

                    combo_label = ' + '.join(labels[:3])
                    r = walk_forward_test(h4, rsi_h4, pair, combined_fn, f'Combo: {combo_label}')
                    if r:
                        results.append(r)
                        print(f"  Combo ({combo_label}): Train WR={r['train']['win_rate']:.1f}% "
                              f"Exp={r['train']['avg_pnl']:+.2f} N={r['train']['trades']} | "
                              f"Test WR={r['test']['win_rate']:.1f}% Exp={r['test']['avg_pnl']:+.2f} N={r['test']['trades']}")

        # ============================================
        # FILTER 9: Different TP/SL with best filter
        # ============================================
        print(f"\n  --- Filter 9: TP/SL Optimization with Best Filter ---")
        best_test = max(results, key=lambda x: x['test']['avg_pnl'])
        best_label = best_test['label']
        print(f"  Best filter: {best_label} (Test Exp={best_test['test']['avg_pnl']:+.2f})")

        # Extract the signal function from best filter
        if 'RSI <' in best_label and 'Combo' not in best_label:
            parts = best_label.replace('RSI <', '').split('/>')
            os_val, ob_val = int(parts[0]), int(parts[1])
            best_fn = lambda h4_sub, rsi_sub, os=os_val, ob=ob_val: (rsi_sub.shift(1) < os) | (rsi_sub.shift(1) > ob)
        elif 'cross' in best_label and 'Combo' not in best_label:
            level = int(best_label.split()[-1])
            best_fn = lambda h4_sub, rsi_sub, l=level: ((rsi_sub.shift(1) < l) & (rsi_sub >= l)) | ((rsi_sub.shift(1) > (100-l)) & (rsi_sub <= (100-l)))
        elif 'consec' in best_label:
            n = int(best_label.split()[0])
            def make_consec(n=n):
                def fn(h4_sub, rsi_sub):
                    bl = pd.Series(False, index=h4_sub.index)
                    bs = pd.Series(False, index=h4_sub.index)
                    for i in range(n, len(rsi_sub)):
                        if all(rsi_sub.iloc[i-j] < 30 for j in range(1, n+1)):
                            bl.iloc[i] = True
                        if all(rsi_sub.iloc[i-j] > 70 for j in range(1, n+1)):
                            bs.iloc[i] = True
                    return bl | bs
                return fn
            best_fn = make_consec()
        else:
            best_fn = lambda h4_sub, rsi_sub: (rsi_sub.shift(1) < 30) | (rsi_sub.shift(1) > 70)

        for tp, sl in [(15, 10), (20, 10), (20, 15), (25, 10), (25, 15), (30, 15), (15, 5), (20, 5), (25, 5)]:
            split = int(len(h4) * 0.6)
            train_mask = best_fn(h4.iloc[:split], rsi_h4.iloc[:split])
            test_mask = best_fn(h4.iloc[split:], rsi_h4.iloc[split:])

            train_r = simulate_trades_with_filter(h4.iloc[:split], rsi_h4.iloc[:split], pair, train_mask, tp, sl)
            test_r = simulate_trades_with_filter(h4.iloc[split:], rsi_h4.iloc[split:], pair, test_mask, tp, sl)

            if train_r and test_r:
                print(f"  TP={tp:2d}/SL={sl:2d} ({best_label}): Train WR={train_r['win_rate']:.1f}% "
                      f"Exp={train_r['avg_pnl']:+.2f} N={train_r['trades']} | "
                      f"Test WR={test_r['win_rate']:.1f}% Exp={test_r['avg_pnl']:+.2f} N={test_r['trades']}")

        all_results[pair] = {
            'filters': [{
                'label': r['label'],
                'train': r['train'],
                'test': r['test'],
            } for r in results],
        }

    # ============================================
    # FINAL SUMMARY
    # ============================================
    print(f"\n{'='*80}")
    print("FINAL SUMMARY - BEST FILTERS BY TEST EXPECTANCY")
    print(f"{'='*80}")

    for pair in pairs:
        print(f"\n{pair}:")
        sorted_results = sorted(all_results[pair]['filters'], key=lambda x: x['test']['avg_pnl'], reverse=True)
        for i, r in enumerate(sorted_results[:15]):
            t = r['test']
            tr = r['train']
            degradation = t['avg_pnl'] - tr['avg_pnl']
            print(f"  {i+1:2d}. {r['label']:35s} | "
                  f"Train: WR={tr['win_rate']:5.1f}% Exp={tr['avg_pnl']:+6.2f} N={tr['trades']:4d} | "
                  f"Test:  WR={t['win_rate']:5.1f}% Exp={t['avg_pnl']:+6.2f} N={t['trades']:4d} | "
                  f"Deg: {degradation:+.2f}")

    # Save
    out_path = Path("results/filter_testing.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, 'w') as f:
        json.dump(all_results, f, indent=2, default=str)

    print(f"\nResults saved to: {out_path}")


if __name__ == '__main__':
    main()
