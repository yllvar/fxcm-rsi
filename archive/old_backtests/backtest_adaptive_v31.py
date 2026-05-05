#!/usr/bin/env python3
"""
Backtest: Adaptive Regime Strategy v3.1
======================================
Tests the latest live trading logic:
- ADX-based regime detection (TREND vs RANGE)
- S/R levels and Fibonacci confirmation
- Entry requires level proximity (within 25 pips)

Usage:
    python backtest_adaptive_v31.py --start 2024-01-01 --end 2025-01-01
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
    'NZD/USD': {'pip_mult': 0.0001},
    'USD/CHF': {'pip_mult': 0.0001},
}

RSI_PERIOD = 14
RSI_OVERSOLD = 30
RSI_OVERBOUGHT = 70
SMA_PERIOD = 20
TP_PIPS = 30
SL_PIPS = 10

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
    df['PLUS_DI'] = plus_di
    df['MINUS_DI'] = minus_di
    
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
    """Get all S/R and Fibonacci levels"""
    support, resistance = find_swing_levels(df.tail(60), 10)
    fib_support, fib_resistance = calculate_fibonacci(df.tail(50), 50)
    
    all_support = support + fib_support
    all_resistance = resistance + fib_resistance
    
    return {'support': all_support, 'resistance': all_resistance}


def check_level_proximity(levels, current_price, direction, pip_mult):
    """Check if price is near S/R or Fibonacci level"""
    max_distance = LEVEL_DISTANCE_PIPS
    
    if direction == 'LONG':
        for level in levels['support']:
            distance = (current_price - level) * (1/pip_mult)
            if 0 <= distance <= max_distance:
                return True, distance, level
    else:
        for level in levels['resistance']:
            distance = (level - current_price) * (1/pip_mult)
            if 0 <= distance <= max_distance:
                return True, distance, level
    
    return False, float('inf'), None


def get_trend(df, periods=3):
    """Get trend direction from H4 data"""
    if df is None or len(df) < periods + 5:
        return 'NEUTRAL'
    
    df = calculate_sma(df, SMA_PERIOD)
    close_col = 'Close' if 'Close' in df.columns else 'BidClose'
    recent = df.tail(periods)
    
    if all(recent[close_col] > recent['SMA']):
        return 'UP'
    elif all(recent[close_col] < recent['SMA']):
        return 'DOWN'
    else:
        return 'NEUTRAL'


def run_backtest(instrument, start_date, end_date):
    """Run backtest for a single instrument"""
    print(f"\n{'='*70}")
    print(f"Backtesting {instrument} | {start_date} to {end_date}")
    print(f"{'='*70}")
    
    fx = ForexConnect()
    fx.login(user_id='D103537483', password='gUy7p', 
             url='www.fxcorporate.com/Hosts.jsp', connection='Demo')
    
    results = {
        'trades': [],
        'wins': 0,
        'losses': 0,
        'total_pips': 0,
        'by_regime': {'TREND': {'trades': 0, 'pips': 0}, 'RANGE': {'trades': 0, 'pips': 0}},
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
    
    if len(df) < 50:
        print(f"Insufficient data for {instrument}")
        fx.logout()
        return None
    
    df = calculate_rsi(df, RSI_PERIOD)
    df = calculate_sma(df, SMA_PERIOD)
    df = calculate_adx(df, 14)
    
    pip_mult = PAIRS_CONFIG.get(instrument, {}).get('pip_mult', 0.0001)
    
    print(f"Total H4 bars: {len(df)}")
    
    trade_count = 0
    
    for i in range(50, len(df) - 1):
        row = df.iloc[i]
        current_price = row['Close']
        
        rsi = row['RSI']
        adx = row['ADX'] if not pd.isna(row['ADX']) else 0
        
        if pd.isna(rsi) or pd.isna(adx):
            continue
        
        h4_slice = df.iloc[:i+1]
        h4_trend = get_trend(h4_slice, 3)
        
        levels = get_levels(h4_slice, pip_mult)
        
        regime = None
        signal = None
        
        if adx >= ADX_STRONG_TREND:
            regime = 'TREND'
            
            if h4_trend == 'UP':
                is_near, distance, level = check_level_proximity(levels, current_price, 'LONG', pip_mult)
                if is_near:
                    signal = 'LONG'
            
            elif h4_trend == 'DOWN':
                is_near, distance, level = check_level_proximity(levels, current_price, 'SHORT', pip_mult)
                if is_near:
                    signal = 'SHORT'
        
        elif adx <= ADX_RANGE:
            regime = 'RANGE'
            
            if rsi < RSI_OVERSOLD:
                is_near, distance, level = check_level_proximity(levels, current_price, 'LONG', pip_mult)
                if is_near:
                    signal = 'LONG'
            
            elif rsi > RSI_OVERBOUGHT:
                is_near, distance, level = check_level_proximity(levels, current_price, 'SHORT', pip_mult)
                if is_near:
                    signal = 'SHORT'
        
        if signal is None:
            continue
        
        trade_count += 1
        entry_price = current_price
        
        if signal == 'LONG':
            tp = entry_price + (TP_PIPS * pip_mult)
            sl = entry_price - (SL_PIPS * pip_mult)
        else:
            tp = entry_price - (TP_PIPS * pip_mult)
            sl = entry_price + (SL_PIPS * pip_mult)
        
        future = df.iloc[i+1:i+20]
        trade_closed = False
        exit_price = None
        exit_reason = None
        
        for j, (idx, future_row) in enumerate(future.iterrows()):
            high = future_row['High']
            low = future_row['Low']
            
            if signal == 'LONG':
                if high >= tp:
                    exit_price = tp
                    exit_reason = 'TP'
                    trade_closed = True
                    break
                elif low <= sl:
                    exit_price = sl
                    exit_reason = 'SL'
                    trade_closed = True
                    break
            else:
                if low <= tp:
                    exit_price = tp
                    exit_reason = 'TP'
                    trade_closed = True
                    break
                elif high >= sl:
                    exit_price = sl
                    exit_reason = 'SL'
                    trade_closed = True
                    break
        
        if not trade_closed:
            exit_price = df.iloc[-1]['Close']
            exit_reason = 'HOLD'
        
        if signal == 'LONG':
            pips = (exit_price - entry_price) * (1/pip_mult)
        else:
            pips = (entry_price - exit_price) * (1/pip_mult)
        
        results['trades'].append({
            'date': row.name,
            'signal': signal,
            'entry': entry_price,
            'exit': exit_price,
            'pips': pips,
            'reason': exit_reason,
            'rsi': rsi,
            'adx': adx,
            'regime': regime,
            'trend': h4_trend
        })
        
        if pips > 0:
            results['wins'] += 1
        else:
            results['losses'] += 1
        
        results['total_pips'] += pips
        
        if regime in results['by_regime']:
            results['by_regime'][regime]['trades'] += 1
            results['by_regime'][regime]['pips'] += pips
    
    fx.logout()
    
    print(f"Total signals generated: {trade_count}")
    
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
    
    print(f"\n{'='*70}")
    print(f"RESULTS: {instrument}")
    print(f"{'='*70}")
    print(f"Total Trades: {total}")
    print(f"Wins: {wins} | Losses: {losses}")
    print(f"Win Rate: {win_rate:.1f}%")
    print(f"Total Pips: {results['total_pips']:+.1f}")
    print(f"Average Pips/Trade: {avg_pips:+.2f}")
    print(f"{'='*70}")
    
    print(f"\nPerformance by Regime:")
    for regime, data in results['by_regime'].items():
        if data['trades'] > 0:
            regime_wr = sum(1 for t in trades if t['regime'] == regime and t['pips'] > 0) / data['trades'] * 100
            regime_avg = data['pips'] / data['trades']
            print(f"  {regime}: {data['trades']} trades, {regime_wr:.1f}% WR, {regime_avg:+.2f} avg pips")
    
    print(f"\nRecent Trades (last 5):")
    for t in trades[-5:]:
        print(f"  {t['date'].strftime('%Y-%m-%d %H:%M')} | {t['signal']:5s} | ADX:{t['adx']:.1f} | {t['regime']:5s} | {t['pips']:+7.1f} pips | {t['reason']}")


def main():
    parser = argparse.ArgumentParser(description='Backtest Adaptive Regime v3.1')
    parser.add_argument('--start', default='2024-01-01', help='Start date')
    parser.add_argument('--end', default='2025-01-01', help='End date')
    parser.add_argument('--pairs', nargs='+', default=['EUR/JPY', 'GBP/JPY', 'AUD/JPY', 'NZD/USD', 'USD/CHF'],
                        help='Pairs to test')
    
    args = parser.parse_args()
    
    all_results = {}
    total_trades = 0
    total_pips = 0
    total_wins = 0
    
    for pair in args.pairs:
        try:
            results = run_backtest(pair, args.start, args.end)
            if results:
                all_results[pair] = results
                print_results(results, pair)
                total_trades += len(results['trades'])
                total_pips += results['total_pips']
                total_wins += results['wins']
        except Exception as e:
            print(f"Error testing {pair}: {e}")
            import traceback
            traceback.print_exc()
    
    if all_results:
        print(f"\n{'='*70}")
        print(f"OVERALL SUMMARY")
        print(f"{'='*70}")
        print(f"Total Trades: {total_trades}")
        print(f"Total Wins: {total_wins}")
        print(f"Total Losses: {total_trades - total_wins}")
        print(f"Overall Win Rate: {total_wins/total_trades*100:.1f}%" if total_trades > 0 else "N/A")
        print(f"Total Pips: {total_pips:+.1f}")
        print(f"Average Pips/Trade: {total_pips/total_trades:+.2f}" if total_trades > 0 else "N/A")


if __name__ == '__main__':
    main()