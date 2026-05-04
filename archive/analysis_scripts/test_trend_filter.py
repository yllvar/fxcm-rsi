#!/usr/bin/env python3
"""
TREND FILTER VALIDATION: Does adding a trend filter help?

Tests:
1. H4 200-bar SMA filter (price must be above SMA for LONG signals)
2. D1 200-bar SMA filter
3. DXY 50-day SMA filter
4. Combined trend filters
5. Does the filter help during downtrend periods?
6. Does the filter reduce trades too much?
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
        return None


def simulate_with_trend(h4_df, h1_df, rsi_h4, dxy_aligned, dxy_sma10, atr_h4,
                         use_atr=True, atr_m2=0.8, atr_m3=1.6,
                         trend_filter=None,  # 'h4_sma200', 'd1_sma200', 'dxy_sma50', 'combined'
                         tp_pips=30, sl_pips=10, max_bars=20):
    """Simulation with optional trend filter"""
    trades = []

    # Compute trend indicators
    h4_sma200 = h4_df['close'].rolling(window=200).mean()

    for sig_idx in range(200, len(h4_df)):  # Need 200 bars for SMA
        prev_rsi = rsi_h4.iloc[sig_idx - 1]
        if prev_rsi >= 30:
            continue

        dxy_val = dxy_aligned.iloc[sig_idx - 1]
        dxy_ma = dxy_sma10.iloc[sig_idx - 1]
        if pd.isna(dxy_val) or pd.isna(dxy_ma):
            continue
        if dxy_val < dxy_ma:
            continue

        # TREND FILTER CHECKS
        if trend_filter == 'h4_sma200':
            # Price must be above H4 200 SMA
            if h4_df.iloc[sig_idx]['close'] < h4_sma200.iloc[sig_idx]:
                continue

        elif trend_filter == 'dxy_sma50':
            # DXY must be above its 50-day SMA
            dxy_sma50 = dxy_aligned.rolling(window=50).mean().iloc[sig_idx - 1]
            if pd.isna(dxy_sma50):
                continue
            if dxy_val < dxy_sma50:
                continue

        elif trend_filter == 'combined':
            # Both H4 SMA200 AND DXY SMA50
            if h4_df.iloc[sig_idx]['close'] < h4_sma200.iloc[sig_idx]:
                continue
            dxy_sma50 = dxy_aligned.rolling(window=50).mean().iloc[sig_idx - 1]
            if pd.isna(dxy_sma50):
                continue
            if dxy_val < dxy_sma50:
                continue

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

        market_price = h1_window.iloc[0]['open']

        if use_atr:
            current_atr = atr_h4.iloc[sig_idx]
            if pd.isna(current_atr) or current_atr == 0:
                continue
            tranche_pips = [0, -atr_m2 * current_atr * PIP_MULT, -atr_m3 * current_atr * PIP_MULT]
        else:
            tranche_pips = [0, -10, -20]

        entries = []
        for offset_pips in tranche_pips:
            limit_price = market_price + offset_pips / PIP_MULT
            entries.append({'price': limit_price, 'filled': False, 'eff_entry': None})

        entries[0]['filled'] = True
        entries[0]['eff_entry'] = entries[0]['price'] + SPREAD / PIP_MULT

        h1_after = h1_df[h1_df.index >= h4_time]
        for e_idx in range(1, len(entries)):
            for j in range(1, min(max_bars * 6 + 1, len(h1_after))):
                bar = h1_after.iloc[j]
                if bar['low'] <= entries[e_idx]['price']:
                    entries[e_idx]['filled'] = True
                    entries[e_idx]['eff_entry'] = entries[e_idx]['price'] + SPREAD / PIP_MULT
                    break

        filled = [e for e in entries if e['filled']]
        if not filled:
            continue

        avg_entry = np.mean([e['eff_entry'] for e in filled])
        n_filled = len(filled)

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
    print("TREND FILTER VALIDATION")
    print("=" * 80)

    h4 = load_h4()
    h1 = load_h1()
    rsi_h4 = compute_rsi(h4['close'], 14)
    atr_h4 = compute_atr(h4, 14)

    start_date = (h4.index[0] - pd.Timedelta(days=60)).strftime('%Y-%m-%d')
    end_date = (h4.index[-1] + pd.Timedelta(days=1)).strftime('%Y-%m-%d')
    dxy_daily = fetch_dxy_data(start_date, end_date)
    if dxy_daily is None:
        return

    dxy_aligned = dxy_daily.reindex(h4.index, method='ffill')
    dxy_sma10 = dxy_aligned.rolling(window=10).mean()

    print(f"\nData: {len(h4)} H4 bars")

    # ===== FULL PERIOD: Test all trend filters =====
    print(f"\n{'='*60}")
    print("FULL PERIOD: Trend Filter Comparison")
    print(f"{'='*60}")

    filters = [
        ('No filter (baseline)', None),
        ('H4 SMA200', 'h4_sma200'),
        ('DXY SMA50', 'dxy_sma50'),
        ('Combined (H4 SMA200 + DXY SMA50)', 'combined'),
    ]

    for label, tf in filters:
        r = simulate_with_trend(h4, h1, rsi_h4, dxy_aligned, dxy_sma10, atr_h4,
                                 use_atr=True, atr_m2=0.8, atr_m3=1.6,
                                 trend_filter=tf)
        if r:
            print(f"  {label:40s}: WR={r['win_rate']:5.1f}% | Exp={r['avg_pnl']:+6.2f} | N={r['trades']:4d} | Total={r['total_pnl']:+8.1f}")

    # ===== WALK-FORWARD: Test trend filters across periods =====
    print(f"\n{'='*60}")
    print("WALK-FORWARD: Trend Filter by Period")
    print(f"{'='*60}")

    h4_bars_per_year = len(h4) / 16
    train_bars = int(h4_bars_per_year * 3)
    test_bars = int(h4_bars_per_year * 1)
    step = test_bars

    wf_results = {label: [] for label, _ in filters}

    start = 0
    period = 0
    while start + train_bars + test_bars <= len(h4):
        period += 1
        test_end = start + train_bars + test_bars
        h4_t = h4.iloc[start + train_bars:test_end]
        rsi_t = rsi_h4.iloc[start + train_bars:test_end]
        dxy_t = dxy_aligned.iloc[start + train_bars:test_end]
        dxy_ma_t = dxy_sma10.iloc[start + train_bars:test_end]
        atr_t = atr_h4.iloc[start + train_bars:test_end]
        h1_t = h1[h1.index >= h4_t.index[0]]

        # Check if this period is in an uptrend or downtrend
        h4_sma200_period = h4_t['close'].rolling(window=200).mean()
        above_sma = (h4_t['close'] > h4_sma200_period).mean() * 100

        for label, tf in filters:
            r = simulate_with_trend(h4_t, h1_t, rsi_t, dxy_t, dxy_ma_t, atr_t,
                                     use_atr=True, atr_m2=0.8, atr_m3=1.6,
                                     trend_filter=tf)
            if r:
                wf_results[label].append({
                    'period': period,
                    'start': str(h4_t.index[0].date()),
                    'end': str(h4_t.index[-1].date()),
                    'above_sma_pct': above_sma,
                    **r
                })

        start += step

    # Print walk-forward results
    print(f"\n  {'Period':8s} | {'Dates':20s} | {'Trend%':7s} | {'Strategy':40s} | {'WR':6s} | {'Exp':7s} | {'N':4s}")
    print(f"  {'-'*95}")

    for i in range(len(wf_results['No filter (baseline)'])):
        for label, _ in filters:
            r = wf_results[label][i]
            print(f"  {r['period']:8d} | {r['start'][:10]}-{r['end'][:10]} | {r['above_sma_pct']:6.1f}% | {label:40s} | {r['win_rate']:5.1f}% | {r['avg_pnl']:+6.2f} | {r['trades']:4d}")

    # Summary
    print(f"\n{'='*60}")
    print("WALK-FORWARD SUMMARY")
    print(f"{'='*60}")

    for label, _ in filters:
        if wf_results[label]:
            avg_wr = np.mean([r['win_rate'] for r in wf_results[label]])
            avg_exp = np.mean([r['avg_pnl'] for r in wf_results[label]])
            total_trades = sum(r['trades'] for r in wf_results[label])
            profitable = sum(1 for r in wf_results[label] if r['avg_pnl'] > 0)
            n_periods = len(wf_results[label])

            print(f"  {label:40s}: {profitable}/{n_periods} profitable | Avg WR={avg_wr:.1f}% | Avg Exp={avg_exp:+.2f} | Total N={total_trades}")

    # ===== REGIME ANALYSIS: How does trend filter perform in different regimes? =====
    print(f"\n{'='*60}")
    print("REGIME ANALYSIS: Trend Filter by Market Condition")
    print(f"{'='*60}")

    # Split into uptrend vs downtrend periods based on H4 SMA200
    h4_sma200_full = h4['close'].rolling(window=200).mean()
    uptrend_mask = h4['close'] > h4_sma200_full
    downtrend_mask = h4['close'] <= h4_sma200_full

    # Count signals in each regime
    total_uptrend_bars = uptrend_mask.sum()
    total_downtrend_bars = downtrend_mask.sum()
    print(f"\n  Uptrend bars: {total_uptrend_bars} ({total_uptrend_bars/len(h4)*100:.1f}%)")
    print(f"  Downtrend bars: {total_downtrend_bars} ({total_downtrend_bars/len(h4)*100:.1f}%)")

    # ===== SAVE =====
    out_path = Path("results/trend_filter_validation.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    save_data = {
        'full_period': {},
        'walk_forward': {},
    }

    for label, tf in filters:
        if wf_results[label]:
            save_data['walk_forward'][label] = [{
                'period': r['period'],
                'start': r['start'],
                'end': r['end'],
                'above_sma_pct': r['above_sma_pct'],
                'win_rate': r['win_rate'],
                'avg_pnl': r['avg_pnl'],
                'trades': r['trades'],
            } for r in wf_results[label]]

    with open(out_path, 'w') as f:
        json.dump(save_data, f, indent=2)

    print(f"\nResults saved to: {out_path}")


if __name__ == '__main__':
    main()
