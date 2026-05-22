#!/usr/bin/env python3
"""
Entry Distance Backtest (v6.9 Signal Model)
=============================================
Validates MEAN_REVERSION_THRESHOLD against H1 JPY-pair data.

Purpose:
- Determine optimal distance threshold for signal firing
- Measure LIMIT fill rate vs distance for BO signals
- Find win rate by distance bucket
- Decide if BO (LIMIT) and MR (MARKET) need different thresholds

Usage:
    python archive/backtest_entry_distance_v69.py --pairs EUR/JPY,GBP/JPY,AUD/JPY --days 90
"""

import argparse
import sys
import os
import json
from datetime import datetime, timedelta
import pandas as pd
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from forexconnect import ForexConnect

PAIRS_CONFIG = {
    'EUR/JPY': {'pip_mult': 0.01},
    'GBP/JPY': {'pip_mult': 0.01},
    'AUD/JPY': {'pip_mult': 0.01},
}

RSI_PERIOD = 14
TP_PIPS = 20
SL_PIPS = 25
MEAN_REVERSION_THRESHOLD = 35.0
ADX_STRONG_TREND = 40
ADX_RANGE = 25

DISTANCE_BUCKETS = [
    (0, 2, '0-2p'),
    (2, 5, '2-5p'),
    (5, 10, '5-10p'),
    (10, 15, '10-15p'),
    (15, 20, '15-20p'),
    (20, 25, '20-25p'),
    (25, 30, '25-30p'),
    (30, 35, '30-35p'),
]


def calculate_rsi(df, period=14):
    delta = df['Close'].diff()
    gain = delta.where(delta > 0, 0).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    df['RSI'] = 100 - (100 / (1 + gain / loss))
    return df


def calculate_adx(df, period=14):
    high = df['High']
    low = df['Low']
    close = df['Close']
    plus_dm = high.diff()
    minus_dm = -low.diff()
    plus_dm = plus_dm.where(plus_dm > 0, 0)
    minus_dm = minus_dm.where(minus_dm > 0, 0)
    tr1 = high - low
    tr2 = abs(high - close.shift())
    tr3 = abs(low - close.shift())
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    atr = tr.rolling(window=period).mean()
    plus_di = 100 * (plus_dm.rolling(window=period).mean() / atr.replace(0, np.nan))
    minus_di = 100 * (minus_dm.rolling(window=period).mean() / atr.replace(0, np.nan))
    plus_di = plus_di.replace([np.inf, -np.inf], np.nan)
    minus_di = minus_di.replace([np.inf, -np.inf], np.nan)
    dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di)
    df['ADX'] = dx.rolling(window=period).mean()
    df['PLUS_DI'] = plus_di
    df['MINUS_DI'] = minus_di
    return df


def calculate_swing_points(df):
    df = df.copy()
    df['IsSwingHigh'] = False
    df['IsSwingLow'] = False
    df['SwingHigh'] = np.nan
    df['SwingLow'] = np.nan
    for i in range(1, len(df) - 1):
        if df['High'].iloc[i] > df['High'].iloc[i - 1] and df['High'].iloc[i] > df['High'].iloc[i + 1]:
            df.iloc[i, df.columns.get_loc('IsSwingHigh')] = True
            df.iloc[i, df.columns.get_loc('SwingHigh')] = df['High'].iloc[i]
        if df['Low'].iloc[i] < df['Low'].iloc[i - 1] and df['Low'].iloc[i] < df['Low'].iloc[i + 1]:
            df.iloc[i, df.columns.get_loc('IsSwingLow')] = True
            df.iloc[i, df.columns.get_loc('SwingLow')] = df['Low'].iloc[i]
    return df


def get_recent_swing(df, swing_type='high'):
    col = 'SwingHigh' if swing_type == 'high' else 'SwingLow'
    flag = 'IsSwingHigh' if swing_type == 'high' else 'IsSwingLow'
    swings = df[df[flag] == True]
    if len(swings) > 0:
        row = swings.iloc[-1]
        return row[col], swings.index[-1]
    return None, None


def get_nearest_swing(df, swing_type='high', current_price=None, lookback=20):
    if current_price is None:
        return None, None
    recent = df.tail(lookback)
    if swing_type == 'high':
        swings = recent[recent['IsSwingHigh'] == True]
        if len(swings) == 0:
            return None, None
        distances = abs(swings['SwingHigh'] - current_price)
        nearest_idx = distances.idxmin()
        return swings.loc[nearest_idx, 'SwingHigh'], nearest_idx
    else:
        swings = recent[recent['IsSwingLow'] == True]
        if len(swings) == 0:
            return None, None
        distances = abs(swings['SwingLow'] - current_price)
        nearest_idx = distances.idxmin()
        return swings.loc[nearest_idx, 'SwingLow'], nearest_idx


def get_distance_bucket(distance_pips):
    for lo, hi, label in DISTANCE_BUCKETS:
        if lo <= distance_pips < hi:
            return label
    return '35+'


def simulate_tp_sl(entry_price, direction, df_future, max_bars):
    # Simulate TP/SL after entry fills
    tp_price = entry_price + (TP_PIPS * 0.01) if direction == 'LONG' else entry_price - (TP_PIPS * 0.01)
    sl_price = entry_price - (SL_PIPS * 0.01) if direction == 'LONG' else entry_price + (SL_PIPS * 0.01)

    bars_scanned = 0
    for _, row in df_future.iterrows():
        bars_scanned += 1
        if bars_scanned > max_bars:
            break
        if direction == 'LONG':
            if row['High'] >= tp_price:
                return 'TP', TP_PIPS, bars_scanned
            if row['Low'] <= sl_price:
                return 'SL', -SL_PIPS, bars_scanned
        else:
            if row['Low'] <= tp_price:
                return 'TP', TP_PIPS, bars_scanned
            if row['High'] >= sl_price:
                return 'SL', -SL_PIPS, bars_scanned
    return 'OPEN', 0, bars_scanned


def check_bo_limit_fill(entry_level, direction, df_future, max_bars=2):
    # BO SHORT: LIMIT at swing_low (above current price). Fills when bar High >= swing_low
    # BO LONG: LIMIT at swing_high (below current price). Fills when bar Low <= swing_high
    bars_scanned = 0
    for _, row in df_future.iterrows():
        bars_scanned += 1
        if bars_scanned > max_bars:
            break
        if direction == 'SHORT':
            if row['High'] >= entry_level:
                return True, bars_scanned, entry_level
        else:
            if row['Low'] <= entry_level:
                return True, bars_scanned, entry_level
    return False, bars_scanned, None


def backtest_instrument(instrument, df_h1, df_h4, mr_entry='market'):
    pip_mult = PAIRS_CONFIG[instrument]['pip_mult']
    df_h1 = calculate_rsi(df_h1, RSI_PERIOD)
    # Pre-calculate swing points on full dataset (swing flags for bar j use j-1, j, j+1).
    # At iteration i, we only query bars < i via iloc[:i], ensuring no lookahead.
    df_h1 = calculate_swing_points(df_h1)

    results = []

    # Iterate through H1 bars (need 30+ bars warmup for RSI + swing)
    for i in range(30, len(df_h1) - 5):
        current_bar = df_h1.iloc[i]
        # Only use confirmed past data for swing lookups (bars 0 to i-1)
        df_past = df_h1.iloc[:i]
        future_bars = df_h1.iloc[i + 1:i + 11]

        rsi_value = current_bar.get('RSI', np.nan)
        if pd.isna(rsi_value):
            continue

        current_price = current_bar['Close']

        # --- P1 filter (pre-signal) ---
        nearest_high_pre, _ = get_nearest_swing(df_past, 'high', current_price)
        nearest_low_pre, _ = get_nearest_swing(df_past, 'low', current_price)
        if nearest_high_pre is not None:
            dist_high = abs(current_price - nearest_high_pre) / pip_mult
            if dist_high < 2:
                continue
        if nearest_low_pre is not None:
            dist_low = abs(current_price - nearest_low_pre) / pip_mult
            if dist_low < 2:
                continue

        # --- Trend filter (6 H1 bars) ---
        if i >= 6:
            closes = df_h1['Close'].iloc[i - 5:i + 1].values
            first_close = closes[0]
            above_first = sum(1 for c in closes[1:] if c > first_close)
            recent_uptrend = above_first >= 4
            recent_downtrend = above_first <= 2
        else:
            recent_uptrend = False
            recent_downtrend = False

        # --- Swing detection (only from completed bars < i) ---
        swing_high, _ = get_recent_swing(df_past, 'high')
        swing_low, _ = get_recent_swing(df_past, 'low')
        if swing_high is None or swing_low is None:
            continue

        nearest_high, _ = get_nearest_swing(df_past, 'high', current_price)
        nearest_low, _ = get_nearest_swing(df_past, 'low', current_price)

        # --- Check 4 signal paths ---
        signal = None
        entry_level = None
        level_type = None
        distance_pips = None
        is_bo = False

        # 1. MR SHORT
        if nearest_high is not None and not recent_uptrend:
            dist_to_high = abs(current_price - nearest_high) / pip_mult
            if dist_to_high <= MEAN_REVERSION_THRESHOLD and rsi_value > 65:
                signal = 'SHORT'
                entry_level = nearest_high
                level_type = 'MR'
                distance_pips = dist_to_high
                is_bo = False

        # 2. BO SHORT
        if signal is None and nearest_low is not None and not recent_uptrend:
            if current_price < nearest_low:
                dist_to_low_break = abs(current_price - nearest_low) / pip_mult
                if dist_to_low_break <= MEAN_REVERSION_THRESHOLD and rsi_value < 60:
                    signal = 'SHORT'
                    entry_level = nearest_low
                    level_type = 'BO'
                    distance_pips = dist_to_low_break
                    is_bo = True

        # 3. MR LONG
        if signal is None and nearest_low is not None and not recent_downtrend:
            dist_to_low = abs(current_price - nearest_low) / pip_mult
            if dist_to_low <= MEAN_REVERSION_THRESHOLD and rsi_value < 35:
                signal = 'LONG'
                entry_level = nearest_low
                level_type = 'MR'
                distance_pips = dist_to_low
                is_bo = False

        # 4. BO LONG
        if signal is None and nearest_high is not None and not recent_downtrend:
            if current_price > nearest_high:
                dist_to_high_break = abs(current_price - nearest_high) / pip_mult
                if dist_to_high_break <= MEAN_REVERSION_THRESHOLD and rsi_value > 40:
                    signal = 'LONG'
                    entry_level = nearest_high
                    level_type = 'BO'
                    distance_pips = dist_to_high_break
                    is_bo = True

        if signal is None:
            continue

        bucket = get_distance_bucket(distance_pips)
        if bucket == '35+':
            continue

        # --- Simulate entry and trade ---
        if is_bo:
            filled, fill_bars, fill_price = check_bo_limit_fill(entry_level, signal, future_bars, max_bars=2)
            if not filled:
                results.append({
                    'instrument': instrument,
                    'bar_time': df_h1.index[i],
                    'bucket': bucket,
                    'distance_pips': distance_pips,
                    'signal': signal,
                    'level_type': level_type,
                    'mr_entry': mr_entry,
                    'filled': False,
                    'outcome': 'NO_FILL',
                    'pips': 0,
                })
                continue
            trade_entry = fill_price
        else:
            if mr_entry == 'limit':
                filled, fill_bars, fill_price = check_bo_limit_fill(entry_level, signal, future_bars, max_bars=2)
                if not filled:
                    results.append({
                        'instrument': instrument,
                        'bar_time': df_h1.index[i],
                        'bucket': bucket,
                        'distance_pips': distance_pips,
                        'signal': signal,
                        'level_type': level_type,
                        'mr_entry': mr_entry,
                        'filled': False,
                        'outcome': 'NO_FILL',
                        'pips': 0,
                    })
                    continue
                trade_entry = fill_price
            else:
                trade_entry = current_price

        outcome, pips, bars_to_close = simulate_tp_sl(trade_entry, signal, future_bars, max_bars=10)

        results.append({
            'instrument': instrument,
            'bar_time': df_h1.index[i],
            'bucket': bucket,
            'distance_pips': distance_pips,
            'signal': signal,
            'level_type': level_type,
            'filled': True,
            'trade_entry': trade_entry,
            'outcome': outcome,
            'pips': pips,
            'bars_to_close': bars_to_close,
        })

    return results


def print_results(all_results, mr_entry='market'):
    print("\n" + "=" * 72)
    print("ENTRY DISTANCE BACKTEST — v6.9 Signal Model")
    print(f"MR entry: {mr_entry}")
    print(f"Period: {90} days")
    print("=" * 72)

    total_signals = len(all_results)
    filled = [r for r in all_results if r['filled']]
    no_fill = [r for r in all_results if not r['filled']]
    print(f"\nTotal signals: {total_signals}  (filled: {len(filled)}, no-fill: {len(no_fill)})")

    # Aggregate by bucket
    print(f"\n{'=' * 72}")
    print(f"{'BUCKET':<10} {'Sig':>5} {'Fill%':>6} {'Win%':>6} {'AvgPip':>7} {'TotPip':>8} {'MR':>5} {'BO':>5} {'Eff':>6}")
    print(f"{'-' * 72}")

    bucket_data = {}
    for lo, hi, label in DISTANCE_BUCKETS:
        bucket_results = [r for r in all_results if r['bucket'] == label]
        if not bucket_results:
            continue
        sig_count = len(bucket_results)
        filled_b = [r for r in bucket_results if r['filled']]
        no_fill_b = [r for r in bucket_results if not r['filled']]
        fill_rate = len(filled_b) / sig_count * 100 if sig_count > 0 else 0
        wins = [r for r in filled_b if r['outcome'] == 'TP']
        losses = [r for r in filled_b if r['outcome'] == 'SL']
        open_trades = [r for r in filled_b if r['outcome'] == 'OPEN']
        win_rate = len(wins) / len(filled_b) * 100 if filled_b else 0
        total_pips = sum(r['pips'] for r in filled_b)
        avg_pips = total_pips / len(filled_b) if filled_b else 0
        mr_count = len([r for r in bucket_results if r['level_type'] == 'MR'])
        bo_count = len([r for r in bucket_results if r['level_type'] == 'BO'])
        efficiency = sig_count * (fill_rate / 100) * (win_rate / 100) / max(1, total_signals) * 100

        bucket_data[label] = {
            'signals': sig_count,
            'fill_rate': fill_rate,
            'win_rate': win_rate,
            'avg_pips': avg_pips,
            'total_pips': total_pips,
            'mr': mr_count,
            'bo': bo_count,
            'wins': len(wins),
            'losses': len(losses),
            'open': len(open_trades),
        }
        print(f"{label:<10} {sig_count:>5} {fill_rate:>5.0f}% {win_rate:>5.0f}% {avg_pips:>+6.1f} {total_pips:>+7.0f} {mr_count:>5} {bo_count:>5} {efficiency:>5.1f}%")

    # Summary stats
    print(f"\n{'=' * 72}")
    print("SUMMARY")
    print(f"{'=' * 72}")

    cumulative = 0
    best_cutoff = None
    best_total = -999999
    print(f"\nCumulative analysis (tightening threshold from 35 down):")
    print(f"{'Threshold':<12} {'Signals':>8} {'FillRate':>9} {'WinRate':>9} {'TotalPips':>10}")
    print(f"{'-' * 48}")
    for lo, hi, label in reversed(DISTANCE_BUCKETS):
        cutoff_buckets = [b for b in DISTANCE_BUCKETS if b[0] < hi or (b[0] == lo and b[1] <= hi)]
        # Simple: sum all buckets up to this point
        sigs = sum(bucket_data[b[2]]['signals'] for b in DISTANCE_BUCKETS if b[2] in bucket_data and b[1] <= hi)
        fills = sum(bucket_data[b[2]]['signals'] - sum(1 for r in all_results if r['bucket'] == b[2] and not r['filled']) for b in DISTANCE_BUCKETS if b[2] in bucket_data and b[1] <= hi)
        tot_pips = sum(bucket_data[b[2]]['total_pips'] for b in DISTANCE_BUCKETS if b[2] in bucket_data and b[1] <= hi)
        fr = fills / sigs * 100 if sigs else 0
        wins = sum(bucket_data[b[2]]['wins'] for b in DISTANCE_BUCKETS if b[2] in bucket_data and b[1] <= hi)
        losses = sum(bucket_data[b[2]]['losses'] for b in DISTANCE_BUCKETS if b[2] in bucket_data and b[1] <= hi)
        wr = wins / (wins + losses) * 100 if (wins + losses) else 0
        print(f"≤ {hi:<3}p      {sigs:>8} {fr:>7.0f}% {wr:>7.0f}% {tot_pips:>+9.0f}")
        if tot_pips > best_total:
            best_total = tot_pips
            best_cutoff = hi

    if best_cutoff:
        print(f"\nRecommended threshold: ≤ {best_cutoff} pips (max total pips: {best_total:+.0f})")

    # MR vs BO split
    print(f"\n{'=' * 72}")
    print("MR vs BO SPLIT")
    print(f"{'=' * 72}")
    for method in ['MR', 'BO']:
        method_results = [r for r in all_results if r['level_type'] == method]
        sigs = len(method_results)
        filled_m = [r for r in method_results if r['filled']]
        fr = len(filled_m) / sigs * 100 if sigs else 0
        wins = [r for r in filled_m if r['outcome'] == 'TP']
        losses = [r for r in filled_m if r['outcome'] == 'SL']
        wr = len(wins) / len(filled_m) * 100 if filled_m else 0
        tot = sum(r['pips'] for r in filled_m)
        avg = tot / len(filled_m) if filled_m else 0
        print(f"{method:<6} Signals={sigs:>4} FillRate={fr:>5.0f}% WinRate={wr:>5.0f}% TotalPips={tot:>+6.0f} AvgPips={avg:>+5.1f}")

    # Cross-tab: distance bucket × method
    print(f"\n{'=' * 72}")
    print("DISTANCE × METHOD CROSS-TAB (Total Pips)")
    print(f"{'=' * 72}")
    print(f"{'Bucket':<10} {'MR Sig':>7} {'MR Pip':>8} {'BO Sig':>7} {'BO Pip':>8} {'BO Fill%':>9}")
    print(f"{'-' * 42}")
    for lo, hi, label in DISTANCE_BUCKETS:
        mr_sig = len([r for r in all_results if r['bucket'] == label and r['level_type'] == 'MR'])
        mr_pip = sum(r['pips'] for r in all_results if r['bucket'] == label and r['level_type'] == 'MR' and r['filled'])
        bo_all = [r for r in all_results if r['bucket'] == label and r['level_type'] == 'BO']
        bo_sig = len(bo_all)
        bo_filled = [r for r in bo_all if r['filled']]
        bo_pip = sum(r['pips'] for r in bo_filled)
        bo_fr = len(bo_filled) / bo_sig * 100 if bo_sig else 0
        if mr_sig > 0 or bo_sig > 0:
            print(f"{label:<10} {mr_sig:>7} {mr_pip:>+7.0f} {bo_sig:>7} {bo_pip:>+7.0f} {bo_fr:>7.0f}%")

    return bucket_data


def main():
    parser = argparse.ArgumentParser(description='Entry Distance Backtest v6.9')
    parser.add_argument('--pairs', type=str, default='EUR/JPY,GBP/JPY,AUD/JPY', help='Comma-separated pairs')
    parser.add_argument('--days', type=int, default=90, help='Days of history')
    parser.add_argument('--mr-entry', type=str, choices=['market', 'limit'], default='market',
                        help='MR entry method: market (fill immediately) or limit (at swing level like BO)')
    args = parser.parse_args()

    pairs = [p.strip() for p in args.pairs.split(',')]
    days = args.days
    mr_entry = args.mr_entry

    end_date = datetime.now()
    start_date = end_date - timedelta(days=days)

    print(f"\nConnecting to FXCM...")
    with ForexConnect() as fx:
        fx.login(
            os.environ.get('FXCM_USER_ID', 'D103537483'),
            os.environ.get('FXCM_PASSWORD', 'gUy7p'),
            os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp'),
            os.environ.get('FXCM_CONNECTION', 'Demo')
        )

        all_results = []

        for instrument in pairs:
            print(f"\n{'=' * 72}")
            print(f"FETCHING {instrument} — {days} days")
            print(f"{'=' * 72}")

            df_h1 = None
            df_h4 = None

            # Fetch H4 data for ADX
            print(f"  Fetching H4 data...")
            history_h4 = fx.get_history(instrument, 'H4', start_date, end_date)
            if history_h4 is None or len(history_h4) < 20:
                print(f"  WARNING: Not enough H4 data for {instrument}, skipping ADX")
            else:
                df_h4 = pd.DataFrame(history_h4)
                df_h4['datetime'] = pd.to_datetime(df_h4['Date'])
                df_h4.set_index('datetime', inplace=True)
                df_h4 = df_h4.sort_index()
                df_h4 = df_h4.rename(columns={
                    'BidClose': 'Close', 'BidOpen': 'Open',
                    'BidHigh': 'High', 'BidLow': 'Low'
                })
                df_h4 = calculate_adx(df_h4, 14)
                print(f"  Got {len(df_h4)} H4 bars")

            # Fetch H1 data for signal logic
            print(f"  Fetching H1 data...")
            history_h1 = fx.get_history(instrument, 'H1', start_date, end_date)
            if history_h1 is None or len(history_h1) < 50:
                print(f"  ERROR: Not enough H1 data for {instrument} (got {len(history_h1) if history_h1 is not None else 0})")
                continue

            df_h1 = pd.DataFrame(history_h1)
            df_h1['datetime'] = pd.to_datetime(df_h1['Date'])
            df_h1.set_index('datetime', inplace=True)
            df_h1 = df_h1.sort_index()
            df_h1 = df_h1.rename(columns={
                'BidClose': 'Close', 'BidOpen': 'Open',
                'BidHigh': 'High', 'BidLow': 'Low'
            })
            print(f"  Got {len(df_h1)} H1 bars")

            print(f"  Running backtest (mr_entry={mr_entry})...")
            results = backtest_instrument(instrument, df_h1, df_h4, mr_entry=mr_entry)
            print(f"  Found {len(results)} signals")
            all_results.extend(results)

        fx.logout()

    print(f"\n{'=' * 72}")
    print(f"COMBINED RESULTS — {len(all_results)} total signals across {len(pairs)} pairs")
    print(f"MR entry mode: {mr_entry}")
    print_results(all_results, mr_entry=mr_entry)

    # Save raw data
    suffix = f'_{mr_entry}' if mr_entry != 'market' else ''
    results_file = f'results/entry_distance_backtest{suffix}_{datetime.now().strftime("%Y%m%d_%H%M%S")}.json'
    os.makedirs('results', exist_ok=True)
    with open(results_file, 'w') as f:
        json.dump(all_results, f, default=str, indent=2)
    print(f"\nRaw results saved to {results_file}")


if __name__ == '__main__':
    main()
