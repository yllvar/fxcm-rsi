#!/usr/bin/env python3
"""
PHASE 2: Multi-Timeframe Entry Refinement

Tests 3 approaches that use lower timeframes to improve entry timing:
6. H4 signal + H1 reversal candle confirmation
7. H4 signal + H1 RSI divergence
8. H4 signal + D1 S/R confluence

Combined with best Phase 1 findings:
- Scale-in 3x entries
- LONG signals only (RSI < 30 + DXY confirms)

Uses REAL USD/JPY data (2010-2026) with rolling walk-forward.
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


def load_d1():
    path = Path("data/USDJPY/USDJPY1440.csv")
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
        print(f"Error fetching DXY: {e}")
        return None


def find_d1_support_resistance(d1_df, lookback=20):
    """Find D1 swing highs/lows"""
    highs = d1_df['high'].values
    lows = d1_df['low'].values
    support = []
    resistance = []
    for i in range(lookback, len(d1_df) - lookback):
        if all(highs[i] >= highs[i-j] for j in range(1, lookback+1)) and \
           all(highs[i] >= highs[i+j] for j in range(1, lookback+1)):
            resistance.append(highs[i])
        if all(lows[i] <= lows[i-j] for j in range(1, lookback+1)) and \
           all(lows[i] <= lows[i+j] for j in range(1, lookback+1)):
            support.append(lows[i])
    return support, resistance


def simulate_scale_in_trades(h4_df, h1_df, d1_df, rsi_h4, dxy_aligned, dxy_sma10,
                              signal_fn, tp_pips=30, sl_pips=10, max_bars=20,
                              scale_levels=[0, -10, -20]):
    """
    Multi-timeframe scale-in simulation.
    signal_fn returns indices of H4 bars where signal fires.
    Then uses H1 data for better entry timing.
    """
    signal_mask = signal_fn(h4_df, rsi_h4, dxy_aligned, dxy_sma10)

    trades = []
    for sig_idx in range(len(h4_df)):
        if not signal_mask.iloc[sig_idx]:
            continue
        if sig_idx + 1 >= len(h4_df):
            continue

        prev_rsi = rsi_h4.iloc[sig_idx - 1] if sig_idx > 0 else 50
        is_long = prev_rsi < 30  # LONG only

        # Find the H1 bar corresponding to this H4 signal
        h4_time = h4_df.index[sig_idx + 1]  # Entry bar time

        # Find H1 bars from signal time forward
        h1_after = h1_df[h1_df.index >= h4_time]
        if len(h1_after) < 2:
            continue

        market_price = h1_after.iloc[0]['open']

        # Calculate entry prices for each tranche
        entries = []
        for offset_pips in scale_levels:
            if is_long:
                limit_price = market_price + offset_pips / PIP_MULT
            else:
                limit_price = market_price - offset_pips / PIP_MULT
            entries.append({'price': limit_price, 'filled': False, 'eff_entry': None})

        # First tranche fills immediately
        entries[0]['filled'] = True
        entries[0]['eff_entry'] = entries[0]['price'] + SPREAD / PIP_MULT

        # Check limit fills on H1
        for e_idx in range(1, len(entries)):
            for j in range(1, min(max_bars * 6 + 1, len(h1_after))):  # 6 H1 bars per H4 bar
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

        # Simulate exit on H4 bars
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
    print("PHASE 2: Multi-Timeframe Entry Refinement")
    print("=" * 80)

    # Load all timeframes
    h4 = load_h4()
    h1 = load_h1()
    d1 = load_d1()

    print(f"\nH4: {len(h4)} bars ({h4.index[0].date()} to {h4.index[-1].date()})")
    print(f"H1: {len(h1)} bars ({h1.index[0].date()} to {h1.index[-1].date()})")
    print(f"D1: {len(d1)} bars ({d1.index[0].date()} to {d1.index[-1].date()})")

    # Compute indicators
    rsi_h4 = compute_rsi(h4['close'], 14)
    rsi_h1 = compute_rsi(h1['close'], 14)

    # DXY
    start_date = (h4.index[0] - pd.Timedelta(days=60)).strftime('%Y-%m-%d')
    end_date = (h4.index[-1] + pd.Timedelta(days=1)).strftime('%Y-%m-%d')
    dxy_daily = fetch_dxy_data(start_date, end_date)
    if dxy_daily is None:
        return

    dxy_aligned = dxy_daily.reindex(h4.index, method='ffill')
    dxy_sma10 = dxy_aligned.rolling(window=10).mean()

    # D1 S/R
    d1_support, d1_resistance = find_d1_support_resistance(d1, lookback=20)
    print(f"\nD1 S/R levels: {len(d1_support)} support, {len(d1_resistance)} resistance")

    # ===== Define Signal Functions =====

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

    # Test 6: H4 signal + H1 reversal candle
    def h1_reversal_candle(h4_df, rsi_s, dxy_s, dxy_ma):
        """
        After H4 LONG signal, wait for H1 bullish reversal candle:
        - Close > Open (bullish)
        - Lower wick > 2x body (hammer-like)
        """
        base = long_dxy_base(h4_df, rsi_s, dxy_s, dxy_ma)
        ok = pd.Series(False, index=h4_df.index)

        for i in range(11, len(h4_df)):
            if not base.iloc[i]:
                continue

            # Get H1 bars for this H4 signal
            h4_time = h4_df.index[i + 1] if i + 1 < len(h4_df) else None
            if h4_time is None:
                continue

            # Look at next 6 H1 bars (1 H4 bar = 6 H1 bars)
            h1_window = h1[(h1.index >= h4_time) & (h1.index < h4_time + pd.Timedelta(hours=6))]
            if len(h1_window) < 2:
                continue

            # Check if any of the first 3 H1 bars is a bullish reversal
            for j in range(min(3, len(h1_window))):
                bar = h1_window.iloc[j]
                body = bar['close'] - bar['open']
                lower_wick = min(bar['open'], bar['close']) - bar['low']
                upper_wick = bar['high'] - max(bar['open'], bar['close'])

                # Bullish reversal: close > open, lower wick > body
                if body > 0 and lower_wick > body * 1.5:
                    ok.iloc[i] = True
                    break

        return ok

    # Test 7: H4 signal + H1 RSI divergence
    def h1_rsi_divergence(h4_df, rsi_s, dxy_s, dxy_ma):
        """
        After H4 LONG signal (RSI < 30), check if H1 RSI shows bullish divergence:
        - Price makes lower low but H1 RSI makes higher low
        """
        base = long_dxy_base(h4_df, rsi_s, dxy_s, dxy_ma)
        ok = pd.Series(False, index=h4_df.index)

        for i in range(11, len(h4_df)):
            if not base.iloc[i]:
                continue

            # Get H1 bars for the last 2 H4 bars (to find divergence)
            h4_time_2ago = h4_df.index[i - 1] if i > 0 else None
            h4_time_now = h4_df.index[i]
            if h4_time_2ago is None:
                continue

            h1_prev = h1[(h1.index >= h4_time_2ago) & (h1.index < h4_time_now)]
            h4_next = h4_df.index[i + 1] if i + 1 < len(h4_df) else h4_time_now + pd.Timedelta(hours=4)
            h1_curr = h1[(h1.index >= h4_time_now) & (h1.index < h4_next)]

            if len(h1_prev) < 2 or len(h1_curr) < 2:
                continue

            # Check if price made lower low but RSI made higher low
            prev_low = h1_prev['low'].min()
            curr_low = h1_curr['low'].min()
            prev_rsi_low = rsi_h1.loc[h1_prev.index].min()
            curr_rsi_low = rsi_h1.loc[h1_curr.index].min()

            # Bullish divergence: lower price, higher RSI
            if curr_low < prev_low and curr_rsi_low > prev_rsi_low:
                ok.iloc[i] = True

        return ok

    # Test 8: H4 signal + D1 S/R confluence
    def d1_sr_confluence(h4_df, rsi_s, dxy_s, dxy_ma):
        """
        After H4 LONG signal, check if price is near D1 support level (within 30 pips)
        """
        base = long_dxy_base(h4_df, rsi_s, dxy_s, dxy_ma)
        ok = pd.Series(False, index=h4_df.index)

        for i in range(11, len(h4_df)):
            if not base.iloc[i]:
                continue

            price = h4_df.iloc[i]['close']
            for s_lvl in d1_support:
                if abs(price - s_lvl) * PIP_MULT <= 30:
                    ok.iloc[i] = True
                    break

        return ok

    # ===== FULL PERIOD TESTS =====
    print(f"\n{'='*60}")
    print("FULL PERIOD BACKTEST (2010-2026)")
    print(f"{'='*60}")

    results = {}

    # Baseline: Scale-in with LONG + DXY
    r = simulate_scale_in_trades(h4, h1, d1, rsi_h4, dxy_aligned, dxy_sma10,
                                  long_dxy_base, 30, 10)
    if r:
        results['Scale-in LONG+DXY'] = r
        print(f"  {'Scale-in LONG+DXY':25s} | WR={r['win_rate']:5.1f}% | Exp={r['avg_pnl']:+6.2f} | N={r['trades']:5d} | Total={r['total_pnl']:+8.1f} | Tranches={r['avg_tranches']:.1f}")

    # Phase 2 tests
    test_configs = [
        ('H1 Reversal Candle', h1_reversal_candle),
        ('H1 RSI Divergence', h1_rsi_divergence),
        ('D1 S/R Confluence', d1_sr_confluence),
    ]

    for label, sig_fn in test_configs:
        r = simulate_scale_in_trades(h4, h1, d1, rsi_h4, dxy_aligned, dxy_sma10,
                                      sig_fn, 30, 10)
        if r:
            results[label] = r
            print(f"  {label:25s} | WR={r['win_rate']:5.1f}% | Exp={r['avg_pnl']:+6.2f} | N={r['trades']:5d} | Total={r['total_pnl']:+8.1f} | Tranches={r['avg_tranches']:.1f}")
        else:
            print(f"  {label:25s} | No trades")

    # ===== COMBO TESTS =====
    print(f"\n{'='*60}")
    print("COMBO TESTS (combining Phase 1 + Phase 2)")
    print(f"{'='*60}")

    # Combo: Scale-in + LONG + DXY + RSI < 25
    def long_deep(h4_df, rsi_s, dxy_s, dxy_ma):
        base = rsi_s.shift(1) < 25
        ok = pd.Series(True, index=h4_df.index)
        for i in range(11, len(h4_df)):
            prev_rsi = rsi_s.iloc[i-1]
            dxy_val = dxy_s.iloc[i-1]
            dxy_ma_val = dxy_ma.iloc[i-1]
            if pd.isna(dxy_val) or pd.isna(dxy_ma_val):
                continue
            if prev_rsi < 25 and dxy_val < dxy_ma_val:
                ok.iloc[i] = False
        return base & ok

    r = simulate_scale_in_trades(h4, h1, d1, rsi_h4, dxy_aligned, dxy_sma10,
                                  long_deep, 30, 10)
    if r:
        results['Scale-in RSI<25+DXY'] = r
        print(f"  {'Scale-in RSI<25+DXY':25s} | WR={r['win_rate']:5.1f}% | Exp={r['avg_pnl']:+6.2f} | N={r['trades']:5d} | Total={r['total_pnl']:+8.1f} | Tranches={r['avg_tranches']:.1f}")

    # Combo: Scale-in + LONG + DXY + D1 S/R
    def long_sr_combo(h4_df, rsi_s, dxy_s, dxy_ma):
        base = long_dxy_base(h4_df, rsi_s, dxy_s, dxy_ma)
        sr_ok = pd.Series(False, index=h4_df.index)
        for i in range(11, len(h4_df)):
            if not base.iloc[i]:
                continue
            price = h4_df.iloc[i]['close']
            for s_lvl in d1_support:
                if abs(price - s_lvl) * PIP_MULT <= 30:
                    sr_ok.iloc[i] = True
                    break
        return sr_ok

    r = simulate_scale_in_trades(h4, h1, d1, rsi_h4, dxy_aligned, dxy_sma10,
                                  long_sr_combo, 30, 10)
    if r:
        results['Scale-in LONG+DXY+S/R'] = r
        print(f"  {'Scale-in LONG+DXY+S/R':25s} | WR={r['win_rate']:5.1f}% | Exp={r['avg_pnl']:+6.2f} | N={r['trades']:5d} | Total={r['total_pnl']:+8.1f} | Tranches={r['avg_tranches']:.1f}")

    # Combo: Scale-in + LONG + DXY + H1 Reversal
    def long_h1_combo(h4_df, rsi_s, dxy_s, dxy_ma):
        base = long_dxy_base(h4_df, rsi_s, dxy_s, dxy_ma)
        rev_ok = pd.Series(False, index=h4_df.index)
        for i in range(11, len(h4_df)):
            if not base.iloc[i]:
                continue
            h4_time = h4_df.index[i + 1] if i + 1 < len(h4_df) else None
            if h4_time is None:
                continue
            h1_window = h1[(h1.index >= h4_time) & (h1.index < h4_time + pd.Timedelta(hours=6))]
            if len(h1_window) < 2:
                continue
            for j in range(min(3, len(h1_window))):
                bar = h1_window.iloc[j]
                body = bar['close'] - bar['open']
                lower_wick = min(bar['open'], bar['close']) - bar['low']
                if body > 0 and lower_wick > body * 1.5:
                    rev_ok.iloc[i] = True
                    break
        return rev_ok

    r = simulate_scale_in_trades(h4, h1, d1, rsi_h4, dxy_aligned, dxy_sma10,
                                  long_h1_combo, 30, 10)
    if r:
        results['Scale-in LONG+DXY+H1Rev'] = r
        print(f"  {'Scale-in LONG+DXY+H1Rev':25s} | WR={r['win_rate']:5.1f}% | Exp={r['avg_pnl']:+6.2f} | N={r['trades']:5d} | Total={r['total_pnl']:+8.1f} | Tranches={r['avg_tranches']:.1f}")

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

        # Recompute D1 S/R for test period
        d1_test = d1[d1.index < h4_test.index[-1]]
        d1_support_test, d1_resistance_test = find_d1_support_resistance(d1_test, lookback=20)

        # H1 test data
        h1_test = h1[h1.index >= h4_test.index[0]]
        d1_test_full = d1[d1.index < h4_test.index[-1]]

        for label in results.keys():
            if label == 'Scale-in LONG+DXY':
                def sig_fn(h4_df, rsi_s, dxy_s, dxy_ma):
                    return long_dxy_base(h4_df, rsi_s, dxy_s, dxy_ma)
            elif label == 'Scale-in RSI<25+DXY':
                def sig_fn(h4_df, rsi_s, dxy_s, dxy_ma):
                    return long_deep(h4_df, rsi_s, dxy_s, dxy_ma)
            elif label == 'Scale-in LONG+DXY+S/R':
                supp_test = d1_support_test
                def sig_fn(h4_df, rsi_s, dxy_s, dxy_ma, st=supp_test):
                    base = long_dxy_base(h4_df, rsi_s, dxy_s, dxy_ma)
                    sr_ok = pd.Series(False, index=h4_df.index)
                    for i in range(11, len(h4_df)):
                        if not base.iloc[i]:
                            continue
                        price = h4_df.iloc[i]['close']
                        for s_lvl in st:
                            if abs(price - s_lvl) * PIP_MULT <= 30:
                                sr_ok.iloc[i] = True
                                break
                    return sr_ok
            elif label == 'Scale-in LONG+DXY+H1Rev':
                def sig_fn(h4_df, rsi_s, dxy_s, dxy_ma):
                    base = long_dxy_base(h4_df, rsi_s, dxy_s, dxy_ma)
                    rev_ok = pd.Series(False, index=h4_df.index)
                    for i in range(11, len(h4_df)):
                        if not base.iloc[i]:
                            continue
                        h4_time = h4_df.index[i + 1] if i + 1 < len(h4_df) else None
                        if h4_time is None:
                            continue
                        h1_win = h1_test[(h1_test.index >= h4_time) & (h1_test.index < h4_time + pd.Timedelta(hours=6))]
                        if len(h1_win) < 2:
                            continue
                        for j in range(min(3, len(h1_win))):
                            bar = h1_win.iloc[j]
                            body = bar['close'] - bar['open']
                            lower_wick = min(bar['open'], bar['close']) - bar['low']
                            if body > 0 and lower_wick > body * 1.5:
                                rev_ok.iloc[i] = True
                                break
                    return rev_ok
            elif label == 'H1 Reversal Candle':
                def sig_fn(h4_df, rsi_s, dxy_s, dxy_ma):
                    base = long_dxy_base(h4_df, rsi_s, dxy_s, dxy_ma)
                    rev_ok = pd.Series(False, index=h4_df.index)
                    for i in range(11, len(h4_df)):
                        if not base.iloc[i]:
                            continue
                        h4_time = h4_df.index[i + 1] if i + 1 < len(h4_df) else None
                        if h4_time is None:
                            continue
                        h1_win = h1_test[(h1_test.index >= h4_time) & (h1_test.index < h4_time + pd.Timedelta(hours=6))]
                        if len(h1_win) < 2:
                            continue
                        for j in range(min(3, len(h1_win))):
                            bar = h1_win.iloc[j]
                            body = bar['close'] - bar['open']
                            lower_wick = min(bar['open'], bar['close']) - bar['low']
                            if body > 0 and lower_wick > body * 1.5:
                                rev_ok.iloc[i] = True
                                break
                    return rev_ok
            elif label == 'H1 RSI Divergence':
                def sig_fn(h4_df, rsi_s, dxy_s, dxy_ma):
                    base = long_dxy_base(h4_df, rsi_s, dxy_s, dxy_ma)
                    div_ok = pd.Series(False, index=h4_df.index)
                    for i in range(11, len(h4_df)):
                        if not base.iloc[i]:
                            continue
                        h4_time_2ago = h4_df.index[i - 1] if i > 0 else None
                        h4_time_now = h4_df.index[i]
                        if h4_time_2ago is None:
                            continue
                        h1_prev = h1_test[(h1_test.index >= h4_time_2ago) & (h1_test.index < h4_time_now)]
                        h4_next = h4_df.index[i + 1] if i + 1 < len(h4_df) else h4_time_now + pd.Timedelta(hours=4)
                        h1_curr = h1_test[(h1_test.index >= h4_time_now) & (h1_test.index < h4_next)]
                        if len(h1_prev) < 2 or len(h1_curr) < 2:
                            continue
                        rsi_h1_test = compute_rsi(h1_test['close'], 14)
                        try:
                            prev_low = h1_prev['low'].min()
                            curr_low = h1_curr['low'].min()
                            prev_rsi_low = rsi_h1_test.loc[h1_prev.index].min()
                            curr_rsi_low = rsi_h1_test.loc[h1_curr.index].min()
                            if curr_low < prev_low and curr_rsi_low > prev_rsi_low:
                                div_ok.iloc[i] = True
                        except:
                            pass
                    return div_ok
            elif label == 'D1 S/R Confluence':
                supp_test = d1_support_test
                def sig_fn(h4_df, rsi_s, dxy_s, dxy_ma, st=supp_test):
                    base = long_dxy_base(h4_df, rsi_s, dxy_s, dxy_ma)
                    sr_ok = pd.Series(False, index=h4_df.index)
                    for i in range(11, len(h4_df)):
                        if not base.iloc[i]:
                            continue
                        price = h4_df.iloc[i]['close']
                        for s_lvl in st:
                            if abs(price - s_lvl) * PIP_MULT <= 30:
                                sr_ok.iloc[i] = True
                                break
                    return sr_ok
            else:
                continue

            r = simulate_scale_in_trades(h4_test, h1_test, d1_test_full, rsi_test,
                                          dxy_test, dxy_ma_test, sig_fn, 30, 10)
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
            profit_pct = profitable / n_periods * 100

            print(f"  {label:25s} | {n_periods:8d} | {profit_pct:7.1f}% | {avg_wr:6.1f}% | {avg_exp:+7.2f} | {total_trades:8d}")

    # ===== SAVE =====
    out_path = Path("results/phase2_multi_timeframe.json")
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
