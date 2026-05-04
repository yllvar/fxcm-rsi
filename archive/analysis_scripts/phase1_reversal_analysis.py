#!/usr/bin/env python3
"""
PHASE 1 REVISED: Reversal Prediction Analysis

Core question: After RSI extreme + candlestick pattern, 
will price move +10 pips before -10 pips?

This is the fundamental prediction the ML model needs to make.
If we can predict reversal direction with >50% accuracy, we profit.
"""

import pandas as pd
import numpy as np
from pathlib import Path
import json
from datetime import datetime
from scipy import stats
import warnings
warnings.filterwarnings('ignore')

PAIRS = ['USDJPY', 'EURJPY', 'AUDUSD', 'USDCAD']
PIP_MULTIPLIERS = {'USDJPY': 100, 'EURJPY': 100, 'AUDUSD': 10000, 'USDCAD': 10000}
SPREADS = {'USDJPY': 1.3, 'EURJPY': 1.5, 'AUDUSD': 1.2, 'USDCAD': 1.5}


def load_data(pair, timeframe):
    tf_map = {'H1': '60', 'M30': '30', 'H4': '240'}
    suffix = tf_map.get(timeframe, timeframe)
    path = Path(f"data/{pair}/{pair}{suffix}.csv")
    if not path.exists():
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


def compute_atr(df, period=14):
    high = df['high']
    low = df['low']
    close = df['close']
    tr = pd.concat([high - low, abs(high - close.shift(1)), abs(low - close.shift(1))], axis=1).max(axis=1)
    return tr.rolling(window=period).mean()


def fetch_dxy_data(start_date, end_date):
    import urllib.request, ssl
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
        return pd.Series([c for _, c in dxy_data], index=[t for t, _ in dxy_data])
    except:
        return None


def detect_patterns_at_index(df, idx):
    """Detect patterns at a specific index"""
    if idx < 2:
        return [], 0, 0

    o = df.iloc[idx]['open']
    h = df.iloc[idx]['high']
    l = df.iloc[idx]['low']
    c = df.iloc[idx]['close']
    body = c - o
    range_hl = h - l
    lower_wick = min(o, c) - l
    upper_wick = h - max(o, c)
    body_abs = abs(body)

    prev = df.iloc[idx-1]
    prev_body = prev['close'] - prev['open']
    prev2 = df.iloc[idx-2]
    prev2_body = prev2['close'] - prev2['open']

    safe_body = max(body_abs, 0.00001)
    safe_range = max(range_hl, 0.00001)

    patterns = []

    # Hammer
    if body > 0 and lower_wick > 1.5 * safe_body and upper_wick < 0.5 * safe_body:
        patterns.append('hammer')
    # Bullish Engulfing
    if prev_body < 0 and body > 0 and c > prev['open'] and o < prev['close']:
        patterns.append('bullish_engulfing')
    # Pin Bar Bull
    if lower_wick > 0.66 * safe_range and upper_wick < 0.15 * safe_range:
        patterns.append('pin_bar_bull')
    # Doji Reversal
    if body_abs < 0.1 * safe_range and prev_body < 0:
        patterns.append('doji_reversal')
    # Morning Star
    if prev2_body < 0 and body_abs < 0.3 * abs(prev2_body) and body > 0 and c > (prev2['open'] + prev2['close']) / 2:
        patterns.append('morning_star')
    # Harami Bull
    if prev_body < 0 and body_abs < 0.5 * abs(prev_body) and o > prev['close'] and c < prev['open']:
        patterns.append('harami_bull')
    # Outside Bar
    if idx >= 1:
        prev_range = df.iloc[idx-1]['high'] - df.iloc[idx-1]['low']
        if h >= df.iloc[idx-1]['high'] and l <= df.iloc[idx-1]['low'] and range_hl > prev_range:
            patterns.append('outside_bar')

    # Pattern strength
    wick_ratio = lower_wick / safe_body if body > 0 else 0

    return patterns, wick_ratio, body_abs / safe_range


def analyze_reversal(h4_df, h1_df, m30_df, rsi_h4, dxy_aligned, dxy_sma10, atr_h4, pair):
    """
    For each RSI extreme signal, check if price reverses.
    
    Target: Does price move +10 pips in reversal direction before -10 pips?
    """
    pip_mult = PIP_MULTIPLIERS[pair]
    spread = SPREADS[pair]

    results = []

    for sig_idx in range(200, len(h4_df)):
        prev_rsi = rsi_h4.iloc[sig_idx - 1]

        # Determine direction
        is_long = False
        is_short = False

        if prev_rsi < 30:
            dxy_val = dxy_aligned.iloc[sig_idx - 1]
            dxy_ma = dxy_sma10.iloc[sig_idx - 1]
            if not pd.isna(dxy_val) and not pd.isna(dxy_ma) and dxy_val >= dxy_ma:
                is_long = True
        elif prev_rsi > 70:
            dxy_val = dxy_aligned.iloc[sig_idx - 1]
            dxy_ma = dxy_sma10.iloc[sig_idx - 1]
            if not pd.isna(dxy_val) and not pd.isna(dxy_ma) and dxy_val <= dxy_ma:
                is_short = True

        if not is_long and not is_short:
            continue

        h4_time = h4_df.index[sig_idx + 1] if sig_idx + 1 < len(h4_df) else None
        if h4_time is None:
            continue

        # Get H1 bars for the next 6 hours
        h1_window = h1_df[(h1_df.index >= h4_time) & (h1_df.index < h4_time + pd.Timedelta(hours=6))]
        if len(h1_window) < 2:
            continue

        # Check for candlestick pattern in first 3 H1 bars
        pattern_found = False
        pattern_types = []
        max_wick_ratio = 0
        max_body_ratio = 0

        for j in range(min(3, len(h1_window))):
            h1_idx = h1_df.index.get_loc(h1_window.index[j])
            pats, wick_r, body_r = detect_patterns_at_index(h1_df, h1_idx)
            if pats:
                pattern_found = True
                pattern_types.extend(pats)
                max_wick_ratio = max(max_wick_ratio, wick_r)
                max_body_ratio = max(max_body_ratio, body_r)

        if not pattern_found:
            continue

        # Entry price
        market_price = h1_window.iloc[0]['open']
        if is_long:
            entry = market_price + spread / pip_mult
        else:
            entry = market_price - spread / pip_mult

        # THE KEY QUESTION: Does price move +10 pips before -10 pips?
        h1_after = h1_df[h1_df.index >= h4_time]
        reversal_hit = False
        stop_hit = False
        max_favorable = 0
        max_adverse = 0

        for k in range(1, min(120, len(h1_after))):  # Up to 20 H4 bars worth
            bar = h1_after.iloc[k]
            if is_long:
                fav = (bar['high'] - entry) * pip_mult
                adv = (entry - bar['low']) * pip_mult
                if fav >= 10:
                    reversal_hit = True
                    break
                if adv >= 10:
                    stop_hit = True
                    break
            else:
                fav = (entry - bar['low']) * pip_mult
                adv = (bar['high'] - entry) * pip_mult
                if fav >= 10:
                    reversal_hit = True
                    break
                if adv >= 10:
                    stop_hit = True
                    break

            if fav > max_favorable:
                max_favorable = fav
            if adv > max_adverse:
                max_adverse = adv

        # Build features
        current_atr = atr_h4.iloc[sig_idx]
        if pd.isna(current_atr) or current_atr == 0:
            continue

        # RSI features
        rsi_slope_3 = rsi_h4.iloc[sig_idx - 1] - rsi_h4.iloc[sig_idx - 4] if sig_idx >= 4 else 0
        rsi_slope_5 = rsi_h4.iloc[sig_idx - 1] - rsi_h4.iloc[sig_idx - 6] if sig_idx >= 6 else 0

        # Consecutive bars in signal direction
        if is_long:
            consec = 0
            for k in range(1, 20):
                if sig_idx - k >= 0 and h4_df.iloc[sig_idx - k]['close'] < h4_df.iloc[sig_idx - k]['open']:
                    consec += 1
                else:
                    break
        else:
            consec = 0
            for k in range(1, 20):
                if sig_idx - k >= 0 and h4_df.iloc[sig_idx - k]['close'] > h4_df.iloc[sig_idx - k]['open']:
                    consec += 1
                else:
                    break

        # ATR regime
        atr_percentile = (atr_h4.iloc[:sig_idx] < current_atr).sum() / max(sig_idx, 1) * 100

        # DXY features
        dxy_val = dxy_aligned.iloc[sig_idx - 1]
        dxy_ma10 = dxy_sma10.iloc[sig_idx - 1]
        dxy_vs_sma = (dxy_val - dxy_ma10) / dxy_ma10 * 100 if dxy_ma10 > 0 else 0

        # H1 features
        h1_bar = h1_window.iloc[0]
        h1_body = h1_bar['close'] - h1_bar['open']
        h1_range = h1_bar['high'] - h1_bar['low']
        h1_vol_ratio = h1_bar['volume'] / h1_df['volume'].iloc[max(0, h1_df.index.get_loc(h1_bar.name)-20):h1_df.index.get_loc(h1_bar.name)].mean() if h1_df.index.get_loc(h1_bar.name) >= 20 else 1

        # M30 features
        m30_window = m30_df[(m30_df.index >= h4_time) & (m30_df.index < h4_time + pd.Timedelta(hours=6))]
        m30_pattern_count = 0
        if len(m30_window) > 0:
            for j in range(min(3, len(m30_window))):
                try:
                    m30_idx = m30_df.index.get_loc(m30_window.index[j])
                    if m30_idx >= 2:
                        result = detect_patterns_at_index(m30_df, m30_idx)
                        if len(result) == 3:
                            pats, _, _ = result
                            m30_pattern_count += len(pats)
                except:
                    pass

        result = {
            'pair': pair,
            'time': h4_time,
            'is_long': 1 if is_long else 0,
            'rsi_h4': prev_rsi,
            'rsi_slope_3': rsi_slope_3,
            'rsi_slope_5': rsi_slope_5,
            'consec_bars': consec,
            'atr_value': current_atr * pip_mult,
            'atr_percentile': atr_percentile,
            'dxy_vs_sma': dxy_vs_sma,
            'pattern_count': len(set(pattern_types)),
            'has_hammer': 1 if 'hammer' in pattern_types else 0,
            'has_engulfing': 1 if 'bullish_engulfing' in pattern_types else 0,
            'has_pin_bar': 1 if 'pin_bar_bull' in pattern_types else 0,
            'has_doji': 1 if 'doji_reversal' in pattern_types else 0,
            'has_morning_star': 1 if 'morning_star' in pattern_types else 0,
            'has_outside_bar': 1 if 'outside_bar' in pattern_types else 0,
            'wick_ratio': max_wick_ratio,
            'body_ratio': max_body_ratio,
            'h1_volume_ratio': h1_vol_ratio,
            'm30_pattern_count': m30_pattern_count,
            # THE TARGET
            'reversal_hit': 1 if reversal_hit else 0,
            'stop_hit': 1 if stop_hit else 0,
            'max_favorable': max_favorable,
            'max_adverse': max_adverse,
        }

        results.append(result)

    return pd.DataFrame(results)


def main():
    print("=" * 80)
    print("PHASE 1: Reversal Prediction Analysis")
    print("=" * 80)
    print()
    print("CORE QUESTION: After RSI extreme + candlestick pattern,")
    print("does price move +10 pips before -10 pips?")
    print()

    # Load data
    all_h4, all_h1, all_m30, all_rsi, all_atr = {}, {}, {}, {}, {}

    for pair in PAIRS:
        h4 = load_data(pair, 'H4')
        h1 = load_data(pair, 'H1')
        m30 = load_data(pair, 'M30')
        if h4 is None or h1 is None or m30 is None:
            print(f"  WARNING: Missing data for {pair}")
            continue
        all_h4[pair] = h4
        all_h1[pair] = h1
        all_m30[pair] = m30
        all_rsi[pair] = compute_rsi(h4['close'], 14)
        all_atr[pair] = compute_atr(h4, 14)
        print(f"  {pair}: H4={len(h4)}, H1={len(h1)}, M30={len(m30)}")

    # DXY
    dxy_daily = fetch_dxy_data('2010-01-01', '2026-04-04')
    if dxy_daily is None:
        print("ERROR: Could not fetch DXY")
        return

    all_dxy = {p: dxy_daily.reindex(all_h4[p].index, method='ffill') for p in all_h4}
    all_dxy_sma = {p: all_dxy[p].rolling(window=10).mean() for p in all_h4}

    # Analyze reversal for each pair
    print(f"\n{'='*80}")
    print("ANALYZING REVERSAL SUCCESS...")
    print(f"{'='*80}")

    all_results = []
    for pair in all_h4:
        print(f"\n  Processing {pair}...")
        df = analyze_reversal(
            all_h4[pair], all_h1[pair], all_m30[pair],
            all_rsi[pair], all_dxy[pair], all_dxy_sma[pair],
            all_atr[pair], pair
        )
        if df is not None and len(df) > 0:
            all_results.append(df)
            wr = df['reversal_hit'].mean() * 100
            print(f"    {len(df)} signals | Reversal success: {wr:.1f}%")

    if not all_results:
        print("ERROR: No results")
        return

    result_df = pd.concat(all_results, ignore_index=True)
    print(f"\n  Total: {len(result_df)} signals")

    # Save
    out_path = Path("results/phase1_reversal_features.csv")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    result_df.to_csv(out_path, index=False)
    print(f"  Saved to: {out_path}")

    # ========================================================================
    # STATISTICAL ANALYSIS
    # ========================================================================

    print(f"\n{'='*80}")
    print("REVERSAL SUCCESS ANALYSIS")
    print(f"{'='*80}")

    overall_wr = result_df['reversal_hit'].mean() * 100
    print(f"\n  Overall reversal success rate: {overall_wr:.1f}%")
    print(f"  (Need >50% to be profitable after spread)")

    # By pattern type
    print(f"\n--- By Pattern Type ---")
    pattern_cols = ['has_hammer', 'has_engulfing', 'has_pin_bar', 'has_doji', 'has_morning_star', 'has_outside_bar']
    pattern_names = ['Hammer', 'Bullish Engulfing', 'Pin Bar', 'Doji Reversal', 'Morning Star', 'Outside Bar']

    for col, name in zip(pattern_cols, pattern_names):
        subset = result_df[result_df[col] == 1]
        if len(subset) > 50:
            wr = subset['reversal_hit'].mean() * 100
            n = len(subset)
            # Statistical significance
            p_value = stats.binomtest(int(n * wr / 100), n, 0.5, alternative='greater').pvalue
            sig = '***' if p_value < 0.05 else ''
            print(f"  {name:20s}: N={n:5d} | WR={wr:5.1f}% | p={p_value:.4f} {sig}")

    # By RSI depth
    print(f"\n--- By RSI Depth ---")
    for rsi_range in [(0, 20), (20, 25), (25, 30), (70, 75), (75, 80), (80, 100)]:
        mask = (result_df['rsi_h4'] >= rsi_range[0]) & (result_df['rsi_h4'] < rsi_range[1])
        subset = result_df[mask]
        if len(subset) > 50:
            wr = subset['reversal_hit'].mean() * 100
            n = len(subset)
            p_value = stats.binomtest(int(n * wr / 100), n, 0.5, alternative='greater').pvalue
            sig = '***' if p_value < 0.05 else ''
            print(f"  RSI {rsi_range[0]:2d}-{rsi_range[1]:2d}: N={n:5d} | WR={wr:5.1f}% | p={p_value:.4f} {sig}")

    # By consecutive bars
    print(f"\n--- By Consecutive Bars ---")
    for consec in [(1, 2), (3, 4), (5, 6), (7, 8), (9, 12), (13, 20)]:
        mask = (result_df['consec_bars'] >= consec[0]) & (result_df['consec_bars'] < consec[1])
        subset = result_df[mask]
        if len(subset) > 50:
            wr = subset['reversal_hit'].mean() * 100
            n = len(subset)
            p_value = stats.binomtest(int(n * wr / 100), n, 0.5, alternative='greater').pvalue
            sig = '***' if p_value < 0.05 else ''
            print(f"  {consec[0]:2d}-{consec[1]:2d} bars: N={n:5d} | WR={wr:5.1f}% | p={p_value:.4f} {sig}")

    # By ATR regime
    print(f"\n--- By ATR Percentile ---")
    for atr_range in [(0, 25), (25, 50), (50, 75), (75, 100)]:
        mask = (result_df['atr_percentile'] >= atr_range[0]) & (result_df['atr_percentile'] < atr_range[1])
        subset = result_df[mask]
        if len(subset) > 50:
            wr = subset['reversal_hit'].mean() * 100
            n = len(subset)
            p_value = stats.binomtest(int(n * wr / 100), n, 0.5, alternative='greater').pvalue
            sig = '***' if p_value < 0.05 else ''
            print(f"  {atr_range[0]:2d}-{atr_range[1]:2d}%: N={n:5d} | WR={wr:5.1f}% | p={p_value:.4f} {sig}")

    # By pattern count
    print(f"\n--- By Pattern Count ---")
    for pc in [1, 2, 3, 4, 5]:
        mask = result_df['pattern_count'] == pc
        subset = result_df[mask]
        if len(subset) > 50:
            wr = subset['reversal_hit'].mean() * 100
            n = len(subset)
            p_value = stats.binomtest(int(n * wr / 100), n, 0.5, alternative='greater').pvalue
            sig = '***' if p_value < 0.05 else ''
            print(f"  {pc} pattern(s): N={n:5d} | WR={wr:5.1f}% | p={p_value:.4f} {sig}")

    # By wick ratio
    print(f"\n--- By Wick Ratio ---")
    for wr_range in [(0, 1), (1, 2), (2, 3), (3, 5), (5, 100)]:
        mask = (result_df['wick_ratio'] >= wr_range[0]) & (result_df['wick_ratio'] < wr_range[1])
        subset = result_df[mask]
        if len(subset) > 50:
            wr = subset['reversal_hit'].mean() * 100
            n = len(subset)
            p_value = stats.binomtest(int(n * wr / 100), n, 0.5, alternative='greater').pvalue
            sig = '***' if p_value < 0.05 else ''
            print(f"  Wick {wr_range[0]:.0f}-{wr_range[1]:.0f}: N={n:5d} | WR={wr:5.1f}% | p={p_value:.4f} {sig}")

    # By volume ratio
    print(f"\n--- By Volume Ratio ---")
    for vr_range in [(0, 0.5), (0.5, 1), (1, 1.5), (1.5, 2), (2, 100)]:
        mask = (result_df['h1_volume_ratio'] >= vr_range[0]) & (result_df['h1_volume_ratio'] < vr_range[1])
        subset = result_df[mask]
        if len(subset) > 50:
            wr = subset['reversal_hit'].mean() * 100
            n = len(subset)
            p_value = stats.binomtest(int(n * wr / 100), n, 0.5, alternative='greater').pvalue
            sig = '***' if p_value < 0.05 else ''
            print(f"  Vol {vr_range[0]:.1f}-{vr_range[1]:.1f}: N={n:5d} | WR={wr:5.1f}% | p={p_value:.4f} {sig}")

    # By pair
    print(f"\n--- By Pair ---")
    for pair in PAIRS:
        subset = result_df[result_df['pair'] == pair]
        if len(subset) > 50:
            wr = subset['reversal_hit'].mean() * 100
            n = len(subset)
            p_value = stats.binomtest(int(n * wr / 100), n, 0.5, alternative='greater').pvalue
            sig = '***' if p_value < 0.05 else ''
            print(f"  {pair:10s}: N={n:5d} | WR={wr:5.1f}% | p={p_value:.4f} {sig}")

    # By direction
    print(f"\n--- By Direction ---")
    for direction, label in [(1, 'LONG'), (0, 'SHORT')]:
        subset = result_df[result_df['is_long'] == direction]
        if len(subset) > 50:
            wr = subset['reversal_hit'].mean() * 100
            n = len(subset)
            p_value = stats.binomtest(int(n * wr / 100), n, 0.5, alternative='greater').pvalue
            sig = '***' if p_value < 0.05 else ''
            print(f"  {label:10s}: N={n:5d} | WR={wr:5.1f}% | p={p_value:.4f} {sig}")

    # Save statistics
    stats_path = Path("results/phase1_reversal_stats.json")
    stats_data = {
        'overall_wr': overall_wr,
        'total_signals': len(result_df),
    }
    with open(stats_path, 'w') as f:
        json.dump(stats_data, f, indent=2)

    print(f"\n  Statistics saved to: {stats_path}")
    print(f"\nPhase 1 complete. Ready for Phase 2 ML.")


if __name__ == '__main__':
    main()
