#!/usr/bin/env python3
"""
DEBUG: Why did Phase 4 baseline drop from Phase 3?

Phase 3 baseline: WR=47.5%, Exp=+8.48, N=237 (walk-forward)
Phase 4 baseline: WR=39.6%, Exp=+4.33, N=237 (walk-forward)

Same number of trades but different results. The simulation logic must differ.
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
        print(f"Error: {e}")
        return None


def simulate_phase3_logic(h4_df, h1_df, rsi_h4, dxy_aligned, dxy_sma10,
                            tp_pips=30, sl_pips=10, max_bars=20):
    """
    EXACT Phase 3 logic - replicate the original simulation.
    """
    trades = []
    for sig_idx in range(11, len(h4_df)):
        prev_rsi = rsi_h4.iloc[sig_idx - 1]
        if prev_rsi >= 30:
            continue

        dxy_val = dxy_aligned.iloc[sig_idx - 1]
        dxy_ma = dxy_sma10.iloc[sig_idx - 1]
        if pd.isna(dxy_val) or pd.isna(dxy_ma):
            continue
        if dxy_val < dxy_ma:
            continue

        # H1 Reversal Candle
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

        # Entry with scale-in
        is_long = True
        market_price = h1_window.iloc[0]['open']

        entries = []
        for offset_pips in [0, -10, -20]:
            limit_price = market_price + offset_pips / PIP_MULT
            entries.append({'price': limit_price, 'filled': False, 'eff_entry': None})

        entries[0]['filled'] = True
        entries[0]['eff_entry'] = entries[0]['price'] + SPREAD / PIP_MULT

        # Check limit fills - Phase 3 logic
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

        # Exit on H4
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


def simulate_phase4_logic(h4_df, h1_df, rsi_h4, dxy_aligned, dxy_sma10,
                            tp_pips=30, sl_pips=10, max_bars=20):
    """
    Phase 4 logic - with fixed H1 fill logic.
    """
    trades = []
    for sig_idx in range(11, len(h4_df)):
        prev_rsi = rsi_h4.iloc[sig_idx - 1]
        if prev_rsi >= 30:
            continue

        dxy_val = dxy_aligned.iloc[sig_idx - 1]
        dxy_ma = dxy_sma10.iloc[sig_idx - 1]
        if pd.isna(dxy_val) or pd.isna(dxy_ma):
            continue
        if dxy_val < dxy_ma:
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

        is_long = True
        market_price = h1_window.iloc[0]['open']

        entries = []
        for offset_pips in [0, -10, -20]:
            limit_price = market_price + offset_pips / PIP_MULT
            entries.append({'price': limit_price, 'filled': False, 'eff_entry': None})

        entries[0]['filled'] = True
        entries[0]['eff_entry'] = entries[0]['price'] + SPREAD / PIP_MULT

        # Phase 4 fill logic - use h1_after directly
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
    print("DEBUG: Phase 3 vs Phase 4 Simulation Comparison")
    print("=" * 80)

    h4 = load_h4()
    h1 = load_h1()
    rsi_h4 = compute_rsi(h4['close'], 14)

    start_date = (h4.index[0] - pd.Timedelta(days=60)).strftime('%Y-%m-%d')
    end_date = (h4.index[-1] + pd.Timedelta(days=1)).strftime('%Y-%m-%d')
    dxy_daily = fetch_dxy_data(start_date, end_date)
    if dxy_daily is None:
        return

    dxy_aligned = dxy_daily.reindex(h4.index, method='ffill')
    dxy_sma10 = dxy_aligned.rolling(window=10).mean()

    # Full period comparison
    print(f"\nFULL PERIOD (2010-2026):")
    r3 = simulate_phase3_logic(h4, h1, rsi_h4, dxy_aligned, dxy_sma10)
    r4 = simulate_phase4_logic(h4, h1, rsi_h4, dxy_aligned, dxy_sma10)

    print(f"  Phase 3 logic: WR={r3['win_rate']:.1f}% | Exp={r3['avg_pnl']:+.2f} | N={r3['trades']} | Tranches={r3['avg_tranches']:.1f}")
    print(f"  Phase 4 logic: WR={r4['win_rate']:.1f}% | Exp={r4['avg_pnl']:+.2f} | N={r4['trades']} | Tranches={r4['avg_tranches']:.1f}")

    # Walk-forward comparison
    print(f"\nWALK-FORWARD (3-year train, 1-year test):")

    h4_bars_per_year = len(h4) / 16
    train_bars = int(h4_bars_per_year * 3)
    test_bars = int(h4_bars_per_year * 1)
    step = test_bars

    wf_p3 = []
    wf_p4 = []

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
        h1_test = h1[h1.index >= h4_test.index[0]]

        r3 = simulate_phase3_logic(h4_test, h1_test, rsi_test, dxy_test, dxy_ma_test)
        r4 = simulate_phase4_logic(h4_test, h1_test, rsi_test, dxy_test, dxy_ma_test)

        if r3:
            wf_p3.append(r3)
        if r4:
            wf_p4.append(r4)

        print(f"  Period {period:2d}: P3 WR={r3['win_rate']:.1f}% Exp={r3['avg_pnl']:+.2f} N={r3['trades']} | P4 WR={r4['win_rate']:.1f}% Exp={r4['avg_pnl']:+.2f} N={r4['trades']}")

        start += step

    print(f"\n  Phase 3 AVG: WR={np.mean([r['win_rate'] for r in wf_p3]):.1f}% | Exp={np.mean([r['avg_pnl'] for r in wf_p3]):+.2f}")
    print(f"  Phase 4 AVG: WR={np.mean([r['win_rate'] for r in wf_p4]):.1f}% | Exp={np.mean([r['avg_pnl'] for r in wf_p4]):+.2f}")

    # Count profitable periods
    p3_profitable = sum(1 for r in wf_p3 if r['avg_pnl'] > 0)
    p4_profitable = sum(1 for r in wf_p4 if r['avg_pnl'] > 0)
    print(f"  Phase 3 profitable periods: {p3_profitable}/{len(wf_p3)}")
    print(f"  Phase 4 profitable periods: {p4_profitable}/{len(wf_p4)}")


if __name__ == '__main__':
    main()
