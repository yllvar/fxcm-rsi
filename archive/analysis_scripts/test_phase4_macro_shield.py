#!/usr/bin/env python3
"""
PHASE 4: Macro-Shield Strategy

Tests 3 variants:
1. US10Y Macro Shield filter (alone)
2. ATR-based scaling (alone)
3. Combined: US10Y filter + ATR scaling

Maintains H1 Reversal Candle as primary trigger.
Validates against 13 walk-forward periods.
Target: Maintain 13/13 consistency, improve WR to ~50%, expectancy to ~+10 pips.
"""

import pandas as pd
import numpy as np
from pathlib import Path
import json
import urllib.request
import ssl
from datetime import datetime
import warnings
warnings.filterwarnings('ignore')

PIP_MULT = 100
SPREAD = 1.3


def load_h4():
    path = Path("data/USDJPY/USDJPY240.csv")
    df = pd.read_csv(path, sep='\t', header=None,
                     names=['datetime', 'open', 'high', 'low', 'close', 'volume'])
    df['datetime'] = pd.to_datetime(df['datetime'])
    df.set_index('datetime', inplace=True)
    df.sort_index(inplace=True)
    return df


def load_h1():
    path = Path("data/USDJPY/USDJPY60.csv")
    df = pd.read_csv(path, sep='\t', header=None,
                     names=['datetime', 'open', 'high', 'low', 'close', 'volume'])
    df['datetime'] = pd.to_datetime(df['datetime'])
    df.set_index('datetime', inplace=True)
    df.sort_index(inplace=True)
    return df


def compute_rsi(series, period=14):
    delta = series.diff()
    gain = delta.where(delta > 0, 0).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss
    return 100 - (100 / (1 + rs))


def compute_atr(h4, period=14):
    high = h4['high']
    low = h4['low']
    close = h4['close']
    tr = pd.concat([high - low, abs(high - close.shift(1)), abs(low - close.shift(1))], axis=1).max(axis=1)
    return tr.rolling(window=period).mean()


def fetch_us10y_data(start_date, end_date):
    """Fetch US 10-Year Treasury Yield from Yahoo Finance (^TNX)"""
    print(f"\nFetching US10Y data from {start_date} to {end_date}...")
    try:
        period1 = int(datetime.strptime(start_date, '%Y-%m-%d').timestamp())
        period2 = int(datetime.strptime(end_date, '%Y-%m-%d').timestamp())
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/%5ETNX?period1={period1}&period2={period2}&interval=1d"
        ctx = ssl.create_default_context()
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        response = urllib.request.urlopen(req, context=ctx, timeout=30)
        data = json.loads(response.read().decode())
        result = data['chart']['result'][0]
        timestamps = result['timestamp']
        closes = result['indicators']['quote'][0]['close']
        yld_data = [(pd.Timestamp(ts, unit='s'), c) for ts, c in zip(timestamps, closes) if c is not None]
        if not yld_data:
            print("  ERROR: No US10Y data returned")
            return None
        yld_series = pd.Series([c for _, c in yld_data], index=[t for t, _ in yld_data])
        yld_series.sort_index(inplace=True)
        print(f"  US10Y data: {len(yld_series)} daily bars")
        print(f"  Range: {yld_series.min():.2f}% - {yld_series.max():.2f}%")
        return yld_series
    except Exception as e:
        print(f"  ERROR fetching US10Y: {e}")
        return None


def fetch_dxy_data(start_date, end_date):
    try:
        period1 = int(datetime.strptime(start_date, '%Y-%m-%d').timestamp())
        period2 = int(datetime.strptime(end_date, '%Y-%m-%d').timestamp())
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/DX-Y.NYB?period1={period1}&period2={period2}&interval=1d"
        ctx = ssl.create_default_context()
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        response = urllib.request.urlopen(req, context=ctx, timeout=30)
        data = json.loads(response.read().decode())
        result = data['chart']['result'][0]
        timestamps = result['timestamp']
        closes = result['indicators']['quote'][0]['close']
        dxy_data = [(pd.Timestamp(ts, unit='s'), c) for ts, c in zip(timestamps, closes) if c is not None]
        if not dxy_data:
            return None
        dxy_series = pd.Series([c for _, c in dxy_data], index=[t for t, _ in dxy_data])
        dxy_series.sort_index(inplace=True)
        return dxy_series
    except Exception as e:
        print(f"Error fetching DXY: {e}")
        return None


def simulate_macro_shield(h4_df, h1_df, rsi_h4, dxy_aligned, dxy_sma10,
                           us10y_aligned, atr_h4,
                           use_us10y_filter=False, use_atr_scaling=False,
                           tp_pips=30, sl_pips=10, max_bars=20,
                           atr_mult_2=0.5, atr_mult_3=1.0):
    """
    Phase 4 simulation with optional US10Y filter and ATR scaling.

    Parameters:
    - use_us10y_filter: If True, only enter if US10Y shows bullish divergence
    - use_atr_scaling: If True, use ATR-based tranche spacing instead of fixed pips
    - atr_mult_2: ATR multiplier for tranche 2
    - atr_mult_3: ATR multiplier for tranche 3
    """
    trades = []

    for sig_idx in range(11, len(h4_df)):
        prev_rsi = rsi_h4.iloc[sig_idx - 1]

        # Base signal: RSI < 30 (LONG only)
        if prev_rsi >= 30:
            continue

        # DXY filter
        dxy_val = dxy_aligned.iloc[sig_idx - 1]
        dxy_ma = dxy_sma10.iloc[sig_idx - 1]
        if pd.isna(dxy_val) or pd.isna(dxy_ma):
            continue
        if dxy_val < dxy_ma:
            continue

        # US10Y Macro Shield filter
        if use_us10y_filter:
            us10y_val = us10y_aligned.iloc[sig_idx - 1]
            us10y_sma = us10y_aligned.rolling(window=10).mean().iloc[sig_idx - 1]
            if pd.isna(us10y_val) or pd.isna(us10y_sma):
                continue
            # Bullish divergence: price down (RSI < 30) but yields flat or up
            # Yields >= 10-day SMA = yields holding strength
            if us10y_val < us10y_sma * 0.99:  # Yields also dropping = bearish for USD/JPY
                continue

        # H1 Reversal Candle confirmation
        h4_time = h4_df.index[sig_idx + 1] if sig_idx + 1 < len(h4_df) else None
        if h4_time is None:
            continue

        h1_window = h1_df[(h1_df.index >= h4_time) & (h1_df.index < h4_time + pd.Timedelta(hours=6))]
        if len(h1_window) < 2:
            continue

        reversal_found = False
        for j in range(min(3, len(h1_window))):
            bar = h1_window.iloc[j]
            body = bar['close'] - bar['open']
            lower_wick = min(bar['open'], bar['close']) - bar['low']
            if body > 0 and lower_wick > body * 1.5:
                reversal_found = True
                break

        if not reversal_found:
            continue

        # Entry
        is_long = True
        market_price = h1_window.iloc[0]['open']

        # Calculate tranche prices
        if use_atr_scaling:
            current_atr = atr_h4.iloc[sig_idx]
            if pd.isna(current_atr) or current_atr == 0:
                continue
            tranche_pips = [0, -atr_mult_2 * current_atr * PIP_MULT, -atr_mult_3 * current_atr * PIP_MULT]
        else:
            tranche_pips = [0, -10, -20]

        entries = []
        for offset_pips in tranche_pips:
            if is_long:
                limit_price = market_price + offset_pips / PIP_MULT
            else:
                limit_price = market_price - offset_pips / PIP_MULT
            entries.append({'price': limit_price, 'filled': False, 'eff_entry': None})

        entries[0]['filled'] = True
        entries[0]['eff_entry'] = entries[0]['price'] + SPREAD / PIP_MULT

        # Check limit fills - use h1_after for all future bars
        h1_after = h1_df[h1_df.index >= h4_time]
        for e_idx in range(1, len(entries)):
            for j in range(1, min(max_bars * 6 + 1, len(h1_after))):
                bar = h1_after.iloc[j]
                if is_long and bar['low'] <= entries[e_idx]['price']:
                    entries[e_idx]['filled'] = True
                    entries[e_idx]['eff_entry'] = entries[e_idx]['price'] + SPREAD / PIP_MULT
                    break

        filled_entries = [e for e in entries if e['filled']]
        if not filled_entries:
            continue

        avg_entry = np.mean([e['eff_entry'] for e in filled_entries])
        n_filled = len(filled_entries)

        # Exit simulation on H4 bars
        init_sl = avg_entry - 10 / PIP_MULT
        scaled_out = False
        first_pnl = 0
        peak_fav = 0
        trail_stop = avg_entry - sl_pips / PIP_MULT

        hit = False
        pnl = 0
        for j in range(1, min(max_bars + 1, len(h4_df) - sig_idx - 1)):
            bar = h4_df.iloc[sig_idx + 1 + j]
            if bar['low'] <= init_sl:
                pnl = (init_sl - avg_entry) * PIP_MULT * (n_filled / 3)
                hit = True
                break
            if bar['low'] <= trail_stop:
                exit_p = (trail_stop - avg_entry) * PIP_MULT
                pnl = first_pnl + exit_p * 0.5 * (n_filled / 3) if scaled_out else exit_p * (n_filled / 3)
                hit = True
                break
            close_fav = (bar['close'] - avg_entry) * PIP_MULT
            if close_fav > peak_fav:
                peak_fav = close_fav
                trail_stop = avg_entry + (peak_fav - sl_pips) / PIP_MULT
            if not scaled_out and close_fav >= tp_pips:
                first_pnl = tp_pips * 0.5
                scaled_out = True

        if not hit:
            last = h4_df.iloc[min(sig_idx + 1 + max_bars, len(h4_df) - 1)]
            pnl = (last['close'] - avg_entry) * PIP_MULT * (n_filled / 3)

        trades.append({'pnl': pnl, 'win': pnl > 0, 'tranches': n_filled})

    if not trades:
        return None
    total = len(trades)
    wins = sum(1 for t in trades if t['win'])
    total_pnl = sum(t['pnl'] for t in trades)
    avg_tranches = np.mean([t['tranches'] for t in trades])
    return {
        'trades': total, 'wins': wins, 'losses': total - wins,
        'win_rate': wins / total * 100,
        'avg_pnl': total_pnl / total, 'total_pnl': total_pnl,
        'avg_tranches': avg_tranches,
    }


def main():
    print("=" * 80)
    print("PHASE 4: Macro-Shield Strategy")
    print("=" * 80)

    # Load data
    h4 = load_h4()
    h1 = load_h1()
    rsi_h4 = compute_rsi(h4['close'], 14)
    atr_h4 = compute_atr(h4, 14)

    # DXY
    start_date = (h4.index[0] - pd.Timedelta(days=60)).strftime('%Y-%m-%d')
    end_date = (h4.index[-1] + pd.Timedelta(days=1)).strftime('%Y-%m-%d')
    dxy_daily = fetch_dxy_data(start_date, end_date)
    if dxy_daily is None:
        print("ERROR: Could not fetch DXY data")
        return

    dxy_aligned = dxy_daily.reindex(h4.index, method='ffill')
    dxy_sma10 = dxy_aligned.rolling(window=10).mean()

    # US10Y
    us10y_daily = fetch_us10y_data(start_date, end_date)
    if us10y_daily is None:
        print("ERROR: Could not fetch US10Y data")
        return

    us10y_aligned = us10y_daily.reindex(h4.index, method='ffill')

    print(f"\nData: {len(h4)} H4 bars, {len(h1)} H1 bars")
    print(f"US10Y range: {us10y_daily.min():.2f}% - {us10y_daily.max():.2f}%")

    # ===== FULL PERIOD TESTS =====
    print(f"\n{'='*60}")
    print("FULL PERIOD BACKTEST (2010-2026)")
    print(f"{'='*60}")

    results = {}

    # Baseline: H1 Reversal + Scale-in (from Phase 3)
    r = simulate_macro_shield(h4, h1, rsi_h4, dxy_aligned, dxy_sma10,
                               us10y_aligned, atr_h4,
                               use_us10y_filter=False, use_atr_scaling=False)
    if r:
        results['Baseline (Phase 3)'] = r
        print(f"  {'Baseline (Phase 3)':25s} | WR={r['win_rate']:5.1f}% | Exp={r['avg_pnl']:+6.2f} | N={r['trades']:5d} | Total={r['total_pnl']:+8.1f}")

    # Test 1: US10Y Macro Shield filter alone
    r = simulate_macro_shield(h4, h1, rsi_h4, dxy_aligned, dxy_sma10,
                               us10y_aligned, atr_h4,
                               use_us10y_filter=True, use_atr_scaling=False)
    if r:
        results['US10Y Shield'] = r
        print(f"  {'US10Y Shield':25s} | WR={r['win_rate']:5.1f}% | Exp={r['avg_pnl']:+6.2f} | N={r['trades']:5d} | Total={r['total_pnl']:+8.1f}")

    # Test 2: ATR scaling alone (test different multipliers)
    for m2, m3 in [(0.5, 1.0), (0.6, 1.2), (0.8, 1.6)]:
        r = simulate_macro_shield(h4, h1, rsi_h4, dxy_aligned, dxy_sma10,
                                   us10y_aligned, atr_h4,
                                   use_us10y_filter=False, use_atr_scaling=True,
                                   atr_mult_2=m2, atr_mult_3=m3)
        if r:
            label = f'ATR {m2}/{m3}'
            results[label] = r
            print(f"  {label:25s} | WR={r['win_rate']:5.1f}% | Exp={r['avg_pnl']:+6.2f} | N={r['trades']:5d} | Total={r['total_pnl']:+8.1f}")

    # Test 3: Combined US10Y + ATR scaling
    for m2, m3 in [(0.5, 1.0), (0.6, 1.2), (0.8, 1.6)]:
        r = simulate_macro_shield(h4, h1, rsi_h4, dxy_aligned, dxy_sma10,
                                   us10y_aligned, atr_h4,
                                   use_us10y_filter=True, use_atr_scaling=True,
                                   atr_mult_2=m2, atr_mult_3=m3)
        if r:
            label = f'US10Y+ATR {m2}/{m3}'
            results[label] = r
            print(f"  {label:25s} | WR={r['win_rate']:5.1f}% | Exp={r['avg_pnl']:+6.2f} | N={r['trades']:5d} | Total={r['total_pnl']:+8.1f}")

    # ===== ROLLING WALK-FORWARD =====
    print(f"\n{'='*60}")
    print("ROLLING WALK-FORWARD (3-year train, 1-year test)")
    print(f"{'='*60}")

    h4_bars_per_year = len(h4) / 16
    train_bars = int(h4_bars_per_year * 3)
    test_bars = int(h4_bars_per_year * 1)
    step = test_bars

    wf_results = {label: [] for label in results.keys()}

    start = 0
    period = 0
    while start + train_bars + test_bars <= len(h4):
        period += 1
        train_end = start + train_bars
        test_end = train_end + test_bars

        h4_test = h4.iloc[train_end:test_end]
        rsi_test = rsi_h4.iloc[train_end:test_end]
        dxy_test = dxy_aligned.iloc[train_end:test_end]
        dxy_ma_test = dxy_sma10.iloc[train_end:test_end]
        us10y_test = us10y_aligned.iloc[train_end:test_end]
        atr_test = atr_h4.iloc[train_end:test_end]
        h1_test = h1[h1.index >= h4_test.index[0]]

        for label in results.keys():
            # Determine parameters from label
            if label == 'Baseline (Phase 3)':
                use_us10y = False
                use_atr = False
                m2, m3 = 0.5, 1.0
            elif label == 'US10Y Shield':
                use_us10y = True
                use_atr = False
                m2, m3 = 0.5, 1.0
            elif label.startswith('ATR'):
                use_us10y = False
                use_atr = True
                m2 = float(label.split()[1].split('/')[0])
                m3 = float(label.split()[1].split('/')[1])
            elif label.startswith('US10Y+ATR'):
                use_us10y = True
                use_atr = True
                m2 = float(label.split()[1].split('/')[0])
                m3 = float(label.split()[1].split('/')[1])
            else:
                continue

            r = simulate_macro_shield(h4_test, h1_test, rsi_test, dxy_test, dxy_ma_test,
                                       us10y_test, atr_test,
                                       use_us10y_filter=use_us10y, use_atr_scaling=use_atr,
                                       atr_mult_2=m2, atr_mult_3=m3)
            if r:
                wf_results[label].append({
                    'period': period,
                    'start': str(h4_test.index[0].date()),
                    'end': str(h4_test.index[-1].date()),
                    **r
                })

        start += step

    # Print walk-forward summary
    print(f"\n  {'Strategy':25s} | {'Periods':8s} | {'Profit%':8s} | {'Avg WR':7s} | {'Avg Exp':8s} | {'Total N':8s}")
    print(f"  {'-'*75}")

    for label in results.keys():
        if wf_results[label]:
            avg_wr = np.mean([r['win_rate'] for r in wf_results[label]])
            avg_exp = np.mean([r['avg_pnl'] for r in wf_results[label]])
            total_trades = sum(r['trades'] for r in wf_results[label])
            profitable = sum(1 for r in wf_results[label] if r['avg_pnl'] > 0)
            n_periods = len(wf_results[label])
            profit_pct = profitable / n_periods * 100 if n_periods > 0 else 0

            marker = " ***" if profit_pct == 100 else ""
            print(f"  {label:25s} | {n_periods:8d} | {profit_pct:7.1f}% | {avg_wr:6.1f}% | {avg_exp:+7.2f} | {total_trades:8d}{marker}")

    # ===== SAVE =====
    out_path = Path("results/phase4_macro_shield.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    save_results = {}
    for label, r in results.items():
        save_results[label] = {k: v for k, v in r.items()}
    save_results['walk_forward'] = {}
    for label, periods in wf_results.items():
        save_results['walk_forward'][label] = [{k: v for k, v in r.items()} for r in periods]

    with open(out_path, 'w') as f:
        json.dump(save_results, f, indent=2)

    print(f"\nResults saved to: {out_path}")


if __name__ == '__main__':
    main()
