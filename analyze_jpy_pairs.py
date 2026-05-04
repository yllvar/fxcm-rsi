#!/usr/bin/env python3
"""
Analyze last 48 hours of JPY pairs market data and trading history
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
    close_col = 'BidClose' if 'BidClose' in df.columns else 'Close'
    delta = df[close_col].diff()
    gain = delta.where(delta > 0, 0).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss
    df['RSI'] = 100 - (100 / (1 + rs))
    return df

def calculate_adx(df, period=14):
    high_col = 'BidHigh' if 'BidHigh' in df.columns else 'High'
    low_col = 'BidLow' if 'BidLow' in df.columns else 'Low'
    close_col = 'BidClose' if 'BidClose' in df.columns else 'Close'
    
    high = df[high_col]
    low = df[low_col]
    close = df[close_col]
    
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
    df['PLUS_DI'] = plus_di
    df['MINUS_DI'] = minus_di
    df['ATR'] = atr
    return df

def calculate_obv(df):
    """Calculate On-Balance Volume"""
    close_col = 'BidClose' if 'BidClose' in df.columns else 'Close'
    volume_col = 'Volume' if 'Volume' in df.columns else 'volume'
    
    if volume_col not in df.columns:
        df['OBV'] = 0
        df['OBV_SMA'] = 0
        return df
    
    obv = [0]
    for i in range(1, len(df)):
        if df[close_col].iloc[i] > df[close_col].iloc[i-1]:
            obv.append(obv[-1] + df[volume_col].iloc[i])
        elif df[close_col].iloc[i] < df[close_col].iloc[i-1]:
            obv.append(obv[-1] - df[volume_col].iloc[i])
        else:
            obv.append(obv[-1])
    df['OBV'] = obv
    df['OBV_SMA'] = pd.Series(obv).rolling(window=20).mean()
    return df

def calculate_sma(df, period=20):
    close_col = 'BidClose' if 'BidClose' in df.columns else 'Close'
    df['SMA'] = df[close_col].rolling(window=period).mean()
    return df

def find_swing_levels(df, lookback=10):
    """Find swing highs and lows"""
    if df is None or len(df) < lookback * 2:
        return [], []
    
    high_col = 'BidHigh' if 'BidHigh' in df.columns else 'High'
    low_col = 'BidLow' if 'BidLow' in df.columns else 'Low'
    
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

def analyze_pair(fx, instrument):
    """Analyze a single pair"""
    print(f"\n{'='*60}")
    print(f"ANALYZING: {instrument}")
    print(f"{'='*60}")
    
    pip_mult = 0.01 if 'JPY' in instrument else 0.0001
    
    # Get H4 data for last 48 hours (12 candles)
    history = fx.get_history(instrument, 'H4', quotes_count=50)
    if history is None or len(history) == 0:
        print(f"ERROR: Could not get H4 data for {instrument}")
        return None
    
    # Convert to DataFrame
    df_h4 = pd.DataFrame(history)
    df_h4['datetime'] = pd.to_datetime(df_h4['Date'])
    df_h4.set_index('datetime', inplace=True)
    df_h4 = df_h4.sort_index()
    df_h4 = df_h4.rename(columns={
        'BidClose': 'Close',
        'BidOpen': 'Open',
        'BidHigh': 'High',
        'BidLow': 'Low'
    })
    
    if len(df_h4) < 20:
        print(f"ERROR: Not enough data for {instrument}")
        return None
    
    df_h4 = calculate_rsi(df_h4, 14)
    df_h4 = calculate_adx(df_h4, 14)
    df_h4 = calculate_sma(df_h4, 20)
    df_h4 = calculate_obv(df_h4)
    
    # Current state
    current = df_h4.iloc[-1]
    previous = df_h4.iloc[-2]
    
    print(f"\n--- CURRENT STATE (H4) ---")
    print(f"Price: {current['Close']:.5f}")
    print(f"RSI: {current['RSI']:.2f}")
    print(f"ADX: {current['ADX']:.2f}")
    print(f"ATR: {current['ATR']/pip_mult:.1f} pips")
    print(f"SMA(20): {current['SMA']:.5f}")
    print(f"Price vs SMA: {'ABOVE' if current['Close'] > current['SMA'] else 'BELOW'}")
    
    # Trend detection
    recent = df_h4.tail(5)
    if all(recent['Close'] > recent['SMA']):
        trend = 'UP'
    elif all(recent['Close'] < recent['SMA']):
        trend = 'DOWN'
    else:
        trend = 'NEUTRAL'
    
    print(f"H4 Trend: {trend}")
    
    # Regime detection
    if current['ADX'] >= 40:
        regime = 'TREND'
    elif current['ADX'] <= 25:
        regime = 'RANGE'
    else:
        regime = 'TRANSITION'
    
    print(f"Regime: {regime}")
    
    # Support/Resistance levels
    support, resistance = find_swing_levels(df_h4.tail(30), 5)
    
    print(f"\n--- KEY LEVELS ---")
    if support:
        nearest_support = min(support, key=lambda x: abs(x - current['Close']))
        dist_support = (current['Close'] - nearest_support) / pip_mult
        print(f"Nearest Support: {nearest_support:.5f} ({dist_support:.1f} pips away)")
    
    if resistance:
        nearest_resistance = min(resistance, key=lambda x: abs(x - current['Close']))
        dist_resistance = (nearest_resistance - current['Close']) / pip_mult
        print(f"Nearest Resistance: {nearest_resistance:.5f} ({dist_resistance:.1f} pips away)")
    
    # OBV Analysis
    print(f"\n--- VOLUME ANALYSIS (OBV) ---")
    obv_current = current['OBV']
    obv_sma = current['OBV_SMA']
    obv_trend = 'BULLISH' if obv_current > obv_sma else 'BEARISH'
    print(f"OBV: {obv_current:.0f}")
    print(f"OBV SMA(20): {obv_sma:.0f}")
    print(f"OBV Trend: {obv_trend}")
    
    # Check for divergence
    price_change = (current['Close'] - df_h4.iloc[-10]['Close']) / pip_mult
    obv_change = current['OBV'] - df_h4.iloc[-10]['OBV']
    
    if price_change > 20 and obv_change < 0:
        print("WARNING: Bearish divergence - price up, OBV down")
    elif price_change < -20 and obv_change > 0:
        print("WARNING: Bullish divergence - price down, OBV up")
    else:
        print(f"Price change (10 bars): {price_change:.1f} pips")
        print(f"OBV change (10 bars): {obv_change:.0f}")
    
    # Last 48 hours analysis
    print(f"\n--- LAST 48 HOURS (12 H4 candles) ---")
    last_48h = df_h4.tail(12)
    
    high_48h = last_48h['High'].max()
    low_48h = last_48h['Low'].min()
    range_48h = (high_48h - low_48h) / pip_mult
    
    print(f"High: {high_48h:.5f}")
    print(f"Low: {low_48h:.5f}")
    print(f"Range: {range_48h:.1f} pips")
    print(f"ATR (avg): {last_48h['ATR'].mean()/pip_mult:.1f} pips")
    
    # Price action analysis
    print(f"\n--- PRICE ACTION ---")
    for i in range(-6, 0):
        bar = df_h4.iloc[i]
        bar_time = bar.name if hasattr(bar, 'name') else f"Bar {i}"
        direction = 'BULL' if bar['Close'] > bar['Open'] else 'BEAR'
        body = abs(bar['Close'] - bar['Open']) / pip_mult
        wick = (bar['High'] - bar['Low']) / pip_mult
        print(f"  {bar_time}: {direction} Body={body:.1f} Wick={wick:.1f} RSI={bar['RSI']:.1f}")
    
    # Signal analysis
    print(f"\n--- SIGNAL ANALYSIS ---")
    
    # Check if we're near a level
    near_level = False
    level_type = None
    level_price = None
    
    if support:
        for s in support:
            dist = (current['Close'] - s) / pip_mult
            if 0 <= dist <= 25:
                near_level = True
                level_type = 'SUPPORT'
                level_price = s
                print(f"NEAR SUPPORT: {s:.5f} ({dist:.1f} pips away)")
                break
    
    if not near_level and resistance:
        for r in resistance:
            dist = (r - current['Close']) / pip_mult
            if 0 <= dist <= 25:
                near_level = True
                level_type = 'RESISTANCE'
                level_price = r
                print(f"NEAR RESISTANCE: {r:.5f} ({dist:.1f} pips away)")
                break
    
    if not near_level:
        print("NOT near any key level (within 25 pips)")
    
    # Check RSI conditions
    if current['RSI'] < 30:
        print(f"RSI OVERSOLD: {current['RSI']:.1f}")
    elif current['RSI'] > 70:
        print(f"RSI OVERBOUGHT: {current['RSI']:.1f}")
    else:
        print(f"RSI NEUTRAL: {current['RSI']:.1f}")
    
    # Would we have a signal?
    print(f"\n--- WOULD WE HAVE A SIGNAL? ---")
    
    signal = None
    if regime == 'TREND' and trend != 'NEUTRAL':
        if trend == 'UP' and near_level and level_type == 'SUPPORT':
            signal = 'LONG'
            print(f"TREND mode, UP trend, near support -> LONG signal")
        elif trend == 'DOWN' and near_level and level_type == 'RESISTANCE':
            signal = 'SHORT'
            print(f"TREND mode, DOWN trend, near resistance -> SHORT signal")
        else:
            print(f"TREND mode but no valid setup")
    elif regime == 'RANGE':
        if current['RSI'] < 30 and near_level and level_type == 'SUPPORT':
            signal = 'LONG'
            print(f"RANGE mode, RSI oversold, near support -> LONG signal")
        elif current['RSI'] > 70 and near_level and level_type == 'RESISTANCE':
            signal = 'SHORT'
            print(f"RANGE mode, RSI overbought, near resistance -> SHORT signal")
        else:
            print(f"RANGE mode but RSI not at extreme or not near level")
    else:
        print(f"TRANSITION zone - no signal")
    
    return {
        'instrument': instrument,
        'price': current['Close'],
        'rsi': current['RSI'],
        'adx': current['ADX'],
        'atr': current['ATR']/pip_mult,
        'trend': trend,
        'regime': regime,
        'obv_trend': obv_trend,
        'near_level': near_level,
        'signal': signal
    }

def main():
    print("="*60)
    print("JPY PAIRS ANALYSIS - LAST 48 HOURS")
    print(f"Time: {datetime.now()}")
    print("="*60)
    
    results = []
    
    with ForexConnect() as fx:
        print(f"\nConnecting to FXCM...")
        fx.login(USER_ID, PASSWORD, URL, CONNECTION)
        print(f"Connected!")
        
        for pair in PAIRS:
            result = analyze_pair(fx, pair)
            if result:
                results.append(result)
        
        fx.logout()
    
    print(f"\n{'='*60}")
    print("SUMMARY")
    print(f"{'='*60}")
    
    for r in results:
        print(f"\n{r['instrument']}:")
        print(f"  Price: {r['price']:.5f}")
        print(f"  Trend: {r['trend']}, Regime: {r['regime']}")
        print(f"  RSI: {r['rsi']:.1f}, ADX: {r['adx']:.1f}, ATR: {r['atr']:.1f} pips")
        print(f"  OBV: {r['obv_trend']}")
        print(f"  Near Level: {r['near_level']}")
        print(f"  Signal: {r['signal'] or 'NONE'}")

if __name__ == '__main__':
    main()
