#!/usr/bin/env python3
"""
Analyze why we're getting fewer signals with trend filter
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

RSI_PERIOD = 14
RSI_OVERSOLD = 30
RSI_OVERBOUGHT = 70
ADX_STRONG_TREND = 40
ADX_RANGE = 25
LEVEL_DISTANCE_PIPS = 25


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
    df['PLUS_DI'] = plus_di
    df['MINUS_DI'] = minus_di
    return df


def get_data(fx, instrument, timeframe, days=60):
    date_to = datetime.now()
    date_from = date_to - timedelta(days=days)
    
    history = fx.get_history(
        instrument=instrument,
        timeframe=timeframe,
        date_from=date_from,
        date_to=date_to
    )
    
    if history is None or len(history) == 0:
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
    
    return df


def analyze_signal_filters():
    print("="*70)
    print("SIGNAL FILTER ANALYSIS")
    print("="*70)
    
    with ForexConnect() as fx:
        fx.login(USER_ID, PASSWORD, URL, CONNECTION)
        
        for pair in PAIRS:
            print(f"\n{'='*70}")
            print(f"ANALYZING: {pair}")
            print(f"{'='*70}")
            
            pip_mult = 0.01 if 'JPY' in pair else 0.0001
            
            df_h4 = get_data(fx, pair, 'H4', days=90)
            df_h1 = get_data(fx, pair, 'H1', days=90)
            
            if df_h4 is None or df_h1 is None:
                continue
            
            df_h4 = calculate_rsi(df_h4, RSI_PERIOD)
            df_h4 = calculate_adx(df_h4, 14)
            
            df_h1 = calculate_rsi(df_h1, RSI_PERIOD)
            
            # Count potential signals
            total_bars = 0
            rsi_extreme = 0
            in_range_mode = 0
            trend_aligned = 0
            near_level = 0
            all_conditions = 0
            
            for i in range(30, len(df_h1)):
                total_bars += 1
                
                h1_bar = df_h1.iloc[i]
                h1_time = df_h1.index[i]
                
                h4_idx = df_h4.index.get_indexer([h1_time], method='pad')[0]
                if h4_idx < 5:
                    continue
                
                h4_bar = df_h4.iloc[h4_idx]
                
                rsi = h1_bar['RSI']
                adx = h4_bar['ADX']
                plus_di = h4_bar['PLUS_DI']
                minus_di = h4_bar['MINUS_DI']
                
                if pd.isna(rsi) or pd.isna(adx):
                    continue
                
                # Check RSI extreme
                if rsi > RSI_OVERBOUGHT or rsi < RSI_OVERSOLD:
                    rsi_extreme += 1
                
                # Check RANGE mode
                if adx <= ADX_RANGE:
                    in_range_mode += 1
                    
                    # Check trend alignment
                    trend = 'UP' if plus_di > minus_di else 'DOWN'
                    
                    if rsi > RSI_OVERBOUGHT and trend == 'DOWN':
                        trend_aligned += 1
                    elif rsi < RSI_OVERSOLD and trend == 'UP':
                        trend_aligned += 1
                    
                    # Check near level (simplified)
                    current_price = h1_bar['Close']
                    # Just check if price is in a reasonable range
                    near_level += 1  # Assume always near some level for now
                    
                    # All conditions
                    if (rsi > RSI_OVERBOUGHT and trend == 'DOWN') or \
                       (rsi < RSI_OVERSOLD and trend == 'UP'):
                        all_conditions += 1
            
            print(f"\nTotal H1 bars analyzed: {total_bars}")
            print(f"RSI extreme (>70 or <30): {rsi_extreme} ({rsi_extreme/total_bars*100:.1f}%)")
            print(f"In RANGE mode (ADX <= 25): {in_range_mode} ({in_range_mode/total_bars*100:.1f}%)")
            print(f"Trend aligned with RSI: {trend_aligned} ({trend_aligned/total_bars*100:.1f}%)")
            print(f"All conditions met: {all_conditions} ({all_conditions/total_bars*100:.1f}%)")
            
            # Show ADX distribution
            print(f"\nADX Distribution:")
            print(f"  Min: {df_h4['ADX'].min():.1f}")
            print(f"  Max: {df_h4['ADX'].max():.1f}")
            print(f"  Mean: {df_h4['ADX'].mean():.1f}")
            
            # Show trend direction
            recent = df_h4.tail(20)
            up_trend = (recent['PLUS_DI'] > recent['MINUS_DI']).sum()
            print(f"\nRecent trend direction: {up_trend}/20 bars UP")
        
        fx.logout()


if __name__ == '__main__':
    analyze_signal_filters()
