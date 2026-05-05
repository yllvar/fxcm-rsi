#!/usr/bin/env python3
"""
Backtest: ATR SL Configuration Combinations
============================================

Tests all 6 combinations of:
- ATR Timeframe: H1 vs H4
- Minimum SL: None, 15 pips, 20 pips, 25 pips

Signal logic: Hybrid Approach (Price action + RSI + DI)

Usage:
    python backtest_atr_configurations.py --days 90
"""

import argparse
import sys
import os
from datetime import datetime, timedelta
import pandas as pd
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from forexconnect import ForexConnect, fxcorepy

PAIRS = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY']

PAIRS_CONFIG = {
    'EUR/JPY': {'pip_mult': 0.01},
    'GBP/JPY': {'pip_mult': 0.01},
    'AUD/JPY': {'pip_mult': 0.01},
    'USD/JPY': {'pip_mult': 0.01},
}

RSI_PERIOD = 14
RSI_LONG_CONFIRM = 40
RSI_SHORT_CONFIRM = 60
SWING_LOOKBACK = 3
MAX_ENTRY_DISTANCE_PIPS = 30
ATR_SL_MULTIPLIER = 1.5
TP_PIPS = 20
TRAIL_ACTIVATE_PIPS = 15
TRAIL_STOP_PIPS = 5

CONFIGS = [
    {'name': 'H1 No Min',      'atr_tf': 'H1', 'min_sl_pips': 0},
    {'name': 'H1 Min 15',      'atr_tf': 'H1', 'min_sl_pips': 15},
    {'name': 'H1 Min 20',      'atr_tf': 'H1', 'min_sl_pips': 20},
    {'name': 'H1 Min 25',      'atr_tf': 'H1', 'min_sl_pips': 25},
    {'name': 'H4 No Min',      'atr_tf': 'H4', 'min_sl_pips': 0},
    {'name': 'H4 Min 20',      'atr_tf': 'H4', 'min_sl_pips': 20},
]


def calculate_rsi(df, period=14):
    delta = df['Close'].diff()
    gain = delta.where(delta > 0, 0).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss
    df['RSI'] = 100 - (100 / (1 + rs))
    return df


def calculate_adx_di(df, period=14):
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

    plus_di = plus_di.replace([np.inf, -np.inf], np.nan).fillna(0)
    minus_di = minus_di.replace([np.inf, -np.inf], np.nan).fillna(0)

    dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di).replace(0, np.nan)
    adx = dx.rolling(window=period).mean()

    df['ADX'] = adx
    df['PLUS_DI'] = plus_di
    df['MINUS_DI'] = minus_di

    return df


def calculate_swing_points(df, lookback=3):
    df = df.copy()
    df['SwingHigh'] = np.nan
    df['SwingLow'] = np.nan
    df['IsSwingHigh'] = False
    df['IsSwingLow'] = False

    highs = df['High'].values
    lows = df['Low'].values

    for i in range(lookback, len(df) - lookback):
        if all(highs[i] >= highs[i-j] for j in range(1, lookback+1)) and \
           all(highs[i] >= highs[i+j] for j in range(1, lookback+1)):
            df.iloc[i, df.columns.get_loc('SwingHigh')] = highs[i]
            df.iloc[i, df.columns.get_loc('IsSwingHigh')] = True

        if all(lows[i] <= lows[i-j] for j in range(1, lookback+1)) and \
           all(lows[i] <= lows[i+j] for j in range(1, lookback+1)):
            df.iloc[i, df.columns.get_loc('SwingLow')] = lows[i]
            df.iloc[i, df.columns.get_loc('IsSwingLow')] = True

    return df


def get_recent_swing(df, swing_type='high', lookback=20):
    if swing_type == 'high':
        swings = df[df['IsSwingHigh']].tail(lookback)
        if len(swings) > 0:
            return swings['SwingHigh'].iloc[-1], swings.index[-1]
    else:
        swings = df[df['IsSwingLow']].tail(lookback)
        if len(swings) > 0:
            return swings['SwingLow'].iloc[-1], swings.index[-1]
    return None, None


def simulate_trade(entry_price, direction, df_future, sl_pips, tp_pips, pip_mult,
                   trail_activate=TRAIL_ACTIVATE_PIPS, trail_stop=TRAIL_STOP_PIPS):
    """Simulate trade with ATR SL + fixed TP + trailing stop."""
    sl_distance = sl_pips * pip_mult

    if direction == 'LONG':
        tp_price = entry_price + (tp_pips * pip_mult)
        sl_price_initial = entry_price - sl_distance
        trail_activate_price = entry_price + (trail_activate * pip_mult)
        trail_stop_price = entry_price + (trail_stop * pip_mult)
    else:
        tp_price = entry_price - (tp_pips * pip_mult)
        sl_price_initial = entry_price + sl_distance
        trail_activate_price = entry_price - (trail_activate * pip_mult)
        trail_stop_price = entry_price - (trail_stop * pip_mult)

    current_sl = sl_price_initial
    trailing_activated = False
    max_profit_pips = 0

    for i, row in df_future.iterrows():
        if direction == 'LONG':
            if row['High'] >= tp_price:
                return 'TP', tp_pips, sl_pips, max_profit_pips
            elif row['Low'] <= current_sl:
                if trailing_activated:
                    return 'TRAIL_EXIT', trail_stop, sl_pips, max_profit_pips
                else:
                    return 'SL', -sl_pips, sl_pips, max_profit_pips
            current_profit = (row['Close'] - entry_price) / pip_mult
            max_profit_pips = max(max_profit_pips, current_profit)
            if row['High'] >= trail_activate_price and not trailing_activated:
                trailing_activated = True
                current_sl = trail_stop_price
        else:
            if row['Low'] <= tp_price:
                return 'TP', tp_pips, sl_pips, max_profit_pips
            elif row['High'] >= current_sl:
                if trailing_activated:
                    return 'TRAIL_EXIT', trail_stop, sl_pips, max_profit_pips
                else:
                    return 'SL', -sl_pips, sl_pips, max_profit_pips
            current_profit = (entry_price - row['Close']) / pip_mult
            max_profit_pips = max(max_profit_pips, current_profit)
            if row['Low'] <= trail_activate_price and not trailing_activated:
                trailing_activated = True
                current_sl = trail_stop_price

    return 'OPEN', 0, sl_pips, max_profit_pips


def backtest_atr_configurations(days=90):
    print(f"\n{'='*70}")
    print(f"ATR SL CONFIGURATION BACKTEST")
    print(f"Days: {days}")
    print(f"Pairs: {PAIRS}")
    print(f"Strategy: ATR 1.5x SL + Fixed 20 TP + Trailing (activate +15, stop +5)")
    print(f"{'='*70}\n")

    all_config_trades = {c['name']: [] for c in CONFIGS}

    with ForexConnect() as fx:
        fx.login(os.environ.get('FXCM_USER_ID', 'D103537483'),
                 os.environ.get('FXCM_PASSWORD', 'gUy7p'),
                 os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp'),
                 os.environ.get('FXCM_CONNECTION', 'Demo'))

        # Also get fixed 20/20 baseline
        baseline_trades = []

        for instrument in PAIRS:
            print(f"\nProcessing {instrument}...")

            pip_mult = PAIRS_CONFIG.get(instrument, {}).get('pip_mult', 0.01)

            end_date = datetime.now()
            start_date = end_date - timedelta(days=days)

            # Get H1 data
            h1_data = fx.get_history(instrument, 'H1', start_date, end_date)
            if h1_data is None or len(h1_data) < 100:
                print(f"  ERROR: Not enough H1 data")
                continue

            # Get H4 data for ATR
            h4_data = fx.get_history(instrument, 'H4', start_date, end_date)
            if h4_data is None or len(h4_data) < 100:
                print(f"  ERROR: Not enough H4 data")
                continue

            # Prepare H1 dataframe
            df_h1 = pd.DataFrame(h1_data)
            df_h1['datetime'] = pd.to_datetime(df_h1['Date'])
            df_h1.set_index('datetime', inplace=True)
            df_h1 = df_h1.sort_index()
            df_h1 = df_h1.rename(columns={
                'BidClose': 'Close', 'BidOpen': 'Open', 'BidHigh': 'High', 'BidLow': 'Low'
            })

            # Prepare H4 dataframe
            df_h4 = pd.DataFrame(h4_data)
            df_h4['datetime'] = pd.to_datetime(df_h4['Date'])
            df_h4.set_index('datetime', inplace=True)
            df_h4 = df_h4.sort_index()
            df_h4 = df_h4.rename(columns={
                'BidClose': 'Close', 'BidOpen': 'Open', 'BidHigh': 'High', 'BidLow': 'Low'
            })

            print(f"  H1: {len(df_h1)} bars, H4: {len(df_h4)} bars")

            # Calculate indicators on H1
            df_h1 = calculate_rsi(df_h1, RSI_PERIOD)
            df_h1 = calculate_adx_di(df_h1, 14)
            df_h1 = calculate_swing_points(df_h1, SWING_LOOKBACK)

            # Calculate ATR on H1
            tr1_h1 = df_h1['High'] - df_h1['Low']
            tr2_h1 = abs(df_h1['High'] - df_h1['Close'].shift())
            tr3_h1 = abs(df_h1['Low'] - df_h1['Close'].shift())
            tr_h1 = pd.concat([tr1_h1, tr2_h1, tr3_h1], axis=1).max(axis=1)
            df_h1['ATR_H1'] = tr_h1.rolling(window=14).mean()

            # Calculate ATR on H4
            tr1_h4 = df_h4['High'] - df_h4['Low']
            tr2_h4 = abs(df_h4['High'] - df_h4['Close'].shift())
            tr3_h4 = abs(df_h4['Low'] - df_h4['Close'].shift())
            tr_h4 = pd.concat([tr1_h4, tr2_h4, tr3_h4], axis=1).max(axis=1)
            df_h4['ATR_H4'] = tr_h4.rolling(window=14).mean()

            # Calculate DI on H4 (for signal logic using previous H4 bar)
            df_h4 = calculate_adx_di(df_h4, 14)
            df_h4 = calculate_swing_points(df_h4, SWING_LOOKBACK)

            # Build H4 ATR lookup
            h4_atr_lookup = {}
            for idx, row in df_h4.iterrows():
                if not pd.isna(row.get('ATR_H4')):
                    h4_atr_lookup[idx] = row['ATR_H4']

            # Iterate through H1 bars for signals
            for i in range(50, len(df_h1) - 10):
                current_bar = df_h1.iloc[i]
                future_bars = df_h1.iloc[i+1:i+11]

                rsi = current_bar.get('RSI', np.nan)
                plus_di = current_bar.get('PLUS_DI', 0)
                minus_di = current_bar.get('MINUS_DI', 0)
                current_price = current_bar['Close']
                atr_h1 = current_bar.get('ATR_H1', np.nan)

                if pd.isna(rsi) or pd.isna(atr_h1) or atr_h1 == 0:
                    continue

                # Get H4 ATR (use last H4 bar that ended before this H1 bar)
                current_time = df_h1.index[i]
                atr_h4 = None
                for h4_time in reversed(list(h4_atr_lookup.keys())):
                    if h4_time <= current_time:
                        atr_h4 = h4_atr_lookup[h4_time]
                        break

                # Get swing points from H1
                swing_high, _ = get_recent_swing(df_h1.iloc[:i], 'high', 20)
                swing_low, _ = get_recent_swing(df_h1.iloc[:i], 'low', 20)

                signal = None
                entry_distance = None

                if plus_di > minus_di:
                    if swing_high and current_price > swing_high:
                        entry_distance = (current_price - swing_high) / pip_mult
                        if rsi > RSI_LONG_CONFIRM:
                            signal = 'LONG'
                elif minus_di > plus_di:
                    if swing_low and current_price < swing_low:
                        entry_distance = (swing_low - current_price) / pip_mult
                        if rsi < RSI_SHORT_CONFIRM:
                            signal = 'SHORT'

                if signal and entry_distance is not None and entry_distance <= MAX_ENTRY_DISTANCE_PIPS:
                    # Fixed 20/20 baseline
                    outcome_base, pips_base, _, max_profit_base = simulate_trade(
                        current_price, signal, future_bars, 20, 20, pip_mult)
                    baseline_trades.append({
                        'instrument': instrument,
                        'direction': signal,
                        'outcome': outcome_base,
                        'pips': pips_base,
                        'sl_pips': 20,
                        'max_profit': max_profit_base,
                    })

                    # ATR configurations
                    for config in CONFIGS:
                        if config['atr_tf'] == 'H1':
                            atr_value = atr_h1
                        else:
                            atr_value = atr_h4 if atr_h4 else atr_h1

                        if atr_value is None or atr_value == 0:
                            continue

                        # Calculate SL distance
                        sl_pips = (atr_value / pip_mult) * ATR_SL_MULTIPLIER

                        # Apply minimum SL
                        if config['min_sl_pips'] > 0:
                            sl_pips = max(sl_pips, config['min_sl_pips'])

                        # Cap SL at reasonable maximum (3x current)
                        sl_pips = min(sl_pips, 80)

                        outcome, pips, sl_dist, max_profit = simulate_trade(
                            current_price, signal, future_bars, sl_pips, 20, pip_mult)

                        all_config_trades[config['name']].append({
                            'instrument': instrument,
                            'direction': signal,
                            'outcome': outcome,
                            'pips': pips,
                            'sl_pips': sl_dist,
                            'max_profit': max_profit,
                            'atr_value': atr_value,
                            'atr_pips': atr_value / pip_mult,
                        })

        fx.logout()

    # Results
    print(f"\n{'='*70}")
    print("RESULTS: ALL CONFIGURATIONS")
    print(f"{'='*70}")

    def calc_stats(trades, name):
        completed = [t for t in trades if t['outcome'] in ['TP', 'SL', 'TRAIL_EXIT']]
        if not completed:
            return None

        wins = [t for t in completed if t['pips'] > 0]
        losses = [t for t in completed if t['pips'] < 0]
        total = len(completed)
        win_rate = len(wins) / total * 100
        total_pips = sum(t['pips'] for t in completed)
        avg_pips = total_pips / total
        avg_sl = np.mean([abs(t['sl_pips']) for t in completed])
        avg_win = np.mean([t['pips'] for t in wins]) if wins else 0
        avg_loss = np.mean([abs(t['pips']) for t in losses]) if losses else 0
        risk_reward = avg_win / avg_loss if avg_loss > 0 else 0
        profit_factor = (sum(t['pips'] for t in wins) / abs(sum(t['pips'] for t in losses))) if losses and sum(t['pips'] for t in losses) != 0 else 0

        # Per instrument breakdown
        per_inst = {}
        for inst in PAIRS:
            inst_trades = [t for t in completed if t['instrument'] == inst]
            if inst_trades:
                inst_wins = len([t for t in inst_trades if t['pips'] > 0])
                inst_total = len(inst_trades)
                inst_pips = sum(t['pips'] for t in inst_trades)
                per_inst[inst] = {
                    'trades': inst_total,
                    'win_rate': inst_wins / inst_total * 100,
                    'pips': inst_pips,
                }

        return {
            'name': name,
            'total': total,
            'wins': len(wins),
            'losses': len(losses),
            'win_rate': win_rate,
            'total_pips': total_pips,
            'avg_pips': avg_pips,
            'avg_sl': avg_sl,
            'avg_win': avg_win,
            'avg_loss': avg_loss,
            'risk_reward': risk_reward,
            'profit_factor': profit_factor,
            'per_inst': per_inst,
        }

    # Baseline
    baseline_stats = calc_stats(baseline_trades, 'Fixed 20/20 (Current)')
    configs_stats = {}
    for config in CONFIGS:
        stats = calc_stats(all_config_trades[config['name']], config['name'])
        if stats:
            configs_stats[config['name']] = stats

    # Print baseline
    if baseline_stats:
        print(f"\n{'='*70}")
        print(f"BASELINE: {baseline_stats['name']}")
        print(f"{'='*70}")
        print(f"  Trades: {baseline_stats['total']}")
        print(f"  Win Rate: {baseline_stats['win_rate']:.1f}%")
        print(f"  Total Pips: {baseline_stats['total_pips']:.1f}")
        print(f"  Avg Pips/Trade: {baseline_stats['avg_pips']:.1f}")
        print(f"  R:R: {baseline_stats['risk_reward']:.2f}")
        print(f"  Profit Factor: {baseline_stats['profit_factor']:.2f}")

    # Print all configs
    print(f"\n{'='*70}")
    print("ATR CONFIGURATION COMPARISON")
    print(f"{'='*70}\n")

    header = f"{'Config':<20} {'Trades':>7} {'WR%':>7} {'Pips':>8} {'Avg':>7} {'AvgSL':>7} {'R:R':>6} {'PF':>6}"
    print(header)
    print("-" * len(header))

    if baseline_stats:
        print(f"{'Fixed 20/20':<20} {baseline_stats['total']:>7} {baseline_stats['win_rate']:>6.1f}% {baseline_stats['total_pips']:>8.1f} {baseline_stats['avg_pips']:>7.1f} {baseline_stats['avg_sl']:>7.1f} {baseline_stats['risk_reward']:>6.2f} {baseline_stats['profit_factor']:>6.2f}")

    for name in [c['name'] for c in CONFIGS]:
        if name in configs_stats:
            s = configs_stats[name]
            print(f"{name:<20} {s['total']:>7} {s['win_rate']:>6.1f}% {s['total_pips']:>8.1f} {s['avg_pips']:>7.1f} {s['avg_sl']:>7.1f} {s['risk_reward']:>6.2f} {s['profit_factor']:>6.2f}")

    # Per-instrument comparison
    print(f"\n{'='*70}")
    print("PER-INSTRUMENT BREAKDOWN")
    print(f"{'='*70}")

    for inst in PAIRS:
        print(f"\n  {inst}:")
        if baseline_stats and inst in baseline_stats['per_inst']:
            bi = baseline_stats['per_inst'][inst]
            print(f"    Fixed 20/20:       {bi['trades']:>3} trades, {bi['win_rate']:>5.1f}% WR, {bi['pips']:>7.1f} pips")
        for name in [c['name'] for c in CONFIGS]:
            if name in configs_stats and inst in configs_stats[name]['per_inst']:
                ci = configs_stats[name]['per_inst'][inst]
                print(f"    {name:<18}: {ci['trades']:>3} trades, {ci['win_rate']:>5.1f}% WR, {ci['pips']:>7.1f} pips")

    # SL distribution
    print(f"\n{'='*70}")
    print("SL DISTRODUCTION BY CONFIGURATION")
    print(f"{'='*70}")

    for name in [c['name'] for c in CONFIGS]:
        if name in configs_stats:
            trades = all_config_trades[name]
            completed = [t for t in trades if t['outcome'] in ['TP', 'SL', 'TRAIL_EXIT']]
            if not completed:
                continue

            sl_values = sorted([abs(t['sl_pips']) for t in completed])
            print(f"\n  {name}:")
            print(f"    Min SL: {min(sl_values):.1f} pips")
            print(f"    Max SL: {max(sl_values):.1f} pips")
            print(f"    Median SL: {np.median(sl_values):.1f} pips")
            print(f"    Mean SL: {np.mean(sl_values):.1f} pips")

            # Bucket distribution
            buckets = {'<20': 0, '20-30': 0, '30-40': 0, '40-50': 0, '50+': 0}
            for sl in sl_values:
                if sl < 20:
                    buckets['<20'] += 1
                elif sl < 30:
                    buckets['20-30'] += 1
                elif sl < 40:
                    buckets['30-40'] += 1
                elif sl < 50:
                    buckets['40-50'] += 1
                else:
                    buckets['50+'] += 1

            total = len(sl_values)
            for bucket, count in buckets.items():
                pct = count / total * 100
                bar = '#' * int(pct / 2)
                print(f"    {bucket:>6}: {count:>3} ({pct:>5.1f}%) {bar}")

    # Final recommendation
    print(f"\n{'='*70}")
    print("RECOMMENDATION")
    print(f"{'='*70}")

    # Find best config by total pips
    best_pips_name = None
    best_pips_value = -999999
    for name, s in configs_stats.items():
        if s['total_pips'] > best_pips_value:
            best_pips_value = s['total_pips']
            best_pips_name = name

    # Find best config by profit factor
    best_pf_name = None
    best_pf_value = 0
    for name, s in configs_stats.items():
        if s['profit_factor'] > best_pf_value:
            best_pf_value = s['profit_factor']
            best_pf_name = name

    # Find best config by win rate
    best_wr_name = None
    best_wr_value = 0
    for name, s in configs_stats.items():
        if s['win_rate'] > best_wr_value:
            best_wr_value = s['win_rate']
            best_wr_name = name

    print(f"\n  Best by Total Pips:    {best_pips_name} ({best_pips_value:.1f} pips)")
    print(f"  Best by Profit Factor: {best_pf_name} ({best_pf_value:.2f})")
    print(f"  Best by Win Rate:      {best_wr_name} ({best_wr_value:.1f}%)")

    # Improvement over baseline
    if baseline_stats:
        print(f"\n  vs Fixed 20/20 Baseline:")
        for name in [c['name'] for c in CONFIGS]:
            if name in configs_stats:
                s = configs_stats[name]
                wr_diff = s['win_rate'] - baseline_stats['win_rate']
                pips_diff = s['total_pips'] - baseline_stats['total_pips']
                pf_diff = s['profit_factor'] - baseline_stats['profit_factor']
                print(f"    {name}: WR {wr_diff:+.1f}%, Pips {pips_diff:+.1f}, PF {pf_diff:+.2f}")

    return baseline_trades, all_config_trades


def main():
    parser = argparse.ArgumentParser(description='ATR SL Configuration Backtest')
    parser.add_argument('--days', type=int, default=90, help='Number of days to backtest')

    args = parser.parse_args()

    backtest_atr_configurations(args.days)


if __name__ == '__main__':
    main()