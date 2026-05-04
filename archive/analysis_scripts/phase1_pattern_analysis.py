#!/usr/bin/env python3
"""
PHASE 1: Statistical Pattern Analysis

Comprehensive analysis of candlestick patterns across 4 pairs (USDJPY, EURJPY, AUDUSD, USDCAD)
on H1 and M30 timeframes.

Analyzes:
1. Pattern frequency at RSI extremes
2. Pattern profitability (win rate, avg P/L, MFE, MAE)
3. Pattern context (RSI depth, consecutive bars, ATR regime, DXY alignment)
4. Statistical significance of each pattern

Output: Detailed report + feature dataset for Phase 2 ML
"""

import pandas as pd
import numpy as np
from pathlib import Path
import json
from datetime import datetime
from scipy import stats
import warnings
warnings.filterwarnings('ignore')

# Configuration
PAIRS = ['USDJPY', 'EURJPY', 'AUDUSD', 'USDCAD']
TIMEFRAMES = ['H1', 'M30']
PIP_MULTIPLIERS = {'USDJPY': 100, 'EURJPY': 100, 'AUDUSD': 10000, 'USDCAD': 10000}
SPREADS = {'USDJPY': 1.3, 'EURJPY': 1.5, 'AUDUSD': 1.2, 'USDCAD': 1.5}

# Strategy parameters
RSI_PERIOD = 14
RSI_OVERSOLD = 30
RSI_OVERBOUGHT = 70
TP_PIPS = 30
SL_PIPS = 10
MAX_BARS = 20


def load_data(pair, timeframe):
    """Load OHLCV data for a pair and timeframe"""
    tf_map = {'H1': '60', 'M30': '30', 'H4': '240', 'D1': '1440'}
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


def compute_sma(series, period):
    return series.rolling(window=period).mean()


def fetch_dxy_data(start_date, end_date):
    """Fetch DXY data from Yahoo Finance"""
    import urllib.request
    import ssl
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
    except Exception as e:
        print(f"  Warning: Could not fetch DXY: {e}")
        return None


# ============================================================================
# CANDLESTICK PATTERN DETECTION ENGINE
# ============================================================================

def detect_patterns(df):
    """
    Detect all candlestick patterns in a DataFrame.
    Returns a DataFrame with boolean columns for each pattern.
    """
    n = len(df)
    patterns = pd.DataFrame(index=df.index)

    o = df['open'].values
    h = df['high'].values
    l = df['low'].values
    c = df['close'].values

    body = c - o
    range_hl = h - l
    lower_wick = np.minimum(o, c) - l
    upper_wick = h - np.maximum(o, c)
    body_abs = np.abs(body)

    # Previous bar
    prev_body = np.roll(body, 1)
    prev_body[0] = 0
    prev_o = np.roll(o, 1)
    prev_o[0] = 0
    prev_c = np.roll(c, 1)
    prev_c[0] = 0

    # Two bars ago
    prev2_body = np.roll(body, 2)
    prev2_body[:2] = 0
    prev2_o = np.roll(o, 2)
    prev2_o[:2] = 0
    prev2_c = np.roll(c, 2)
    prev2_c[:2] = 0

    # Avoid division by zero
    safe_body = np.where(body_abs < 1e-10, 1e-10, body_abs)
    safe_range = np.where(range_hl < 1e-10, 1e-10, range_hl)

    # 1. Hammer (bullish): lower wick > 1.5x body, bullish close, small upper wick
    patterns['hammer'] = (body > 0) & (lower_wick > 1.5 * safe_body) & (upper_wick < 0.5 * safe_body)

    # 2. Inverted Hammer (bullish): upper wick > 1.5x body, bullish close
    patterns['inverted_hammer'] = (body > 0) & (upper_wick > 1.5 * safe_body) & (lower_wick < 0.5 * safe_body)

    # 3. Bullish Engulfing: previous bearish, current bullish and engulfs
    patterns['bullish_engulfing'] = (prev_body < 0) & (body > 0) & (c > prev_o) & (o < prev_c)

    # 4. Bearish Engulfing: previous bullish, current bearish and engulfs
    patterns['bearish_engulfing'] = (prev_body > 0) & (body < 0) & (c < prev_o) & (o > prev_c)

    # 5. Pin Bar Bullish: lower wick > 66% of range
    patterns['pin_bar_bull'] = (lower_wick > 0.66 * safe_range) & (upper_wick < 0.15 * safe_range)

    # 6. Pin Bar Bearish: upper wick > 66% of range
    patterns['pin_bar_bear'] = (upper_wick > 0.66 * safe_range) & (lower_wick < 0.15 * safe_range)

    # 7. Doji: body < 10% of range
    patterns['doji'] = body_abs < 0.1 * safe_range

    # 8. Doji Reversal: doji after 2+ bearish bars
    patterns['doji_reversal'] = patterns['doji'].values & (prev_body < 0) & (prev2_body < 0)

    # 9. Morning Star: 3-bar bullish reversal
    patterns['morning_star'] = (prev2_body < 0) & (body_abs < 0.3 * np.abs(prev2_body)) & \
                               (body > 0) & (c > (prev2_o + prev2_c) / 2)

    # 10. Evening Star: 3-bar bearish reversal
    patterns['evening_star'] = (prev2_body > 0) & (body_abs < 0.3 * np.abs(prev2_body)) & \
                               (body < 0) & (c < (prev2_o + prev2_c) / 2)

    # 11. Three White Soldiers: 3 consecutive bullish bars with higher closes
    patterns['three_white'] = (body > 0) & (np.roll(body, 1) > 0) & (np.roll(body, 2) > 0) & \
                              (c > np.roll(c, 1)) & (np.roll(c, 1) > np.roll(c, 2))
    patterns['three_white'].iloc[:2] = False

    # 12. Three Black Crows: 3 consecutive bearish bars with lower closes
    patterns['three_black'] = (body < 0) & (np.roll(body, 1) < 0) & (np.roll(body, 2) < 0) & \
                              (c < np.roll(c, 1)) & (np.roll(c, 1) < np.roll(c, 2))
    patterns['three_black'].iloc[:2] = False

    # 13. Harami (bullish): small body inside previous large bearish body
    patterns['harami_bull'] = (prev_body < 0) & (body_abs < 0.5 * np.abs(prev_body)) & \
                              (o > prev_c) & (c < prev_o)

    # 14. Outside Bar: current range engulfs previous range
    prev_range = np.roll(range_hl, 1)
    prev_range[0] = 0
    patterns['outside_bar'] = (h >= np.roll(h, 1)) & (l <= np.roll(l, 1)) & (range_hl > prev_range)
    patterns['outside_bar'].iloc[0] = False

    # Pattern strength scores
    patterns['wick_ratio'] = lower_wick / safe_body  # Higher = stronger bullish rejection
    patterns['body_atr_ratio'] = body_abs / safe_range  # How significant is the body?
    patterns['range_atr_ratio'] = range_hl / safe_range  # Normalized range

    return patterns


# ============================================================================
# FEATURE ENGINEERING
# ============================================================================

def build_features(h4_df, h1_df, m30_df, rsi_h4, dxy_aligned, dxy_sma10, atr_h4, pair):
    """
    Build comprehensive feature dataset for ML.
    Returns a DataFrame with features and labels.
    """
    pip_mult = PIP_MULTIPLIERS[pair]
    spread = SPREADS[pair]

    # Detect patterns on H1 and M30
    h1_patterns = detect_patterns(h1_df)
    m30_patterns = detect_patterns(m30_df)

    # Compute additional indicators
    h1_rsi = compute_rsi(h1_df['close'], RSI_PERIOD)
    h1_atr = compute_atr(h1_df, 14)
    h1_sma20 = compute_sma(h1_df['close'], 20)
    h1_sma50 = compute_sma(h1_df['close'], 50)

    m30_rsi = compute_rsi(m30_df['close'], RSI_PERIOD)
    m30_atr = compute_atr(m30_df, 14)

    h4_sma50 = compute_sma(h4_df['close'], 50)
    h4_sma200 = compute_sma(h4_df['close'], 200)

    # Volume features
    h1_vol_ma = h1_df['volume'].rolling(window=20).mean()
    m30_vol_ma = m30_df['volume'].rolling(window=20).mean()

    # Find all signals
    signals = []

    for sig_idx in range(200, len(h4_df)):
        prev_rsi = rsi_h4.iloc[sig_idx - 1]

        # Signal condition
        is_long = False
        is_short = False

        if prev_rsi < RSI_OVERSOLD:
            dxy_val = dxy_aligned.iloc[sig_idx - 1]
            dxy_ma = dxy_sma10.iloc[sig_idx - 1]
            if not pd.isna(dxy_val) and not pd.isna(dxy_ma) and dxy_val >= dxy_ma:
                is_long = True

        elif prev_rsi > RSI_OVERBOUGHT:
            dxy_val = dxy_aligned.iloc[sig_idx - 1]
            dxy_ma = dxy_sma10.iloc[sig_idx - 1]
            if not pd.isna(dxy_val) and not pd.isna(dxy_ma) and dxy_val <= dxy_ma:
                is_short = True

        if not is_long and not is_short:
            continue

        h4_time = h4_df.index[sig_idx + 1] if sig_idx + 1 < len(h4_df) else None
        if h4_time is None:
            continue

        # Find H1 bars in the next 6 hours
        h1_window = h1_df[(h1_df.index >= h4_time) & (h1_df.index < h4_time + pd.Timedelta(hours=6))]
        if len(h1_window) < 2:
            continue

        # Find M30 bars in the next 6 hours
        m30_window = m30_df[(m30_df.index >= h4_time) & (m30_df.index < h4_time + pd.Timedelta(hours=6))]

        # Check for patterns in first 3 H1 bars
        for j in range(min(3, len(h1_window))):
            h1_idx = h1_df.index.get_loc(h1_window.index[j])

            # Get pattern info
            pattern_types = []
            pattern_strength = 0

            for pname in ['hammer', 'inverted_hammer', 'bullish_engulfing', 'bearish_engulfing',
                          'pin_bar_bull', 'pin_bar_bear', 'doji', 'doji_reversal',
                          'morning_star', 'evening_star', 'three_white', 'three_black',
                          'harami_bull', 'outside_bar']:
                if h1_patterns[pname].iloc[h1_idx]:
                    pattern_types.append(pname)

            if not pattern_types:
                continue  # No pattern found at this bar

            # Build features
            current_atr = atr_h4.iloc[sig_idx]
            if pd.isna(current_atr) or current_atr == 0:
                continue

            # RSI features
            rsi_slope_3 = rsi_h4.iloc[sig_idx - 1] - rsi_h4.iloc[sig_idx - 4] if sig_idx >= 4 else 0
            rsi_slope_5 = rsi_h4.iloc[sig_idx - 1] - rsi_h4.iloc[sig_idx - 6] if sig_idx >= 6 else 0

            # Consecutive down bars
            consec_down = 0
            for k in range(1, 20):
                if sig_idx - k >= 0 and h4_df.iloc[sig_idx - k]['close'] < h4_df.iloc[sig_idx - k]['open']:
                    consec_down += 1
                else:
                    break

            # Distance from SMAs
            dist_sma50 = (h4_df.iloc[sig_idx]['close'] - h4_sma50.iloc[sig_idx]) / h4_sma50.iloc[sig_idx] * 100 if not pd.isna(h4_sma50.iloc[sig_idx]) else 0
            dist_sma200 = (h4_df.iloc[sig_idx]['close'] - h4_sma200.iloc[sig_idx]) / h4_sma200.iloc[sig_idx] * 100 if not pd.isna(h4_sma200.iloc[sig_idx]) else 0

            # ATR regime (percentile)
            atr_percentile = (atr_h4.iloc[:sig_idx] < current_atr).sum() / max(sig_idx, 1) * 100

            # DXY features
            dxy_val = dxy_aligned.iloc[sig_idx - 1]
            dxy_ma10 = dxy_sma10.iloc[sig_idx - 1]
            dxy_ma50 = dxy_aligned.iloc[max(0, sig_idx-50):sig_idx].mean() if sig_idx >= 50 else dxy_val
            dxy_slope = dxy_aligned.iloc[sig_idx - 1] - dxy_aligned.iloc[sig_idx - 11] if sig_idx >= 11 else 0

            # H1 pattern features
            h1_bar = h1_df.iloc[h1_idx]
            h1_body = h1_bar['close'] - h1_bar['open']
            h1_range = h1_bar['high'] - h1_bar['low']
            h1_lower_wick = min(h1_bar['open'], h1_bar['close']) - h1_bar['low']
            h1_upper_wick = h1_bar['high'] - max(h1_bar['open'], h1_bar['close'])
            h1_wick_ratio = h1_lower_wick / max(abs(h1_body), 0.0001)
            h1_body_atr = abs(h1_body) / max(h1_atr.iloc[h1_idx], 0.0001) if not pd.isna(h1_atr.iloc[h1_idx]) else 0

            # H1 RSI
            h1_rsi_val = h1_rsi.iloc[h1_idx] if h1_idx < len(h1_rsi) else 50

            # H1 distance from SMAs
            h1_dist_sma20 = (h1_bar['close'] - h1_sma20.iloc[h1_idx]) / h1_sma20.iloc[h1_idx] * 100 if h1_idx < len(h1_sma20) and not pd.isna(h1_sma20.iloc[h1_idx]) else 0
            h1_dist_sma50 = (h1_bar['close'] - h1_sma50.iloc[h1_idx]) / h1_sma50.iloc[h1_idx] * 100 if h1_idx < len(h1_sma50) and not pd.isna(h1_sma50.iloc[h1_idx]) else 0

            # Volume ratio
            h1_vol_ratio = h1_df.iloc[h1_idx]['volume'] / h1_vol_ma.iloc[h1_idx] if h1_idx < len(h1_vol_ma) and h1_vol_ma.iloc[h1_idx] > 0 else 1

            # M30 features (if available)
            m30_rsi_val = 50
            m30_pattern_count = 0
            if len(m30_window) > 0:
                m30_idx = m30_df.index.get_loc(m30_window.index[0])
                if m30_idx < len(m30_rsi):
                    m30_rsi_val = m30_rsi.iloc[m30_idx]
                # Count M30 patterns
                for pname in ['hammer', 'bullish_engulfing', 'pin_bar_bull', 'doji_reversal', 'morning_star']:
                    if m30_idx < len(m30_patterns) and m30_patterns[pname].iloc[m30_idx]:
                        m30_pattern_count += 1

            # Simulate trade to get label
            market_price = h1_window.iloc[0]['open']
            is_bullish_signal = is_long

            # Simple trade simulation for labeling
            if is_bullish_signal:
                entry = market_price + spread / pip_mult
                init_sl = entry - 10 / pip_mult
                tp_price = entry + 30 / pip_mult
            else:
                entry = market_price - spread / pip_mult
                init_sl = entry + 10 / pip_mult
                tp_price = entry - 30 / pip_mult

            # Find trade outcome
            h1_after = h1_df[h1_df.index >= h4_time]
            hit = False
            pnl = 0
            peak_fav = 0
            max_adv = 0

            for k in range(1, min(MAX_BARS * 6 + 1, len(h1_after))):
                bar = h1_after.iloc[k]
                if is_bullish_signal:
                    fav = (bar['high'] - entry) * pip_mult
                    adv = (entry - bar['low']) * pip_mult
                    if bar['low'] <= init_sl:
                        pnl = (init_sl - entry) * pip_mult
                        hit = True
                        break
                    if bar['close'] >= tp_price:
                        pnl = 30
                        hit = True
                        break
                else:
                    fav = (entry - bar['low']) * pip_mult
                    adv = (bar['high'] - entry) * pip_mult
                    if bar['high'] >= init_sl:
                        pnl = (entry - init_sl) * pip_mult
                        hit = True
                        break
                    if bar['close'] <= tp_price:
                        pnl = 30
                        hit = True
                        break

                if fav > peak_fav:
                    peak_fav = fav
                if adv > max_adv:
                    max_adv = adv

            if not hit:
                last_idx = min(sig_idx + 1 + MAX_BARS, len(h4_df) - 1)
                last = h4_df.iloc[last_idx]
                pnl = (last['close'] - entry) * pip_mult if is_bullish_signal else (entry - last['close']) * pip_mult

            # Features
            features = {
                'pair': pair,
                'time': h4_time,
                'is_long': 1 if is_long else 0,
                'rsi_h4': prev_rsi,
                'rsi_slope_3': rsi_slope_3,
                'rsi_slope_5': rsi_slope_5,
                'consec_down_bars': consec_down,
                'dist_sma50_pct': dist_sma50,
                'dist_sma200_pct': dist_sma200,
                'atr_value': current_atr * pip_mult,
                'atr_percentile': atr_percentile,
                'dxy_value': dxy_val,
                'dxy_vs_sma10': (dxy_val - dxy_ma10) / dxy_ma10 * 100 if dxy_ma10 > 0 else 0,
                'dxy_vs_sma50': (dxy_val - dxy_ma50) / dxy_ma50 * 100 if dxy_ma50 > 0 else 0,
                'dxy_slope': dxy_slope,
                'pattern_type': '|'.join(pattern_types),
                'pattern_count': len(pattern_types),
                'h1_wick_ratio': h1_wick_ratio,
                'h1_body_atr': h1_body_atr,
                'h1_rsi': h1_rsi_val,
                'h1_dist_sma20': h1_dist_sma20,
                'h1_dist_sma50': h1_dist_sma50,
                'h1_volume_ratio': h1_vol_ratio,
                'm30_rsi': m30_rsi_val,
                'm30_pattern_count': m30_pattern_count,
                'pnl_pips': pnl,
                'is_profitable': 1 if pnl > 0 else 0,
                'mfe_pips': peak_fav,
                'mae_pips': max_adv,
            }

            signals.append(features)

    return pd.DataFrame(signals)


def main():
    print("=" * 80)
    print("PHASE 1: Statistical Pattern Analysis")
    print("=" * 80)
    print(f"\nPairs: {PAIRS}")
    print(f"Timeframes: H4 (signal), H1 (entry), M30 (confirmation)")
    print()

    # Load all data
    all_h4 = {}
    all_h1 = {}
    all_m30 = {}
    all_rsi = {}
    all_atr = {}

    start_date = '2010-01-01'
    end_date = '2026-04-04'

    for pair in PAIRS:
        h4 = load_data(pair, 'H4')
        h1 = load_data(pair, 'H1')
        m30 = load_data(pair, 'M30')

        if h4 is None or h1 is None or m30 is None:
            print(f"WARNING: Missing data for {pair}")
            continue

        all_h4[pair] = h4
        all_h1[pair] = h1
        all_m30[pair] = m30
        all_rsi[pair] = compute_rsi(h4['close'], RSI_PERIOD)
        all_atr[pair] = compute_atr(h4, 14)

        print(f"  {pair}: H4={len(h4)}, H1={len(h1)}, M30={len(m30)}")

    # Fetch DXY
    print(f"\nFetching DXY data...")
    dxy_daily = fetch_dxy_data(start_date, end_date)
    if dxy_daily is None:
        print("ERROR: Could not fetch DXY")
        return

    all_dxy = {}
    all_dxy_sma = {}
    for pair in all_h4:
        all_dxy[pair] = dxy_daily.reindex(all_h4[pair].index, method='ffill')
        all_dxy_sma[pair] = all_dxy[pair].rolling(window=10).mean()

    # Build feature dataset
    print(f"\n{'='*80}")
    print("Building feature dataset...")
    print(f"{'='*80}")

    all_features = []
    for pair in all_h4:
        print(f"\n  Processing {pair}...")
        features = build_features(
            all_h4[pair], all_h1[pair], all_m30[pair],
            all_rsi[pair], all_dxy[pair], all_dxy_sma[pair],
            all_atr[pair], pair
        )
        if features is not None and len(features) > 0:
            all_features.append(features)
            print(f"    Generated {len(features)} signal instances")

    if not all_features:
        print("ERROR: No features generated")
        return

    feature_df = pd.concat(all_features, ignore_index=True)
    print(f"\n  Total signals: {len(feature_df)}")

    # Save feature dataset
    out_path = Path("results/phase1_features.csv")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    feature_df.to_csv(out_path, index=False)
    print(f"  Saved to: {out_path}")

    # ========================================================================
    # STATISTICAL ANALYSIS
    # ========================================================================

    print(f"\n{'='*80}")
    print("STATISTICAL ANALYSIS")
    print(f"{'='*80}")

    # 1. Overall statistics
    print(f"\n--- Overall Statistics ---")
    print(f"  Total signals: {len(feature_df)}")
    print(f"  Overall win rate: {feature_df['is_profitable'].mean()*100:.1f}%")
    print(f"  Average P/L: {feature_df['pnl_pips'].mean():+.2f} pips")
    print(f"  Median P/L: {feature_df['pnl_pips'].median():+.2f} pips")

    # 2. Pattern frequency and profitability
    print(f"\n--- Pattern Frequency & Profitability ---")

    # Expand pattern types
    pattern_rows = []
    for _, row in feature_df.iterrows():
        patterns = row['pattern_type'].split('|')
        for p in patterns:
            pattern_rows.append({
                'pattern': p,
                'pair': row['pair'],
                'pnl_pips': row['pnl_pips'],
                'is_profitable': row['is_profitable'],
                'mfe_pips': row['mfe_pips'],
                'mae_pips': row['mae_pips'],
                'rsi_h4': row['rsi_h4'],
            })

    pattern_df = pd.DataFrame(pattern_rows)

    pattern_stats = pattern_df.groupby('pattern').agg({
        'is_profitable': ['count', 'mean'],
        'pnl_pips': ['mean', 'median', 'std'],
        'mfe_pips': 'mean',
        'mae_pips': 'mean',
        'rsi_h4': 'mean',
    }).round(2)

    pattern_stats.columns = ['count', 'win_rate', 'avg_pnl', 'median_pnl', 'std_pnl', 'avg_mfe', 'avg_mae', 'avg_rsi']
    pattern_stats['win_rate'] = pattern_stats['win_rate'] * 100

    # Statistical significance test
    pattern_stats['p_value'] = pattern_stats.apply(
        lambda row: stats.binomtest(int(row['count'] * row['win_rate'] / 100),
                                     int(row['count']), 0.5, alternative='greater').pvalue
        if row['count'] > 10 else 1.0, axis=1
    )
    pattern_stats['significant'] = pattern_stats['p_value'] < 0.05

    print(f"\n  {'Pattern':25s} | {'Count':6s} | {'WR':6s} | {'Avg P/L':8s} | {'Med P/L':8s} | {'MFE':7s} | {'MAE':7s} | {'Sig?':5s}")
    print(f"  {'-'*90}")

    for pname in sorted(pattern_stats.index):
        s = pattern_stats.loc[pname]
        sig = '***' if s['significant'] else ''
        print(f"  {pname:25s} | {int(s['count']):6d} | {s['win_rate']:5.1f}% | {s['avg_pnl']:+7.2f} | {s['median_pnl']:+7.2f} | {s['avg_mfe']:6.1f} | {s['avg_mae']:6.1f} | {str(s['significant']):5s}")

    # 3. Context Analysis
    print(f"\n--- Context Analysis ---")

    # RSI depth
    print(f"\n  By RSI Depth:")
    for rsi_range in [(0, 20), (20, 25), (25, 30), (70, 75), (75, 80), (80, 100)]:
        mask = (feature_df['rsi_h4'] >= rsi_range[0]) & (feature_df['rsi_h4'] < rsi_range[1])
        subset = feature_df[mask]
        if len(subset) > 10:
            print(f"    RSI {rsi_range[0]:2d}-{rsi_range[1]:2d}: N={len(subset):4d} | WR={subset['is_profitable'].mean()*100:.1f}% | Avg P/L={subset['pnl_pips'].mean():+.2f}")

    # Consecutive down bars
    print(f"\n  By Consecutive Down Bars:")
    for consec in [(1, 2), (3, 4), (5, 6), (7, 10), (11, 20)]:
        mask = (feature_df['consec_down_bars'] >= consec[0]) & (feature_df['consec_down_bars'] < consec[1])
        subset = feature_df[mask]
        if len(subset) > 10:
            print(f"    {consec[0]:2d}-{consec[1]:2d} bars: N={len(subset):4d} | WR={subset['is_profitable'].mean()*100:.1f}% | Avg P/L={subset['pnl_pips'].mean():+.2f}")

    # ATR regime
    print(f"\n  By ATR Percentile:")
    for atr_range in [(0, 25), (25, 50), (50, 75), (75, 100)]:
        mask = (feature_df['atr_percentile'] >= atr_range[0]) & (feature_df['atr_percentile'] < atr_range[1])
        subset = feature_df[mask]
        if len(subset) > 10:
            print(f"    {atr_range[0]:2d}-{atr_range[1]:2d}%: N={len(subset):4d} | WR={subset['is_profitable'].mean()*100:.1f}% | Avg P/L={subset['pnl_pips'].mean():+.2f}")

    # DXY alignment
    print(f"\n  By DXY Alignment:")
    for dxy_range in [(-5, -1), (-1, 0), (0, 1), (1, 5)]:
        mask = (feature_df['dxy_vs_sma10'] >= dxy_range[0]) & (feature_df['dxy_vs_sma10'] < dxy_range[1])
        subset = feature_df[mask]
        if len(subset) > 10:
            print(f"    DXY {dxy_range[0]:+.0f} to {dxy_range[1]:+.0f}%: N={len(subset):4d} | WR={subset['is_profitable'].mean()*100:.1f}% | Avg P/L={subset['pnl_pips'].mean():+.2f}")

    # Pattern count
    print(f"\n  By Pattern Count:")
    for pc in [1, 2, 3, 4, 5]:
        mask = feature_df['pattern_count'] == pc
        subset = feature_df[mask]
        if len(subset) > 10:
            print(f"    {pc} pattern(s): N={len(subset):4d} | WR={subset['is_profitable'].mean()*100:.1f}% | Avg P/L={subset['pnl_pips'].mean():+.2f}")

    # Wick ratio
    print(f"\n  By Wick Ratio (H1):")
    for wr in [(0, 1), (1, 2), (2, 3), (3, 5), (5, 100)]:
        mask = (feature_df['h1_wick_ratio'] >= wr[0]) & (feature_df['h1_wick_ratio'] < wr[1])
        subset = feature_df[mask]
        if len(subset) > 10:
            print(f"    Wick ratio {wr[0]:.0f}-{wr[1]:.0f}: N={len(subset):4d} | WR={subset['is_profitable'].mean()*100:.1f}% | Avg P/L={subset['pnl_pips'].mean():+.2f}")

    # Volume ratio
    print(f"\n  By Volume Ratio (H1):")
    for vr in [(0, 0.5), (0.5, 1), (1, 1.5), (1.5, 2), (2, 100)]:
        mask = (feature_df['h1_volume_ratio'] >= vr[0]) & (feature_df['h1_volume_ratio'] < vr[1])
        subset = feature_df[mask]
        if len(subset) > 10:
            print(f"    Vol ratio {vr[0]:.1f}-{vr[1]:.1f}: N={len(subset):4d} | WR={subset['is_profitable'].mean()*100:.1f}% | Avg P/L={subset['pnl_pips'].mean():+.2f}")

    # Save statistical analysis
    stats_path = Path("results/phase1_statistics.json")
    stats_data = {
        'overall': {
            'total_signals': len(feature_df),
            'win_rate': feature_df['is_profitable'].mean() * 100,
            'avg_pnl': feature_df['pnl_pips'].mean(),
            'median_pnl': feature_df['pnl_pips'].median(),
        },
        'pattern_stats': pattern_stats.to_dict('index'),
    }

    with open(stats_path, 'w') as f:
        json.dump(stats_data, f, indent=2, default=str)

    print(f"\n  Statistics saved to: {stats_path}")
    print(f"\nPhase 1 complete. Feature dataset ready for Phase 2 ML.")


if __name__ == '__main__':
    main()
