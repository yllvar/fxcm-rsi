#!/usr/bin/env python3
"""
Deep dive into why JPY pairs are not generating signals
"""

import os
import sys
from datetime import datetime, timedelta
import pandas as pd
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from forexconnect import ForexConnect, fxcorepy, Common

USER_ID = os.environ.get('FXCM_USER_ID', 'D103537483')
PASSWORD = os.environ.get('FXCM_PASSWORD', 'gUy7p')
URL = os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp')
CONNECTION = os.environ.get('FXCM_CONNECTION', 'Demo')

PAIRS = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY']

def calculate_rsi(df, period=14):
    delta = df['Close'].diff()
    gain = delta.where(delta > 0, 0).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    df['RSI'] = 100 - (100 / (1 + gain/loss))
    return df

def calculate_adx(df, period=14):
    high = df['High']
    low = df['Low']
    close = df['Close']
    
    plus_dm = high.diff()
    minus_dm = low.diff()
    plus_dm[plus_dm < 0] = 0
    minus_dm[minus_dm > 0] = 0
    
    tr1 = high - low
    tr2 = abs(high - close.shift())
    tr3 = abs(low - close.shift())
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    
    atr = tr.rolling(window=period).mean()
    plus_di = 100 * (plus_dm.rolling(window=period).mean() / atr)
    minus_di = 100 * (abs(minus_dm.rolling(window=period).mean()) / atr)
    
    dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di)
    df['ADX'] = dx.rolling(window=period).mean()
    df['ATR'] = atr
    return df

def calculate_sma(df, period=20):
    df['SMA'] = df['Close'].rolling(window=period).mean()
    return df

def find_swing_levels(df, lookback=10):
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

def analyze_pair_deep(fx, instrument):
    print(f"\n{'='*60}")
    print(f"DEEP ANALYSIS: {instrument}")
    print(f"{'='*60}")
    
    pip_mult = 0.01 if 'JPY' in instrument else 0.0001
    
    # Get H4 data
    history = fx.get_history(instrument, 'H4', quotes_count=100)
    if history is None or len(history) == 0:
        print(f"ERROR: Could not get data")
        return None
    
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
    
    df = calculate_rsi(df, 14)
    df = calculate_adx(df, 14)
    df = calculate_sma(df, 20)
    
    # Current and previous candle (as used by live system)
    current = df.iloc[-1]
    previous = df.iloc[-2]  # This is what live system uses
    
    print(f"\n--- CANDLE COMPARISON ---")
    print(f"Current candle (iloc[-1]):")
    print(f"  Time: {df.index[-1]}")
    print(f"  Close: {current['Close']:.5f}")
    print(f"  RSI: {current['RSI']:.2f}")
    print(f"  ADX: {current['ADX']:.2f}")
    
    print(f"\nPrevious candle (iloc[-2]) - USED BY LIVE SYSTEM:")
    print(f"  Time: {df.index[-2]}")
    print(f"  Close: {previous['Close']:.5f}")
    print(f"  RSI: {previous['RSI']:.2f}")
    print(f"  ADX: {previous['ADX']:.2f}")
    
    # Support/Resistance
    support, resistance = find_swing_levels(df.tail(30), 5)
    
    print(f"\n--- KEY LEVELS ---")
    print(f"Support levels: {len(support)}")
    for s in support[-5:]:
        dist = (previous['Close'] - s) / pip_mult
        print(f"  {s:.5f} ({dist:.1f} pips away)")
    
    print(f"\nResistance levels: {len(resistance)}")
    for r in resistance[-5:]:
        dist = (r - previous['Close']) / pip_mult
        print(f"  {r:.5f} ({dist:.1f} pips away)")
    
    # Check signal conditions
    print(f"\n--- SIGNAL CONDITIONS (using previous candle) ---")
    
    rsi = previous['RSI']
    adx = previous['ADX']
    price = previous['Close']
    
    # Regime
    if adx >= 40:
        regime = 'TREND'
    elif adx <= 25:
        regime = 'RANGE'
    else:
        regime = 'TRANSITION'
    
    print(f"ADX: {adx:.2f} -> Regime: {regime}")
    print(f"RSI: {rsi:.2f} (need <30 for LONG, >70 for SHORT)")
    
    # Check if near level
    near_support = None
    near_resistance = None
    
    for s in support:
        dist = (price - s) / pip_mult
        if 0 <= dist <= 25:
            near_support = s
            break
    
    for r in resistance:
        dist = (r - price) / pip_mult
        if 0 <= dist <= 25:
            near_resistance = r
            break
    
    print(f"\nNear support (within 25 pips): {near_support:.5f}" if near_support else "Near support: NO")
    print(f"Near resistance (within 25 pips): {near_resistance:.5f}" if near_resistance else "Near resistance: NO")
    
    # Would signal fire?
    print(f"\n--- WOULD SIGNAL FIRE? ---")
    
    if regime == 'TREND':
        print("TREND mode - need trend direction + near level")
        # Check trend
        recent = df.iloc[-7:-2]  # Previous 5 candles
        if all(recent['Close'] > recent['SMA']):
            trend = 'UP'
        elif all(recent['Close'] < recent['SMA']):
            trend = 'DOWN'
        else:
            trend = 'NEUTRAL'
        print(f"  Trend: {trend}")
        
        if trend == 'UP' and near_support:
            print("  -> LONG signal would fire (UP trend + near support)")
        elif trend == 'DOWN' and near_resistance:
            print("  -> SHORT signal would fire (DOWN trend + near resistance)")
        else:
            print("  -> NO signal (trend/level mismatch)")
    
    elif regime == 'RANGE':
        print("RANGE mode - need RSI extreme + near level")
        print(f"  RSI < 30: {rsi < 30}")
        print(f"  RSI > 70: {rsi > 70}")
        
        if rsi < 30 and near_support:
            print("  -> LONG signal would fire (RSI oversold + near support)")
        elif rsi > 70 and near_resistance:
            print("  -> SHORT signal would fire (RSI overbought + near resistance)")
        else:
            if rsi >= 30 and rsi <= 70:
                print("  -> NO signal (RSI not at extreme)")
            elif not near_support and not near_resistance:
                print("  -> NO signal (not near any level)")
    
    else:
        print("TRANSITION mode - NO signals allowed")
    
    # RSI history
    print(f"\n--- RSI HISTORY (last 10 candles) ---")
    for i in range(-10, 0):
        bar = df.iloc[i]
        extreme = ""
        if bar['RSI'] < 30:
            extreme = " <-- OVERSOLD"
        elif bar['RSI'] > 70:
            extreme = " <-- OVERBOUGHT"
        print(f"  {df.index[i]}: RSI={bar['RSI']:.2f}{extreme}")
    
    return {
        'instrument': instrument,
        'current_rsi': current['RSI'],
        'previous_rsi': previous['RSI'],
        'adx': adx,
        'regime': regime
    }

def main():
    print("="*60)
    print("WHY JPY PAIRS NOT GENERATING SIGNALS?")
    print(f"Time: {datetime.now()}")
    print("="*60)
    
    with ForexConnect() as fx:
        fx.login(USER_ID, PASSWORD, URL, CONNECTION)
        
        for pair in PAIRS:
            analyze_pair_deep(fx, pair)
        
        fx.logout()

if __name__ == '__main__':
    main()
