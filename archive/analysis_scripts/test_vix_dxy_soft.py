#!/usr/bin/env python3
"""
VIX + DXY Filter Testing - SOFT FILTERS

Instead of hard filters (AND logic), test:
1. VIX/DXY as signal WEIGHTS (adjust TP/SL based on regime)
2. VIX/DXY as DIRECTION filters (only take trades aligned with macro)
3. VIX/DXY as ENTRY TIMING (wait for alignment)

Uses REAL data from yfinance. Walk-forward validation.
"""

import pandas as pd
import numpy as np
from pathlib import Path
import json
import yfinance as yf
from datetime import datetime, timedelta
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
    """Fetch VIX and DXY, align to H4"""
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

    vix_aligned = vix_close.reindex(h4_df.index, method='ffill')
    dxy_aligned = dxy_close.reindex(h4_df.index, method='ffill')

    print(f"  VIX: {len(vix_close)} daily → {vix_aligned.notna().sum()} H4 bars")
    print(f"  DXY: {len(dxy_close)} daily → {dxy_aligned.notna().sum()} H4 bars")
    print(f"  VIX range: {vix_aligned.min():.2f} - {vix_aligned.max():.2f}")
    print(f"  DXY range: {dxy_aligned.min():.2f} - {dxy_aligned.max():.2f}")

    return vix_aligned, dxy_aligned


def simulate_trades(h4_df, rsi, signal_mask, tp_pips=25, sl_pips=10, max_bars=20):
    """Fixed exit logic, bar close only"""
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

        trades.append({'pnl': pnl, 'win': pnl > 0, 'direction': 'LONG' if is_long else 'SHORT'})

    if not trades:
        return None
    total = len(trades)
    wins = sum(1 for t in trades if t['win'])
    total_pnl = sum(t['pnl'] for t in trades)
    longs = [t for t in trades if t['direction'] == 'LONG']
    shorts = [t for t in trades if t['direction'] == 'SHORT']
    return {
        'trades': total, 'wins': wins, 'losses': total - wins,
        'win_rate': wins / total * 100,
        'avg_pnl': total_pnl / total, 'total_pnl': total_pnl,
        'long_trades': len(longs),
        'short_trades': len(shorts),
        'long_wr': sum(1 for t in longs if t['win']) / len(longs) * 100 if longs else 0,
        'short_wr': sum(1 for t in shorts if t['win']) / len(shorts) * 100 if shorts else 0,
    }


def main():
    print("=" * 80)
    print("VIX + DXY FILTER TESTING - SOFT FILTERS")
    print("=" * 80)

    h4 = load_usdjpy_h4()
    print(f"\nUSD/JPY H4: {len(h4)} bars, {h4.index[0]} to {h4.index[-1]}")

    vix, dxy = fetch_and_align(h4)
    rsi = compute_rsi(h4['close'].values, 14)
    dxy_sma20 = dxy.rolling(window=20).mean()
    vix_median = vix.median()

    split = int(len(h4) * 0.6)
    print(f"\nSplit: Train={split}, Test={len(h4)-split}")

    results = []

    # ===== BASELINE =====
    base_mask = (rsi.shift(1) < 30) | (rsi.shift(1) > 70)
    base_train = simulate_trades(h4.iloc[:split], rsi.iloc[:split], base_mask.iloc[:split], 25, 10)
    base_test = simulate_trades(h4.iloc[split:], rsi.iloc[split:], base_mask.iloc[split:], 25, 10)
    if base_train and base_test:
        results.append({'label': 'Baseline (RSI only)', 'train': base_train, 'test': base_test})
        print(f"\n  Baseline: Train WR={base_train['win_rate']:.1f}% Exp={base_train['avg_pnl']:+.2f} N={base_train['trades']} | "
              f"Test WR={base_test['win_rate']:.1f}% Exp={base_test['avg_pnl']:+.2f} N={base_test['trades']}")

    # ===== TEST 1: VIX Regime Filter (soft - only filter one direction) =====
    print(f"\n--- Test 1: VIX Regime Filter ---")
    # Idea: When VIX is HIGH, SHORT signals are stronger (risk off = JPY up)
    # When VIX is LOW, LONG signals are stronger (risk on = JPY down)
    # But we DON'T filter out the other direction entirely
    for vix_threshold in [15, 18, 20]:
        def make_vix_regime(vt=vix_threshold):
            def fn(rsi_sub, vix_sub):
                base = (rsi_sub.shift(1) < 30) | (rsi_sub.shift(1) > 70)
                regime_ok = pd.Series(True, index=rsi_sub.index)
                for i in range(1, len(rsi_sub)):
                    prev_rsi = rsi_sub.iloc[i-1]
                    prev_vix = vix_sub.iloc[i-1] if i-1 < len(vix_sub) else vix_median
                    if pd.isna(prev_vix):
                        prev_vix = vix_median
                    # Block LONG when VIX is very high (risk off = bad for LONG JPY pairs)
                    if prev_rsi < 30 and prev_vix > vt + 5:
                        regime_ok.iloc[i] = False
                    # Block SHORT when VIX is very low (risk on = bad for SHORT JPY pairs)
                    if prev_rsi > 70 and prev_vix < vt - 5:
                        regime_ok.iloc[i] = False
                return base & regime_ok
            return fn

        mask_train = make_vix_regime()(rsi.iloc[:split], vix.iloc[:split])
        mask_test = make_vix_regime()(rsi.iloc[split:], vix.iloc[split:])

        train_r = simulate_trades(h4.iloc[:split], rsi.iloc[:split], mask_train, 25, 10)
        test_r = simulate_trades(h4.iloc[split:], rsi.iloc[split:], mask_test, 25, 10)

        if train_r and test_r:
            results.append({'label': f'VIX regime >{vix_threshold}', 'train': train_r, 'test': test_r})
            print(f"  VIX regime {vix_threshold}: Train WR={train_r['win_rate']:.1f}% Exp={train_r['avg_pnl']:+.2f} N={train_r['trades']} L:{train_r['long_trades']} S:{train_r['short_trades']} | "
                  f"Test WR={test_r['win_rate']:.1f}% Exp={test_r['avg_pnl']:+.2f} N={test_r['trades']} L:{test_r['long_trades']} S:{test_r['short_trades']}")

    # ===== TEST 2: DXY Trend Filter (soft) =====
    print(f"\n--- Test 2: DXY Trend Filter ---")
    # Idea: Only LONG USD/JPY when DXY is above its SMA (USD strong)
    # Only SHORT USD/JPY when DXY is below its SMA (USD weak)
    for dxy_period in [10, 20, 30]:
        def make_dxy_trend(per=dxy_period):
            def fn(rsi_sub, dxy_sub):
                base = (rsi_sub.shift(1) < 30) | (rsi_sub.shift(1) > 70)
                trend_ok = pd.Series(True, index=rsi_sub.index)
                dxy_sma = dxy_sub.rolling(window=per).mean()
                for i in range(per + 1, len(rsi_sub)):
                    prev_rsi = rsi_sub.iloc[i-1]
                    dxy_val = dxy_sub.iloc[i-1]
                    dxy_ma = dxy_sma.iloc[i-1]
                    if pd.isna(dxy_val) or pd.isna(dxy_ma):
                        continue
                    # Block LONG when DXY is below SMA (USD weak)
                    if prev_rsi < 30 and dxy_val < dxy_ma:
                        trend_ok.iloc[i] = False
                    # Block SHORT when DXY is above SMA (USD strong)
                    if prev_rsi > 70 and dxy_val > dxy_ma:
                        trend_ok.iloc[i] = False
                return base & trend_ok
            return fn

        mask_train = make_dxy_trend(dxy_period)(rsi.iloc[:split], dxy.iloc[:split])
        mask_test = make_dxy_trend(dxy_period)(rsi.iloc[split:], dxy.iloc[split:])

        train_r = simulate_trades(h4.iloc[:split], rsi.iloc[:split], mask_train, 25, 10)
        test_r = simulate_trades(h4.iloc[split:], rsi.iloc[split:], mask_test, 25, 10)

        if train_r and test_r:
            results.append({'label': f'DXY trend SMA{dxy_period}', 'train': train_r, 'test': test_r})
            print(f"  DXY SMA{dxy_period}:    Train WR={train_r['win_rate']:.1f}% Exp={train_r['avg_pnl']:+.2f} N={train_r['trades']} L:{train_r['long_trades']} S:{train_r['short_trades']} | "
                  f"Test WR={test_r['win_rate']:.1f}% Exp={test_r['avg_pnl']:+.2f} N={test_r['trades']} L:{test_r['long_trades']} S:{test_r['short_trades']}")

    # ===== TEST 3: VIX + DXY Combined (soft) =====
    print(f"\n--- Test 3: VIX + DXY Combined (Soft) ---")
    for vt, dp in [(18, 20), (15, 10), (20, 30)]:
        def make_soft_combo(vt=vt, dp=dp):
            def fn(rsi_sub, vix_sub, dxy_sub):
                base = (rsi_sub.shift(1) < 30) | (rsi_sub.shift(1) > 70)
                ok = pd.Series(True, index=rsi_sub.index)
                dxy_sma = dxy_sub.rolling(window=dp).mean()
                for i in range(dp + 1, len(rsi_sub)):
                    prev_rsi = rsi_sub.iloc[i-1]
                    prev_vix = vix_sub.iloc[i-1] if not pd.isna(vix_sub.iloc[i-1]) else vix_median
                    dxy_val = dxy_sub.iloc[i-1]
                    dxy_ma = dxy_sma.iloc[i-1]
                    if pd.isna(dxy_val) or pd.isna(dxy_ma):
                        continue

                    # LONG: block if VIX too high AND DXY below SMA (double bad)
                    if prev_rsi < 30 and prev_vix > vt + 5 and dxy_val < dxy_ma:
                        ok.iloc[i] = False
                    # SHORT: block if VIX too low AND DXY above SMA (double bad)
                    if prev_rsi > 70 and prev_vix < vt - 5 and dxy_val > dxy_ma:
                        ok.iloc[i] = False
                return base & ok
            return fn

        mask_train = make_soft_combo()(rsi.iloc[:split], vix.iloc[:split], dxy.iloc[:split])
        mask_test = make_soft_combo()(rsi.iloc[split:], vix.iloc[split:], dxy.iloc[split:])

        train_r = simulate_trades(h4.iloc[:split], rsi.iloc[:split], mask_train, 25, 10)
        test_r = simulate_trades(h4.iloc[split:], rsi.iloc[split:], mask_test, 25, 10)

        if train_r and test_r:
            results.append({'label': f'VIX+DXY soft V{vt}D{dp}', 'train': train_r, 'test': test_r})
            print(f"  VIX+DXY soft V{vt}D{dp}: Train WR={train_r['win_rate']:.1f}% Exp={train_r['avg_pnl']:+.2f} N={train_r['trades']} L:{train_r['long_trades']} S:{train_r['short_trades']} | "
                  f"Test WR={test_r['win_rate']:.1f}% Exp={test_r['avg_pnl']:+.2f} N={test_r['trades']} L:{test_r['long_trades']} S:{test_r['short_trades']}")

    # ===== TEST 4: VIX/DXY as TP/SL Adjusters =====
    print(f"\n--- Test 4: VIX/DXY as TP/SL Adjusters ---")
    # Idea: When VIX is high, widen SL (more volatility), increase TP (bigger moves)
    # When VIX is low, tighten SL, reduce TP
    # This tests if regime-adaptive exits work better than fixed exits

    base_mask_all = (rsi.shift(1) < 30) | (rsi.shift(1) > 70)

    # Simulate with different TP/SL based on VIX regime
    for vix_high_tp, vix_high_sl, vix_low_tp, vix_low_sl in [
        (30, 15, 20, 10),
        (35, 15, 15, 10),
        (40, 20, 20, 10),
    ]:
        def simulate_regime_exits(rsi_sub, vix_sub, h4_sub, vt=18):
            trades = []
            for sig_idx in range(len(h4_sub)):
                if not base_mask_all.iloc[h4_sub.index.get_loc(h4_sub.index[sig_idx])]:
                    continue
                if sig_idx + 1 >= len(h4_sub):
                    continue

                prev_rsi = rsi_sub.iloc[sig_idx - 1] if sig_idx > 0 else 50
                is_long = prev_rsi < 50
                entry_price = h4_sub.iloc[sig_idx + 1]['open']
                eff_entry = entry_price + SPREAD / PIP_MULT if is_long else entry_price - SPREAD / PIP_MULT

                # Adjust TP/SL based on VIX regime
                prev_vix = vix_sub.iloc[sig_idx - 1] if sig_idx > 0 and sig_idx - 1 < len(vix_sub) else vix_median
                if pd.isna(prev_vix):
                    prev_vix = vix_median

                if prev_vix > vt:
                    tp, sl = vix_high_tp, vix_high_sl
                else:
                    tp, sl = vix_low_tp, vix_low_sl

                init_sl = eff_entry - 10 / PIP_MULT if is_long else eff_entry + 10 / PIP_MULT
                scaled_out = False
                first_pnl = 0
                peak_fav = 0
                trail_stop = eff_entry - sl / PIP_MULT if is_long else eff_entry + sl / PIP_MULT

                hit = False
                for j in range(1, min(21, len(h4_sub) - sig_idx - 1)):
                    bar = h4_sub.iloc[sig_idx + 1 + j]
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
                            trail_stop = eff_entry + (peak_fav - sl) / PIP_MULT
                        if not scaled_out and close_fav >= tp:
                            first_pnl = tp * 0.5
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
                            trail_stop = eff_entry - (peak_fav - sl) / PIP_MULT
                        if not scaled_out and close_fav >= tp:
                            first_pnl = tp * 0.5
                            scaled_out = True

                if not hit:
                    last = h4_sub.iloc[min(sig_idx + 1 + 20, len(h4_sub) - 1)]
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

        train_r = simulate_regime_exits(rsi.iloc[:split], vix.iloc[:split], h4.iloc[:split], vt=18)
        test_r = simulate_regime_exits(rsi.iloc[split:], vix.iloc[split:], h4.iloc[split:], vt=18)

        if train_r and test_r:
            label = f'Regime exits H{vix_high_tp}/{vix_high_sl} L{vix_low_tp}/{vix_low_sl}'
            results.append({'label': label, 'train': train_r, 'test': test_r})
            print(f"  {label}: Train WR={train_r['win_rate']:.1f}% Exp={train_r['avg_pnl']:+.2f} N={train_r['trades']} | "
                  f"Test WR={test_r['win_rate']:.1f}% Exp={test_r['avg_pnl']:+.2f} N={test_r['trades']}")

    # ===== TEST 5: Analyze LONG vs SHORT separately with VIX/DXY =====
    print(f"\n--- Test 5: LONG vs SHORT Analysis with VIX/DXY ---")
    # Separate analysis: does VIX help SHORT more than LONG?
    long_mask = rsi.shift(1) < 30
    short_mask = rsi.shift(1) > 70

    long_train = simulate_trades(h4.iloc[:split], rsi.iloc[:split], long_mask.iloc[:split], 25, 10)
    long_test = simulate_trades(h4.iloc[split:], rsi.iloc[split:], long_mask.iloc[split:], 25, 10)
    short_train = simulate_trades(h4.iloc[:split], rsi.iloc[:split], short_mask.iloc[:split], 25, 10)
    short_test = simulate_trades(h4.iloc[split:], rsi.iloc[split:], short_mask.iloc[split:], 25, 10)

    if long_train and long_test:
        print(f"  LONG only:   Train WR={long_train['win_rate']:.1f}% Exp={long_train['avg_pnl']:+.2f} N={long_train['trades']} | "
              f"Test WR={long_test['win_rate']:.1f}% Exp={long_test['avg_pnl']:+.2f} N={long_test['trades']}")
    if short_train and short_test:
        print(f"  SHORT only:  Train WR={short_train['win_rate']:.1f}% Exp={short_train['avg_pnl']:+.2f} N={short_train['trades']} | "
              f"Test WR={short_test['win_rate']:.1f}% Exp={short_test['avg_pnl']:+.2f} N={short_test['trades']}")

    # Now filter SHORT by VIX > median
    def short_vix_high(rsi_sub, vix_sub):
        ok = pd.Series(False, index=rsi_sub.index)
        for i in range(1, len(rsi_sub)):
            if rsi_sub.iloc[i-1] > 70:
                prev_vix = vix_sub.iloc[i-1] if not pd.isna(vix_sub.iloc[i-1]) else vix_median
                if prev_vix > vix_median:
                    ok.iloc[i] = True
        return ok

    # Now filter LONG by DXY above SMA
    def long_dxy_up(rsi_sub, dxy_sub):
        ok = pd.Series(False, index=rsi_sub.index)
        dxy_sma = dxy_sub.rolling(window=20).mean()
        for i in range(21, len(rsi_sub)):
            if rsi_sub.iloc[i-1] < 30:
                dxy_val = dxy_sub.iloc[i-1]
                dxy_ma = dxy_sma.iloc[i-1]
                if not pd.isna(dxy_val) and not pd.isna(dxy_ma) and dxy_val > dxy_ma:
                    ok.iloc[i] = True
        return ok

    sv_train = short_vix_high(rsi.iloc[:split], vix.iloc[:split])
    sv_test = short_vix_high(rsi.iloc[split:], vix.iloc[split:])
    sv_train_r = simulate_trades(h4.iloc[:split], rsi.iloc[:split], sv_train, 25, 10)
    sv_test_r = simulate_trades(h4.iloc[split:], rsi.iloc[split:], sv_test, 25, 10)

    ld_train = long_dxy_up(rsi.iloc[:split], dxy.iloc[:split])
    ld_test = long_dxy_up(rsi.iloc[split:], dxy.iloc[split:])
    ld_train_r = simulate_trades(h4.iloc[:split], rsi.iloc[:split], ld_train, 25, 10)
    ld_test_r = simulate_trades(h4.iloc[split:], rsi.iloc[split:], ld_test, 25, 10)

    if sv_train_r and sv_test_r:
        results.append({'label': 'SHORT + VIX>median', 'train': sv_train_r, 'test': sv_test_r})
        print(f"  SHORT+VIX>med: Train WR={sv_train_r['win_rate']:.1f}% Exp={sv_train_r['avg_pnl']:+.2f} N={sv_train_r['trades']} | "
              f"Test WR={sv_test_r['win_rate']:.1f}% Exp={sv_test_r['avg_pnl']:+.2f} N={sv_test_r['trades']}")

    if ld_train_r and ld_test_r:
        results.append({'label': 'LONG + DXY>SMA20', 'train': ld_train_r, 'test': ld_test_r})
        print(f"  LONG+DXY>SMA:  Train WR={ld_train_r['win_rate']:.1f}% Exp={ld_train_r['avg_pnl']:+.2f} N={ld_train_r['trades']} | "
              f"Test WR={ld_test_r['win_rate']:.1f}% Exp={ld_test_r['avg_pnl']:+.2f} N={ld_test_r['trades']}")

    # Combined: SHORT+VIX + LONG+DXY
    def combined_dir(rsi_sub, vix_sub, dxy_sub):
        short_ok = short_vix_high(rsi_sub, vix_sub)
        long_ok = long_dxy_up(rsi_sub, dxy_sub)
        return short_ok | long_ok

    comb_train = combined_dir(rsi.iloc[:split], vix.iloc[:split], dxy.iloc[:split])
    comb_test = combined_dir(rsi.iloc[split:], vix.iloc[split:], dxy.iloc[split:])
    comb_train_r = simulate_trades(h4.iloc[:split], rsi.iloc[:split], comb_train, 25, 10)
    comb_test_r = simulate_trades(h4.iloc[split:], rsi.iloc[split:], comb_test, 25, 10)

    if comb_train_r and comb_test_r:
        results.append({'label': 'SHORT+VIX + LONG+DXY', 'train': comb_train_r, 'test': comb_test_r})
        print(f"  S+VIX+L+DXY:   Train WR={comb_train_r['win_rate']:.1f}% Exp={comb_train_r['avg_pnl']:+.2f} N={comb_train_r['trades']} | "
              f"Test WR={comb_test_r['win_rate']:.1f}% Exp={comb_test_r['avg_pnl']:+.2f} N={comb_test_r['trades']}")

    # ===== FINAL SUMMARY =====
    print(f"\n{'='*80}")
    print("FINAL SUMMARY - VIX/DXY FILTER RESULTS")
    print(f"{'='*80}")

    sorted_r = sorted(results, key=lambda x: x['test']['avg_pnl'], reverse=True)
    for i, r in enumerate(sorted_r):
        t = r['test']
        tr = r['train']
        deg = t['avg_pnl'] - tr['avg_pnl']
        print(f"  {i+1:2d}. {r['label']:35s} | "
              f"Train: WR={tr['win_rate']:5.1f}% Exp={tr['avg_pnl']:+6.2f} N={tr['trades']:4d} | "
              f"Test:  WR={t['win_rate']:5.1f}% Exp={t['avg_pnl']:+6.2f} N={t['trades']:4d} | "
              f"Deg: {deg:+.2f}")

    # Save
    out_path = Path("results/vix_dxy_soft_filter_test.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, 'w') as f:
        json.dump(results, f, indent=2)

    print(f"\nResults saved to: {out_path}")


if __name__ == '__main__':
    main()
