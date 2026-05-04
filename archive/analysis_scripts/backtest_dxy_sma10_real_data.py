#!/usr/bin/env python3
"""
DXY SMA10 + RSI Strategy Backtest on REAL USD/JPY Data (2010-2026)

Uses the user's comprehensive data files:
- data/USDJPY/USDJPY240.csv (H4 bars)
- DXY fetched from Yahoo Finance for same period

Tests:
1. Baseline: RSI extremes only
2. DXY SMA10 filter: RSI + DXY trend confirmation
3. Rolling walk-forward validation
4. Different TP/SL combinations

Exit logic: Scale@TP/Trail@SL (bar close only, NO look-ahead)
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

SPREAD = 1.3  # USD/JPY spread in pips
PIP_MULT = 100


def load_usdjpy_h4():
    """Load USD/JPY H4 data from user's CSV file"""
    path = Path("data/USDJPY/USDJPY240.csv")
    if not path.exists():
        print(f"ERROR: {path} not found!")
        return None

    df = pd.read_csv(path, sep='\t', header=None,
                     names=['datetime', 'open', 'high', 'low', 'close', 'volume'])
    df['datetime'] = pd.to_datetime(df['datetime'])
    df.set_index('datetime', inplace=True)
    df.sort_index(inplace=True)

    print(f"USD/JPY H4 data loaded:")
    print(f"  Bars: {len(df)}")
    print(f"  Range: {df.index[0]} to {df.index[-1]}")
    print(f"  Price range: {df['close'].min():.3f} - {df['close'].max():.3f}")

    return df


def fetch_dxy_data(start_date, end_date):
    """Fetch DXY (US Dollar Index) from Yahoo Finance"""
    print(f"\nFetching DXY data from {start_date} to {end_date}...")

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

        dxy_data = []
        for ts, c in zip(timestamps, closes):
            if c is not None:
                dxy_data.append((pd.Timestamp(ts, unit='s'), c))

        if not dxy_data:
            print("  WARNING: No DXY data from DX-Y.NYB, trying UUP ETF...")
            url = f"https://query1.finance.yahoo.com/v8/finance/chart/UUP?period1={period1}&period2={period2}&interval=1d"
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
            response = urllib.request.urlopen(req, context=ctx, timeout=30)
            data = json.loads(response.read().decode())
            result = data['chart']['result'][0]
            timestamps = result['timestamp']
            closes = result['indicators']['quote'][0]['close']
            dxy_data = []
            for ts, c in zip(timestamps, closes):
                if c is not None:
                    dxy_data.append((pd.Timestamp(ts, unit='s'), c))

        if not dxy_data:
            print("  ERROR: Could not fetch DXY data")
            return None

        dxy_series = pd.Series(
            [c for _, c in dxy_data],
            index=[t for t, _ in dxy_data]
        )
        dxy_series.sort_index(inplace=True)

        print(f"  DXY data: {len(dxy_series)} daily bars")
        print(f"  Range: {dxy_series.min():.2f} - {dxy_series.max():.2f}")

        return dxy_series
    except Exception as e:
        print(f"  ERROR fetching DXY: {e}")
        return None


def compute_rsi(series, period=14):
    delta = series.diff()
    gain = delta.where(delta > 0, 0).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss
    return 100 - (100 / (1 + rs))


def simulate_trades(h4_df, rsi, dxy_aligned, signal_fn, tp_pips=30, sl_pips=10, max_bars=20):
    """
    Simulate trades with correct exit logic.
    signal_fn(h4_df, rsi, dxy_aligned) -> boolean Series
    """
    signals = signal_fn(h4_df, rsi, dxy_aligned)

    trades = []
    for sig_idx in range(len(h4_df)):
        if not signals.iloc[sig_idx]:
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
    print("DXY SMA10 + RSI BACKTEST - REAL USD/JPY DATA (2010-2026)")
    print("=" * 80)

    # Load USD/JPY H4 data
    h4 = load_usdjpy_h4()
    if h4 is None:
        return

    # Compute RSI
    rsi = compute_rsi(h4['close'], 14)

    # Fetch DXY data
    start_date = (h4.index[0] - pd.Timedelta(days=60)).strftime('%Y-%m-%d')
    end_date = (h4.index[-1] + pd.Timedelta(days=1)).strftime('%Y-%m-%d')
    dxy_daily = fetch_dxy_data(start_date, end_date)
    if dxy_daily is None:
        print("Cannot proceed without DXY data")
        return

    # Align DXY to H4 timestamps (forward fill)
    dxy_aligned = dxy_daily.reindex(h4.index, method='ffill')
    dxy_sma10 = dxy_aligned.rolling(window=10).mean()

    valid = dxy_aligned.notna() & dxy_sma10.notna()
    print(f"\nAligned DXY to H4: {valid.sum()}/{len(h4)} valid bars")

    # Define signal functions
    def baseline_signal(h4_df, rsi_s, dxy_s):
        return (rsi_s.shift(1) < 30) | (rsi_s.shift(1) > 70)

    def dxy_sma10_signal(h4_df, rsi_s, dxy_s):
        base = (rsi_s.shift(1) < 30) | (rsi_s.shift(1) > 70)
        ok = pd.Series(True, index=h4_df.index)
        for i in range(11, len(h4_df)):
            prev_rsi = rsi_s.iloc[i-1]
            dxy_val = dxy_s.iloc[i-1]
            dxy_ma = dxy_sma10.iloc[i-1]
            if pd.isna(dxy_val) or pd.isna(dxy_ma):
                continue
            if prev_rsi < 30 and dxy_val < dxy_ma:
                ok.iloc[i] = False
            if prev_rsi > 70 and dxy_val > dxy_ma:
                ok.iloc[i] = False
        return base & ok

    # ===== FULL PERIOD BACKTEST =====
    print(f"\n{'='*60}")
    print("FULL PERIOD BACKTEST (2010-2026)")
    print(f"{'='*60}")

    results = {}

    for tp, sl in [(20, 10), (25, 10), (30, 10), (30, 15), (20, 5), (25, 5), (30, 5)]:
        for label, sig_fn in [('Baseline', baseline_signal), ('DXY SMA10', dxy_sma10_signal)]:
            r = simulate_trades(h4, rsi, dxy_aligned, sig_fn, tp, sl)
            if r:
                key = f"{label} TP={tp}/SL={sl}"
                results[key] = r
                print(f"  {key:30s} | WR={r['win_rate']:5.1f}% | Exp={r['avg_pnl']:+6.2f} | N={r['trades']:5d} | Total={r['total_pnl']:+8.1f}")

    # ===== ROLLING WALK-FORWARD =====
    print(f"\n{'='*60}")
    print("ROLLING WALK-FORWARD (3-year train, 1-year test)")
    print(f"{'='*60}")

    h4_bars_per_year = len(h4) / 16  # ~16 years of data
    train_bars = int(h4_bars_per_year * 3)
    test_bars = int(h4_bars_per_year * 1)
    step = test_bars

    wf_results = {'Baseline': [], 'DXY SMA10': []}

    start = 0
    period = 0
    while start + train_bars + test_bars <= len(h4):
        period += 1
        train_end = start + train_bars
        test_end = train_end + test_bars

        h4_train = h4.iloc[start:train_end]
        h4_test = h4.iloc[train_end:test_end]
        rsi_train = rsi.iloc[start:train_end]
        rsi_test = rsi.iloc[train_end:test_end]
        dxy_train = dxy_aligned.iloc[start:train_end]
        dxy_test = dxy_aligned.iloc[train_end:test_end]

        for label, sig_fn in [('Baseline', baseline_signal), ('DXY SMA10', dxy_sma10_signal)]:
            r = simulate_trades(h4_test, rsi_test, dxy_test, sig_fn, 30, 10)
            if r:
                wf_results[label].append({
                    'period': period,
                    'start': str(h4_test.index[0].date()),
                    'end': str(h4_test.index[-1].date()),
                    **r
                })

        start += step

    print(f"\n  {'Period':8s} | {'Dates':20s} | {'Strategy':12s} | {'WR':6s} | {'Exp':7s} | {'N':5s}")
    print(f"  {'-'*65}")

    for label in ['Baseline', 'DXY SMA10']:
        for r in wf_results[label]:
            print(f"  {r['period']:8d} | {r['start'][:10]}-{r['end'][:10]} | {label:12s} | {r['win_rate']:5.1f}% | {r['avg_pnl']:+6.2f} | {r['trades']:5d}")

    # Summary
    print(f"\n{'='*60}")
    print("WALK-FORWARD SUMMARY")
    print(f"{'='*60}")

    for label in ['Baseline', 'DXY SMA10']:
        if wf_results[label]:
            avg_wr = np.mean([r['win_rate'] for r in wf_results[label]])
            avg_exp = np.mean([r['avg_pnl'] for r in wf_results[label]])
            total_trades = sum(r['trades'] for r in wf_results[label])
            total_pnl = sum(r['total_pnl'] for r in wf_results[label])
            profitable = sum(1 for r in wf_results[label] if r['avg_pnl'] > 0)

            print(f"\n  {label}:")
            print(f"    Periods: {len(wf_results[label])}, Profitable: {profitable}/{len(wf_results[label])}")
            print(f"    Avg WR: {avg_wr:.1f}%, Avg Exp: {avg_exp:+.2f} pips")
            print(f"    Total: {total_trades} trades, {total_pnl:+.1f} pips")

    # Save results
    out_path = Path("results/dxy_sma10_full_backtest.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, 'w') as f:
        json.dump({
            'full_period': results,
            'walk_forward': wf_results,
        }, f, indent=2)

    print(f"\nResults saved to: {out_path}")


if __name__ == '__main__':
    main()
