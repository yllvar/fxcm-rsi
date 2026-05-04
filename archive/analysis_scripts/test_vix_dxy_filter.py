#!/usr/bin/env python3
"""
VIX + DXY Filter Testing for USD/JPY

Tests if adding VIX and DXY filters improves the RSI baseline strategy.
Uses REAL data from yfinance (not synthetic/outdated).
Walk-forward validation with correct exit logic.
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
SPREAD = 1.3  # USD/JPY spread
PIP_MULT = 100


def load_usdjpy_h4():
    """Load USD/JPY H4 data"""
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


def fetch_vix_dxy_data(start_date, end_date):
    """
    Fetch VIX and DXY data from yfinance.
    Returns DataFrames aligned to USD/JPY H4 timestamps.
    """
    print(f"  Fetching VIX (^VIX) from {start_date} to {end_date}...")
    vix = yf.download('^VIX', start=start_date, end=end_date, progress=False)
    if vix.empty:
        print("  WARNING: VIX data empty, trying alternative ticker...")
        vix = yf.download('VIXY', start=start_date, end=end_date, progress=False)

    print(f"  Fetching DXY (DX-Y.NYB) from {start_date} to {end_date}...")
    dxy = yf.download('DX-Y.NYB', start=start_date, end=end_date, progress=False)
    if dxy.empty:
        print("  WARNING: DXY data empty, trying UUP as proxy...")
        dxy = yf.download('UUP', start=start_date, end=end_date, progress=False)

    # Clean up multi-level columns if present
    if isinstance(vix.columns, pd.MultiIndex):
        vix.columns = vix.columns.droplevel(1)
    if isinstance(dxy.columns, pd.MultiIndex):
        dxy.columns = dxy.columns.droplevel(1)

    print(f"  VIX data: {len(vix)} rows, columns: {list(vix.columns)}")
    print(f"  DXY data: {len(dxy)} rows, columns: {list(dxy.columns)}")

    # Determine close column
    vix_close_col = 'Close' if 'Close' in vix.columns else (vix.columns[0] if len(vix.columns) > 0 else None)
    dxy_close_col = 'Close' if 'Close' in dxy.columns else (dxy.columns[0] if len(dxy.columns) > 0 else None)

    if vix_close_col is None or dxy_close_col is None:
        print("  ERROR: Could not find Close column")
        print(f"  VIX columns: {list(vix.columns)}")
        print(f"  DXY columns: {list(dxy.columns)}")
        return None, None

    vix_series = vix[vix_close_col].dropna()
    dxy_series = dxy[dxy_close_col].dropna()

    print(f"  VIX range: {vix_series.min():.2f} - {vix_series.max():.2f}")
    print(f"  DXY range: {dxy_series.min():.2f} - {dxy_series.max():.2f}")

    return vix_series, dxy_series


def align_vix_dxy_to_h4(h4_df, vix_series, dxy_series):
    """
    Align daily VIX/DXY data to H4 timestamps using forward fill.
    """
    # Create H4-aligned index
    vix_aligned = vix_series.reindex(h4_df.index, method='ffill')
    dxy_aligned = dxy_series.reindex(h4_df.index, method='ffill')

    # Drop rows where we don't have VIX/DXY data
    valid = vix_aligned.notna() & dxy_aligned.notna()
    print(f"  Aligned VIX: {vix_aligned.notna().sum()}/{len(h4_df)} bars")
    print(f"  Aligned DXY: {dxy_aligned.notna().sum()}/{len(h4_df)} bars")
    print(f"  Valid (both): {valid.sum()}/{len(h4_df)} bars")

    return vix_aligned, dxy_aligned, valid


def simulate_trades(h4_df, rsi, signal_mask, tp_pips=25, sl_pips=10, max_bars=20):
    """
    FIXED exit logic: Scale@TP/Trail@SL, bar close only, NO look-ahead.
    """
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


def main():
    print("=" * 80)
    print("VIX + DXY FILTER TESTING - USD/JPY")
    print("=" * 80)

    # Load USD/JPY H4 data
    h4 = load_usdjpy_h4()
    print(f"\nUSD/JPY H4 data:")
    print(f"  Bars: {len(h4)}")
    print(f"  Range: {h4.index[0]} to {h4.index[-1]}")

    # Fetch VIX and DXY
    start = (h4.index[0] - timedelta(days=30)).strftime('%Y-%m-%d')
    end = (h4.index[-1] + timedelta(days=1)).strftime('%Y-%m-%d')
    vix_series, dxy_series = fetch_vix_dxy_data(start, end)

    if vix_series is None or dxy_series is None:
        print("\nERROR: Could not fetch VIX/DXY data. Exiting.")
        return

    # Align to H4
    vix_aligned, dxy_aligned, valid_mask = align_vix_dxy_to_h4(h4, vix_series, dxy_series)

    # Compute RSI
    rsi = compute_rsi(h4['close'].values, 14)

    # Split data
    split = int(len(h4) * 0.6)
    print(f"\nWalk-forward split: Train={split} bars, Test={len(h4)-split} bars")

    results = []

    # ===== BASELINE: RSI only (no VIX/DXY) =====
    print(f"\n--- Baseline: RSI Only ---")
    base_mask = (rsi.shift(1) < 30) | (rsi.shift(1) > 70)
    base_mask_train = base_mask.iloc[:split] & valid_mask.iloc[:split]
    base_mask_test = base_mask.iloc[split:] & valid_mask.iloc[split:]

    base_train = simulate_trades(h4.iloc[:split], rsi.iloc[:split], base_mask_train, 25, 10)
    base_test = simulate_trades(h4.iloc[split:], rsi.iloc[split:], base_mask_test, 25, 10)

    if base_train and base_test:
        results.append({'label': 'Baseline (RSI only)', 'train': base_train, 'test': base_test})
        print(f"  Train: WR={base_train['win_rate']:.1f}% Exp={base_train['avg_pnl']:+.2f} N={base_train['trades']}")
        print(f"  Test:  WR={base_test['win_rate']:.1f}% Exp={base_test['avg_pnl']:+.2f} N={base_test['trades']}")

    # ===== TEST 1: VIX Filter =====
    print(f"\n--- Test 1: VIX Filter ---")
    # Theory: High VIX (>20) = risk off = JPY strengthens = SHORT signals better
    # Low VIX (<15) = risk on = JPY weakens = LONG signals better
    for vix_high, vix_low in [(20, 15), (25, 15), (20, 12), (18, 15)]:
        def make_vix_filter(vh=vix_high, vl=vix_low):
            def fn(rsi_sub, vix_sub, valid_sub):
                base = (rsi_sub.shift(1) < 30) | (rsi_sub.shift(1) > 70)
                vix_ok = pd.Series(False, index=rsi_sub.index)
                for i in range(len(rsi_sub)):
                    if i == 0 or pd.isna(vix_sub.iloc[i-1]):
                        continue
                    prev_vix = vix_sub.iloc[i-1]
                    prev_rsi = rsi_sub.iloc[i-1]
                    # SHORT when VIX is high (risk off, JPY strength)
                    if prev_rsi > 70 and prev_vix > vh:
                        vix_ok.iloc[i] = True
                    # LONG when VIX is low (risk on, JPY weakness)
                    elif prev_rsi < 30 and prev_vix < vl:
                        vix_ok.iloc[i] = True
                return base & vix_ok & valid_sub
            return fn

        mask_train = make_vix_filter()(rsi.iloc[:split], vix_aligned.iloc[:split], valid_mask.iloc[:split])
        mask_test = make_vix_filter()(rsi.iloc[split:], vix_aligned.iloc[split:], valid_mask.iloc[split:])

        train_r = simulate_trades(h4.iloc[:split], rsi.iloc[:split], mask_train, 25, 10)
        test_r = simulate_trades(h4.iloc[split:], rsi.iloc[split:], mask_test, 25, 10)

        if train_r and test_r:
            results.append({'label': f'VIX >{vix_high}/<{vix_low}', 'train': train_r, 'test': test_r})
            print(f"  VIX >{vix_high}/<{vix_low}: Train WR={train_r['win_rate']:.1f}% Exp={train_r['avg_pnl']:+.2f} N={train_r['trades']} | "
                  f"Test WR={test_r['win_rate']:.1f}% Exp={test_r['avg_pnl']:+.2f} N={test_r['trades']}")

    # ===== TEST 2: DXY Filter =====
    print(f"\n--- Test 2: DXY Filter ---")
    # Theory: DXY trending up = USD strength = LONG USD/JPY better
    # DXY trending down = USD weakness = SHORT USD/JPY better
    for dxy_period in [10, 20, 30]:
        def make_dxy_filter(per=dxy_period):
            def fn(rsi_sub, dxy_sub, valid_sub):
                base = (rsi_sub.shift(1) < 30) | (rsi_sub.shift(1) > 70)
                dxy_ok = pd.Series(False, index=rsi_sub.index)
                dxy_sma = dxy_sub.rolling(window=per).mean()
                for i in range(per + 1, len(rsi_sub)):
                    if pd.isna(dxy_sub.iloc[i-1]) or pd.isna(dxy_sma.iloc[i-1]):
                        continue
                    prev_rsi = rsi_sub.iloc[i-1]
                    dxy_above = dxy_sub.iloc[i-1] > dxy_sma.iloc[i-1]
                    # LONG when DXY above SMA (USD strength)
                    if prev_rsi < 30 and dxy_above:
                        dxy_ok.iloc[i] = True
                    # SHORT when DXY below SMA (USD weakness)
                    elif prev_rsi > 70 and not dxy_above:
                        dxy_ok.iloc[i] = True
                return base & dxy_ok & valid_sub
            return fn

        mask_train = make_dxy_filter()(rsi.iloc[:split], vix_aligned.iloc[:split], valid_mask.iloc[:split])
        mask_test = make_dxy_filter()(rsi.iloc[split:], vix_aligned.iloc[split:], valid_mask.iloc[split:])

        train_r = simulate_trades(h4.iloc[:split], rsi.iloc[:split], mask_train, 25, 10)
        test_r = simulate_trades(h4.iloc[split:], rsi.iloc[split:], mask_test, 25, 10)

        if train_r and test_r:
            results.append({'label': f'DXY SMA{dxy_period}', 'train': train_r, 'test': test_r})
            print(f"  DXY SMA{dxy_period}:  Train WR={train_r['win_rate']:.1f}% Exp={train_r['avg_pnl']:+.2f} N={train_r['trades']} | "
                  f"Test WR={test_r['win_rate']:.1f}% Exp={test_r['avg_pnl']:+.2f} N={test_r['trades']}")

    # ===== TEST 3: VIX + DXY Combined =====
    print(f"\n--- Test 3: VIX + DXY Combined ---")
    for vix_h, vix_l, dxy_p in [(20, 15, 20), (25, 15, 20), (20, 12, 10), (18, 15, 30)]:
        def make_combo_filter(vh=vix_h, vl=vix_l, dp=dxy_p):
            def fn(rsi_sub, vix_sub, dxy_sub, valid_sub):
                base = (rsi_sub.shift(1) < 30) | (rsi_sub.shift(1) > 70)
                combo_ok = pd.Series(False, index=rsi_sub.index)
                dxy_sma = dxy_sub.rolling(window=dp).mean()

                for i in range(dp + 1, len(rsi_sub)):
                    if pd.isna(vix_sub.iloc[i-1]) or pd.isna(dxy_sub.iloc[i-1]):
                        continue
                    prev_rsi = rsi_sub.iloc[i-1]
                    prev_vix = vix_sub.iloc[i-1]
                    dxy_above = dxy_sub.iloc[i-1] > dxy_sma.iloc[i-1]

                    # LONG: RSI oversold + VIX low (risk on) + DXY above SMA (USD strong)
                    if prev_rsi < 30 and prev_vix < vl and dxy_above:
                        combo_ok.iloc[i] = True
                    # SHORT: RSI overbought + VIX high (risk off) + DXY below SMA (USD weak)
                    elif prev_rsi > 70 and prev_vix > vh and not dxy_above:
                        combo_ok.iloc[i] = True

                return base & combo_ok & valid_sub
            return fn

        mask_train = make_combo_filter()(rsi.iloc[:split], vix_aligned.iloc[:split], vix_aligned.iloc[:split], valid_mask.iloc[:split])
        mask_test = make_combo_filter()(rsi.iloc[split:], vix_aligned.iloc[split:], vix_aligned.iloc[split:], valid_mask.iloc[split:])

        train_r = simulate_trades(h4.iloc[:split], rsi.iloc[:split], mask_train, 25, 10)
        test_r = simulate_trades(h4.iloc[split:], rsi.iloc[split:], mask_test, 25, 10)

        if train_r and test_r:
            results.append({'label': f'VIX>{vix_h}/<{vix_l}+DXY{dp}', 'train': train_r, 'test': test_r})
            print(f"  VIX>{vix_h}/<{vix_l}+DXY{dp}: Train WR={train_r['win_rate']:.1f}% Exp={train_r['avg_pnl']:+.2f} N={train_r['trades']} | "
                  f"Test WR={test_r['win_rate']:.1f}% Exp={test_r['avg_pnl']:+.2f} N={test_r['trades']}")

    # ===== TEST 4: VIX/DXY as separate LONG/SHORT filters =====
    print(f"\n--- Test 4: VIX Only for SHORT, DXY Only for LONG ---")
    def make_asymmetric_filter(vh=20, dp=20):
        def fn(rsi_sub, vix_sub, dxy_sub, valid_sub):
            base = (rsi_sub.shift(1) < 30) | (rsi_sub.shift(1) > 70)
            asym_ok = pd.Series(False, index=rsi_sub.index)
            dxy_sma = dxy_sub.rolling(window=dp).mean()

            for i in range(dp + 1, len(rsi_sub)):
                if pd.isna(vix_sub.iloc[i-1]) or pd.isna(dxy_sub.iloc[i-1]):
                    continue
                prev_rsi = rsi_sub.iloc[i-1]
                prev_vix = vix_sub.iloc[i-1]
                dxy_above = dxy_sub.iloc[i-1] > dxy_sma.iloc[i-1]

                # LONG: RSI oversold + DXY above SMA (USD strength confirms)
                if prev_rsi < 30 and dxy_above:
                    asym_ok.iloc[i] = True
                # SHORT: RSI overbought + VIX high (risk off confirms JPY strength)
                elif prev_rsi > 70 and prev_vix > vh:
                    asym_ok.iloc[i] = True

            return base & asym_ok & valid_sub
        return fn

    mask_train = make_asymmetric_filter()(rsi.iloc[:split], vix_aligned.iloc[:split], vix_aligned.iloc[:split], valid_mask.iloc[:split])
    mask_test = make_asymmetric_filter()(rsi.iloc[split:], vix_aligned.iloc[split:], vix_aligned.iloc[split:], valid_mask.iloc[split:])

    train_r = simulate_trades(h4.iloc[:split], rsi.iloc[:split], mask_train, 25, 10)
    test_r = simulate_trades(h4.iloc[split:], rsi.iloc[split:], mask_test, 25, 10)

    if train_r and test_r:
        results.append({'label': 'VIX SHORT + DXY LONG', 'train': train_r, 'test': test_r})
        print(f"  VIX>20 SHORT+DXY LONG: Train WR={train_r['win_rate']:.1f}% Exp={train_r['avg_pnl']:+.2f} N={train_r['trades']} | "
              f"Test WR={test_r['win_rate']:.1f}% Exp={test_r['avg_pnl']:+.2f} N={test_r['trades']}")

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
    out_path = Path("results/vix_dxy_filter_test.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, 'w') as f:
        json.dump(results, f, indent=2)

    print(f"\nResults saved to: {out_path}")


if __name__ == '__main__':
    main()
