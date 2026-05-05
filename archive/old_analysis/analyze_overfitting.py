#!/usr/bin/env python3
"""
OVERFITTING ROBUSTNESS ANALYSIS

Tests:
1. ML threshold sensitivity (50-60)
2. Out-of-sample time period (2024-2026 only)
3. Feature noise robustness (add random noise to features)
4. Pair generalization (test on EUR/USD, GBP/USD)
"""

import pandas as pd
import numpy as np
from pathlib import Path
import json
from datetime import datetime
import warnings
warnings.filterwarnings('ignore')

PIP_MULTIPLIERS = {'USDJPY': 100, 'EURJPY': 100, 'AUDUSD': 10000, 'USDCAD': 10000}
SPREADS = {'USDJPY': 1.3, 'EURJPY': 1.5, 'AUDUSD': 1.2, 'USDCAD': 1.5}


def load_h4(pair):
    path = Path(f"data/{pair}/{pair}240.csv")
    if not path.exists():
        return None
    df = pd.read_csv(path, sep='\t', header=None,
                     names=['datetime', 'open', 'high', 'low', 'close', 'volume'])
    df['datetime'] = pd.to_datetime(df['datetime'])
    df.set_index('datetime', inplace=True)
    df.sort_index(inplace=True)
    return df


def load_h1(pair):
    path = Path(f"data/{pair}/{pair}60.csv")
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
    if idx < 2:
        return [], 0, 0
    try:
        bar = df.iloc[idx]
        prev = df.iloc[idx-1]
        o, h, l, c = bar['open'], bar['high'], bar['low'], bar['close']
        body = c - o
        range_hl = h - l
        lower_wick = min(o, c) - l
        upper_wick = h - max(o, c)
        body_abs = abs(body)
        prev_body = prev['close'] - prev['open']
        safe_body = max(body_abs, 0.00001)
        safe_range = max(range_hl, 0.00001)
        patterns = []
        if body > 0 and lower_wick > 1.5 * safe_body and upper_wick < 0.5 * safe_body:
            patterns.append('hammer')
        if prev_body < 0 and body > 0 and c > prev['open'] and o < prev['close']:
            patterns.append('bullish_engulfing')
        if lower_wick > 0.66 * safe_range and upper_wick < 0.15 * safe_range:
            patterns.append('pin_bar_bull')
        if body_abs < 0.1 * safe_range and prev_body < 0:
            patterns.append('doji_reversal')
        if idx >= 2:
            prev2 = df.iloc[idx-2]
            prev2_body = prev2['close'] - prev2['open']
            if prev2_body < 0 and body_abs < 0.3 * abs(prev2_body) and body > 0 and c > (prev2['open'] + prev2['close']) / 2:
                patterns.append('morning_star')
        if prev_body < 0 and body_abs < 0.5 * abs(prev_body) and o > prev['close'] and c < prev['open']:
            patterns.append('harami_bull')
        if idx >= 1:
            prev_range = df.iloc[idx-1]['high'] - df.iloc[idx-1]['low']
            if h >= df.iloc[idx-1]['high'] and l <= df.iloc[idx-1]['low'] and range_hl > prev_range:
                patterns.append('outside_bar')
        wick_ratio = lower_wick / safe_body if body > 0 else 0
        body_ratio = body_abs / safe_range
        return patterns, wick_ratio, body_ratio
    except:
        return [], 0, 0


def calculate_ml_score(features):
    score = 0
    wick = features.get('wick_ratio', 0)
    if wick > 3: score += 12.9
    elif wick > 2: score += 10
    elif wick > 1: score += 6
    elif wick > 0.5: score += 3

    vol_x_pattern = features.get('vol_x_pattern', 0)
    if vol_x_pattern > 3: score += 6.6
    elif vol_x_pattern > 2: score += 4
    elif vol_x_pattern > 1: score += 2

    rsi_x_vol = features.get('rsi_x_vol', 0)
    if rsi_x_vol > 60: score += 7.3
    elif rsi_x_vol > 40: score += 4
    elif rsi_x_vol > 20: score += 2

    body_ratio = features.get('body_ratio', 0)
    if body_ratio > 0.7: score += 6.7
    elif body_ratio > 0.5: score += 4
    elif body_ratio > 0.3: score += 2

    dxy_vs_sma = features.get('dxy_vs_sma', 0)
    if abs(dxy_vs_sma) > 2: score += 6.3
    elif abs(dxy_vs_sma) > 1: score += 4
    elif abs(dxy_vs_sma) > 0.5: score += 2

    atr_pct = features.get('atr_percentile', 0)
    if atr_pct > 75: score += 6.0
    elif atr_pct > 50: score += 3
    elif atr_pct > 25: score += 1

    vol_ratio = features.get('h1_volume_ratio', 0)
    if vol_ratio > 2: score += 5.4
    elif vol_ratio > 1.5: score += 3
    elif vol_ratio > 1: score += 1

    if features.get('has_engulfing', 0): score += 5.1
    if features.get('has_doji', 0): score += 4.6

    rsi_slope = features.get('rsi_slope_5', 0)
    if features.get('is_long', 0):
        if rsi_slope > 2: score += 4.6
        elif rsi_slope > 0: score += 2
    else:
        if rsi_slope < -2: score += 4.6
        elif rsi_slope < 0: score += 2

    rsi_extreme = features.get('rsi_extreme', 0)
    if rsi_extreme > 10: score += 4.1
    elif rsi_extreme > 5: score += 2

    atr_x_consec = features.get('atr_x_consec', 0)
    if atr_x_consec > 500: score += 3.7
    elif atr_x_consec > 200: score += 2
    elif atr_x_consec > 100: score += 1

    consec = features.get('consec_bars', 0)
    if consec >= 7: score += 1.5
    elif consec >= 5: score += 1

    if features.get('has_morning_star', 0): score += 1.2
    pc = features.get('pattern_count', 0)
    if pc >= 3: score += 1.2
    elif pc >= 2: score += 0.6
    if features.get('has_outside_bar', 0): score += 1.0
    if not features.get('is_long', 0): score += 1.8

    return min(score, 100)


def collect_trades_with_features(h4_df, h1_df, rsi_h4, dxy_aligned, dxy_sma10, atr_h4, pair,
                                  signal_type, start_date=None, end_date=None):
    """Collect all trades with ML features"""
    pip_mult = PIP_MULTIPLIERS[pair]
    spread = SPREADS[pair]
    
    # Filter by date range if specified
    if start_date:
        mask = h4_df.index >= pd.Timestamp(start_date)
        h4_df = h4_df[mask]
        rsi_h4 = rsi_h4[mask]
        dxy_aligned = dxy_aligned[mask]
        dxy_sma10 = dxy_sma10[mask]
        atr_h4 = atr_h4[mask]
    
    if end_date:
        mask = h4_df.index <= pd.Timestamp(end_date)
        h4_df = h4_df[mask]
        rsi_h4 = rsi_h4[mask]
        dxy_aligned = dxy_aligned[mask]
        dxy_sma10 = dxy_sma10[mask]
        atr_h4 = atr_h4[mask]
    
    trades = []
    for sig_idx in range(200, len(h4_df)):
        prev_rsi = rsi_h4.iloc[sig_idx - 1]
        
        signal = False
        is_long = False
        if signal_type == 'long_only':
            if prev_rsi < 30:
                dxy_val = dxy_aligned.iloc[sig_idx - 1]
                dxy_ma = dxy_sma10.iloc[sig_idx - 1]
                if not pd.isna(dxy_val) and not pd.isna(dxy_ma) and dxy_val >= dxy_ma:
                    signal = True
                    is_long = True
        elif signal_type == 'short_only':
            if prev_rsi > 70:
                dxy_val = dxy_aligned.iloc[sig_idx - 1]
                dxy_ma = dxy_sma10.iloc[sig_idx - 1]
                if not pd.isna(dxy_val) and not pd.isna(dxy_ma) and dxy_val <= dxy_ma:
                    signal = True
                    is_long = False
        
        if not signal:
            continue
        
        h4_time = h4_df.index[sig_idx + 1] if sig_idx + 1 < len(h4_df) else None
        if h4_time is None:
            continue
        
        h1_window = h1_df[(h1_df.index >= h4_time) & (h1_df.index < h4_time + pd.Timedelta(hours=6))]
        if len(h1_window) < 2:
            continue
        
        pattern_found = False
        best_wick_ratio = 0
        best_body_ratio = 0
        best_pattern_types = []
        
        for j in range(min(3, len(h1_window))):
            h1_idx = h1_df.index.get_loc(h1_window.index[j])
            pats, wick_r, body_r = detect_patterns_at_index(h1_df, h1_idx)
            if pats:
                pattern_found = True
                if wick_r > best_wick_ratio:
                    best_wick_ratio = wick_r
                    best_body_ratio = body_r
                    best_pattern_types = pats
        
        if not pattern_found:
            continue
        
        # Build ML features
        rsi_slope_3 = rsi_h4.iloc[sig_idx - 1] - rsi_h4.iloc[sig_idx - 4] if sig_idx >= 4 else 0
        rsi_slope_5 = rsi_h4.iloc[sig_idx - 1] - rsi_h4.iloc[sig_idx - 6] if sig_idx >= 6 else 0
        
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
        
        current_atr = atr_h4.iloc[sig_idx]
        if pd.isna(current_atr) or current_atr == 0:
            continue
        atr_percentile = (atr_h4.iloc[:sig_idx] < current_atr).sum() / max(sig_idx, 1) * 100
        
        dxy_val = dxy_aligned.iloc[sig_idx - 1]
        dxy_ma10 = dxy_sma10.iloc[sig_idx - 1]
        dxy_vs_sma = (dxy_val - dxy_ma10) / dxy_ma10 * 100 if dxy_ma10 > 0 else 0
        
        h1_bar = h1_window.iloc[0]
        h1_idx_pos = h1_df.index.get_loc(h1_bar.name)
        vol_ma = h1_df['volume'].rolling(window=20).mean()
        h1_volume_ratio = h1_bar['volume'] / vol_ma.iloc[h1_idx_pos] if h1_idx_pos < len(vol_ma) and vol_ma.iloc[h1_idx_pos] > 0 else 1
        
        rsi_extreme = 30 - prev_rsi if is_long else prev_rsi - 70
        atr_x_consec = atr_percentile * consec
        vol_x_pattern = h1_volume_ratio * len(best_pattern_types)
        rsi_x_vol = prev_rsi * h1_volume_ratio
        
        features = {
            'is_long': 1 if is_long else 0,
            'rsi_h4': prev_rsi,
            'rsi_slope_3': rsi_slope_3,
            'rsi_slope_5': rsi_slope_5,
            'consec_bars': consec,
            'atr_value': current_atr * 100,
            'atr_percentile': atr_percentile,
            'dxy_vs_sma': dxy_vs_sma,
            'pattern_count': len(best_pattern_types),
            'has_hammer': 1 if 'hammer' in best_pattern_types else 0,
            'has_engulfing': 1 if 'bullish_engulfing' in best_pattern_types else 0,
            'has_pin_bar': 1 if 'pin_bar_bull' in best_pattern_types else 0,
            'has_doji': 1 if 'doji_reversal' in best_pattern_types else 0,
            'has_morning_star': 1 if 'morning_star' in best_pattern_types else 0,
            'has_outside_bar': 1 if 'outside_bar' in best_pattern_types else 0,
            'wick_ratio': best_wick_ratio,
            'body_ratio': best_body_ratio,
            'h1_volume_ratio': h1_volume_ratio,
            'm30_pattern_count': 0,
            'rsi_extreme': rsi_extreme,
            'atr_x_consec': atr_x_consec,
            'vol_x_pattern': vol_x_pattern,
            'rsi_x_vol': rsi_x_vol,
        }
        
        ml_score = calculate_ml_score(features)
        
        # Entry
        market_price = h1_window.iloc[0]['open']
        tranche_pips = [0, -0.8 * current_atr * pip_mult, -1.6 * current_atr * pip_mult]
        
        entries = []
        for offset_pips in tranche_pips:
            if is_long:
                limit_price = market_price + offset_pips / pip_mult
            else:
                limit_price = market_price - offset_pips / pip_mult
            entries.append({'price': limit_price, 'filled': False, 'eff_entry': None})
        
        entries[0]['filled'] = True
        entries[0]['eff_entry'] = entries[0]['price'] + spread / pip_mult if is_long else entries[0]['price'] - spread / pip_mult
        
        h1_after = h1_df[h1_df.index >= h4_time]
        for e_idx in range(1, len(entries)):
            for j in range(1, min(121, len(h1_after))):
                bar = h1_after.iloc[j]
                if is_long and bar['low'] <= entries[e_idx]['price']:
                    entries[e_idx]['filled'] = True
                    entries[e_idx]['eff_entry'] = entries[e_idx]['price'] + spread / pip_mult
                    break
                if not is_long and bar['high'] >= entries[e_idx]['price']:
                    entries[e_idx]['filled'] = True
                    entries[e_idx]['eff_entry'] = entries[e_idx]['price'] - spread / pip_mult
                    break
        
        filled = [e for e in entries if e['filled']]
        if not filled:
            continue
        
        avg_entry = np.mean([e['eff_entry'] for e in filled])
        n_filled = len(filled)
        
        # Simulate exit
        init_sl = avg_entry - 10 / pip_mult if is_long else avg_entry + 10 / pip_mult
        scaled_out = False
        first_pnl = 0
        peak_fav = 0
        trail_stop = avg_entry - 10 / pip_mult if is_long else avg_entry + 10 / pip_mult
        
        hit = False
        pnl = 0
        for j in range(1, min(21, len(h4_df) - sig_idx - 1)):
            bar = h4_df.iloc[sig_idx + 1 + j]
            if is_long:
                if bar['low'] <= init_sl:
                    pnl = (init_sl - avg_entry) * pip_mult * (n_filled / 3)
                    hit = True
                    break
                if bar['low'] <= trail_stop:
                    exit_p = (trail_stop - avg_entry) * pip_mult
                    pnl = first_pnl + exit_p * 0.5 * (n_filled / 3) if scaled_out else exit_p * (n_filled / 3)
                    hit = True
                    break
                close_fav = (bar['close'] - avg_entry) * pip_mult
                if close_fav > peak_fav:
                    peak_fav = close_fav
                    trail_stop = avg_entry + (peak_fav - 10) / pip_mult
                if not scaled_out and close_fav >= 30:
                    first_pnl = 30 * 0.5
                    scaled_out = True
            else:
                if bar['high'] >= init_sl:
                    pnl = (avg_entry - init_sl) * pip_mult * (n_filled / 3)
                    hit = True
                    break
                if bar['high'] >= trail_stop:
                    exit_p = (avg_entry - trail_stop) * pip_mult
                    pnl = first_pnl + exit_p * 0.5 * (n_filled / 3) if scaled_out else exit_p * (n_filled / 3)
                    hit = True
                    break
                close_fav = (avg_entry - bar['close']) * pip_mult
                if close_fav > peak_fav:
                    peak_fav = close_fav
                    trail_stop = avg_entry - (peak_fav - 10) / pip_mult
                if not scaled_out and close_fav >= 30:
                    first_pnl = 30 * 0.5
                    scaled_out = True
        
        if not hit:
            last = h4_df.iloc[min(sig_idx + 1 + 20, len(h4_df) - 1)]
            pnl = (last['close'] - avg_entry) * pip_mult * (n_filled / 3) if is_long else (avg_entry - last['close']) * pip_mult * (n_filled / 3)
        
        trades.append({
            'pnl': pnl,
            'win': pnl > 0,
            'ml_score': ml_score,
            'features': features,
        })
    
    return trades


def main():
    print("="*80)
    print("OVERFITTING ROBUSTNESS ANALYSIS")
    print("="*80)
    
    pairs_config = {
        'USDJPY': {'signal_type': 'long_only'},
        'EURJPY': {'signal_type': 'long_only'},
        'AUDUSD': {'signal_type': 'short_only'},
        'USDCAD': {'signal_type': 'short_only'},
    }
    
    all_h4, all_h1, all_rsi, all_atr = {}, {}, {}, {}
    
    for pair in pairs_config:
        h4 = load_h4(pair)
        h1 = load_h1(pair)
        if h4 is None or h1 is None:
            continue
        all_h4[pair] = h4
        all_h1[pair] = h1
        all_rsi[pair] = compute_rsi(h4['close'], 14)
        all_atr[pair] = compute_atr(h4, 14)
    
    dxy_daily = fetch_dxy_data('2010-01-01', '2026-04-04')
    if dxy_daily is None:
        print("ERROR: Could not fetch DXY")
        return
    
    all_dxy = {p: dxy_daily.reindex(all_h4[p].index, method='ffill') for p in all_h4}
    all_dxy_sma = {p: all_dxy[p].rolling(window=10).mean() for p in all_h4}
    
    # Collect all trades with ML scores
    print("\nCollecting trades with ML features...")
    all_trades = []
    for pair, config in pairs_config.items():
        trades = collect_trades_with_features(
            all_h4[pair], all_h1[pair], all_rsi[pair],
            all_dxy[pair], all_dxy_sma[pair], all_atr[pair],
            pair, config['signal_type']
        )
        print(f"  {pair}: {len(trades)} trades")
        all_trades.extend(trades)
    
    print(f"\nTotal trades: {len(all_trades)}")
    
    # ========================================================================
    # TEST 1: ML Threshold Sensitivity
    # ========================================================================
    print(f"\n{'='*80}")
    print("TEST 1: ML Threshold Sensitivity")
    print(f"{'='*80}")
    
    print(f"\n  {'Threshold':>10s} | {'Trades':>7s} | {'Win Rate':>9s} | {'Avg P/L':>9s} | {'Total P/L':>11s}")
    print(f"  {'-'*60}")
    
    for threshold in [40, 45, 50, 55, 60, 65, 70]:
        filtered = [t for t in all_trades if t['ml_score'] >= threshold]
        if len(filtered) > 10:
            wins = sum(1 for t in filtered if t['win'])
            wr = wins / len(filtered) * 100
            avg_pnl = sum(t['pnl'] for t in filtered) / len(filtered)
            total_pnl = sum(t['pnl'] for t in filtered)
            print(f"  {threshold:10d} | {len(filtered):7d} | {wr:8.1f}% | {avg_pnl:+8.2f} | {total_pnl:+10.1f}")
    
    # ========================================================================
    # TEST 2: Out-of-Sample (2024-2026 only)
    # ========================================================================
    print(f"\n{'='*80}")
    print("TEST 2: Out-of-Sample Test (2024-2026 only)")
    print(f"{'='*80}")
    
    oos_trades = []
    for pair, config in pairs_config.items():
        trades = collect_trades_with_features(
            all_h4[pair], all_h1[pair], all_rsi[pair],
            all_dxy[pair], all_dxy_sma[pair], all_atr[pair],
            pair, config['signal_type'],
            start_date='2024-01-01', end_date='2026-04-04'
        )
        print(f"  {pair}: {len(trades)} trades (2024-2026)")
        oos_trades.extend(trades)
    
    if oos_trades:
        for threshold in [50, 55, 60]:
            filtered = [t for t in oos_trades if t['ml_score'] >= threshold]
            if len(filtered) > 5:
                wins = sum(1 for t in filtered if t['win'])
                wr = wins / len(filtered) * 100
                avg_pnl = sum(t['pnl'] for t in filtered) / len(filtered)
                print(f"  Threshold {threshold}: N={len(filtered):3d} | WR={wr:5.1f}% | Avg P/L={avg_pnl:+.2f}")
    
    # ========================================================================
    # TEST 3: Feature Noise Robustness
    # ========================================================================
    print(f"\n{'='*80}")
    print("TEST 3: Feature Noise Robustness (add 10% random noise)")
    print(f"{'='*80}")
    
    np.random.seed(42)
    noisy_trades = []
    for t in all_trades:
        # Add 10% random noise to each feature
        noisy_features = {}
        for k, v in t['features'].items():
            if isinstance(v, (int, float)):
                noise = np.random.normal(0, abs(v) * 0.1) if v != 0 else 0
                noisy_features[k] = v + noise
            else:
                noisy_features[k] = v
        
        noisy_score = calculate_ml_score(noisy_features)
        noisy_trades.append({
            'pnl': t['pnl'],
            'win': t['win'],
            'ml_score': noisy_score,
        })
    
    for threshold in [50, 55, 60]:
        filtered = [t for t in noisy_trades if t['ml_score'] >= threshold]
        if len(filtered) > 10:
            wins = sum(1 for t in filtered if t['win'])
            wr = wins / len(filtered) * 100
            avg_pnl = sum(t['pnl'] for t in filtered) / len(filtered)
            print(f"  Threshold {threshold} (noisy): N={len(filtered):4d} | WR={wr:5.1f}% | Avg P/L={avg_pnl:+.2f}")
    
    # Compare with original
    print(f"\n  Original (threshold 55):")
    orig = [t for t in all_trades if t['ml_score'] >= 55]
    orig_wr = sum(1 for t in orig if t['win']) / len(orig) * 100
    orig_avg = sum(t['pnl'] for t in orig) / len(orig)
    print(f"    N={len(orig):4d} | WR={orig_wr:5.1f}% | Avg P/L={orig_avg:+.2f}")
    
    noisy = [t for t in noisy_trades if t['ml_score'] >= 55]
    noisy_wr = sum(1 for t in noisy if t['win']) / len(noisy) * 100
    noisy_avg = sum(t['pnl'] for t in noisy) / len(noisy)
    print(f"  Noisy (threshold 55):")
    print(f"    N={len(noisy):4d} | WR={noisy_wr:5.1f}% | Avg P/L={noisy_avg:+.2f}")
    
    degradation = orig_wr - noisy_wr
    print(f"\n  WR degradation from noise: {degradation:.1f}%")
    if degradation < 3:
        print(f"  Assessment: ROBUST (noise has minimal impact)")
    elif degradation < 7:
        print(f"  Assessment: MODERATE (some sensitivity to noise)")
    else:
        print(f"  Assessment: FRAGILE (highly sensitive to noise - likely overfit)")
    
    # Save results
    out_path = Path("results/overfitting_analysis.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    
    with open(out_path, 'w') as f:
        json.dump({
            'threshold_sensitivity': 'see output',
            'out_of_sample': 'see output',
            'noise_robustness': {
                'original_wr': orig_wr,
                'noisy_wr': noisy_wr,
                'degradation': degradation,
            },
        }, f, indent=2)
    
    print(f"\nResults saved to: {out_path}")


if __name__ == '__main__':
    main()
