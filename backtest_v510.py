#!/usr/bin/env python3
"""
BACKTEST: v5.10 Mean-Reversion Signals
Tests if v5.10 correctly captures mean-reversion trades at support/resistance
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
MAX_ENTRY_DISTANCE_PIPS = 15
COUNTER_TREND_DISTANCE_PIPS = 5.0
MEAN_REVERSION_THRESHOLD = 35.0  # v5.10

ATR_PERIOD = 14
ATR_SL_MULT = 1.5
MIN_SL_PIPS = 25

TP_PIPS = 20
TRAIL_ACTIVATE_PIPS = 15
TRAIL_STOP_PIPS = 5

def calculate_rsi(df, period=14):
    delta = df['Close'].diff()
    gain = delta.where(delta > 0, 0).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss
    df['RSI'] = 100 - (100 / (1 + rs))
    return df

def calculate_atr(df, period=14):
    high_low = df['High'] - df['Low']
    high_close = np.abs(df['High'] - df['Close'].shift())
    low_close = np.abs(df['Low'] - df['Close'].shift())
    ranges = pd.concat([high_low, high_close, low_close], axis=1)
    true_range = np.max(ranges, axis=1)
    df['ATR'] = true_range.rolling(period).mean()
    return df

def get_swing_points(df, lookback=3):
    """Find swing high and low points"""
    swing_high = None
    swing_low = None
    
    if len(df) < lookback * 2 + 1:
        return swing_high, swing_low
    
    recent = df.tail(lookback * 2 + 1)
    
    # Swing high: middle candle has highest high
    if len(recent) >= 3:
        mid_idx = len(recent) // 2
        mid_high = recent.iloc[mid_idx]['High']
        if mid_high >= recent['High'].max():
            swing_high = mid_high
    
    # Swing low: middle candle has lowest low
    if len(recent) >= 3:
        mid_idx = len(recent) // 2
        mid_low = recent.iloc[mid_idx]['Low']
        if mid_low <= recent['Low'].min():
            swing_low = mid_low
    
    # Fallback: use recent high/low
    if swing_high is None:
        swing_high = df['High'].tail(20).max()
    if swing_low is None:
        swing_low = df['Low'].tail(20).min()
    
    return swing_high, swing_low

def get_signal_v510(df, idx, pip_mult):
    """v5.10 signal generation with mean-reversion"""
    if idx < SWING_LOOKBACK + RSI_PERIOD:
        return None, None, None
    
    current_price = df.iloc[idx]['Close']
    rsi = df.iloc[idx]['RSI']
    
    # Calculate DI values (simplified for backtest)
    plus_di = 25.0  # Placeholder
    minus_di = 20.0
    
    # Get swing points
    swing_high, swing_low = get_swing_points(df.iloc[:idx+1], SWING_LOOKBACK)
    
    if swing_high is None or swing_low is None:
        return None, None, None
    
    signal = None
    entry_level = None
    level_type = None
    
    # ==========================================
    # LONG SIGNALS
    # ==========================================
    if plus_di > minus_di:  # Uptrend
        # Breakout LONG
        if current_price > swing_high:
            entry_distance = abs(current_price - swing_high) / pip_mult
            if entry_distance <= MAX_ENTRY_DISTANCE_PIPS and rsi > RSI_LONG_CONFIRM:
                signal = 'LONG'
                entry_level = swing_high
                level_type = 'SWING_HIGH_BREAK'
        
        # Counter-trend SHORT
        if signal is None:
            dist_to_high = abs(current_price - swing_high) / pip_mult
            if dist_to_high <= COUNTER_TREND_DISTANCE_PIPS and rsi < RSI_SHORT_CONFIRM:
                signal = 'SHORT'
                entry_level = swing_high
                level_type = 'SWING_HIGH_REJECTION'
        
        # Mean-reversion LONG (v5.10)
        if signal is None:
            dist_to_low = abs(current_price - swing_low) / pip_mult
            if dist_to_low <= MEAN_REVERSION_THRESHOLD:
                signal = 'LONG'
                entry_level = swing_low
                level_type = 'SWING_LOW_BOUNCE'
    
    # ==========================================
    # SHORT SIGNALS
    # ==========================================
    elif minus_di > plus_di:  # Downtrend
        # Breakout SHORT
        if current_price < swing_low:
            entry_distance = abs(swing_low - current_price) / pip_mult
            if entry_distance <= MAX_ENTRY_DISTANCE_PIPS and rsi < RSI_SHORT_CONFIRM:
                signal = 'SHORT'
                entry_level = swing_low
                level_type = 'SWING_LOW_BREAK'
        
        # Counter-trend LONG
        if signal is None:
            dist_to_low = abs(current_price - swing_low) / pip_mult
            if dist_to_low <= COUNTER_TREND_DISTANCE_PIPS and rsi > RSI_LONG_CONFIRM:
                signal = 'LONG'
                entry_level = swing_low
                level_type = 'SWING_LOW_BOUNCE'
        
        # Mean-reversion SHORT (v5.10)
        if signal is None:
            dist_to_high = abs(current_price - swing_high) / pip_mult
            if dist_to_high <= MEAN_REVERSION_THRESHOLD:
                signal = 'SHORT'
                entry_level = swing_high
                level_type = 'SWING_HIGH_REJECTION'
    
    return signal, entry_level, level_type

def run_backtest(args):
    start_date = datetime.now() - timedelta(days=args.days)
    end_date = datetime.now()
    
    all_trades = []
    
    with ForexConnect() as fx:
        fx.login(os.environ.get('FXCM_USER_ID', 'D103537483'),
                 os.environ.get('FXCM_PASSWORD', 'gUy7p'),
                 os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp'),
                 os.environ.get('FXCM_CONNECTION', 'Demo'))
        
        for pair in PAIRS:
            print(f"\n{'='*70}")
            print(f"Testing {pair}")
            print(f"{'='*70}")
            
            pip_mult = PAIRS_CONFIG[pair]['pip_mult']
            
            try:
                history = fx.get_history(pair, 'H1', start_date, end_date)
                
                if history is None or len(history) < 100:
                    print(f"  ERROR: Not enough data for {pair}")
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
                
                df = calculate_rsi(df, RSI_PERIOD)
                df = calculate_atr(df, ATR_PERIOD)
                
                trades = []
                
                for i in range(len(df)):
                    signal, entry_level, level_type = get_signal_v510(df, i, pip_mult)
                    
                    if signal is None or entry_level is None:
                        continue
                    
                    # Calculate SL based on ATR
                    atr = df.iloc[i]['ATR']
                    sl_pips = max(atr * ATR_SL_MULT / pip_mult, MIN_SL_PIPS)
                    
                    # Simulate trade
                    entry_price = entry_level
                    sl_price = entry_price - sl_pips * pip_mult if signal == 'LONG' else entry_price + sl_pips * pip_mult
                    tp_price = entry_price + TP_PIPS * pip_mult if signal == 'LONG' else entry_price - TP_PIPS * pip_mult
                    
                    # Check future bars for exit
                    exit_price = None
                    exit_type = None
                    
                    for j in range(i+1, min(i+50, len(df))):
                        future_price = df.iloc[j]['Close']
                        
                        if signal == 'LONG':
                            if future_price <= sl_price:
                                exit_price = sl_price
                                exit_type = 'SL'
                                break
                            elif future_price >= tp_price:
                                exit_price = tp_price
                                exit_type = 'TP'
                                break
                            elif future_price >= entry_price + TRAIL_ACTIVATE_PIPS * pip_mult:
                                # Trailing stop
                                trail_sl = future_price - TRAIL_STOP_PIPS * pip_mult
                                if j + 1 < len(df) and df.iloc[j+1]['Close'] <= trail_sl:
                                    exit_price = trail_sl
                                    exit_type = 'TRAIL'
                                    break
                        else:  # SHORT
                            if future_price >= sl_price:
                                exit_price = sl_price
                                exit_type = 'SL'
                                break
                            elif future_price <= tp_price:
                                exit_price = tp_price
                                exit_type = 'TP'
                                break
                            elif future_price <= entry_price - TRAIL_ACTIVATE_PIPS * pip_mult:
                                # Trailing stop
                                trail_sl = future_price + TRAIL_STOP_PIPS * pip_mult
                                if j + 1 < len(df) and df.iloc[j+1]['Close'] >= trail_sl:
                                    exit_price = trail_sl
                                    exit_type = 'TRAIL'
                                    break
                    
                    if exit_price is None:
                        exit_price = df.iloc[-1]['Close']
                        exit_type = 'END'
                    
                    pips = (exit_price - entry_price) / pip_mult if signal == 'LONG' else (entry_price - exit_price) / pip_mult
                    
                    trades.append({
                        'pair': pair,
                        'signal': signal,
                        'entry': entry_price,
                        'exit': exit_price,
                        'pips': pips,
                        'type': level_type,
                        'exit_type': exit_type,
                        'date': df.iloc[i]['Date']
                    })
                
                all_trades.extend(trades)
                print(f"  Trades: {len(trades)}")
                
                # Count by type
                breakout = sum(1 for t in trades if 'BREAK' in t['type'])
                counter = sum(1 for t in trades if 'REJECTION' in t['type'] or 'BOUNCE' in t['type'])
                
                print(f"  Breakout trades: {breakout}")
                print(f"  Counter-trend/Mean-rev trades: {counter}")
                
            except Exception as e:
                print(f"Error processing {pair}: {e}")
                continue
    
    # Summary
    print(f"\n{'='*70}")
    print(f"BACKTEST RESULTS: v5.10 Mean-Reversion")
    print(f"{'='*70}")
    
    if not all_trades:
        print("No trades found!")
        return
    
    df_trades = pd.DataFrame(all_trades)
    
    total_trades = len(df_trades)
    wins = len(df_trades[df_trades['pips'] > 0])
    win_rate = (wins / total_trades * 100) if total_trades > 0 else 0
    total_pips = df_trades['pips'].sum()
    
    print(f"\nTotal Trades: {total_trades}")
    print(f"Win Rate: {win_rate:.1f}%")
    print(f"Total Pips: {total_pips:.1f}")
    print(f"Avg Pips/Trade: {total_pips/total_trades:.1f}")
    
    # By signal type
    print(f"\n{'='*70}")
    print("BY SIGNAL TYPE:")
    print(f"{'='*70}")
    
    for level_type in df_trades['type'].unique():
        type_trades = df_trades[df_trades['type'] == level_type]
        type_wins = len(type_trades[type_trades['pips'] > 0])
        type_wr = (type_wins / len(type_trades) * 100) if len(type_trades) > 0 else 0
        type_pips = type_trades['pips'].sum()
        
        print(f"\n{level_type}:")
        print(f"  Trades: {len(type_trades)}")
        print(f"  Win Rate: {type_wr:.1f}%")
        print(f"  Total Pips: {type_pips:.1f}")

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--days', type=int, default=30)
    args = parser.parse_args()
    
    run_backtest(args)
