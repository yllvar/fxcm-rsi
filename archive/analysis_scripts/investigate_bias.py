#!/usr/bin/env python3
"""
INVESTIGATION: Is there a systematic bias in the simulation?

82/87 ATR combos achieve 13/13 profitability. This is suspicious.
Let's check:
1. Are we double-counting or overlapping trades?
2. Is the exit logic correct?
3. Are we using future data anywhere?
4. What's the distribution of individual trade results?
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


def simulate_with_details(h4_df, h1_df, rsi_h4, dxy_aligned, dxy_sma10, atr_h4,
                           use_atr=False, atr_m2=0.8, atr_m3=1.6,
                           tp_pips=30, sl_pips=10, max_bars=20):
    """Simulation that returns individual trade details for analysis"""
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
        exit_bar = 0
        exit_type = ''

        for j in range(1, min(max_bars + 1, len(h4_df) - sig_idx - 1)):
            bar = h4_df.iloc[sig_idx + 1 + j]
            if bar['low'] <= init_sl:
                pnl = (init_sl - avg_entry) * PIP_MULT * (n_filled / 3)
                hit = True
                exit_bar = j
                exit_type = 'SL'
                break
            if bar['low'] <= trail_stop:
                exit_p = (trail_stop - avg_entry) * PIP_MULT
                pnl = first_pnl + exit_p * 0.5 * (n_filled / 3) if scaled_out else exit_p * (n_filled / 3)
                hit = True
                exit_bar = j
                exit_type = 'TRAIL'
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
            exit_bar = max_bars
            exit_type = 'TIMEOUT'

        trades.append({
            'sig_idx': sig_idx,
            'entry_time': h4_time,
            'avg_entry': avg_entry,
            'n_filled': n_filled,
            'pnl': pnl,
            'win': pnl > 0,
            'exit_bar': exit_bar,
            'exit_type': exit_type,
            'peak_fav': peak_fav,
            'scaled_out': scaled_out,
        })

    return trades


def main():
    print("=" * 80)
    print("INVESTIGATION: Systematic Bias Check")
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

    # Run with ATR 0.8/1.6 (the claimed best)
    print(f"\nRunning simulation with ATR 0.8/1.6...")
    trades = simulate_with_details(h4, h1, rsi_h4, dxy_aligned, dxy_sma10, atr_h4,
                                    use_atr=True, atr_m2=0.8, atr_m3=1.6)

    print(f"\nTotal trades: {len(trades)}")

    # Check 1: Trade distribution
    pnl_values = [t['pnl'] for t in trades]
    print(f"\n--- Trade P/L Distribution ---")
    print(f"  Mean: {np.mean(pnl_values):+.2f}")
    print(f"  Median: {np.median(pnl_values):+.2f}")
    print(f"  Std: {np.std(pnl_values):.2f}")
    print(f"  Min: {np.min(pnl_values):+.2f}")
    print(f"  Max: {np.max(pnl_values):+.2f}")
    print(f"  Win rate: {sum(1 for t in trades if t['win']) / len(trades) * 100:.1f}%")

    # Check 2: Exit type distribution
    exit_types = {}
    for t in trades:
        et = t['exit_type']
        exit_types[et] = exit_types.get(et, 0) + 1
    print(f"\n--- Exit Type Distribution ---")
    for et, count in sorted(exit_types.items()):
        pct = count / len(trades) * 100
        print(f"  {et:10s}: {count:4d} ({pct:.1f}%)")

    # Check 3: How many trades are TIMEOUT (no exit hit)?
    timeout_trades = [t for t in trades if t['exit_type'] == 'TIMEOUT']
    if timeout_trades:
        print(f"\n--- TIMEOUT Trades Analysis ---")
        print(f"  Count: {len(timeout_trades)}")
        print(f"  Win rate: {sum(1 for t in timeout_trades if t['win']) / len(timeout_trades) * 100:.1f}%")
        print(f"  Avg P/L: {np.mean([t['pnl'] for t in timeout_trades]):+.2f}")
        print(f"  Avg peak fav: {np.mean([t['peak_fav'] for t in timeout_trades]):.1f} pips")
        print(f"  Avg scaled out: {np.mean([t['scaled_out'] for t in timeout_trades])*100:.1f}%")

    # Check 4: Are trades overlapping? (same sig_idx appearing multiple times)
    sig_indices = [t['sig_idx'] for t in trades]
    print(f"\n--- Trade Overlap Check ---")
    print(f"  Unique signal indices: {len(set(sig_indices))}")
    print(f"  Total trades: {len(trades)}")
    if len(sig_indices) != len(set(sig_indices)):
        print(f"  WARNING: {len(sig_indices) - len(set(sig_indices))} duplicate signal indices!")
    else:
        print(f"  No overlapping trades - each signal produces exactly 1 trade")

    # Check 5: Compare ATR vs Fixed Pips on SAME signals
    print(f"\n--- ATR vs Fixed Pips (same signals) ---")
    trades_fixed = simulate_with_details(h4, h1, rsi_h4, dxy_aligned, dxy_sma10, atr_h4,
                                          use_atr=False)

    print(f"  Fixed pips: {len(trades_fixed)} trades, WR={sum(1 for t in trades_fixed if t['win'])/len(trades_fixed)*100:.1f}%, Exp={np.mean([t['pnl'] for t in trades_fixed]):+.2f}")
    print(f"  ATR 0.8/1.6: {len(trades)} trades, WR={sum(1 for t in trades if t['win'])/len(trades)*100:.1f}%, Exp={np.mean([t['pnl'] for t in trades]):+.2f}")

    # Check 6: Entry price comparison
    atr_entries = [t['avg_entry'] for t in trades]
    fixed_entries = [t['avg_entry'] for t in trades_fixed]

    # Match trades by signal index
    atr_by_sig = {t['sig_idx']: t for t in trades}
    fixed_by_sig = {t['sig_idx']: t for t in trades_fixed}

    common_sigs = set(atr_by_sig.keys()) & set(fixed_by_sig.keys())
    if common_sigs:
        print(f"\n--- Entry Price Comparison ({len(common_sigs)} common signals) ---")
        atr_pnls = [atr_by_sig[s]['pnl'] for s in common_sigs]
        fixed_pnls = [fixed_by_sig[s]['pnl'] for s in common_sigs]
        print(f"  ATR avg P/L: {np.mean(atr_pnls):+.2f}")
        print(f"  Fixed avg P/L: {np.mean(fixed_pnls):+.2f}")
        print(f"  ATR avg entry: {np.mean([atr_by_sig[s]['avg_entry'] for s in common_sigs]):.5f}")
        print(f"  Fixed avg entry: {np.mean([fixed_by_sig[s]['avg_entry'] for s in common_sigs]):.5f}")

    # Check 7: What happens with ZERO tranche spacing? (sanity check)
    print(f"\n--- Sanity Check: ATR 0.01/0.02 (essentially single entry) ---")
    trades_tiny = simulate_with_details(h4, h1, rsi_h4, dxy_aligned, dxy_sma10, atr_h4,
                                         use_atr=True, atr_m2=0.01, atr_m3=0.02)
    print(f"  Trades: {len(trades_tiny)}, WR={sum(1 for t in trades_tiny if t['win'])/len(trades_tiny)*100:.1f}%, Exp={np.mean([t['pnl'] for t in trades_tiny]):+.2f}")
    print(f"  Avg tranches: {np.mean([t['n_filled'] for t in trades_tiny]):.1f}")

    # Check 8: Walk-forward with ATR 2.0/3.0 (the 'best')
    print(f"\n--- Walk-Forward: ATR 2.0/3.0 (top performer) ---")
    h4_bars_per_year = len(h4) / 16
    train_bars = int(h4_bars_per_year * 3)
    test_bars = int(h4_bars_per_year * 1)
    step = test_bars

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

        trades_t = simulate_with_details(h4_t, h1_t, rsi_t, dxy_t, dxy_ma_t, atr_t,
                                          use_atr=True, atr_m2=2.0, atr_m3=3.0)
        if trades_t:
            wr = sum(1 for t in trades_t if t['win']) / len(trades_t) * 100
            exp = np.mean([t['pnl'] for t in trades_t])
            timeout_pct = sum(1 for t in trades_t if t['exit_type'] == 'TIMEOUT') / len(trades_t) * 100
            print(f"  Period {period:2d}: WR={wr:.1f}% | Exp={exp:+.2f} | N={len(trades_t)} | Timeout%={timeout_pct:.1f}%")
        start += step


if __name__ == '__main__':
    main()
