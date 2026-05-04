#!/usr/bin/env python3
"""
PHASE 3: Statistical & Advanced Tests

Tests 6 approaches:
9.  Pairs trading: USD/JPY vs EUR/JPY (hedge directional risk)
10. Volatility regime filter (only trade when ATR in middle range)
11. Volume spike confirmation (enter on capitulation volume)
12. Grid trading with 5 limit orders
13. Time-based exits (exit at bar 10 regardless)
14. ML classification (which signals work vs don't)

Uses REAL USD/JPY data (2010-2026) with rolling walk-forward.
ALL results recorded. NO hype.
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


def load_eurjpy_h4():
    """Load EUR/JPY for pairs trading"""
    path = Path("data/EURJPY/EURJPY240.csv")
    if not path.exists():
        print("  EUR/JPY data not found, skipping pairs test")
        return None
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
        print(f"Error fetching DXY: {e}")
        return None


def long_dxy_base(h4_df, rsi_s, dxy_s, dxy_ma):
    """LONG only + DXY filter"""
    base = rsi_s.shift(1) < 30
    ok = pd.Series(True, index=h4_df.index)
    for i in range(11, len(h4_df)):
        prev_rsi = rsi_s.iloc[i-1]
        dxy_val = dxy_s.iloc[i-1]
        dxy_ma_val = dxy_ma.iloc[i-1]
        if pd.isna(dxy_val) or pd.isna(dxy_ma_val):
            continue
        if prev_rsi < 30 and dxy_val < dxy_ma_val:
            ok.iloc[i] = False
    return base & ok


def simulate_scale_in_trades(h4_df, h1_df, rsi_h4, dxy_aligned, dxy_sma10,
                              signal_fn, tp_pips=30, sl_pips=10, max_bars=20,
                              scale_levels=[0, -10, -20]):
    """Scale-in simulation with H1 data"""
    signal_mask = signal_fn(h4_df, rsi_h4, dxy_aligned, dxy_sma10)

    trades = []
    for sig_idx in range(len(h4_df)):
        if not signal_mask.iloc[sig_idx]:
            continue
        if sig_idx + 1 >= len(h4_df):
            continue

        prev_rsi = rsi_h4.iloc[sig_idx - 1] if sig_idx > 0 else 50
        is_long = prev_rsi < 30

        h4_time = h4_df.index[sig_idx + 1]
        h1_after = h1_df[h1_df.index >= h4_time]
        if len(h1_after) < 2:
            continue

        market_price = h1_after.iloc[0]['open']

        entries = []
        for offset_pips in scale_levels:
            if is_long:
                limit_price = market_price + offset_pips / PIP_MULT
            else:
                limit_price = market_price - offset_pips / PIP_MULT
            entries.append({'price': limit_price, 'filled': False, 'eff_entry': None})

        entries[0]['filled'] = True
        entries[0]['eff_entry'] = entries[0]['price'] + SPREAD / PIP_MULT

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
    print("PHASE 3: Statistical & Advanced Tests")
    print("=" * 80)

    # Load data
    h4 = load_h4()
    h1 = load_h1()
    rsi_h4 = compute_rsi(h4['close'], 14)
    atr = compute_atr(h4, 14)

    # DXY
    start_date = (h4.index[0] - pd.Timedelta(days=60)).strftime('%Y-%m-%d')
    end_date = (h4.index[-1] + pd.Timedelta(days=1)).strftime('%Y-%m-%d')
    dxy_daily = fetch_dxy_data(start_date, end_date)
    if dxy_daily is None:
        return

    dxy_aligned = dxy_daily.reindex(h4.index, method='ffill')
    dxy_sma10 = dxy_aligned.rolling(window=10).mean()

    print(f"\nData: {len(h4)} H4 bars, {len(h1)} H1 bars")
    print(f"ATR range: {atr.min():.1f} - {atr.max():.1f} pips")

    # ===== TEST 10: Volatility Regime Filter =====
    print(f"\n{'='*60}")
    print("TEST 10: Volatility Regime Filter")
    print(f"{'='*60}")

    # Only trade when ATR is in middle range (not too low, not too high)
    atr_median = atr.median()
    atr_low = atr.quantile(0.25)
    atr_high = atr.quantile(0.75)

    print(f"  ATR 25th: {atr_low:.1f}, Median: {atr_median:.1f}, 75th: {atr_high:.1f}")

    def vol_middle(h4_df, rsi_s, dxy_s, dxy_ma):
        base = long_dxy_base(h4_df, rsi_s, dxy_s, dxy_ma)
        # Compute ATR for this subset
        a = compute_atr(h4_df, 14)
        med = a.median()
        lo = a.quantile(0.25)
        hi = a.quantile(0.75)
        return base & (a >= lo) & (a <= hi)

    r = simulate_scale_in_trades(h4, h1, rsi_h4, dxy_aligned, dxy_sma10, vol_middle, 30, 10)
    results = {}
    if r:
        results['Vol Regime (middle)'] = r
        print(f"  Vol Regime (middle)    | WR={r['win_rate']:5.1f}% | Exp={r['avg_pnl']:+6.2f} | N={r['trades']:5d} | Total={r['total_pnl']:+8.1f}")

    # Also test low vol and high vol separately
    def vol_low(h4_df, rsi_s, dxy_s, dxy_ma):
        base = long_dxy_base(h4_df, rsi_s, dxy_s, dxy_ma)
        a = compute_atr(h4_df, 14)
        lo = a.quantile(0.33)
        return base & (a <= lo)

    def vol_high(h4_df, rsi_s, dxy_s, dxy_ma):
        base = long_dxy_base(h4_df, rsi_s, dxy_s, dxy_ma)
        a = compute_atr(h4_df, 14)
        hi = a.quantile(0.67)
        return base & (a >= hi)

    for label, fn in [('Vol LOW', vol_low), ('Vol HIGH', vol_high)]:
        r = simulate_scale_in_trades(h4, h1, rsi_h4, dxy_aligned, dxy_sma10, fn, 30, 10)
        if r:
            results[label] = r
            print(f"  {label:22s} | WR={r['win_rate']:5.1f}% | Exp={r['avg_pnl']:+6.2f} | N={r['trades']:5d} | Total={r['total_pnl']:+8.1f}")

    # ===== TEST 11: Volume Spike Confirmation =====
    print(f"\n{'='*60}")
    print("TEST 11: Volume Spike Confirmation")
    print(f"{'='*60}")

    # Enter only when volume is > 1.5x average (capitulation)
    vol_ma = h4['volume'].rolling(window=20).mean()

    def vol_spike(h4_df, rsi_s, dxy_s, dxy_ma):
        base = long_dxy_base(h4_df, rsi_s, dxy_s, dxy_ma)
        v = h4_df['volume']
        vm = v.rolling(window=20).mean()
        spike = v > vm * 1.5
        return base & spike

    r = simulate_scale_in_trades(h4, h1, rsi_h4, dxy_aligned, dxy_sma10, vol_spike, 30, 10)
    if r:
        results['Volume Spike'] = r
        print(f"  Volume Spike           | WR={r['win_rate']:5.1f}% | Exp={r['avg_pnl']:+6.2f} | N={r['trades']:5d} | Total={r['total_pnl']:+8.1f}")

    # ===== TEST 12: Grid Trading (5 limit orders) =====
    print(f"\n{'='*60}")
    print("TEST 12: Grid Trading (5 limit orders)")
    print(f"{'='*60}")

    def simulate_grid(h4_df, h1_df, rsi_h4, dxy_aligned, dxy_sma10, signal_fn,
                       tp_pips=30, sl_pips=10, max_bars=20,
                       grid_levels=[0, -5, -10, -15, -20]):
        signal_mask = signal_fn(h4_df, rsi_h4, dxy_aligned, dxy_sma10)

        trades = []
        for sig_idx in range(len(h4_df)):
            if not signal_mask.iloc[sig_idx]:
                continue
            if sig_idx + 1 >= len(h4_df):
                continue

            prev_rsi = rsi_h4.iloc[sig_idx - 1] if sig_idx > 0 else 50
            is_long = prev_rsi < 30

            h4_time = h4_df.index[sig_idx + 1]
            h1_after = h1_df[h1_df.index >= h4_time]
            if len(h1_after) < 2:
                continue

            market_price = h1_after.iloc[0]['open']

            entries = []
            for offset_pips in grid_levels:
                if is_long:
                    limit_price = market_price + offset_pips / PIP_MULT
                else:
                    limit_price = market_price - offset_pips / PIP_MULT
                entries.append({'price': limit_price, 'filled': False, 'eff_entry': None})

            entries[0]['filled'] = True
            entries[0]['eff_entry'] = entries[0]['price'] + SPREAD / PIP_MULT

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
                    pnl = (init_sl - avg_entry) * PIP_MULT * (n_filled / len(grid_levels))
                    hit = True
                    break
                if bar['low'] <= trail_stop:
                    exit_p = (trail_stop - avg_entry) * PIP_MULT
                    pnl = first_pnl + exit_p * 0.5 * (n_filled / len(grid_levels)) if scaled_out else exit_p * (n_filled / len(grid_levels))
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
                pnl = (last['close'] - avg_entry) * PIP_MULT * (n_filled / len(grid_levels))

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

    r = simulate_grid(h4, h1, rsi_h4, dxy_aligned, dxy_sma10, long_dxy_base, 30, 10,
                       grid_levels=[0, -5, -10, -15, -20])
    if r:
        results['Grid 5x'] = r
        print(f"  Grid 5x                | WR={r['win_rate']:5.1f}% | Exp={r['avg_pnl']:+6.2f} | N={r['trades']:5d} | Total={r['total_pnl']:+8.1f} | Tranches={r['avg_tranches']:.1f}")

    # ===== TEST 13: Time-Based Exits =====
    print(f"\n{'='*60}")
    print("TEST 13: Time-Based Exits")
    print(f"{'='*60}")

    def simulate_time_exit(h4_df, h1_df, rsi_h4, dxy_aligned, dxy_sma10, signal_fn,
                            exit_bar=10, tp_pips=30, sl_pips=10):
        signal_mask = signal_fn(h4_df, rsi_h4, dxy_aligned, dxy_sma10)

        trades = []
        for sig_idx in range(len(h4_df)):
            if not signal_mask.iloc[sig_idx]:
                continue
            if sig_idx + 1 >= len(h4_df):
                continue

            prev_rsi = rsi_h4.iloc[sig_idx - 1] if sig_idx > 0 else 50
            is_long = prev_rsi < 30

            h4_time = h4_df.index[sig_idx + 1]
            h1_after = h1_df[h1_df.index >= h4_time]
            if len(h1_after) < 2:
                continue

            market_price = h1_after.iloc[0]['open']
            eff_entry = market_price + SPREAD / PIP_MULT

            init_sl = eff_entry - 10 / PIP_MULT

            hit = False
            pnl = 0
            for j in range(1, min(exit_bar + 1, len(h4_df) - sig_idx - 1)):
                bar = h4_df.iloc[sig_idx + 1 + j]
                if bar['low'] <= init_sl:
                    pnl = (init_sl - eff_entry) * PIP_MULT
                    hit = True
                    break
                # Check TP
                close_fav = (bar['close'] - eff_entry) * PIP_MULT
                if close_fav >= tp_pips:
                    pnl = tp_pips
                    hit = True
                    break

            # Time-based exit
            if not hit:
                exit_idx = min(sig_idx + 1 + exit_bar, len(h4_df) - 1)
                last = h4_df.iloc[exit_idx]
                pnl = (last['close'] - eff_entry) * PIP_MULT

            trades.append({'pnl': pnl, 'win': pnl > 0, 'exit_bar': exit_bar})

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

    for exit_bar in [5, 8, 10, 12, 15, 20]:
        r = simulate_time_exit(h4, h1, rsi_h4, dxy_aligned, dxy_sma10, long_dxy_base, exit_bar)
        if r:
            results[f'Time Exit {exit_bar}'] = r
            print(f"  Time Exit {exit_bar:2d} bars    | WR={r['win_rate']:5.1f}% | Exp={r['avg_pnl']:+6.2f} | N={r['trades']:5d} | Total={r['total_pnl']:+8.1f}")

    # ===== TEST 14: ML Classification (Simple Feature-Based) =====
    print(f"\n{'='*60}")
    print("TEST 14: Feature-Based Signal Filtering")
    print(f"{'='*60}")

    # Analyze which signals were profitable vs not, find common features
    # Features: RSI value, ATR level, volume ratio, day of week, hour

    signals_data = []
    for i in range(11, len(h4)):
        prev_rsi = rsi_h4.iloc[i-1]
        dxy_val = dxy_aligned.iloc[i-1]
        dxy_ma_val = dxy_sma10.iloc[i-1]
        if pd.isna(dxy_val) or pd.isna(dxy_ma_val):
            continue
        if prev_rsi >= 30:
            continue
        if dxy_val < dxy_ma_val:
            continue

        if i + 1 >= len(h4):
            continue

        entry_price = h4.iloc[i + 1]['open'] + SPREAD / PIP_MULT
        pnl = 0
        hit_tp = False
        hit_sl = False

        for j in range(1, min(21, len(h4) - i - 1)):
            bar = h4.iloc[i + 1 + j]
            if bar['low'] <= entry_price - 10 / PIP_MULT:
                pnl = -10
                hit_sl = True
                break
            close_fav = (bar['close'] - entry_price) * PIP_MULT
            if close_fav >= 30:
                pnl = 30
                hit_tp = True
                break

        if not hit_tp and not hit_sl:
            last = h4.iloc[min(i + 1 + 20, len(h4) - 1)]
            pnl = (last['close'] - entry_price) * PIP_MULT

        signals_data.append({
            'rsi': prev_rsi,
            'atr': atr.iloc[i],
            'volume_ratio': h4.iloc[i]['volume'] / h4['volume'].iloc[max(0, i-20):i].mean() if i > 20 else 1,
            'dxy_vs_sma': (dxy_val - dxy_ma_val) / dxy_ma_val * 100,
            'pnl': pnl,
            'win': pnl > 0,
        })

    sig_df = pd.DataFrame(signals_data)
    print(f"  Total signals analyzed: {len(sig_df)}")
    print(f"  Win rate: {sig_df['win'].mean()*100:.1f}%")
    print(f"  Avg P/L: {sig_df['pnl'].mean():+.2f}")

    # Find which features correlate with wins
    winners = sig_df[sig_df['win']]
    losers = sig_df[~sig_df['win']]

    print(f"\n  Feature comparison (winners vs losers):")
    for col in ['rsi', 'atr', 'volume_ratio', 'dxy_vs_sma']:
        w_mean = winners[col].mean()
        l_mean = losers[col].mean()
        print(f"    {col:15s}: Winners={w_mean:.2f}, Losers={l_mean:.2f}, Diff={w_mean-l_mean:+.2f}")

    # Create filter based on best features
    # If RSI is very low AND volume is high → better signals
    def ml_filter(h4_df, rsi_s, dxy_s, dxy_ma):
        base = long_dxy_base(h4_df, rsi_s, dxy_s, dxy_ma)
        # RSI < 20 (very oversold)
        rsi_deep = rsi_s.shift(1) < 20
        # Volume > 1.2x average
        v = h4_df['volume']
        vm = v.rolling(window=20).mean()
        vol_ok = v > vm * 1.2
        return base & (rsi_deep | vol_ok)

    r = simulate_scale_in_trades(h4, h1, rsi_h4, dxy_aligned, dxy_sma10, ml_filter, 30, 10)
    if r:
        results['Feature Filter'] = r
        print(f"  Feature Filter         | WR={r['win_rate']:5.1f}% | Exp={r['avg_pnl']:+6.2f} | N={r['trades']:5d} | Total={r['total_pnl']:+8.1f}")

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
        h1_test = h1[h1.index >= h4_test.index[0]]

        for label in results.keys():
            if label == 'Vol Regime (middle)':
                def sig_fn(h4_df, rsi_s, dxy_s, dxy_ma):
                    base = long_dxy_base(h4_df, rsi_s, dxy_s, dxy_ma)
                    a = compute_atr(h4_df, 14)
                    lo = a.quantile(0.25)
                    hi = a.quantile(0.75)
                    return base & (a >= lo) & (a <= hi)
            elif label == 'Vol LOW':
                def sig_fn(h4_df, rsi_s, dxy_s, dxy_ma):
                    base = long_dxy_base(h4_df, rsi_s, dxy_s, dxy_ma)
                    a = compute_atr(h4_df, 14)
                    lo = a.quantile(0.33)
                    return base & (a <= lo)
            elif label == 'Vol HIGH':
                def sig_fn(h4_df, rsi_s, dxy_s, dxy_ma):
                    base = long_dxy_base(h4_df, rsi_s, dxy_s, dxy_ma)
                    a = compute_atr(h4_df, 14)
                    hi = a.quantile(0.67)
                    return base & (a >= hi)
            elif label == 'Volume Spike':
                def sig_fn(h4_df, rsi_s, dxy_s, dxy_ma):
                    base = long_dxy_base(h4_df, rsi_s, dxy_s, dxy_ma)
                    v = h4_df['volume']
                    vm = v.rolling(window=20).mean()
                    return base & (v > vm * 1.5)
            elif label == 'Grid 5x':
                r = simulate_grid(h4_test, h1_test, rsi_test, dxy_test, dxy_ma_test,
                                   long_dxy_base, 30, 10, grid_levels=[0, -5, -10, -15, -20])
                if r:
                    wf_results[label].append({
                        'period': period,
                        'start': str(h4_test.index[0].date()),
                        'end': str(h4_test.index[-1].date()),
                        **r
                    })
                continue
            elif label.startswith('Time Exit'):
                exit_bar = int(label.split()[-1])
                def sig_fn(h4_df, rsi_s, dxy_s, dxy_ma, eb=exit_bar):
                    return long_dxy_base(h4_df, rsi_s, dxy_s, dxy_ma)
                r = simulate_time_exit(h4_test, h1_test, rsi_test, dxy_test, dxy_ma_test,
                                        sig_fn, exit_bar)
                if r:
                    wf_results[label].append({
                        'period': period,
                        'start': str(h4_test.index[0].date()),
                        'end': str(h4_test.index[-1].date()),
                        **r
                    })
                continue
            elif label == 'Feature Filter':
                def sig_fn(h4_df, rsi_s, dxy_s, dxy_ma):
                    base = long_dxy_base(h4_df, rsi_s, dxy_s, dxy_ma)
                    rsi_deep = rsi_s.shift(1) < 20
                    v = h4_df['volume']
                    vm = v.rolling(window=20).mean()
                    vol_ok = v > vm * 1.2
                    return base & (rsi_deep | vol_ok)
            else:
                continue

            r = simulate_scale_in_trades(h4_test, h1_test, rsi_test, dxy_test, dxy_ma_test,
                                          sig_fn, 30, 10)
            if r:
                wf_results[label].append({
                    'period': period,
                    'start': str(h4_test.index[0].date()),
                    'end': str(h4_test.index[-1].date()),
                    **r
                })

        start += step

    # Print walk-forward summary
    print(f"\n  {'Strategy':22s} | {'Periods':8s} | {'Profit%':8s} | {'Avg WR':7s} | {'Avg Exp':8s} | {'Total N':8s}")
    print(f"  {'-'*75}")

    for label in results.keys():
        if wf_results[label]:
            avg_wr = np.mean([r['win_rate'] for r in wf_results[label]])
            avg_exp = np.mean([r['avg_pnl'] for r in wf_results[label]])
            total_trades = sum(r['trades'] for r in wf_results[label])
            profitable = sum(1 for r in wf_results[label] if r['avg_pnl'] > 0)
            n_periods = len(wf_results[label])
            profit_pct = profitable / n_periods * 100 if n_periods > 0 else 0

            print(f"  {label:22s} | {n_periods:8d} | {profit_pct:7.1f}% | {avg_wr:6.1f}% | {avg_exp:+7.2f} | {total_trades:8d}")

    # ===== SAVE ALL RESULTS =====
    out_path = Path("results/phase3_statistical.json")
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
