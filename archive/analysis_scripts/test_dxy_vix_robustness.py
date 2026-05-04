#!/usr/bin/env python3
"""
DXY SMA10 + VIX Regime - ROBUSTNESS TEST

Goal: Verify if DXY SMA10 edge is real or overfit.
Method: 
1. Multiple walk-forward splits (not just 60/40)
2. Test DXY SMA10 with different TP/SL
3. Combine with VIX regime
4. Check if edge persists across different time periods
"""

import pandas as pd
import numpy as np
from pathlib import Path
import json
import yfinance as yf
from datetime import timedelta
import warnings
warnings.filterwarnings('ignore')

DATA_DIR = Path("statistical_arbitrage/data")
SPREAD = 1.3
PIP_MULT = 100


def load_usdjpy_h4():
    path = DATA_DIR / "USDJPY" / "ohlcv" / "USDJPY-H4-COMBINED.csv"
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


def compute_rsi(closes, period=14):
    s = pd.Series(closes)
    delta = s.diff()
    gain = delta.where(delta > 0, 0).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss
    return 100 - (100 / (1 + rs))


def fetch_and_align(h4_df):
    start = (h4_df.index[0] - timedelta(days=30)).strftime('%Y-%m-%d')
    end = (h4_df.index[-1] + timedelta(days=1)).strftime('%Y-%m-%d')
    vix = yf.download('^VIX', start=start, end=end, progress=False)
    if isinstance(vix.columns, pd.MultiIndex):
        vix.columns = vix.columns.droplevel(1)
    vix_close = vix['Close'].dropna()
    dxy = yf.download('DX-Y.NYB', start=start, end=end, progress=False)
    if isinstance(dxy.columns, pd.MultiIndex):
        dxy.columns = dxy.columns.droplevel(1)
    dxy_close = dxy['Close'].dropna()
    return vix_close.reindex(h4_df.index, method='ffill'), dxy_close.reindex(h4_df.index, method='ffill')


def simulate_trades(h4_df, rsi, signal_mask, tp_pips=25, sl_pips=10, max_bars=20):
    """Fixed exit logic, bar close only, NO look-ahead"""
    trades = []
    for sig_idx in range(len(h4_df)):
        if not signal_mask.iloc[sig_idx]:
            continue
        if sig_idx + 1 >= len(h4_df):
            continue
        prev_rsi = rsi.iloc[sig_idx - 1] if sig_idx > 0 else 50
        is_long = prev_rsi < 50
        entry_price = h4_df.iloc[sig_idx + 1]['open']
        eff_entry = entry_price + SPREAD / PIP_MULT if is_long else entry_price - SPREAD / PIP_MULT
        init_sl = eff_entry - 10 / PIP_MULT if is_long else eff_entry + 10 / PIP_MULT
        scaled_out = False
        first_pnl = 0
        peak_fav = 0
        trail_stop = eff_entry - sl_pips / PIP_MULT if is_long else eff_entry + sl_pips / PIP_MULT
        hit = False
        for j in range(1, min(max_bars + 1, len(h4_df) - sig_idx - 1)):
            bar = h4_df.iloc[sig_idx + 1 + j]
            if is_long:
                if bar['low'] <= init_sl:
                    pnl = (init_sl - eff_entry) * PIP_MULT
                    hit = True
                    break
                if bar['low'] <= trail_stop:
                    exit_p = (trail_stop - eff_entry) * PIP_MULT
                    pnl = first_pnl + exit_p * 0.5 if scaled_out else exit_p
                    hit = True
                    break
                close_fav = (bar['close'] - eff_entry) * PIP_MULT
                if close_fav > peak_fav:
                    peak_fav = close_fav
                    trail_stop = eff_entry + (peak_fav - sl_pips) / PIP_MULT
                if not scaled_out and close_fav >= tp_pips:
                    first_pnl = tp_pips * 0.5
                    scaled_out = True
            else:
                if bar['high'] >= init_sl:
                    pnl = (eff_entry - init_sl) * PIP_MULT
                    hit = True
                    break
                if bar['high'] >= trail_stop:
                    exit_p = (eff_entry - trail_stop) * PIP_MULT
                    pnl = first_pnl + exit_p * 0.5 if scaled_out else exit_p
                    hit = True
                    break
                close_fav = (eff_entry - bar['close']) * PIP_MULT
                if close_fav > peak_fav:
                    peak_fav = close_fav
                    trail_stop = eff_entry - (peak_fav - sl_pips) / PIP_MULT
                if not scaled_out and close_fav >= tp_pips:
                    first_pnl = tp_pips * 0.5
                    scaled_out = True
        if not hit:
            last = h4_df.iloc[min(sig_idx + 1 + max_bars, len(h4_df) - 1)]
            pnl = (last['close'] - eff_entry) * PIP_MULT if is_long else (eff_entry - last['close']) * PIP_MULT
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


def dxy_sma10_signal(rsi_sub, dxy_sub):
    """DXY SMA10 filter: only trade when DXY confirms direction"""
    base = (rsi_sub.shift(1) < 30) | (rsi_sub.shift(1) > 70)
    ok = pd.Series(True, index=rsi_sub.index)
    dxy_sma = dxy_sub.rolling(window=10).mean()
    for i in range(11, len(rsi_sub)):
        prev_rsi = rsi_sub.iloc[i-1]
        dxy_val = dxy_sub.iloc[i-1]
        dxy_ma = dxy_sma.iloc[i-1]
        if pd.isna(dxy_val) or pd.isna(dxy_ma):
            continue
        if prev_rsi < 30 and dxy_val < dxy_ma:
            ok.iloc[i] = False
        if prev_rsi > 70 and dxy_val > dxy_ma:
            ok.iloc[i] = False
    return base & ok


def dxy_vix_combined(rsi_sub, dxy_sub, vix_sub, vix_threshold=18):
    """DXY SMA10 + VIX regime filter"""
    base = (rsi_sub.shift(1) < 30) | (rsi_sub.shift(1) > 70)
    ok = pd.Series(True, index=rsi_sub.index)
    dxy_sma = dxy_sub.rolling(window=10).mean()
    for i in range(11, len(rsi_sub)):
        prev_rsi = rsi_sub.iloc[i-1]
        dxy_val = dxy_sub.iloc[i-1]
        dxy_ma = dxy_sma.iloc[i-1]
        prev_vix = vix_sub.iloc[i-1] if not pd.isna(vix_sub.iloc[i-1]) else 18
        if pd.isna(dxy_val) or pd.isna(dxy_ma):
            continue
        # DXY filter
        if prev_rsi < 30 and dxy_val < dxy_ma:
            ok.iloc[i] = False
        if prev_rsi > 70 and dxy_val > dxy_ma:
            ok.iloc[i] = False
        # VIX regime filter
        if prev_rsi < 30 and prev_vix > vix_threshold + 5:
            ok.iloc[i] = False
        if prev_rsi > 70 and prev_vix < vix_threshold - 5:
            ok.iloc[i] = False
    return base & ok


def walk_forward_rolling(h4, rsi, vix, dxy, signal_fn, tp=25, sl=10, train_bars=1200, step=300):
    """
    Rolling walk-forward: multiple train/test splits.
    This tests if the edge persists across different time periods.
    """
    all_train_results = []
    all_test_results = []

    start = 0
    while start + train_bars + 300 <= len(h4):
        train_end = start + train_bars
        test_end = min(train_end + 300, len(h4))

        h4_train = h4.iloc[start:train_end]
        h4_test = h4.iloc[train_end:test_end]
        rsi_train = rsi.iloc[start:train_end]
        rsi_test = rsi.iloc[train_end:test_end]
        vix_train = vix.iloc[start:train_end]
        vix_test = vix.iloc[train_end:test_end]
        dxy_train = dxy.iloc[start:train_end]
        dxy_test = dxy.iloc[train_end:test_end]

        train_mask = signal_fn(rsi_train, dxy_train, vix_train)
        test_mask = signal_fn(rsi_test, dxy_test, vix_test)

        train_r = simulate_trades(h4_train, rsi_train, train_mask, tp, sl)
        test_r = simulate_trades(h4_test, rsi_test, test_mask, tp, sl)

        if train_r and test_r:
            all_train_results.append(train_r)
            all_test_results.append(test_r)

        start += step

    return all_train_results, all_test_results


def main():
    print("=" * 80)
    print("DXY SMA10 + VIX - ROBUSTNESS TEST")
    print("=" * 80)

    h4 = load_usdjpy_h4()
    vix, dxy = fetch_and_align(h4)
    rsi = compute_rsi(h4['close'].values, 14)

    print(f"\nData: {len(h4)} H4 bars, {h4.index[0]} to {h4.index[-1]}")
    print(f"VIX range: {vix.min():.2f} - {vix.max():.2f}")
    print(f"DXY range: {dxy.min():.2f} - {dxy.max():.2f}")

    results = {}

    # ===== TEST 1: Rolling Walk-Forward (DXY SMA10) =====
    print(f"\n{'='*60}")
    print("TEST 1: Rolling Walk-Forward - DXY SMA10")
    print(f"{'='*60}")
    print(f"  Train: 1200 bars (~6 months), Test: 300 bars (~2 months)")
    print(f"  Step: 300 bars (~2 months)")

    def dxy_fn(rsi_s, dxy_s, vix_s):
        return dxy_sma10_signal(rsi_s, dxy_s)

    for tp, sl in [(15, 10), (20, 10), (25, 10), (30, 10), (20, 15), (25, 15), (30, 15)]:
        train_rs, test_rs = walk_forward_rolling(h4, rsi, vix, dxy, dxy_fn, tp, sl)

        if test_rs:
            avg_wr = np.mean([r['win_rate'] for r in test_rs])
            avg_exp = np.mean([r['avg_pnl'] for r in test_rs])
            total_trades = sum(r['trades'] for r in test_rs)
            total_pnl = sum(r['total_pnl'] for r in test_rs)
            # Check consistency: how many periods were profitable?
            profitable_periods = sum(1 for r in test_rs if r['avg_pnl'] > 0)

            key = f'DXY SMA10 TP={tp}/SL={sl}'
            results[key] = {
                'avg_wr': avg_wr, 'avg_exp': avg_exp,
                'total_trades': total_trades, 'total_pnl': total_pnl,
                'periods': len(test_rs), 'profitable_periods': profitable_periods,
                'period_results': test_rs,
            }

            print(f"\n  TP={tp:2d}/SL={sl:2d}:")
            print(f"    Periods: {len(test_rs)}, Profitable: {profitable_periods}/{len(test_rs)}")
            print(f"    Avg WR: {avg_wr:.1f}%, Avg Exp: {avg_exp:+.2f} pips")
            print(f"    Total: {total_trades} trades, {total_pnl:+.1f} pips")
            for i, r in enumerate(test_rs):
                print(f"      Period {i+1}: WR={r['win_rate']:.1f}% Exp={r['avg_pnl']:+.2f} N={r['trades']}")

    # ===== TEST 2: Rolling Walk-Forward (DXY SMA10 + VIX) =====
    print(f"\n{'='*60}")
    print("TEST 2: Rolling Walk-Forward - DXY SMA10 + VIX Regime")
    print(f"{'='*60}")

    for vt in [15, 18, 20]:
        for tp, sl in [(20, 10), (25, 10), (30, 10), (25, 15)]:
            def combo_fn(rsi_s, dxy_s, vix_s, vth=vt):
                return dxy_vix_combined(rsi_s, dxy_s, vix_s, vth)

            train_rs, test_rs = walk_forward_rolling(h4, rsi, vix, dxy, combo_fn, tp, sl)

            if test_rs:
                avg_wr = np.mean([r['win_rate'] for r in test_rs])
                avg_exp = np.mean([r['avg_pnl'] for r in test_rs])
                total_trades = sum(r['trades'] for r in test_rs)
                total_pnl = sum(r['total_pnl'] for r in test_rs)
                profitable_periods = sum(1 for r in test_rs if r['avg_pnl'] > 0)

                key = f'DXY+VIX V{vt} TP={tp}/SL={sl}'
                results[key] = {
                    'avg_wr': avg_wr, 'avg_exp': avg_exp,
                    'total_trades': total_trades, 'total_pnl': total_pnl,
                    'periods': len(test_rs), 'profitable_periods': profitable_periods,
                    'period_results': test_rs,
                }

                print(f"\n  VIX>{vt} TP={tp:2d}/SL={sl:2d}:")
                print(f"    Periods: {len(test_rs)}, Profitable: {profitable_periods}/{len(test_rs)}")
                print(f"    Avg WR: {avg_wr:.1f}%, Avg Exp: {avg_exp:+.2f} pips")
                print(f"    Total: {total_trades} trades, {total_pnl:+.1f} pips")

    # ===== TEST 3: Baseline comparison (same rolling test) =====
    print(f"\n{'='*60}")
    print("TEST 3: Baseline - RSI Only (same rolling test)")
    print(f"{'='*60}")

    def baseline_fn(rsi_s, dxy_s, vix_s):
        return (rsi_s.shift(1) < 30) | (rsi_s.shift(1) > 70)

    train_rs, test_rs = walk_forward_rolling(h4, rsi, vix, dxy, baseline_fn, 25, 10)
    if test_rs:
        avg_wr = np.mean([r['win_rate'] for r in test_rs])
        avg_exp = np.mean([r['avg_pnl'] for r in test_rs])
        total_trades = sum(r['trades'] for r in test_rs)
        total_pnl = sum(r['total_pnl'] for r in test_rs)
        profitable_periods = sum(1 for r in test_rs if r['avg_pnl'] > 0)

        print(f"\n  Baseline TP=25/SL=10:")
        print(f"    Periods: {len(test_rs)}, Profitable: {profitable_periods}/{len(test_rs)}")
        print(f"    Avg WR: {avg_wr:.1f}%, Avg Exp: {avg_exp:+.2f} pips")
        print(f"    Total: {total_trades} trades, {total_pnl:+.1f} pips")

        results['Baseline TP=25/SL=10'] = {
            'avg_wr': avg_wr, 'avg_exp': avg_exp,
            'total_trades': total_trades, 'total_pnl': total_pnl,
            'periods': len(test_rs), 'profitable_periods': profitable_periods,
        }

    # ===== FINAL SUMMARY =====
    print(f"\n{'='*80}")
    print("FINAL SUMMARY - RANKED BY AVERAGE EXPECTANCY")
    print(f"{'='*80}")
    print(f"\n  {'Strategy':35s} | {'Periods':8s} | {'Profit%':8s} | {'Avg WR':7s} | {'Avg Exp':8s} | {'Total N':8s} | {'Total P/L':10s}")
    print(f"  {'-'*90}")

    sorted_r = sorted(results.items(), key=lambda x: x[1]['avg_exp'], reverse=True)
    for label, r in sorted_r:
        profit_pct = r['profitable_periods'] / r['periods'] * 100 if r['periods'] > 0 else 0
        print(f"  {label:35s} | {r['periods']:8d} | {profit_pct:7.1f}% | {r['avg_wr']:6.1f}% | {r['avg_exp']:+7.2f} | {r['total_trades']:8d} | {r['total_pnl']:+10.1f}")

    # Overfitting check
    print(f"\n{'='*80}")
    print("OVERFITTING CHECK")
    print(f"{'='*80}")
    print(f"\n  A strategy is overfit if:")
    print(f"  - It works in some periods but not others (low profitable%)")
    print(f"  - Small changes in parameters cause big changes in results")
    print(f"  - Test performance is much worse than train")

    for label, r in sorted_r[:5]:
        profit_pct = r['profitable_periods'] / r['periods'] * 100 if r['periods'] > 0 else 0
        consistent = "✓ CONSISTENT" if profit_pct >= 60 else "✗ INCONSISTENT"
        print(f"  {label:35s} | {profit_pct:5.1f}% profitable | {consistent}")

    # Save
    out_path = Path("results/dxy_vix_robustness_test.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    # Save summary only (not full period results to keep file small)
    summary = {}
    for label, r in results.items():
        summary[label] = {k: v for k, v in r.items() if k != 'period_results'}

    with open(out_path, 'w') as f:
        json.dump(summary, f, indent=2)

    print(f"\nResults saved to: {out_path}")


if __name__ == '__main__':
    main()
