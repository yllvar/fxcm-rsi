#!/usr/bin/env python3
"""
Backtest: RSI + D1/H4 Trend + S/R + Fibonacci Strategy
========================================================
Tests the latest live trading logic:
- RSI 25/75 thresholds (with extreme override >80/<15)
- D1 + H4 trend alignment required
- S/R levels within 20 pips
- Fibonacci zones within 0.30 pips (JPY)

Usage:
    python backtest_latest_strategy.py --instrument EUR/JPY --start 2024-01-01 --end 2025-01-01
"""

import argparse
import sys
import os
from datetime import datetime, timedelta
import pandas as pd
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from forexconnect import ForexConnect, fxcorepy

PAIRS_CONFIG = {
    'EUR/JPY': {'pip_mult': 0.01},
    'GBP/JPY': {'pip_mult': 0.01},
    'AUD/JPY': {'pip_mult': 0.01},
    'NZD/USD': {'pip_mult': 0.0001},
    'USD/CHF': {'pip_mult': 0.0001},
}

RSI_PERIOD = 14
RSI_OVERSOLD = 25
RSI_OVERBOUGHT = 75
RSI_EXTREME_OVERRIDE = None  # REMOVED - Only trade with trend alignment
SMA_PERIOD = 20
TP_PIPS = 30
SL_PIPS = 10
SR_DISTANCE_PIPS = 20
FIB_ZONE_PIPS = 0.30  # For JPY pairs


def calculate_rsi(df, period=14):
    close_col = 'Close' if 'Close' in df.columns else 'BidClose'
    delta = df[close_col].diff()
    gain = delta.where(delta > 0, 0).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss
    df['RSI'] = 100 - (100 / (1 + rs))
    return df


def calculate_sma(df, period=20):
    df['SMA'] = df['Close'].rolling(window=period).mean()
    return df


def get_trend(df, periods=3):
    """Get trend direction: UP, DOWN, or NEUTRAL"""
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


def find_swing_levels(df, lookback=10):
    """Find swing highs and lows"""
    if df is None or len(df) < lookback * 2:
        return [], []
    
    highs = df['High'].values
    lows = df['Low'].values
    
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


def check_fibonacci_zone(df, current_price, instrument):
    """Check if price is in Fibonacci retracement zone"""
    if df is None or len(df) < 50:
        return False, None, float('inf')
    
    recent = df.tail(50)
    swing_high = recent['High'].max()
    swing_low = recent['Low'].min()
    
    diff = swing_high - swing_low
    if diff == 0:
        return False, None, float('inf')
    
    pip_mult = PAIRS_CONFIG.get(instrument, {}).get('pip_mult', 0.0001)
    zone_pips = FIB_ZONE_PIPS if 'JPY' in instrument else 30
    
    fib_ratios = [0.236, 0.382, 0.5, 0.618, 0.786]
    
    for ratio in fib_ratios:
        fib_level = swing_high - ratio * diff
        distance = abs(current_price - fib_level) * (1/pip_mult)
        
        if distance <= zone_pips:
            return True, ratio, distance
    
    return False, None, float('inf')


def check_level_proximity(levels, current_price, direction, pip_mult):
    """Check if price is near S/R level"""
    max_distance = SR_DISTANCE_PIPS
    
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
    """Run backtest for a single instrument"""
    print(f"\n{'='*60}")
    print(f"Backtesting {instrument} from {start_date} to {end_date}")
    print(f"{'='*60}")
    
    fx = ForexConnect()
    fx.login(user_id='D103537483', password='gUy7p', 
             url='www.fxcorporate.com/Hosts.jsp', connection='Demo')
    
    results = {
        'trades': [],
        'wins': 0,
        'losses': 0,
        'total_pips': 0,
    }
    
    date_to = datetime.strptime(end_date, '%Y-%m-%d')
    date_from = datetime.strptime(start_date, '%Y-%m-%d')
    
    h4_data = fx.get_history(instrument=instrument, timeframe='H4', 
                             date_from=date_from, date_to=date_to)
    d1_data = fx.get_history(instrument=instrument, timeframe='D1', 
                             date_from=date_from - timedelta(days=60), 
                             date_to=date_to)
    
    df_h4 = pd.DataFrame(h4_data)
    df_h4['datetime'] = pd.to_datetime(df_h4['Date'])
    df_h4.set_index('datetime', inplace=True)
    df_h4 = df_h4.sort_index()
    df_h4 = df_h4.rename(columns={'BidClose': 'Close', 'BidOpen': 'Open', 
                                   'BidHigh': 'High', 'BidLow': 'Low'})
    
    if len(df_h4) < 50:
        print(f"Insufficient data for {instrument}")
        return None
    
    df_d1 = None
    if d1_data is not None:
        df_d1 = pd.DataFrame(d1_data)
        if len(df_d1) > 0:
            df_d1['datetime'] = pd.to_datetime(df_d1['Date'])
            df_d1.set_index('datetime', inplace=True)
            df_d1 = df_d1.sort_index()
            df_d1 = df_d1.rename(columns={'BidClose': 'Close', 'BidOpen': 'Open',
                                          'BidHigh': 'High', 'BidLow': 'Low'})
    
    df_h4 = calculate_rsi(df_h4, RSI_PERIOD)
    
    pip_mult = PAIRS_CONFIG.get(instrument, {}).get('pip_mult', 0.0001)
    
    print(f"Total H4 bars: {len(df_h4)}")
    
    for i in range(50, len(df_h4) - 1):
        bar = df_h4.iloc[i]
        current_price = bar['Close']
        
        rsi = bar['RSI']
        if pd.isna(rsi):
            continue
        
        if rsi < RSI_OVERSOLD:
            signal = 'LONG'
        elif rsi > RSI_OVERBOUGHT:
            signal = 'SHORT'
        else:
            continue
        
        h4_slice = df_h4.iloc[:i+1]
        h4_trend = get_trend(h4_slice, 3)
        
        if df_d1 is not None:
            d1_aligned = df_d1.reindex(h4_slice.index, method='ffill')
            d1_trend = get_trend(d1_aligned.dropna(), 3) if len(d1_aligned.dropna()) > 10 else 'NEUTRAL'
        else:
            d1_trend = 'NEUTRAL'
        
        # REMOVED RSI override - Only trade with trend alignment
        if signal == 'LONG' and (d1_trend != 'UP' or h4_trend != 'UP'):
            continue
        if signal == 'SHORT' and (d1_trend != 'DOWN' or h4_trend != 'DOWN'):
            continue
        
        h4_window = h4_slice.tail(60)
        support, resistance = find_swing_levels(h4_window, 10)
        levels = {'support': support, 'resistance': resistance}
        
        is_near_level, _ = check_level_proximity(levels, current_price, signal, pip_mult)
        
        if not is_near_level:
            in_fib, fib_ratio, fib_dist = check_fibonacci_zone(h4_window, current_price, instrument)
            if not in_fib:
                continue
        
        entry_price = bar['Close']
        
        if signal == 'LONG':
            tp = entry_price + (TP_PIPS * pip_mult)
            sl = entry_price - (SL_PIPS * pip_mult)
        else:
            tp = entry_price - (TP_PIPS * pip_mult)
            sl = entry_price + (SL_PIPS * pip_mult)
        
        future = df_h4.iloc[i+1:i+20]
        trade_closed = False
        exit_price = None
        exit_reason = None
        
        for j, future_bar in enumerate(future.iterrows()):
            high = future_bar[1]['High']
            low = future_bar[1]['Low']
            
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
            exit_price = df_h4.iloc[-1]['Close']
            exit_reason = 'HOLD'
        
        if signal == 'LONG':
            pips = (exit_price - entry_price) * (1/pip_mult)
        else:
            pips = (entry_price - exit_price) * (1/pip_mult)
        
        results['trades'].append({
            'date': bar.name,
            'signal': signal,
            'entry': entry_price,
            'exit': exit_price,
            'pips': pips,
            'reason': exit_reason,
            'rsi': rsi,
            'd1_trend': d1_trend,
            'h4_trend': h4_trend
        })
        
        if pips > 0:
            results['wins'] += 1
        else:
            results['losses'] += 1
        
        results['total_pips'] += pips
    
    fx.logout()
    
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
    
    print(f"\n{'='*60}")
    print(f"RESULTS: {instrument}")
    print(f"{'='*60}")
    print(f"Total Trades: {total}")
    print(f"Wins: {wins} | Losses: {losses}")
    print(f"Win Rate: {win_rate:.1f}%")
    print(f"Total Pips: {results['total_pips']:+.1f}")
    print(f"Average Pips/Trade: {avg_pips:+.2f}")
    print(f"{'='*60}")
    
    wins_list = [t for t in trades if t['pips'] > 0]
    losses_list = [t for t in trades if t['pips'] <= 0]
    
    if wins_list:
        avg_win = sum(t['pips'] for t in wins_list) / len(wins_list)
        print(f"Average Win: {avg_win:+.2f} pips")
    
    if losses_list:
        avg_loss = sum(t['pips'] for t in losses_list) / len(losses_list)
        print(f"Average Loss: {avg_loss:+.2f} pips")
    
    print(f"\nRecent Trades (last 5):")
    for t in trades[-5:]:
        print(f"  {t['date'].strftime('%Y-%m-%d')} | {t['signal']:5s} | RSI:{t['rsi']:.1f} | D1:{t['d1_trend']:6s} | H4:{t['h4_trend']:6s} | {t['pips']:+7.1f} pips | {t['reason']}")


def main():
    parser = argparse.ArgumentParser(description='Backtest latest RSI strategy')
    parser.add_argument('--instrument', default='EUR/JPY', help='Instrument to test')
    parser.add_argument('--start', default='2024-01-01', help='Start date')
    parser.add_argument('--end', default='2025-01-01', help='End date')
    parser.add_argument('--pairs', nargs='+', default=['EUR/JPY', 'GBP/JPY', 'AUD/JPY', 'NZD/USD', 'USD/CHF'],
                        help='Pairs to test')
    
    args = parser.parse_args()
    
    if args.instrument:
        results = run_backtest(args.instrument, args.start, args.end)
        if results:
            print_results(results, args.instrument)
    else:
        all_results = {}
        for pair in args.pairs:
            try:
                results = run_backtest(pair, args.start, args.end)
                if results:
                    all_results[pair] = results
                    print_results(results, pair)
            except Exception as e:
                print(f"Error testing {pair}: {e}")
        
        if all_results:
            total_trades = sum(r['total_trades'] if 'total_trades' in r else len(r['trades']) for r in all_results.values())
            total_pips = sum(r['total_pips'] for r in all_results.values())
            print(f"\n{'='*60}")
            print(f"OVERALL RESULTS")
            print(f"{'='*60}")
            print(f"Total Trades: {total_trades}")
            print(f"Total Pips: {total_pips:+.1f}")


if __name__ == '__main__':
    main()