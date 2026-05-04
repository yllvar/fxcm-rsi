#!/usr/bin/env python3
"""
Backtest: ATR-based SL vs Fixed 20-pip SL
===========================================

Purpose: Quantify the difference between ATR-based SL and fixed 20-pip SL.

Tests:
1. Fixed 20/20 TP/SL (current strategy)
2. ATR-based SL with fixed 20-pip TP (1.5x ATR SL)
3. ATR-based SL with ATR-based TP (1.5x ATR SL, 1x ATR TP)
4. ATR-based SL with trailing stop (1.5x ATR SL, then trail)

Signal logic: Hybrid Approach (Price action + RSI + DI)

Usage:
    python backtest_atr_sl.py --days 90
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

ATR_PERIOD = 14
ATR_SL_MULT = 1.5
ATR_TP_MULT = 1.0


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


def simulate_trade_fixed(entry_price, direction, df_future, tp_pips, sl_pips, pip_mult):
    """Simulate trade with fixed TP/SL pips."""
    if direction == 'LONG':
        tp_price = entry_price + (tp_pips * pip_mult)
        sl_price = entry_price - (sl_pips * pip_mult)
    else:
        tp_price = entry_price - (tp_pips * pip_mult)
        sl_price = entry_price + (sl_pips * pip_mult)

    for i, row in df_future.iterrows():
        if direction == 'LONG':
            if row['High'] >= tp_price:
                return 'TP', tp_pips, tp_pips
            elif row['Low'] <= sl_price:
                return 'SL', -sl_pips, -sl_pips
        else:
            if row['Low'] <= tp_price:
                return 'TP', tp_pips, tp_pips
            elif row['High'] >= sl_price:
                return 'SL', -sl_pips, -sl_pips

    return 'OPEN', 0, 0


def simulate_trade_atr(entry_price, direction, df_future, atr_value, pip_mult, tp_pips_fixed=20):
    """Simulate trade with ATR-based SL and fixed TP."""
    sl_distance = ATR_SL_MULT * atr_value
    sl_pips = sl_distance / pip_mult

    if direction == 'LONG':
        tp_price = entry_price + (tp_pips_fixed * pip_mult)
        sl_price = entry_price - sl_distance
    else:
        tp_price = entry_price - (tp_pips_fixed * pip_mult)
        sl_price = entry_price + sl_distance

    for i, row in df_future.iterrows():
        if direction == 'LONG':
            if row['High'] >= tp_price:
                return 'TP', tp_pips_fixed, sl_pips
            elif row['Low'] <= sl_price:
                return 'SL', -sl_pips, -sl_pips
        else:
            if row['Low'] <= tp_price:
                return 'TP', tp_pips_fixed, sl_pips
            elif row['High'] >= sl_price:
                return 'SL', -sl_pips, -sl_pips

    return 'OPEN', 0, 0


def simulate_trade_atr_atr_tp(entry_price, direction, df_future, atr_value, pip_mult):
    """Simulate trade with ATR-based SL and ATR-based TP (1.5x ATR SL, 1x ATR TP)."""
    sl_distance = ATR_SL_MULT * atr_value
    tp_distance = ATR_TP_MULT * atr_value
    sl_pips = sl_distance / pip_mult
    tp_pips = tp_distance / pip_mult

    if direction == 'LONG':
        tp_price = entry_price + tp_distance
        sl_price = entry_price - sl_distance
    else:
        tp_price = entry_price - tp_distance
        sl_price = entry_price + sl_distance

    for i, row in df_future.iterrows():
        if direction == 'LONG':
            if row['High'] >= tp_price:
                return 'TP', tp_pips, sl_pips
            elif row['Low'] <= sl_price:
                return 'SL', -sl_pips, -sl_pips
        else:
            if row['Low'] <= tp_price:
                return 'TP', tp_pips, sl_pips
            elif row['High'] >= sl_price:
                return 'SL', -sl_pips, -sl_pips

    return 'OPEN', 0, 0


def simulate_trade_atr_trailing(entry_price, direction, df_future, atr_value, pip_mult,
                                 trail_activate_pips=15, trail_stop_pips=5, tp_pips_fixed=20):
    """
    Simulate trade with ATR-based initial SL + trailing stop.
    1. Initial SL = 1.5x ATR from entry
    2. When profit reaches trail_activate_pips, move SL to entry + trail_stop_pips
    3. TP = fixed 20 pips
    """
    sl_distance = ATR_SL_MULT * atr_value
    sl_pips_initial = sl_distance / pip_mult

    if direction == 'LONG':
        tp_price = entry_price + (tp_pips_fixed * pip_mult)
        sl_price_initial = entry_price - sl_distance
        trail_activate_price = entry_price + (trail_activate_pips * pip_mult)
        trail_stop_price = entry_price + (trail_stop_pips * pip_mult)
    else:
        tp_price = entry_price - (tp_pips_fixed * pip_mult)
        sl_price_initial = entry_price + sl_distance
        trail_activate_price = entry_price - (trail_activate_pips * pip_mult)
        trail_stop_price = entry_price - (trail_stop_pips * pip_mult)

    current_sl = sl_price_initial
    trailing_activated = False

    for i, row in df_future.iterrows():
        if direction == 'LONG':
            if row['High'] >= tp_price:
                return 'TP', tp_pips_fixed, sl_pips_initial
            elif row['Low'] <= current_sl:
                if trailing_activated:
                    pips_result = trail_stop_pips
                    return 'TRAIL_EXIT', trail_stop_pips, sl_pips_initial
                else:
                    return 'SL', -sl_pips_initial, -sl_pips_initial
            if row['High'] >= trail_activate_price:
                trailing_activated = True
                current_sl = trail_stop_price
        else:
            if row['Low'] <= tp_price:
                return 'TP', tp_pips_fixed, sl_pips_initial
            elif row['High'] >= current_sl:
                if trailing_activated:
                    return 'TRAIL_EXIT', trail_stop_pips, sl_pips_initial
                else:
                    return 'SL', -sl_pips_initial, -sl_pips_initial
            if row['Low'] <= trail_activate_price:
                trailing_activated = True
                current_sl = trail_stop_price

    return 'OPEN', 0, 0


def backtest_atr_sl(days=90):
    print(f"\n{'='*70}")
    print(f"ATR-BASED SL vs FIXED 20-PIP SL BACKTEST")
    print(f"Days: {days}")
    print(f"Pairs: {PAIRS}")
    print(f"{'='*70}\n")

    print("STRATEGIES:")
    print("  1. Fixed 20/20 TP/SL (current)")
    print("  2. ATR 1.5x SL / Fixed 20 TP")
    print("  3. ATR 1.5x SL / ATR 1x TP")
    print("  4. ATR 1.5x SL / Fixed 20 TP / Trailing (activate +15, stop +5)")
    print()

    all_trades = {1: [], 2: [], 3: [], 4: []}

    with ForexConnect() as fx:
        fx.login(os.environ.get('FXCM_USER_ID', 'D103537483'),
                 os.environ.get('FXCM_PASSWORD', 'gUy7p'),
                 os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp'),
                 os.environ.get('FXCM_CONNECTION', 'Demo'))

        for instrument in PAIRS:
            print(f"\nProcessing {instrument}...")

            pip_mult = PAIRS_CONFIG.get(instrument, {}).get('pip_mult', 0.01)

            end_date = datetime.now()
            start_date = end_date - timedelta(days=days)

            history = fx.get_history(instrument, 'H1', start_date, end_date)

            if history is None or len(history) < 100:
                print(f"  ERROR: Not enough data")
                continue

            df = pd.DataFrame(history)
            df['datetime'] = pd.to_datetime(df['Date'])
            df.set_index('datetime', inplace=True)
            df = df.sort_index()
            df = df.rename(columns={
                'BidClose': 'Close',
                'BidOpen': 'Open',
                'BidHigh': 'High',
                'BidLow': 'Low'
            })

            print(f"  Got {len(df)} H1 bars")

            df = calculate_rsi(df, RSI_PERIOD)
            df = calculate_adx_di(df, 14)
            df = calculate_swing_points(df, SWING_LOOKBACK)

            # Calculate ATR for SL sizing
            tr1 = df['High'] - df['Low']
            tr2 = abs(df['High'] - df['Close'].shift())
            tr3 = abs(df['Low'] - df['Close'].shift())
            tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
            df['ATR'] = tr.rolling(window=ATR_PERIOD).mean()

            for i in range(50, len(df) - 10):
                current_bar = df.iloc[i]
                future_bars = df.iloc[i+1:i+11]

                rsi = current_bar.get('RSI', np.nan)
                plus_di = current_bar.get('PLUS_DI', 0)
                minus_di = current_bar.get('MINUS_DI', 0)
                current_price = current_bar['Close']
                atr_value = current_bar.get('ATR', np.nan)

                if pd.isna(rsi) or pd.isna(atr_value) or atr_value == 0:
                    continue

                swing_high, _ = get_recent_swing(df.iloc[:i], 'high', 20)
                swing_low, _ = get_recent_swing(df.iloc[:i], 'low', 20)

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
                    atr_pips = atr_value / pip_mult

                    # Strategy 1: Fixed 20/20
                    outcome1, pips1, _ = simulate_trade_fixed(
                        current_price, signal, future_bars, 20, 20, pip_mult)

                    # Strategy 2: ATR 1.5x SL / Fixed 20 TP
                    outcome2, pips2, sl_pips2 = simulate_trade_atr(
                        current_price, signal, future_bars, atr_value, pip_mult, tp_pips_fixed=20)

                    # Strategy 3: ATR 1.5x SL / ATR 1x TP
                    outcome3, pips3, sl_pips3 = simulate_trade_atr_atr_tp(
                        current_price, signal, future_bars, atr_value, pip_mult)

                    # Strategy 4: ATR 1.5x SL / Fixed 20 TP / Trailing
                    outcome4, pips4, sl_pips4 = simulate_trade_atr_trailing(
                        current_price, signal, future_bars, atr_value, pip_mult)

                    trade_data = {
                        'instrument': instrument,
                        'time': df.index[i],
                        'direction': signal,
                        'entry_price': current_price,
                        'entry_distance': entry_distance,
                        'rsi': rsi,
                        'atr': atr_value,
                        'atr_pips': atr_pips,
                        'plus_di': plus_di,
                        'minus_di': minus_di,
                    }

                    all_trades[1].append({**trade_data,
                        'outcome': outcome1, 'pips': pips1, 'sl_pips': 20})

                    all_trades[2].append({**trade_data,
                        'outcome': outcome2, 'pips': pips2, 'sl_pips': sl_pips2})

                    all_trades[3].append({**trade_data,
                        'outcome': outcome3, 'pips': pips3, 'sl_pips': sl_pips3})

                    all_trades[4].append({**trade_data,
                        'outcome': outcome4, 'pips': pips4, 'sl_pips': sl_pips4})

        fx.logout()

    # Print results
    strategy_names = {
        1: "Fixed 20/20 TP/SL",
        2: "ATR 1.5x SL / Fixed 20 TP",
        3: "ATR 1.5x SL / ATR 1x TP",
        4: "ATR 1.5x SL / Fixed 20 TP / Trail",
    }

    print(f"\n{'='*70}")
    print("COMPREHENSIVE RESULTS")
    print(f"{'='*70}")

    detailed_results = {}

    for strat_id, trades in all_trades.items():
        if not trades:
            continue

        completed = [t for t in trades if t['outcome'] in ['TP', 'SL', 'TRAIL_EXIT']]
        wins = [t for t in completed if t['pips'] > 0]
        losses = [t for t in completed if t['pips'] < 0]
        total = len(completed)
        win_rate = (len(wins) / total * 100) if total > 0 else 0
        total_pips = sum(t['pips'] for t in completed)
        avg_pips = total_pips / total if total > 0 else 0
        avg_sl = sum(abs(t['sl_pips']) for t in completed) / total if total > 0 else 0
        avg_win = np.mean([t['pips'] for t in wins]) if wins else 0
        avg_loss = np.mean([abs(t['pips']) for t in losses]) if losses else 0
        risk_reward = avg_win / avg_loss if avg_loss > 0 else 0
        profit_factor = (sum(t['pips'] for t in wins) / abs(sum(t['pips'] for t in losses))) if losses and sum(t['pips'] for t in losses) != 0 else 0

        # Per-instrument breakdown
        per_instrument = {}
        for inst in PAIRS:
            inst_trades = [t for t in completed if t['instrument'] == inst]
            if inst_trades:
                inst_wins = len([t for t in inst_trades if t['pips'] > 0])
                inst_total = len(inst_trades)
                inst_wr = (inst_wins / inst_total * 100) if inst_total > 0 else 0
                inst_pips = sum(t['pips'] for t in inst_trades)
                per_instrument[inst] = {
                    'trades': inst_total,
                    'win_rate': inst_wr,
                    'total_pips': inst_pips,
                }

        # SL distribution
        sl_ranges = {'<25': 0, '25-35': 0, '35-50': 0, '>50': 0}
        for t in completed:
            sl = abs(t['sl_pips'])
            if sl < 25:
                sl_ranges['<25'] += 1
            elif sl < 35:
                sl_ranges['25-35'] += 1
            elif sl < 50:
                sl_ranges['35-50'] += 1
            else:
                sl_ranges['>50'] += 1

        detailed_results[strat_id] = {
            'name': strategy_names[strat_id],
            'total_trades': total,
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
            'per_instrument': per_instrument,
            'sl_ranges': sl_ranges,
        }

    for strat_id, r in detailed_results.items():
        print(f"\n{'='*70}")
        print(f"STRATEGY {strat_id}: {r['name']}")
        print(f"{'='*70}")
        print(f"  Total Trades: {r['total_trades']}")
        print(f"  Wins: {r['wins']} | Losses: {r['losses']}")
        print(f"  Win Rate: {r['win_rate']:.1f}%")
        print(f"  Total Pips: {r['total_pips']:.1f}")
        print(f"  Avg Pips/Trade: {r['avg_pips']:.1f}")
        print(f"  Avg SL Distance: {r['avg_sl']:.1f} pips")
        print(f"  Avg Win: {r['avg_win']:.1f} pips")
        print(f"  Avg Loss: {r['avg_loss']:.1f} pips")
        print(f"  Risk/Reward: {r['risk_reward']:.2f}")
        print(f"  Profit Factor: {r['profit_factor']:.2f}")

        print(f"\n  SL Distribution (ATR-based only):")
        for rng, cnt in r['sl_ranges'].items():
            pct = (cnt / r['total_trades'] * 100) if r['total_trades'] > 0 else 0
            print(f"    {rng} pips: {cnt} ({pct:.0f}%)")

        print(f"\n  Per Instrument:")
        for inst, data in r['per_instrument'].items():
            print(f"    {inst}: {data['trades']} trades, {data['win_rate']:.1f}% WR, {data['total_pips']:.1f} pips")

    # Head-to-head comparison
    if 1 in detailed_results and 2 in detailed_results:
        print(f"\n{'='*70}")
        print("HEAD-TO-HEAD: Fixed 20/20 vs ATR 1.5x SL")
        print(f"{'='*70}")

        r1 = detailed_results[1]
        r2 = detailed_results[2]

        print(f"\n{'Metric':<25} {'Fixed 20/20':>15} {'ATR 1.5x SL':>15} {'Difference':>15}")
        print("-" * 70)
        print(f"{'Win Rate':<25} {r1['win_rate']:>14.1f}% {r2['win_rate']:>14.1f}% {r2['win_rate']-r1['win_rate']:>+14.1f}%")
        print(f"{'Total Pips':<25} {r1['total_pips']:>15.1f} {r2['total_pips']:>15.1f} {r2['total_pips']-r1['total_pips']:>+15.1f}")
        print(f"{'Avg Pips/Trade':<25} {r1['avg_pips']:>15.1f} {r2['avg_pips']:>15.1f} {r2['avg_pips']-r1['avg_pips']:>+15.1f}")
        print(f"{'Avg SL Distance':<25} {r1['avg_sl']:>15.1f} {r2['avg_sl']:>15.1f} {r2['avg_sl']-r1['avg_sl']:>+15.1f}")
        print(f"{'Risk/Reward':<25} {r1['risk_reward']:>15.2f} {r2['risk_reward']:>15.2f} {r2['risk_reward']-r1['risk_reward']:>+15.2f}")
        print(f"{'Profit Factor':<25} {r1['profit_factor']:>15.2f} {r2['profit_factor']:>15.2f} {r2['profit_factor']-r1['profit_factor']:>+15.2f}")

        trades_fixed = [t for t in all_trades[1] if t['outcome'] in ['TP', 'SL']]
        trades_atr = [t for t in all_trades[2] if t['outcome'] in ['TP', 'SL']]

        sl_became_tp = 0
        sl_stayed_sl = 0
        tp_became_sl = 0

        min_len = min(len(trades_fixed), len(trades_atr))
        for i in range(min_len):
            if trades_fixed[i]['outcome'] == 'SL' and trades_atr[i]['outcome'] == 'TP':
                sl_became_tp += 1
            elif trades_fixed[i]['outcome'] == 'SL' and trades_atr[i]['outcome'] == 'SL':
                sl_stayed_sl += 1
            elif trades_fixed[i]['outcome'] == 'TP' and trades_atr[i]['outcome'] == 'SL':
                tp_became_sl += 1

        print(f"\nTrade Outcome Transitions (Fixed → ATR):")
        total_compared = min_len
        if total_compared > 0:
            print(f"  Trades compared:       {total_compared}")
            print(f"  SL → TP (rescued):    {sl_became_tp} trades ({sl_became_tp/total_compared*100:.1f}%)")
            print(f"  SL → SL (still lost):  {sl_stayed_sl} trades ({sl_stayed_sl/total_compared*100:.1f}%)")
            print(f"  TP → SL (worsened):    {tp_became_sl} trades ({tp_became_sl/total_compared*100:.1f}%)")
        else:
            print(f"  No trades to compare")

        net_change = (sl_became_tp * 20) - (tp_became_sl * 20)
        print(f"\n  Net Pips Impact: {net_change:+.0f} pips")

    # Compare all 4 strategies
    print(f"\n{'='*70}")
    print("ALL STRATEGIES COMPARISON")
    print(f"{'='*70}")
    print(f"\n{'Strategy':<35} {'Trades':>7} {'WR%':>7} {'Pips':>8} {'Avg':>7} {'RR':>6} {'PF':>6}")
    print("-" * 76)

    for strat_id in sorted(detailed_results.keys()):
        r = detailed_results[strat_id]
        print(f"{r['name']:<35} {r['total_trades']:>7} {r['win_rate']:>6.1f}% {r['total_pips']:>8.1f} {r['avg_pips']:>7.1f} {r['risk_reward']:>6.2f} {r['profit_factor']:>6.2f}")

    # Recommendation
    print(f"\n{'='*70}")
    print("RECOMMENDATION")
    print(f"{'='*70}")

    best_pips = max(detailed_results.values(), key=lambda x: x['total_pips'])
    best_wr = max(detailed_results.values(), key=lambda x: x['win_rate'])
    best_avg = max(detailed_results.values(), key=lambda x: x['avg_pips'])
    best_pf = max(detailed_results.values(), key=lambda x: x['profit_factor'])

    print(f"\n  Best Total Pips:    {best_pips['name']} ({best_pips['total_pips']:.1f} pips)")
    print(f"  Best Win Rate:      {best_wr['name']} ({best_wr['win_rate']:.1f}%)")
    print(f"  Best Avg Pips:     {best_avg['name']} ({best_avg['avg_pips']:.1f})")
    print(f"  Best Profit Factor: {best_pf['name']} ({best_pf['profit_factor']:.2f})")

    return all_trades, detailed_results


def main():
    parser = argparse.ArgumentParser(description='ATR-based SL vs Fixed SL Backtest')
    parser.add_argument('--days', type=int, default=90, help='Number of days to backtest')

    args = parser.parse_args()

    backtest_atr_sl(args.days)


if __name__ == '__main__':
    main()