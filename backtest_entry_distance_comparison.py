#!/usr/bin/env python3
"""
Backtest: Entry Distance Filter Comparison
=================================

Purpose: Compare entry distance filters: 30 pips vs 40 pips

The 40 pips filter should reduce late entries caused by fakeout patterns.

Usage:
    python backtest_entry_distance_comparison.py --days 90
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
}

RSI_PERIOD = 14
RSI_LONG_CONFIRM = 40
RSI_SHORT_CONFIRM = 60
SWING_LOOKBACK = 3
TP_PIPS = 20
ATR_PERIOD = 14
ATR_SL_MULTIPLIER = 1.5
MIN_SL_PIPS = 25
TRAIL_ACTIVATE_PIPS = 15
TRAIL_STOP_PIPS = 5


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
    plus_dm[plus_dm < 0] = 0
    minus_dm[minus_dm < 0] = 0
    
    tr1 = high - low
    tr2 = abs(high - close.shift())
    tr3 = abs(low - close.shift())
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    atr = tr.rolling(window=period).mean()
    
    plus_di = 100 * (plus_dm.rolling(window=period).mean() / atr)
    minus_di = 100 * (minus_dm.rolling(window=period).mean() / atr)
    
    dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di)
    adx = dx.rolling(window=period).mean()
    
    df['+DI'] = plus_di
    df['-DI'] = minus_di
    df['ADX'] = adx
    return df


def get_swing_points(df, lookback=3):
    highs = df['High'].tail(lookback + 1)
    lows = df['Low'].tail(lookback + 1)
    swing_high = highs.max()
    swing_low = lows.min()
    return swing_high, swing_low


def calculate_atr(df, period=14):
    high = df['High']
    low = df['Low']
    close = df['Close']
    
    tr1 = high - low
    tr2 = abs(high - close.shift())
    tr3 = abs(low - close.shift())
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    df['ATR'] = tr.rolling(window=period).mean()
    return df


def calculate_entry_distance(current_price, swing_high, swing_low, direction):
    if direction == 'LONG':
        return abs(current_price - swing_high) / PAIRS_CONFIG['GBP/JPY']['pip_mult']
    else:
        return abs(swing_low - current_price) / PAIRS_CONFIG['GBP/JPY']['pip_mult']


def run_backtest(pair, days=90, entry_distance_filter=30):
    """Run backtest with specific entry distance filter"""
    
    fx = ForexConnect()
    try:
        fx.login()
        
        end_date = datetime.now()
        start_date = end_date - timedelta(days=days)
        
        df = fx.get_history(
            pair,
            timeframe='H1',
            start=start_date,
            end=end_date
        )
        
        if df is None or df.empty:
            print(f"No data for {pair}")
            return None
        
        df = calculate_rsi(df)
        df = calculate_adx_di(df)
        df = calculate_atr(df)
        
        trades = []
        position = None
        entry_price = None
        entry_direction = None
        sl_pips = 0
        trail_activated = False
        entry_distance_at_signal = 0
        
        pip_mult = PAIRS_CONFIG[pair]['pip_mult']
        
        for i in range(50, len(df)):
            current = df.iloc[i]
            current_price = current['Close']
            prev = df.iloc[i-1]
            
            swing_high, swing_low = get_swing_points(df.iloc[:i+1])
            
            rsi = current['RSI']
            plus_di = current['+DI']
            minus_di = current['-DI']
            adx = current['ADX']
            atr = current['ATR']
            
            if pd.isna(rsi) or pd.isna(plus_di) or pd.isna(minus_di) or pd.isna(adx):
                continue
            
            if position is None:
                entry_distance_long = (swing_high - current_price) / pip_mult
                entry_distance_short = (current_price - swing_low) / pip_mult
                
                if (plus_di > minus_di and rsi > RSI_LONG_CONFIRM and 
                    current_price > swing_high and
                    entry_distance_long <= entry_distance_filter):
                    
                    position = 'LONG'
                    entry_price = current_price
                    entry_distance_at_signal = entry_distance_long
                    
                    sl_distance = max(atr * ATR_SL_MULTIPLIER / pip_mult, MIN_SL_PIPS)
                    sl_pips = sl_distance
                    trail_activated = False
                    
                elif (minus_di > plus_di and rsi < RSI_SHORT_CONFIRM and 
                      current_price < swing_low and
                      entry_distance_short <= entry_distance_filter):
                    
                    position = 'SHORT'
                    entry_price = current_price
                    entry_distance_at_signal = entry_distance_short
                    
                    sl_distance = max(atr * ATR_SL_MULTIPLIER / pip_mult, MIN_SL_PIPS)
                    sl_pips = sl_distance
                    trail_activated = False
                    
            else:
                if position == 'LONG':
                    pnl_pips = (current_price - entry_price) / pip_mult
                    
                    if pnl_pips >= TP_PIPS:
                        trades.append({
                            'pair': pair,
                            'direction': position,
                            'entry': entry_price,
                            'exit': current_price,
                            'pnl': pnl_pips,
                            'entry_distance': entry_distance_at_signal,
                            'result': 'TP'
                        })
                        position = None
                        
                    elif pnl_pips <= -sl_pips:
                        trades.append({
                            'pair': pair,
                            'direction': position,
                            'entry': entry_price,
                            'exit': current_price,
                            'pnl': pnl_pips,
                            'entry_distance': entry_distance_at_signal,
                            'result': 'SL'
                        })
                        position = None
                        
                    elif pnl_pips >= TRAIL_ACTIVATE_PIPS and not trail_activated:
                        trail_activated = True
                        
                    elif trail_activated and pnl_pips <= TRAIL_STOP_PIPS:
                        trades.append({
                            'pair': pair,
                            'direction': position,
                            'entry': entry_price,
                            'exit': current_price,
                            'pnl': pnl_pips,
                            'entry_distance': entry_distance_at_signal,
                            'result': 'TRAIL_SL'
                        })
                        position = None
                        
                else:
                    pnl_pips = (entry_price - current_price) / pip_mult
                    
                    if pnl_pips >= TP_PIPS:
                        trades.append({
                            'pair': pair,
                            'direction': position,
                            'entry': entry_price,
                            'exit': current_price,
                            'pnl': pnl_pips,
                            'entry_distance': entry_distance_at_signal,
                            'result': 'TP'
                        })
                        position = None
                        
                    elif pnl_pips <= -sl_pips:
                        trades.append({
                            'pair': pair,
                            'direction': position,
                            'entry': entry_price,
                            'exit': current_price,
                            'pnl': pnl_pips,
                            'entry_distance': entry_distance_at_signal,
                            'result': 'SL'
                        })
                        position = None
                        
                    elif pnl_pips >= TRAIL_ACTIVATE_PIPS and not trail_activated:
                        trail_activated = True
                        
                    elif trail_activated and pnl_pips <= TRAIL_STOP_PIPS:
                        trades.append({
                            'pair': pair,
                            'direction': position,
                            'entry': entry_price,
                            'exit': current_price,
                            'pnl': pnl_pips,
                            'entry_distance': entry_distance_at_signal,
                            'result': 'TRAIL_SL'
                        })
                        position = None
        
        fx.logout()
        return trades
        
    except Exception as e:
        print(f"Error backtesting {pair}: {e}")
        return None


def main():
    parser = argparse.ArgumentParser(description='Compare entry distance filters')
    parser.add_argument('--days', type=int, default=90, help='Number of days to backtest')
    parser.add_argument('--pair', type=str, default='GBP/JPY', help='Pair to backtest')
    args = parser.parse_args()
    
    print(f"\n{'='*60}")
    print(f"BACKTEST: Entry Distance Filter Comparison")
    print(f"{'='*60}")
    print(f"Pair: {args.pair}")
    print(f"Days: {args.days}")
    print(f"\nComparing 30 pips vs 40 pips entry distance filter...\n")
    
    for filter_dist in [30, 40]:
        trades = run_backtest(args.pair, args.days, filter_dist)
        
        if trades:
            wins = sum(1 for t in trades if t['pnl'] > 0)
            total = len(trades)
            win_rate = (wins / total * 100) if total > 0 else 0
            total_pips = sum(t['pnl'] for t in trades)
            
            print(f"\n--- Filter: {filter_dist} pips ---")
            print(f"Trades: {total}")
            print(f"Win Rate: {win_rate:.1f}%")
            print(f"Total Pips: {total_pips:.1f}")
            
            for result in ['TP', 'SL', 'TRAIL_SL']:
                count = sum(1 for t in trades if t['result'] == result)
                pips = sum(t['pnl'] for t in trades if t['result'] == result)
                print(f"  {result}: {count} trades, {pips:.1f} pips")
        else:
            print(f"\nNo trades for {filter_dist} pips filter")
    
    print(f"\n{'='*60}\n")


if __name__ == '__main__':
    main()