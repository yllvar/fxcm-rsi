#!/usr/bin/env python3
"""
Backtest v3.4: Full 5-Year Simulation with Trailing Stop
=========================================================
Exact match to live trading v3.4:
- ADX-based regime detection
- Bar close confirmation
- Trailing stop (close 50% at +15 pips)
- Fibonacci levels + S/R

Usage:
    python backtest_v34_full.py --pairs EUR/JPY GBP/JPY AUD/JPY USD/CHF
"""

import argparse
import sys
import os
from datetime import datetime, timedelta
import pandas as pd
import numpy as np

from forexconnect import ForexConnect

PAIRS_CONFIG = {
    'EUR/JPY': {'pip_mult': 0.01},
    'GBP/JPY': {'pip_mult': 0.01},
    'AUD/JPY': {'pip_mult': 0.01},
    'USD/CHF': {'pip_mult': 0.0001},
}

RSI_PERIOD = 14
RSI_OVERSOLD = 30
RSI_OVERBOUGHT = 70
SMA_PERIOD = 20
TP_PIPS = 30
SL_PIPS = 10
TRAIL_ACTIVATE_PIPS = 15
TRAIL_CLOSE_PCT = 0.50

ADX_STRONG_TREND = 25
ADX_RANGE = 20
LEVEL_DISTANCE_PIPS = 25


def calculate_rsi(df, period=14):
    close_col = 'Close' if 'Close' in df.columns else 'BidClose'
    delta = df[close_col].diff()
    gain = delta.where(delta > 0, 0).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss
    df['RSI'] = 100 - (100 / (1 + rs))
    return df


def calculate_sma(df, period=20):
    close_col = 'Close' if 'Close' in df.columns else 'BidClose'
    df['SMA'] = df[close_col].rolling(window=period).mean()
    return df


def calculate_adx(df, period=14):
    close_col = 'Close' if 'Close' in df.columns else 'BidClose'
    high_col = 'High' if 'High' in df.columns else 'BidHigh'
    low_col = 'Low' if 'Low' in df.columns else 'BidLow'
    
    high = df[high_col]
    low = df[low_col]
    close = df[close_col]
    
    plus_dm = high.diff()
    minus_dm = -low.diff()
    
    plus_dm = plus_dm.where(plus_dm > 0, 0)
    minus_dm = minus_dm.where(minus_dm > 0, 0)
    
    tr1 = high - low
    tr2 = abs(high - close.shift())
    tr3 = abs(low - close.shift())
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    
    atr = tr.rolling(window=period).mean()
    
    plus_di = 100 * (plus_dm.rolling(window=period).mean() / atr)
    minus_di = 100 * (minus_dm.rolling(window=period).mean() / atr)
    
    dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di)
    adx = dx.rolling(window=period).mean()
    
    df['ADX'] = adx
    return df


def find_swing_levels(df, lookback=10):
    if df is None or len(df) < lookback * 2:
        return [], []
    
    high_col = 'High' if 'High' in df.columns else 'BidHigh'
    low_col = 'Low' if 'Low' in df.columns else 'BidLow'
    
    highs = df[high_col].values
    lows = df[low_col].values
    
    support = []
    resistance = []
    
    for i in range(lookback, len(df) - lookback):
        if all(highs[i] >= highs[i-j] for j in range(1, lookback+1)) and \
           all(highs[i] >= highs[i+j] for j in range(1, lookback+1)):
            resistance.append(highs[i])
        
        if all(lows[i] <= lows[i-j] for j in range(1, lookback+1)) and \
           all(lows[i] <= lows[i+j] for j in range(1, lookback+1)):
            support.append(lows[i])
    
    return support, resistance


def calculate_fibonacci(df, lookback=50):
    if df is None or len(df) < lookback:
        return [], []
    
    high_col = 'High' if 'High' in df.columns else 'BidHigh'
    low_col = 'Low' if 'Low' in df.columns else 'BidLow'
    
    recent = df.tail(lookback)
    swing_high = recent[high_col].max()
    swing_low = recent[low_col].min()
    
    diff = swing_high - swing_low
    if diff == 0:
        return [], []
    
    fib_ratios = [0.236, 0.382, 0.5, 0.618, 0.786]
    
    support = [swing_high - r * diff for r in fib_ratios]
    resistance = [swing_low + r * diff for r in fib_ratios]
    
    return support, resistance


def get_levels(df, pip_mult):
    support, resistance = find_swing_levels(df.tail(60), 10)
    fib_support, fib_resistance = calculate_fibonacci(df.tail(50), 50)
    
    all_support = support + fib_support
    all_resistance = resistance + fib_resistance
    
    return {'support': all_support, 'resistance': all_resistance}


def get_h4_trend(df, periods=3):
    if df is None or len(df) < periods + 5:
        return 'NEUTRAL'
    
    df = calculate_sma(df, SMA_PERIOD)
    recent = df.tail(periods)
    close_col = 'Close' if 'Close' in df.columns else 'BidClose'
    sma_col = 'SMA'
    
    if all(recent[close_col] > recent[sma_col]):
        return 'UP'
    elif all(recent[close_col] < recent[sma_col]):
        return 'DOWN'
    else:
        return 'NEUTRAL'


def check_level_proximity(levels, current_price, direction, pip_mult):
    max_distance = LEVEL_DISTANCE_PIPS
    
    if direction == 'LONG':
        for support in levels['support']:
            distance = (current_price - support) * (1/pip_mult)
            if 0 <= distance <= max_distance:
                return True, distance
        for resistance in levels['resistance']:
            distance = (current_price - resistance) * (1/pip_mult)
            if -max_distance <= distance < 0:
                return True, distance
    else:
        for resistance in levels['resistance']:
            distance = (resistance - current_price) * (1/pip_mult)
            if 0 <= distance <= max_distance:
                return True, distance
        for support in levels['support']:
            distance = (support - current_price) * (1/pip_mult)
            if -max_distance <= distance < 0:
                return True, distance
    
    return False, float('inf')


def run_backtest(instrument, start_date, end_date):
    print(f"\n{'='*70}")
    print(f"BACKTEST v3.4: {instrument} | {start_date} to {end_date}")
    print(f"{'='*70}")
    
    fx = ForexConnect()
    fx.login(user_id='D103537483', password='gUy7p', 
             url='www.fxcorporate.com/Hosts.jsp', connection='Demo')
    
    results = {
        'trades': [],
        'wins': 0,
        'losses': 0,
        'total_pips': 0,
        'trailing_activations': 0,
    }
    
    date_to = datetime.strptime(end_date, '%Y-%m-%d')
    date_from = datetime.strptime(start_date, '%Y-%m-%d')
    
    h4_data = fx.get_history(instrument=instrument, timeframe='H4', 
                             date_from=date_from, date_to=date_to)
    
    df = pd.DataFrame(h4_data)
    df['datetime'] = pd.to_datetime(df['Date'])
    df.set_index('datetime', inplace=True)
    df = df.sort_index()
    df = df.rename(columns={'BidClose': 'Close', 'BidOpen': 'Open', 
                           'BidHigh': 'High', 'BidLow': 'Low'})
    
    if len(df) < 100:
        print(f"Insufficient data for {instrument}")
        return None
    
    df = calculate_rsi(df, RSI_PERIOD)
    df = calculate_adx(df, 14)
    df = calculate_sma(df, SMA_PERIOD)
    
    pip_mult = PAIRS_CONFIG.get(instrument, {}).get('pip_mult', 0.0001)
    
    print(f"Total H4 bars: {len(df)}")
    
    regime_stats = {'TREND': 0, 'RANGE': 0, 'TRANSITION': 0}
    
    for i in range(50, len(df) - 1):
        previous = df.iloc[i-1]
        current_bar = df.iloc[i]
        
        current_price = float(previous['Close'])
        rsi_value = previous['RSI']
        adx_value = previous['ADX'] if not pd.isna(previous['ADX']) else 0
        
        if pd.isna(rsi_value) or pd.isna(adx_value):
            continue
        
        h4_trend = get_h4_trend(df.iloc[:i+1], 3)
        
        if adx_value >= ADX_STRONG_TREND:
            regime = 'TREND'
            regime_stats['TREND'] += 1
        elif adx_value <= ADX_RANGE:
            regime = 'RANGE'
            regime_stats['RANGE'] += 1
        else:
            regime = 'TRANSITION'
            regime_stats['TRANSITION'] += 1
            continue
        
        levels = get_levels(df.iloc[:i+1], pip_mult)
        signal = None
        
        if regime == 'TREND':
            if h4_trend == 'UP':
                is_near, _ = check_level_proximity(levels, current_price, 'LONG', pip_mult)
                if is_near:
                    signal = 'LONG'
            elif h4_trend == 'DOWN':
                is_near, _ = check_level_proximity(levels, current_price, 'SHORT', pip_mult)
                if is_near:
                    signal = 'SHORT'
        
        elif regime == 'RANGE':
            if rsi_value < RSI_OVERSOLD:
                is_near, _ = check_level_proximity(levels, current_price, 'LONG', pip_mult)
                if is_near:
                    signal = 'LONG'
            elif rsi_value > RSI_OVERBOUGHT:
                is_near, _ = check_level_proximity(levels, current_price, 'SHORT', pip_mult)
                if is_near:
                    signal = 'SHORT'
        
        if signal is None:
            continue
        
        entry_price = current_price
        
        if signal == 'LONG':
            tp = entry_price + (TP_PIPS * pip_mult)
            sl = entry_price - (SL_PIPS * pip_mult)
        else:
            tp = entry_price - (TP_PIPS * pip_mult)
            sl = entry_price + (SL_PIPS * pip_mult)
        
        future = df.iloc[i+1:i+60]
        
        position_closed = False
        exit_price = None
        exit_reason = None
        trailing_triggered = False
        
        for j, (idx, future_bar) in enumerate(future.iterrows()):
            high = future_bar['High']
            low = future_bar['Low']
            close = future_bar['Close']
            
            if signal == 'LONG':
                if high >= tp:
                    exit_price = tp
                    exit_reason = 'TP'
                    position_closed = True
                    break
                elif low <= sl:
                    exit_price = sl
                    exit_reason = 'SL'
                    position_closed = True
                    break
                
                if not trailing_triggered:
                    profit_pips = (close - entry_price) * (1/pip_mult)
                    if profit_pips >= TRAIL_ACTIVATE_PIPS:
                        trailing_triggered = True
                        results['trailing_activations'] += 1
                        
                        half_tp = entry_price + (15 * pip_mult)
                        remaining_tp = tp
                        
                        if close >= half_tp:
                            exit_price = half_tp
                            exit_reason = 'TRAIL_HALF'
                            position_closed = True
                            break
            else:
                if low <= tp:
                    exit_price = tp
                    exit_reason = 'TP'
                    position_closed = True
                    break
                elif high >= sl:
                    exit_price = sl
                    exit_reason = 'SL'
                    position_closed = True
                    break
                
                if not trailing_triggered:
                    profit_pips = (entry_price - close) * (1/pip_mult)
                    if profit_pips >= TRAIL_ACTIVATE_PIPS:
                        trailing_triggered = True
                        results['trailing_activations'] += 1
                        
                        half_tp = entry_price - (15 * pip_mult)
                        remaining_tp = tp
                        
                        if close <= half_tp:
                            exit_price = half_tp
                            exit_reason = 'TRAIL_HALF'
                            position_closed = True
                            break
        
        if not position_closed:
            exit_price = df.iloc[-1]['Close']
            exit_reason = 'HOLD'
        
        if signal == 'LONG':
            pips = (exit_price - entry_price) * (1/pip_mult)
        else:
            pips = (entry_price - exit_price) * (1/pip_mult)
        
        results['trades'].append({
            'date': previous.name,
            'signal': signal,
            'entry': entry_price,
            'exit': exit_price,
            'pips': pips,
            'reason': exit_reason,
            'regime': regime,
            'adx': adx_value,
            'rsi': rsi_value,
            'h4_trend': h4_trend
        })
        
        if pips > 0:
            results['wins'] += 1
        else:
            results['losses'] += 1
        
        results['total_pips'] += pips
    
    fx.logout()
    
    results['regime_stats'] = regime_stats
    
    return results


def print_results(results, instrument):
    if not results or not results['trades']:
        print(f"No trades generated for {instrument}")
        return
    
    trades = results['trades']
    total = len(trades)
    wins = results['wins']
    losses = results['losses']
    win_rate = (wins / total * 100) if total > 0 else 0
    avg_pips = results['total_pips'] / total if total > 0 else 0
    
    regime_stats = results.get('regime_stats', {})
    trail_count = results.get('trailing_activations', 0)
    
    print(f"\n{'='*70}")
    print(f"RESULTS: {instrument}")
    print(f"{'='*70}")
    print(f"Total Trades: {total}")
    print(f"Wins: {wins} | Losses: {losses}")
    print(f"Win Rate: {win_rate:.1f}%")
    print(f"Total Pips: {results['total_pips']:+,.1f}")
    print(f"Avg Pips/Trade: {avg_pips:+,.2f}")
    print(f"Trailing Activations: {trail_count}")
    print(f"\nRegime Distribution: TREND={regime_stats.get('TREND',0)}, RANGE={regime_stats.get('RANGE',0)}, TRANS={regime_stats.get('TRANSITION',0)}")
    print(f"{'='*70}")
    
    wins_list = [t for t in trades if t['pips'] > 0]
    losses_list = [t for t in trades if t['pips'] <= 0]
    
    if wins_list:
        avg_win = sum(t['pips'] for t in wins_list) / len(wins_list)
        print(f"Avg Win: {avg_win:+.2f} pips | Max: {max(t['pips'] for t in wins_list):+.2f}")
    
    if losses_list:
        avg_loss = sum(t['pips'] for t in losses_list) / len(losses_list)
        print(f"Avg Loss: {avg_loss:.2f} pips | Max: {min(t['pips'] for t in losses_list):.2f}")
    
    print(f"\nBy Regime:")
    regimes = {}
    for t in trades:
        r = t['regime']
        if r not in regimes:
            regimes[r] = {'wins': 0, 'losses': 0, 'pips': 0}
        if t['pips'] > 0:
            regimes[r]['wins'] += 1
        else:
            regimes[r]['losses'] += 1
        regimes[r]['pips'] += t['pips']
    
    for r, stats in regimes.items():
        wr = stats['wins'] / (stats['wins'] + stats['losses']) * 100 if (stats['wins'] + stats['losses']) > 0 else 0
        print(f"  {r}: {stats['wins']}W/{stats['losses']}L ({wr:.1f}% WR) | {stats['pips']:+,.1f} pips")
    
    print(f"\nRecent Trades (last 5):")
    for t in trades[-5:]:
        print(f"  {t['date'].strftime('%Y-%m-%d %H:%M')} | {t['signal']:5s} | {t['regime']:8s} | ADX:{t['adx']:5.1f} | {t['pips']:+7.1f} pips | {t['reason']}")


def main():
    parser = argparse.ArgumentParser(description='Backtest v3.4 with trailing stop')
    parser.add_argument('--start', default='2020-01-01', help='Start date')
    parser.add_argument('--end', default='2025-01-01', help='End date')
    parser.add_argument('--pairs', nargs='+', default=['EUR/JPY', 'GBP/JPY', 'AUD/JPY', 'USD/CHF'],
                        help='Pairs to test')
    
    args = parser.parse_args()
    
    print(f"\n{'='*70}")
    print(f"BACKTEST v3.4 - FULL 5 YEAR WITH TRAILING STOP")
    print(f"Parameters: ADX>{ADX_STRONG_TREND} (trend), ADX<{ADX_RANGE} (range)")
    print(f"TP={TP_PIPS}pips, SL={SL_PIPS}pips, Trail@+{TRAIL_ACTIVATE_PIPS}pips (50%)")
    print(f"{'='*70}")
    
    all_results = {}
    
    for pair in args.pairs:
        try:
            results = run_backtest(pair, args.start, args.end)
            if results:
                all_results[pair] = results
                print_results(results, pair)
        except Exception as e:
            print(f"Error testing {pair}: {e}")
            import traceback
            traceback.print_exc()
    
    if all_results:
        total_trades = sum(len(r['trades']) for r in all_results.values())
        total_wins = sum(r['wins'] for r in all_results.values())
        total_losses = sum(r['losses'] for r in all_results.values())
        total_pips = sum(r['total_pips'] for r in all_results.values())
        
        overall_wr = (total_wins / total_trades * 100) if total_trades > 0 else 0
        avg_pips = total_pips / total_trades if total_trades > 0 else 0
        
        print(f"\n{'='*70}")
        print(f"OVERALL RESULTS (All Pairs)")
        print(f"{'='*70}")
        print(f"Total Trades: {total_trades}")
        print(f"Wins: {total_wins} | Losses: {total_losses}")
        print(f"Overall Win Rate: {overall_wr:.1f}%")
        print(f"Total Pips: {total_pips:+,.1f}")
        print(f"Avg Pips/Trade: {avg_pips:+,.2f}")
        
        print(f"\nPer Pair Summary:")
        print(f"{'Pair':<12} {'Trades':>8} {'WR':>8} {'Pips':>12} {'Avg':>10}")
        print(f"{'-'*50}")
        for pair, r in all_results.items():
            pair_wr = r['wins'] / len(r['trades']) * 100 if len(r['trades']) > 0 else 0
            pair_avg = r['total_pips'] / len(r['trades']) if len(r['trades']) > 0 else 0
            print(f"{pair:<12} {len(r['trades']):>8} {pair_wr:>7.1f}% {r['total_pips']:>+12,.1f} {pair_avg:>+10,.2f}")
        
        print(f"{'='*70}")


if __name__ == '__main__':
    main()