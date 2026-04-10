#!/usr/bin/env python3
"""
Test: High Volatility Strategy Adjustments
===========================================
Compares current v3.4 vs new parameters:
- Option 1: ADX TREND=40, RANGE=25 (vs current 25/20)
- Option 3: Volatility-based SL/TP (wider in high ADX)

Usage:
    python test_high_volatility.py --pairs EUR/JPY GBP/JPY AUD/JPY USD/CHF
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

ADX_STRONG_TREND = 25
ADX_RANGE = 20
LEVEL_DISTANCE_PIPS = 25

TRAIL_ACTIVATE_PIPS = 15
TRAIL_CLOSE_PCT = 0.50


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


def calculate_atr(df, period=14):
    close_col = 'Close' if 'Close' in df.columns else 'BidClose'
    high_col = 'High' if 'High' in df.columns else 'BidHigh'
    low_col = 'Low' if 'Low' in df.columns else 'BidLow'
    
    high = df[high_col]
    low = df[low_col]
    close = df[close_col]
    
    tr1 = high - low
    tr2 = abs(high - close.shift())
    tr3 = abs(low - close.shift())
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    df['ATR'] = tr.rolling(window=period).mean()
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
    return {'support': support + fib_support, 'resistance': resistance + fib_resistance}


def get_h4_trend(df, periods=3):
    if df is None or len(df) < periods + 5:
        return 'NEUTRAL'
    df = calculate_sma(df.copy(), SMA_PERIOD)
    recent = df.tail(periods)
    close_col = 'Close' if 'Close' in df.columns else 'BidClose'
    if all(recent[close_col] > recent['SMA']):
        return 'UP'
    elif all(recent[close_col] < recent['SMA']):
        return 'DOWN'
    return 'NEUTRAL'


def check_level_proximity(levels, current_price, direction, pip_mult, max_distance=25):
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


def run_backtest(instrument, start_date, end_date, config):
    """Run backtest with specific configuration"""
    ADX_TREND = config['ADX_TREND']
    ADX_RANGE = config['ADX_RANGE']
    TP_PIPS = config['TP_PIPS']
    SL_PIPS = config['SL_PIPS']
    USE_VOLATILITY = config.get('USE_VOLATILITY', False)
    
    fx = ForexConnect()
    fx.login(user_id='D103537483', password='gUy7p', 
             url='www.fxcorporate.com/Hosts.jsp', connection='Demo')
    
    results = {'trades': [], 'wins': 0, 'losses': 0, 'total_pips': 0, 'trailing_activations': 0}
    
    date_to = datetime.strptime(end_date, '%Y-%m-%d')
    date_from = datetime.strptime(start_date, '%Y-%m-%d')
    
    h4_data = fx.get_history(instrument=instrument, timeframe='H4', 
                             date_from=date_from, date_to=date_to)
    
    df = pd.DataFrame(h4_data)
    df['datetime'] = pd.to_datetime(df['Date'])
    df.set_index('datetime', inplace=True)
    df = df.sort_index()
    df = df.rename(columns={'BidClose': 'Close', 'BidOpen': 'Open', 'BidHigh': 'High', 'BidLow': 'Low'})
    
    if len(df) < 100:
        return None
    
    df = calculate_rsi(df, RSI_PERIOD)
    df = calculate_adx(df, 14)
    df = calculate_sma(df, SMA_PERIOD)
    df = calculate_atr(df, 14)
    
    pip_mult = PAIRS_CONFIG.get(instrument, {}).get('pip_mult', 0.0001)
    
    for i in range(50, len(df) - 1):
        previous = df.iloc[i-1]
        current_price = float(previous['Close'])
        rsi_value = previous['RSI']
        adx_value = previous['ADX'] if not pd.isna(previous['ADX']) else 0
        atr_value = previous['ATR'] if not pd.isna(previous['ATR']) else 0
        
        if pd.isna(rsi_value) or pd.isna(adx_value):
            continue
        
        h4_trend = get_h4_trend(df.iloc[:i+1], 3)
        
        if USE_VOLATILITY and adx_value > 40:
            tp_pips = 45
            sl_pips = 15
            level_distance = 35
        else:
            tp_pips = TP_PIPS
            sl_pips = SL_PIPS
            level_distance = LEVEL_DISTANCE_PIPS
        
        if adx_value >= ADX_TREND:
            regime = 'TREND'
        elif adx_value <= ADX_RANGE:
            regime = 'RANGE'
        else:
            continue
        
        levels = get_levels(df.iloc[:i+1], pip_mult)
        signal = None
        
        if regime == 'TREND':
            if h4_trend == 'UP':
                is_near, _ = check_level_proximity(levels, current_price, 'LONG', pip_mult, level_distance)
                if is_near:
                    signal = 'LONG'
            elif h4_trend == 'DOWN':
                is_near, _ = check_level_proximity(levels, current_price, 'SHORT', pip_mult, level_distance)
                if is_near:
                    signal = 'SHORT'
        
        elif regime == 'RANGE':
            if rsi_value < RSI_OVERSOLD:
                is_near, _ = check_level_proximity(levels, current_price, 'LONG', pip_mult, level_distance)
                if is_near:
                    signal = 'LONG'
            elif rsi_value > RSI_OVERBOUGHT:
                is_near, _ = check_level_proximity(levels, current_price, 'SHORT', pip_mult, level_distance)
                if is_near:
                    signal = 'SHORT'
        
        if signal is None:
            continue
        
        entry_price = current_price
        if signal == 'LONG':
            tp = entry_price + (tp_pips * pip_mult)
            sl = entry_price - (sl_pips * pip_mult)
        else:
            tp = entry_price - (tp_pips * pip_mult)
            sl = entry_price + (sl_pips * pip_mult)
        
        future = df.iloc[i+1:i+60]
        position_closed = False
        exit_price = None
        exit_reason = None
        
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
                
                profit_pips = (close - entry_price) * (1/pip_mult)
                if profit_pips >= TRAIL_ACTIVATE_PIPS and not position_closed:
                    results['trailing_activations'] += 1
                    half_tp = entry_price + (TRAIL_ACTIVATE_PIPS * pip_mult)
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
                
                profit_pips = (entry_price - close) * (1/pip_mult)
                if profit_pips >= TRAIL_ACTIVATE_PIPS and not position_closed:
                    results['trailing_activations'] += 1
                    half_tp = entry_price - (TRAIL_ACTIVATE_PIPS * pip_mult)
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
            'pips': pips,
            'reason': exit_reason,
            'regime': regime,
            'adx': adx_value,
            'rsi': rsi_value,
        })
        
        if pips > 0:
            results['wins'] += 1
        else:
            results['losses'] += 1
        results['total_pips'] += pips
    
    fx.logout()
    return results


def main():
    parser = argparse.ArgumentParser(description='Test high volatility adjustments')
    parser.add_argument('--start', default='2020-01-01', help='Start date')
    parser.add_argument('--end', default='2025-01-01', help='End date')
    parser.add_argument('--pairs', nargs='+', default=['EUR/JPY', 'GBP/JPY', 'AUD/JPY', 'USD/CHF'])
    args = parser.parse_args()
    
    configs = {
        'v3.4 (Baseline)': {
            'ADX_TREND': 25,
            'ADX_RANGE': 20,
            'TP_PIPS': 30,
            'SL_PIPS': 10,
            'USE_VOLATILITY': False,
        },
        'Option 1 (ADX 40/25)': {
            'ADX_TREND': 40,
            'ADX_RANGE': 25,
            'TP_PIPS': 30,
            'SL_PIPS': 10,
            'USE_VOLATILITY': False,
        },
        'Option 3 (Volatility)': {
            'ADX_TREND': 40,
            'ADX_RANGE': 25,
            'TP_PIPS': 30,
            'SL_PIPS': 10,
            'USE_VOLATILITY': True,
        },
    }
    
    print(f"\n{'='*80}")
    print(f"TESTING HIGH VOLATILITY STRATEGY ADJUSTMENTS")
    print(f"Period: {args.start} to {args.end}")
    print(f"{'='*80}\n")
    
    all_results = {}
    
    for pair in args.pairs:
        print(f"\n{'='*60}")
        print(f"Testing {pair}...")
        print(f"{'='*60}")
        
        pair_results = {}
        
        for config_name, config in configs.items():
            try:
                results = run_backtest(pair, args.start, args.end, config)
                if results and results['trades']:
                    total = len(results['trades'])
                    wins = results['wins']
                    wr = (wins / total * 100) if total > 0 else 0
                    pips = results['total_pips']
                    avg = pips / total if total > 0 else 0
                    
                    print(f"  {config_name}: {total} trades | WR: {wr:.1f}% | Pips: {pips:+,.0f} | Avg: {avg:+.2f}")
                    
                    pair_results[config_name] = results
                else:
                    print(f"  {config_name}: No trades generated")
            except Exception as e:
                print(f"  {config_name}: Error - {e}")
        
        if pair_results:
            all_results[pair] = pair_results
    
    print(f"\n\n{'='*80}")
    print("SUMMARY COMPARISON")
    print(f"{'='*80}")
    print(f"\n{'Config':<25} {'Total Trades':>12} {'Win Rate':>10} {'Total Pips':>14} {'Avg Pips':>10}")
    print(f"{'-'*75}")
    
    for config_name in configs.keys():
        total_trades = sum(len(r['trades']) for r in all_results.values() if config_name in r)
        total_wins = sum(r['wins'] for r in all_results.values() if config_name in r)
        total_pips = sum(r['total_pips'] for r in all_results.values() if config_name in r)
        
        if total_trades > 0:
            wr = total_wins / total_trades * 100
            avg = total_pips / total_trades
        else:
            wr = 0
            avg = 0
        
        print(f"{config_name:<25} {total_trades:>12} {wr:>9.1f}% {total_pips:>+14,.0f} {avg:>+10.2f}")
    
    print(f"\n{'='*80}")
    
    baseline_pips = sum(r['total_pips'] for r in all_results.values() if 'v3.4 (Baseline)' in r)
    option1_pips = sum(r['total_pips'] for r in all_results.values() if 'Option 1 (ADX 40/25)' in r)
    option3_pips = sum(r['total_pips'] for r in all_results.values() if 'Option 3 (Volatility)' in r)
    
    print(f"\nPip Difference from Baseline:")
    print(f"  Option 1 (ADX 40/25): {option1_pips - baseline_pips:+,.0f} pips")
    print(f"  Option 3 (Volatility): {option3_pips - baseline_pips:+,.0f} pips")


if __name__ == '__main__':
    main()