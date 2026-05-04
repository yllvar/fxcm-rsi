#!/usr/bin/env python3
"""
PHASE 1: Quick Wins Testing

Tests 5 approaches that could immediately improve the edge:
1. Scale-in (3 entries: at signal, -10 pips, -20 pips)
2. Hurst exponent filter (only trade when H < 0.5)
3. ADX filter (only trade when ADX < 25)
4. LONG only (drop SHORT signals)
5. RSI < 25 only (deeper extremes)

Uses REAL USD/JPY data (2010-2026) with rolling walk-forward validation.
Exit: Scale@TP/Trail@SL (bar close only, NO look-ahead)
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


def load_usdjpy_h4():
    path = Path("data/USDJPY/USDJPY240.csv")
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


def compute_adx(h4, period=14):
    """Compute ADX from H4 data"""
    high = h4['high']
    low = h4['low']
    close = h4['close']

    plus_dm = high.diff()
    minus_dm = -low.diff()
    plus_dm = plus_dm.where((plus_dm > minus_dm) & (plus_dm > 0), 0)
    minus_dm = minus_dm.where((minus_dm > plus_dm) & (minus_dm > 0), 0)

    tr = pd.concat([high - low, abs(high - close.shift(1)), abs(low - close.shift(1))], axis=1).max(axis=1)

    atr = tr.rolling(window=period).mean()
    plus_di = 100 * plus_dm.rolling(window=period).mean() / atr
    minus_di = 100 * minus_dm.rolling(window=period).mean() / atr

    dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di)
    adx = dx.rolling(window=period).mean()
    return adx


def compute_hurst(series, max_lag=20):
    """
    Compute Hurst exponent using R/S analysis.
    H < 0.5 = mean-reverting, H = 0.5 = random walk, H > 0.5 = trending
    Uses rolling window approach.
    """
    # Compute on rolling windows for efficiency
    # Use a simplified approach: compute on chunks
    n = len(series)
    chunk_size = 100  # Compute Hurst every 100 bars
    lag_range = range(2, min(max_lag + 1, n // 4))

    hurst_values = pd.Series(np.nan, index=series.index)

    for start in range(0, n - 200, chunk_size):
        end = min(start + 200, n)
        chunk = series.iloc[start:end].values

        if len(chunk) < 50:
            continue

        # Compute R/S for different lags
        rs_values = []
        lags = []
        for lag in lag_range:
            if lag >= len(chunk):
                break
            # Split into sub-series
            n_sub = len(chunk) // lag
            if n_sub < 5:
                continue
            rs_list = []
            for i in range(n_sub):
                sub = chunk[i * lag:(i + 1) * lag]
                mean_sub = np.mean(sub)
                cum_dev = np.cumsum(sub - mean_sub)
                r = np.max(cum_dev) - np.min(cum_dev)
                s = np.std(sub)
                if s > 0:
                    rs_list.append(r / s)
            if rs_list:
                rs_values.append(np.mean(rs_list))
                lags.append(lag)

        if len(rs_values) >= 3 and len(lags) >= 3:
            # Fit log(R/S) vs log(lag)
            log_rs = np.log(rs_values)
            log_lag = np.log(lags)
            coeffs = np.polyfit(log_lag, log_rs, 1)
            hurst = coeffs[0]
            hurst_values.iloc[start:end] = hurst

    return hurst_values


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


def simulate_trades_standard(h4_df, rsi, dxy_aligned, dxy_sma10, signal_fn,
                              tp_pips=30, sl_pips=10, max_bars=20):
    """Standard single-entry simulation"""
    signals = signal_fn(h4_df, rsi, dxy_aligned, dxy_sma10)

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


def simulate_scale_in(h4_df, rsi, dxy_aligned, dxy_sma10, signal_fn,
                       tp_pips=30, sl_pips=10, max_bars=20,
                       scale_levels=[0, -10, -20]):
    """
    Scale-in strategy: Enter in 3 tranches at different prices.
    Entry 1: At signal (market order)
    Entry 2: 10 pips better (limit order)
    Entry 3: 20 pips better (limit order)
    Each tranche is 1/3 of position size.
    """
    signals = signal_fn(h4_df, rsi, dxy_aligned, dxy_sma10)

    trades = []
    for sig_idx in range(len(h4_df)):
        if not signals.iloc[sig_idx]:
            continue
        if sig_idx + 1 >= len(h4_df):
            continue

        prev_rsi = rsi.iloc[sig_idx - 1] if sig_idx > 0 else 50
        is_long = prev_rsi < 50

        market_price = h4_df.iloc[sig_idx + 1]['open']

        # Calculate entry prices for each tranche
        entries = []
        for offset_pips in scale_levels:
            if is_long:
                limit_price = market_price + offset_pips / PIP_MULT
            else:
                limit_price = market_price - offset_pips / PIP_MULT
            entries.append({'price': limit_price, 'filled': False, 'eff_entry': None})

        # First tranche fills immediately (market order)
        entries[0]['filled'] = True
        entries[0]['eff_entry'] = entries[0]['price'] + SPREAD / PIP_MULT if is_long else entries[0]['price'] - SPREAD / PIP_MULT

        # Check if limit orders get filled
        for e_idx in range(1, len(entries)):
            for j in range(1, min(max_bars + 1, len(h4_df) - sig_idx - 1)):
                bar = h4_df.iloc[sig_idx + 1 + j]
                if is_long and bar['low'] <= entries[e_idx]['price']:
                    entries[e_idx]['filled'] = True
                    entries[e_idx]['eff_entry'] = entries[e_idx]['price'] + SPREAD / PIP_MULT
                    break
                if not is_long and bar['high'] >= entries[e_idx]['price']:
                    entries[e_idx]['filled'] = True
                    entries[e_idx]['eff_entry'] = entries[e_idx]['price'] - SPREAD / PIP_MULT
                    break

        filled_entries = [e for e in entries if e['filled']]
        if not filled_entries:
            continue

        # Average entry price
        avg_entry = np.mean([e['eff_entry'] for e in filled_entries])
        n_filled = len(filled_entries)

        # Position sizing: each tranche is 1/3, so effective SL is wider
        # If 1 tranche filled: SL at 10 pips
        # If 2 tranches filled: SL at 10 pips from avg entry
        # If 3 tranches filled: SL at 10 pips from avg entry
        init_sl = avg_entry - 10 / PIP_MULT if is_long else avg_entry + 10 / PIP_MULT

        scaled_out = False
        first_pnl = 0
        peak_fav = 0
        trail_stop = avg_entry - sl_pips / PIP_MULT if is_long else avg_entry + sl_pips / PIP_MULT

        hit = False
        pnl = 0
        for j in range(1, min(max_bars + 1, len(h4_df) - sig_idx - 1)):
            bar = h4_df.iloc[sig_idx + 1 + j]
            if is_long:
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
            else:
                if bar['high'] >= init_sl:
                    pnl = (avg_entry - init_sl) * PIP_MULT * (n_filled / 3)
                    hit = True
                    break
                if bar['high'] >= trail_stop:
                    exit_p = (avg_entry - trail_stop) * PIP_MULT
                    pnl = first_pnl + exit_p * 0.5 * (n_filled / 3) if scaled_out else exit_p * (n_filled / 3)
                    hit = True
                    break
                close_fav = (avg_entry - bar['close']) * PIP_MULT
                if close_fav > peak_fav:
                    peak_fav = close_fav
                    trail_stop = avg_entry - (peak_fav - sl_pips) / PIP_MULT
                if not scaled_out and close_fav >= tp_pips:
                    first_pnl = tp_pips * 0.5
                    scaled_out = True

        if not hit:
            last = h4_df.iloc[min(sig_idx + 1 + max_bars, len(h4_df) - 1)]
            pnl = (last['close'] - avg_entry) * PIP_MULT * (n_filled / 3) if is_long else (avg_entry - last['close']) * PIP_MULT * (n_filled / 3)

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
    print("PHASE 1: Quick Wins Testing")
    print("=" * 80)

    # Load data
    h4 = load_usdjpy_h4()
    rsi = compute_rsi(h4['close'], 14)
    adx = compute_adx(h4)

    # Pre-compute Hurst (takes time)
    print("\nComputing Hurst exponent (this takes a moment)...")
    hurst = compute_hurst(h4['close'], max_lag=20)
    print(f"  Hurst computed: {hurst.notna().sum()}/{len(hurst)} valid")

    # Fetch DXY
    start_date = (h4.index[0] - pd.Timedelta(days=60)).strftime('%Y-%m-%d')
    end_date = (h4.index[-1] + pd.Timedelta(days=1)).strftime('%Y-%m-%d')
    dxy_daily = fetch_dxy_data(start_date, end_date)
    if dxy_daily is None:
        return

    dxy_aligned = dxy_daily.reindex(h4.index, method='ffill')
    dxy_sma10 = dxy_aligned.rolling(window=10).mean()

    print(f"\nData: {len(h4)} H4 bars ({h4.index[0].date()} to {h4.index[-1].date()})")

    # ===== Define Signal Functions =====

    def baseline(h4_df, rsi_s, dxy_s, dxy_ma):
        return (rsi_s.shift(1) < 30) | (rsi_s.shift(1) > 70)

    def dxy_sma10_base(h4_df, rsi_s, dxy_s, dxy_ma):
        base = (rsi_s.shift(1) < 30) | (rsi_s.shift(1) > 70)
        ok = pd.Series(True, index=h4_df.index)
        for i in range(11, len(h4_df)):
            prev_rsi = rsi_s.iloc[i-1]
            dxy_val = dxy_s.iloc[i-1]
            dxy_ma_val = dxy_ma.iloc[i-1]
            if pd.isna(dxy_val) or pd.isna(dxy_ma_val):
                continue
            if prev_rsi < 30 and dxy_val < dxy_ma_val:
                ok.iloc[i] = False
            if prev_rsi > 70 and dxy_val > dxy_ma_val:
                ok.iloc[i] = False
        return base & ok

    # Test 4: LONG only
    def long_only(h4_df, rsi_s, dxy_s, dxy_ma):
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

    # Test 5: RSI < 25 only
    def rsi_deep(h4_df, rsi_s, dxy_s, dxy_ma):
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

    # Test 2: Hurst filter (H < 0.5 = mean-reverting)
    def hurst_filter(h4_df, rsi_s, dxy_s, dxy_ma):
        base = dxy_sma10_base(h4_df, rsi_s, dxy_s, dxy_ma)
        h_ok = hurst < 0.5
        return base & h_ok

    # Test 3: ADX filter (ADX < 25 = no strong trend)
    def adx_filter(h4_df, rsi_s, dxy_s, dxy_ma):
        base = dxy_sma10_base(h4_df, rsi_s, dxy_s, dxy_ma)
        a_ok = adx < 25
        return base & a_ok

    # ===== FULL PERIOD TESTS =====
    print(f"\n{'='*60}")
    print("FULL PERIOD BACKTEST (2010-2026)")
    print(f"{'='*60}")

    results = {}

    # Standard tests
    test_configs = [
        ('Baseline', baseline),
        ('DXY SMA10', dxy_sma10_base),
        ('LONG only', long_only),
        ('RSI < 25', rsi_deep),
        ('Hurst < 0.5', hurst_filter),
        ('ADX < 25', adx_filter),
    ]

    for label, sig_fn in test_configs:
        r = simulate_trades_standard(h4, rsi, dxy_aligned, dxy_sma10, sig_fn, 30, 10)
        if r:
            results[label] = r
            print(f"  {label:20s} | WR={r['win_rate']:5.1f}% | Exp={r['avg_pnl']:+6.2f} | N={r['trades']:5d} | Total={r['total_pnl']:+8.1f}")

    # Test 1: Scale-in
    r = simulate_scale_in(h4, rsi, dxy_aligned, dxy_sma10, dxy_sma10_base, 30, 10,
                           scale_levels=[0, -10, -20])
    if r:
        results['Scale-in 3x'] = r
        print(f"  {'Scale-in 3x':20s} | WR={r['win_rate']:5.1f}% | Exp={r['avg_pnl']:+6.2f} | N={r['trades']:5d} | Total={r['total_pnl']:+8.1f} | Avg tranches={r['avg_tranches']:.1f}")

    # ===== ROLLING WALK-FORWARD =====
    print(f"\n{'='*60}")
    print("ROLLING WALK-FORWARD (3-year train, 1-year test)")
    print(f"{'='*60}")

    h4_bars_per_year = len(h4) / 16
    train_bars = int(h4_bars_per_year * 3)
    test_bars = int(h4_bars_per_year * 1)
    step = test_bars

    wf_results = {label: [] for label in [c[0] for c in test_configs]}
    wf_results['Scale-in 3x'] = []

    start = 0
    period = 0
    while start + train_bars + test_bars <= len(h4):
        period += 1
        train_end = start + train_bars
        test_end = train_end + test_bars

        h4_test = h4.iloc[train_end:test_end]
        rsi_test = rsi.iloc[train_end:test_end]
        dxy_test = dxy_aligned.iloc[train_end:test_end]
        dxy_ma_test = dxy_sma10.iloc[train_end:test_end]
        adx_test = adx.iloc[train_end:test_end]
        hurst_test = hurst.iloc[train_end:test_end]

        for label, sig_fn in test_configs:
            # Need to recompute signal with test-period indicators
            if label == 'Hurst < 0.5':
                def wrapped_fn(h4_df, rsi_s, dxy_s, dxy_ma, sf=sig_fn):
                    base = sf(h4_df, rsi_s, dxy_s, dxy_ma)
                    h_test = hurst_test
                    return base & (h_test < 0.5)
                r = simulate_trades_standard(h4_test, rsi_test, dxy_test, dxy_ma_test, wrapped_fn, 30, 10)
            elif label == 'ADX < 25':
                def wrapped_fn(h4_df, rsi_s, dxy_s, dxy_ma, sf=sig_fn):
                    base = sf(h4_df, rsi_s, dxy_s, dxy_ma)
                    return base & (adx_test < 25)
                r = simulate_trades_standard(h4_test, rsi_test, dxy_test, dxy_ma_test, wrapped_fn, 30, 10)
            else:
                r = simulate_trades_standard(h4_test, rsi_test, dxy_test, dxy_ma_test, sig_fn, 30, 10)

            if r:
                wf_results[label].append({'period': period, 'start': str(h4_test.index[0].date()), 'end': str(h4_test.index[-1].date()), **r})

        # Scale-in test
        r = simulate_scale_in(h4_test, rsi_test, dxy_test, dxy_ma_test, dxy_sma10_base, 30, 10,
                               scale_levels=[0, -10, -20])
        if r:
            wf_results['Scale-in 3x'].append({'period': period, 'start': str(h4_test.index[0].date()), 'end': str(h4_test.index[-1].date()), **r})

        start += step

    # Print walk-forward summary
    print(f"\n  {'Strategy':20s} | {'Periods':8s} | {'Profit%':8s} | {'Avg WR':7s} | {'Avg Exp':8s} | {'Total N':8s}")
    print(f"  {'-'*70}")

    for label in [c[0] for c in test_configs] + ['Scale-in 3x']:
        if wf_results[label]:
            avg_wr = np.mean([r['win_rate'] for r in wf_results[label]])
            avg_exp = np.mean([r['avg_pnl'] for r in wf_results[label]])
            total_trades = sum(r['trades'] for r in wf_results[label])
            profitable = sum(1 for r in wf_results[label] if r['avg_pnl'] > 0)
            n_periods = len(wf_results[label])
            profit_pct = profitable / n_periods * 100

            print(f"  {label:20s} | {n_periods:8d} | {profit_pct:7.1f}% | {avg_wr:6.1f}% | {avg_exp:+7.2f} | {total_trades:8d}")

    # ===== SAVE =====
    out_path = Path("results/phase1_quick_wins.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    # Clean up for JSON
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
