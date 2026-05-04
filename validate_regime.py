#!/usr/bin/env python3
"""
Validate Regime Analysis
=========================
Verify the regime classification and RSI signals with specific examples.

Usage:
    python validate_regime.py --instrument EUR/JPY --timeframe H1
"""

import argparse
import sys
import os
from datetime import datetime, timedelta
import pandas as pd
import numpy as np

from forexconnect import ForexConnect


def calculate_adx(df, period=14):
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
    
    df['ADX'] = adx
    df['PLUS_DI'] = plus_di
    df['MINUS_DI'] = minus_di
    
    return df


def calculate_atr(df, period=14):
    high = df['High']
    low = df['Low']
    close = df['Close']
    
    tr1 = high - low
    tr2 = abs(high - close.shift())
    tr3 = abs(low - close.shift())
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    
    df['ATR'] = tr.rolling(window=period).mean()
    df['ATR_PCT'] = (df['ATR'] / df['Close']) * 100
    
    return df


def calculate_rsi(df, period=14):
    close = df['Close']
    delta = close.diff()
    gain = delta.where(delta > 0, 0).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss
    df['RSI'] = 100 - (100 / (1 + rs))
    return df


def calculate_sma(df, period=20):
    df['SMA_20'] = df['Close'].rolling(window=period).mean()
    return df


def classify_regime(df):
    df = calculate_adx(df, 14)
    df = calculate_atr(df, 14)
    df = calculate_sma(df, 20)
    
    regimes = []
    
    for i in range(len(df)):
        row = df.iloc[i]
        
        if pd.isna(row['ADX']) or pd.isna(row['ATR_PCT']):
            regimes.append('UNKNOWN')
            continue
        
        adx = row['ADX']
        atr_pct = row['ATR_PCT']
        
        if pd.isna(row['SMA_20']):
            regimes.append('UNKNOWN')
            continue
        
        if atr_pct > 0.5:
            regime = 'VOLATILE'
        elif atr_pct < 0.2:
            regime = 'CALM'
        elif adx > 25:
            if row['PLUS_DI'] > row['MINUS_DI']:
                regime = 'STRONG_UP'
            else:
                regime = 'STRONG_DOWN'
        elif adx > 15:
            regime = 'WEAK_TREND'
        else:
            regime = 'RANGE'
        
        regimes.append(regime)
    
    df['REGIME'] = regimes
    return df


def validate_with_examples(df, instrument):
    """Validate by looking at specific regime examples"""
    print(f"\n{'='*70}")
    print(f"VALIDATION: Checking specific examples for {instrument}")
    print(f"{'='*70}")
    
    df = calculate_rsi(df)
    df = classify_regime(df)
    
    for regime in ['STRONG_UP', 'STRONG_DOWN', 'CALM', 'RANGE']:
        regime_df = df[df['REGIME'] == regime]
        
        if len(regime_df) == 0:
            continue
        
        print(f"\n--- {regime} (n={len(regime_df)}) ---")
        
        extreme_rsi = regime_df[(regime_df['RSI'] < 30) | (regime_df['RSI'] > 70)]
        
        if len(extreme_rsi) > 0:
            print(f"  Bars with RSI <30 or >70: {len(extreme_rsi)} ({len(extreme_rsi)/len(regime_df)*100:.1f}%)")
            print(f"  RSI < 30 (LONG signal): {len(regime_df[regime_df['RSI'] < 30])}")
            print(f"  RSI > 70 (SHORT signal): {len(regime_df[regime_df['RSI'] > 70])}")
            
            if regime in ['STRONG_UP', 'STRONG_DOWN']:
                print(f"  ⚠️  Counter-trading risk: RSI signals go AGAINST trend in {regime}")
        else:
            print(f"  No extreme RSI values")


def validate_contradiction(df):
    """Validate the RSI-Tred contradiction with data"""
    print(f"\n{'='*70}")
    print(f"VALIDATION: RSI vs Trend Contradiction Analysis")
    print(f"{'='*70}")
    
    df = calculate_rsi(df)
    df = calculate_adx(df)
    df = calculate_sma(df)
    
    df['SMA_20'] = df['Close'].rolling(window=20).mean()
    df['H4_TREND'] = 'NEUTRAL'
    
    for i in range(3, len(df)):
        recent = df.iloc[i-3:i+1]
        if all(recent['Close'] > recent['SMA_20']):
            df.iloc[i, df.columns.get_loc('H4_TREND')] = 'UP'
        elif all(recent['Close'] < recent['SMA_20']):
            df.iloc[i, df.columns.get_loc('H4_TREND')] = 'DOWN'
    
    long_signals = df[df['RSI'] < 30]
    short_signals = df[df['RSI'] > 70]
    
    print(f"\nRSI LONG signals (RSI < 30): {len(long_signals)}")
    print(f"  - In UP trend: {len(long_signals[long_signals['H4_TREND'] == 'UP'])}")
    print(f"  - In DOWN trend: {len(long_signals[long_signals['H4_TREND'] == 'DOWN'])}")
    print(f"  - In NEUTRAL: {len(long_signals[long_signals['H4_TREND'] == 'NEUTRAL'])}")
    
    print(f"\nRSI SHORT signals (RSI > 70): {len(short_signals)}")
    print(f"  - In UP trend: {len(short_signals[short_signals['H4_TREND'] == 'UP'])}")
    print(f"  - In DOWN trend: {len(short_signals[short_signals['H4_TREND'] == 'DOWN'])}")
    print(f"  - In NEUTRAL: {len(short_signals[short_signals['H4_TREND'] == 'NEUTRAL'])}")
    
    total_rsi_signals = len(long_signals) + len(short_signals)
    if total_rsi_signals > 0:
        contradiction = len(long_signals[long_signals['H4_TREND'] == 'UP']) + len(short_signals[short_signals['H4_TREND'] == 'DOWN'])
        print(f"\n⚠️  CONTRAINDICATION RATE: {contradiction}/{total_rsi_signals} = {contradiction/total_rsi_signals*100:.1f}%")
        print(f"   (RSI signals that go AGAINST the trend)")


def validate_trade_opportunity(df, instrument):
    """What if we only traded with trend?"""
    print(f"\n{'='*70}")
    print(f"VALIDATION: Trade Opportunities with Different Logic")
    print(f"{'='*70}")
    
    df = calculate_rsi(df)
    df = calculate_adx(df)
    df = calculate_sma(df)
    
    df['SMA_20'] = df['Close'].rolling(window=20).mean()
    df['H4_TREND'] = 'NEUTRAL'
    
    for i in range(3, len(df)):
        recent = df.iloc[i-3:i+1]
        if all(recent['Close'] > recent['SMA_20']):
            df.iloc[i, df.columns.get_loc('H4_TREND')] = 'UP'
        elif all(recent['Close'] < recent['SMA_20']):
            df.iloc[i, df.columns.get_loc('H4_TREND')] = 'DOWN'
    
    df['ADX'] = df['ADX'].fillna(0)
    
    scenarios = {
        'Current (RSI 25/75 + D1 trend)': {
            'LONG': (df['RSI'] < 25) & (df['H4_TREND'] == 'UP'),
            'SHORT': (df['RSI'] > 75) & (df['H4_TREND'] == 'DOWN')
        },
        'Pullback (RSI 30/70 + trend pullback)': {
            'LONG': (df['RSI'] < 30) & (df['H4_TREND'] == 'UP') & (df['ADX'] > 20),
            'SHORT': (df['RSI'] > 70) & (df['H4_TREND'] == 'DOWN') & (df['ADX'] > 20)
        },
        'Pure trend (no RSI)': {
            'LONG': (df['H4_TREND'] == 'UP'),
            'SHORT': (df['H4_TREND'] == 'DOWN')
        },
        'Range + RSI': {
            'LONG': (df['RSI'] < 30) & (df['ADX'] < 20),
            'SHORT': (df['RSI'] > 70) & (df['ADX'] < 20)
        },
    }
    
    print(f"\nScenario                          | LONG    | SHORT   | TOTAL")
    print(f"-" * 65)
    
    for name, signals in scenarios.items():
        long_count = signals['LONG'].sum()
        short_count = signals['SHORT'].sum()
        total = long_count + short_count
        print(f"{name:35} | {long_count:6} | {short_count:6} | {total:5}")


def main():
    parser = argparse.ArgumentParser(description='Validate Regime Analysis')
    parser.add_argument('--instrument', default='EUR/JPY', help='Instrument')
    parser.add_argument('--timeframe', default='H1', choices=['H1', 'H4', 'D1'])
    parser.add_argument('--start', default='2024-01-01')
    parser.add_argument('--end', default='2025-01-01')
    
    args = parser.parse_args()
    
    fx = ForexConnect()
    fx.login(user_id='D103537483', password='gUy7p', 
             url='www.fxcorporate.com/Hosts.jsp', connection='Demo')
    
    date_from = datetime.strptime(args.start, '%Y-%m-%d')
    date_to = datetime.strptime(args.end, '%Y-%m-%d')
    
    data = fx.get_history(instrument=args.instrument, timeframe=args.timeframe,
                         date_from=date_from, date_to=date_to)
    
    df = pd.DataFrame(data)
    df['datetime'] = pd.to_datetime(df['Date'])
    df.set_index('datetime', inplace=True)
    df = df.sort_index()
    df = df.rename(columns={'BidClose': 'Close', 'BidOpen': 'Open',
                           'BidHigh': 'High', 'BidLow': 'Low'})
    
    print(f"Data loaded: {len(df)} bars")
    
    validate_with_examples(df, args.instrument)
    validate_contradiction(df)
    validate_trade_opportunity(df, args.instrument)
    
    fx.logout()


if __name__ == '__main__':
    main()