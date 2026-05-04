#!/usr/bin/env python3
"""
Detailed analysis of GBP/JPY losing trades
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

RSI_PERIOD = 14
RSI_OVERSOLD = 30
RSI_OVERBOUGHT = 70
ADX_STRONG_TREND = 40
ADX_RANGE = 25
LEVEL_DISTANCE_PIPS = 25
TP_PIPS = 20
SL_PIPS = 20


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


def calculate_sma(df, period=20):
    df['SMA'] = df['Close'].rolling(window=period).mean()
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


def analyze_gbpjpy():
    print("="*70)
    print("GBP/JPY DETAILED ANALYSIS")
    print("="*70)
    
    with ForexConnect() as fx:
        fx.login(USER_ID, PASSWORD, URL, CONNECTION)
        
        df_h4 = get_data(fx, 'GBP/JPY', 'H4', days=90)
        df_h1 = get_data(fx, 'GBP/JPY', 'H1', days=90)
        
        if df_h4 is None or df_h1 is None:
            print("ERROR: Could not get data")
            return
        
        df_h4 = calculate_rsi(df_h4, RSI_PERIOD)
        df_h4 = calculate_adx(df_h4, 14)
        df_h4 = calculate_sma(df_h4, 20)
        
        df_h1 = calculate_rsi(df_h1, RSI_PERIOD)
        
        pip_mult = 0.01
        
        # Analyze recent H4 candles
        print("\n--- RECENT H4 CANDLES ---")
        for i in range(-20, 0):
            bar = df_h4.iloc[i]
            adx = bar['ADX']
            rsi = bar['RSI']
            
            if adx >= ADX_STRONG_TREND:
                regime = 'TREND'
            elif adx <= ADX_RANGE:
                regime = 'RANGE'
            else:
                regime = 'TRANSITION'
            
            print(f"{df_h4.index[i]}: RSI={rsi:.1f} ADX={adx:.1f} ({regime})")
        
        # Check ADX distribution
        print("\n--- ADX DISTRIBUTION ---")
        adx_values = df_h4['ADX'].dropna()
        print(f"Min ADX: {adx_values.min():.1f}")
        print(f"Max ADX: {adx_values.max():.1f}")
        print(f"Mean ADX: {adx_values.mean():.1f}")
        print(f"Median ADX: {adx_values.median():.1f}")
        
        # Count regimes
        trend_count = len(df_h4[df_h4['ADX'] >= ADX_STRONG_TREND])
        range_count = len(df_h4[df_h4['ADX'] <= ADX_RANGE])
        transition_count = len(df_h4) - trend_count - range_count
        
        print(f"\nTREND mode (ADX >= 40): {trend_count} bars ({trend_count/len(df_h4)*100:.1f}%)")
        print(f"RANGE mode (ADX <= 25): {range_count} bars ({range_count/len(df_h4)*100:.1f}%)")
        print(f"TRANSITION (25 < ADX < 40): {transition_count} bars ({transition_count/len(df_h4)*100:.1f}%)")
        
        # Check RSI distribution
        print("\n--- RSI DISTRIBUTION ---")
        rsi_values = df_h4['RSI'].dropna()
        print(f"Min RSI: {rsi_values.min():.1f}")
        print(f"Max RSI: {rsi_values.max():.1f}")
        print(f"Mean RSI: {rsi_values.mean():.1f}")
        
        oversold_count = len(df_h4[df_h4['RSI'] < RSI_OVERSOLD])
        overbought_count = len(df_h4[df_h4['RSI'] > RSI_OVERBOUGHT])
        
        print(f"\nOversold (RSI < 30): {oversold_count} bars")
        print(f"Overbought (RSI > 70): {overbought_count} bars")
        
        # Check DI (Directional Index)
        print("\n--- DIRECTIONAL INDEX ---")
        recent = df_h4.tail(20)
        print(f"Recent PLUS_DI mean: {recent['PLUS_DI'].mean():.1f}")
        print(f"Recent MINUS_DI mean: {recent['MINUS_DI'].mean():.1f}")
        
        # Check if GBP/JPY is trending
        if recent['PLUS_DI'].mean() > recent['MINUS_DI'].mean():
            print("GBP/JPY is in UPTREND (PLUS_DI > MINUS_DI)")
        else:
            print("GBP/JPY is in DOWNTREND (MINUS_DI > PLUS_DI)")
        
        # Analyze losing trades
        print("\n--- ANALYZING POTENTIAL TRADES ---")
        
        trades = []
        for i in range(30, len(df_h1) - 20):
            h1_bar = df_h1.iloc[i]
            h1_time = df_h1.index[i]
            
            h4_idx = df_h4.index.get_indexer([h1_time], method='pad')[0]
            if h4_idx < 5:
                continue
            
            h4_bar = df_h4.iloc[h4_idx]
            adx = h4_bar['ADX']
            rsi = h1_bar['RSI']
            
            if pd.isna(adx) or pd.isna(rsi):
                continue
            
            if adx >= ADX_STRONG_TREND:
                regime = 'TREND'
            elif adx <= ADX_RANGE:
                regime = 'RANGE'
            else:
                continue
            
            current_price = h1_bar['Close']
            
            # Check for signals
            signal = None
            if regime == 'RANGE':
                if rsi > RSI_OVERBOUGHT:
                    signal = 'SHORT'
                elif rsi < RSI_OVERSOLD:
                    signal = 'LONG'
            
            if signal:
                # Check outcome
                future = df_h1.iloc[i:i+20]
                entry_price = current_price
                
                if signal == 'LONG':
                    max_move = (future['High'].max() - entry_price) / pip_mult
                    min_move = (entry_price - future['Low'].min()) / pip_mult
                else:
                    max_move = (entry_price - future['Low'].min()) / pip_mult
                    min_move = (future['High'].max() - entry_price) / pip_mult
                
                if max_move >= TP_PIPS:
                    result = 'TP'
                    pnl = TP_PIPS
                elif min_move >= SL_PIPS:
                    result = 'SL'
                    pnl = -SL_PIPS
                else:
                    result = 'TIMEOUT'
                    if signal == 'LONG':
                        pnl = (future['Close'].iloc[-1] - entry_price) / pip_mult
                    else:
                        pnl = (entry_price - future['Close'].iloc[-1]) / pip_mult
                
                trades.append({
                    'time': h1_time,
                    'signal': signal,
                    'entry': entry_price,
                    'rsi': rsi,
                    'adx': adx,
                    'regime': regime,
                    'result': result,
                    'pnl': pnl,
                    'max_move': max_move,
                    'min_move': min_move
                })
        
        if trades:
            df_trades = pd.DataFrame(trades)
            
            print(f"\nTotal signals: {len(df_trades)}")
            print(f"LONG signals: {len(df_trades[df_trades['signal'] == 'LONG'])}")
            print(f"SHORT signals: {len(df_trades[df_trades['signal'] == 'SHORT'])}")
            
            # Analyze by direction
            longs = df_trades[df_trades['signal'] == 'LONG']
            shorts = df_trades[df_trades['signal'] == 'SHORT']
            
            print(f"\nLONG trades:")
            print(f"  Count: {len(longs)}")
            print(f"  Win rate: {len(longs[longs['pnl'] > 0]) / len(longs) * 100:.1f}%" if len(longs) > 0 else "  N/A")
            print(f"  Total P/L: {longs['pnl'].sum():.1f} pips")
            
            print(f"\nSHORT trades:")
            print(f"  Count: {len(shorts)}")
            print(f"  Win rate: {len(shorts[shorts['pnl'] > 0]) / len(shorts) * 100:.1f}%" if len(shorts) > 0 else "  N/A")
            print(f"  Total P/L: {shorts['pnl'].sum():.1f} pips")
            
            # Show losing trades
            print("\n--- LOSING TRADES DETAIL ---")
            losers = df_trades[df_trades['pnl'] < 0]
            for _, trade in losers.head(10).iterrows():
                print(f"{trade['time']}: {trade['signal']} @ {trade['entry']:.3f}")
                print(f"  RSI={trade['rsi']:.1f}, ADX={trade['adx']:.1f}")
                print(f"  Max favorable: {trade['max_move']:.1f} pips")
                print(f"  Max adverse: {trade['min_move']:.1f} pips")
                print(f"  Result: {trade['result']}, P/L: {trade['pnl']:.1f}")
        
        fx.logout()


if __name__ == '__main__':
    analyze_gbpjpy()
