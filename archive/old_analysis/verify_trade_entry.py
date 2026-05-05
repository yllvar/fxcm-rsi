#!/usr/bin/env python3
"""
Trade Entry Verification
=========================

Fetch the exact H4 and H1 bars at the time of each trade entry
and compare with logged values.
"""

import sys
import os
from datetime import datetime, timedelta
import pandas as pd
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from forexconnect import ForexConnect, fxcorepy, Common

PAIRS_CONFIG = {
    'EUR/JPY': {'pip_mult': 0.01},
    'GBP/JPY': {'pip_mult': 0.01},
    'AUD/JPY': {'pip_mult': 0.01},
}

RSI_PERIOD = 14
SWING_LOOKBACK = 3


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
    
    plus_dm = plus_dm.where(plus_dm > 0, 0)
    minus_dm = minus_dm.where(minus_dm > 0, 0)
    
    tr1 = high - low
    tr2 = abs(high - close.shift())
    tr3 = abs(low - close.shift())
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    
    atr = tr.rolling(window=period).mean()
    
    plus_di = 100 * (plus_dm.rolling(window=period).mean() / atr.replace(0, np.nan))
    minus_di = 100 * (minus_dm.rolling(window=period).mean() / atr.replace(0, np.nan))
    
    plus_di = plus_di.replace([np.inf, -np.inf], np.nan).fillna(0)
    minus_di = minus_di.replace([np.inf, -np.inf], np.nan).fillna(0)
    
    dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di).replace(0, np.nan)
    adx = dx.rolling(window=period).mean()
    
    df['ADX'] = adx
    df['PLUS_DI'] = plus_di
    df['MINUS_DI'] = minus_di
    
    return df


def calculate_swing_points(df, lookback=3):
    df = df.copy()
    df['IsSwingHigh'] = False
    df['IsSwingLow'] = False
    df['SwingHigh'] = np.nan
    df['SwingLow'] = np.nan
    
    for i in range(lookback, len(df) - lookback):
        is_swing_high = True
        for j in range(1, lookback + 1):
            if df['High'].iloc[i] <= df['High'].iloc[i-j] or df['High'].iloc[i] <= df['High'].iloc[i+j]:
                is_swing_high = False
                break
        
        if is_swing_high:
            df.iloc[i, df.columns.get_loc('IsSwingHigh')] = True
            df.iloc[i, df.columns.get_loc('SwingHigh')] = df['High'].iloc[i]
        
        is_swing_low = True
        for j in range(1, lookback + 1):
            if df['Low'].iloc[i] >= df['Low'].iloc[i-j] or df['Low'].iloc[i] >= df['Low'].iloc[j+j]:
                is_swing_low = False
                break
        
        if is_swing_low:
            df.iloc[i, df.columns.get_loc('IsSwingLow')] = True
            df.iloc[i, df.columns.get_loc('SwingLow')] = df['Low'].iloc[i]
    
    return df


def get_recent_swing(df, swing_type='high', lookback=20):
    if swing_type == 'high':
        swings = df[df['IsSwingHigh'] == True]
    else:
        swings = df[df['IsSwingLow'] == True]
    
    if len(swings) > 0:
        last_swing = swings.iloc[-1]
        return last_swing['High'] if swing_type == 'high' else last_swing['Low'], swings.index[-1]
    
    return None, None


def verify_trade_entry(instrument, entry_time_str, logged_values):
    """
    Verify a specific trade entry
    
    entry_time_str: UTC time string like '2026-04-17 10:53:00'
    logged_values: dict with logged values to compare
    """
    
    print(f"\n{'='*70}")
    print(f"TRADE ENTRY VERIFICATION: {instrument}")
    print(f"Entry Time: {entry_time_str}")
    print(f"{'='*70}")
    
    entry_time = datetime.strptime(entry_time_str, '%Y-%m-%d %H:%M:%S')
    pip_mult = PAIRS_CONFIG.get(instrument, {}).get('pip_mult', 0.01)
    
    with ForexConnect() as fx:
        fx.login(os.environ.get('FXCM_USER_ID', 'D103537483'),
                 os.environ.get('FXCM_PASSWORD', 'gUy7p'),
                 os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp'),
                 os.environ.get('FXCM_CONNECTION', 'Demo'))
        
        # Get H4 data (need bars BEFORE entry time)
        start_date = entry_time - timedelta(days=10)
        end_date = entry_time + timedelta(hours=4)  # A bit after entry
        
        print(f"\nFetching H4 data from {start_date} to {end_date}...")
        history_h4 = fx.get_history(instrument, 'H4', start_date, end_date)
        
        if history_h4 is None or len(history_h4) == 0:
            print(f"  ERROR: No H4 data")
            fx.logout()
            return
        
        df_h4 = pd.DataFrame(history_h4)
        df_h4['datetime'] = pd.to_datetime(df_h4['Date'])
        df_h4.set_index('datetime', inplace=True)
        df_h4 = df_h4.sort_index()
        df_h4 = df_h4.rename(columns={
            'BidClose': 'Close',
            'BidOpen': 'Open',
            'BidHigh': 'High',
            'BidLow': 'Low'
        })
        
        print(f"  Got {len(df_h4)} H4 bars")
        
        # Get H1 data
        start_date_h1 = entry_time - timedelta(days=5)
        end_date_h1 = entry_time + timedelta(hours=1)
        
        print(f"\nFetching H1 data from {start_date_h1} to {end_date_h1}...")
        history_h1 = fx.get_history(instrument, 'H1', start_date_h1, end_date_h1)
        
        if history_h1 is None or len(history_h1) == 0:
            print(f"  ERROR: No H1 data")
            fx.logout()
            return
        
        df_h1 = pd.DataFrame(history_h1)
        df_h1['datetime'] = pd.to_datetime(df_h1['Date'])
        df_h1.set_index('datetime', inplace=True)
        df_h1 = df_h1.sort_index()
        df_h1 = df_h1.rename(columns={
            'BidClose': 'Close',
            'BidOpen': 'Open',
            'BidHigh': 'High',
            'BidLow': 'Low'
        })
        
        print(f"  Got {len(df_h1)} H1 bars")
        
        # Calculate indicators
        df_h4 = calculate_rsi(df_h4, RSI_PERIOD)
        df_h4 = calculate_adx_di(df_h4, 14)
        df_h4 = calculate_swing_points(df_h4, SWING_LOOKBACK)
        
        df_h1 = calculate_rsi(df_h1, RSI_PERIOD)
        
        # Find the H4 bar that was used for signal (previous confirmed bar)
        # At entry time, the code uses df_h4.iloc[-2] which is the bar BEFORE the current bar
        # So we need to find the bar that ends BEFORE entry_time
        
        print(f"\n{'='*70}")
        print("H4 BARS AROUND ENTRY TIME")
        print(f"{'='*70}")
        
        for i in range(len(df_h4)):
            bar_time = df_h4.index[i]
            bar_end = bar_time + timedelta(hours=4)
            
            if bar_time <= entry_time < bar_end:
                # This is the CURRENT bar at entry time
                print(f"\nCURRENT bar (at entry time):")
                print(f"  Time: {bar_time}")
                print(f"  OHLC: O={df_h4['Open'].iloc[i]:.5f} H={df_h4['High'].iloc[i]:.5f} L={df_h4['Low'].iloc[i]:.5f} C={df_h4['Close'].iloc[i]:.5f}")
                
                # The PREVIOUS bar (used for DI/ADX)
                if i > 0:
                    prev_bar = df_h4.iloc[i-1]
                    print(f"\nPREVIOUS bar (used for DI/ADX):")
                    print(f"  Time: {df_h4.index[i-1]}")
                    print(f"  OHLC: O={prev_bar['Open']:.5f} H={prev_bar['High']:.5f} L={prev_bar['Low']:.5f} C={prev_bar['Close']:.5f}")
                    print(f"  RSI: {prev_bar['RSI']:.2f}")
                    print(f"  ADX: {prev_bar['ADX']:.2f}")
                    print(f"  +DI: {prev_bar['PLUS_DI']:.2f}")
                    print(f"  -DI: {prev_bar['MINUS_DI']:.2f}")
                    print(f"  Trend: {'UP' if prev_bar['PLUS_DI'] > prev_bar['MINUS_DI'] else 'DOWN'}")
                    
                    # Get swing points at this time
                    df_up_to_prev = df_h4.iloc[:i]
                    df_up_to_prev = calculate_swing_points(df_up_to_prev, SWING_LOOKBACK)
                    
                    swing_high, _ = get_recent_swing(df_up_to_prev, 'high')
                    swing_low, _ = get_recent_swing(df_up_to_prev, 'low')
                    
                    print(f"\nSwing points (at entry time):")
                    print(f"  Swing High: {swing_high:.5f}" if swing_high else "  Swing High: None")
                    print(f"  Swing Low: {swing_low:.5f}" if swing_low else "  Swing Low: None")
                    
                    # Compare with logged values
                    print(f"\n{'='*70}")
                    print("COMPARISON WITH LOGGED VALUES")
                    print(f"{'='*70}")
                    
                    print(f"\n+DI:")
                    print(f"  Logged: {logged_values.get('plus_di', 'N/A')}")
                    print(f"  Actual: {prev_bar['PLUS_DI']:.2f}")
                    print(f"  Match: {'YES' if abs(float(logged_values.get('plus_di', 0)) - prev_bar['PLUS_DI']) < 0.1 else 'NO'}")
                    
                    print(f"\n-DI:")
                    print(f"  Logged: {logged_values.get('minus_di', 'N/A')}")
                    print(f"  Actual: {prev_bar['MINUS_DI']:.2f}")
                    print(f"  Match: {'YES' if abs(float(logged_values.get('minus_di', 0)) - prev_bar['MINUS_DI']) < 0.1 else 'NO'}")
                    
                    print(f"\nADX:")
                    print(f"  Logged: {logged_values.get('adx', 'N/A')}")
                    print(f"  Actual: {prev_bar['ADX']:.2f}")
                    print(f"  Match: {'YES' if abs(float(logged_values.get('adx', 0)) - prev_bar['ADX']) < 0.1 else 'NO'}")
                    
                    if swing_high:
                        print(f"\nSwing High:")
                        print(f"  Logged: {logged_values.get('swing_high', 'N/A')}")
                        print(f"  Actual: {swing_high:.5f}")
                        print(f"  Match: {'YES' if abs(float(logged_values.get('swing_high', 0)) - swing_high) < 0.0001 else 'NO'}")
                    
                    if swing_low:
                        print(f"\nSwing Low:")
                        print(f"  Logged: {logged_values.get('swing_low', 'N/A')}")
                        print(f"  Actual: {swing_low:.5f}")
                        print(f"  Match: {'YES' if abs(float(logged_values.get('swing_low', 0)) - swing_low) < 0.0001 else 'NO'}")
                
                break
        
        # Find the H1 bar for RSI
        print(f"\n{'='*70}")
        print("H1 BAR FOR RSI")
        print(f"{'='*70}")
        
        for i in range(len(df_h1)):
            bar_time = df_h1.index[i]
            bar_end = bar_time + timedelta(hours=1)
            
            if bar_time <= entry_time < bar_end:
                bar = df_h1.iloc[i]
                print(f"\nH1 bar (at entry time):")
                print(f"  Time: {bar_time}")
                print(f"  OHLC: O={bar['Open']:.5f} H={bar['High']:.5f} L={bar['Low']:.5f} C={bar['Close']:.5f}")
                print(f"  RSI: {bar['RSI']:.2f}")
                
                print(f"\nRSI Comparison:")
                print(f"  Logged: {logged_values.get('rsi', 'N/A')}")
                print(f"  Actual: {bar['RSI']:.2f}")
                print(f"  Match: {'YES' if abs(float(logged_values.get('rsi', 0)) - bar['RSI']) < 0.1 else 'NO'}")
                
                break
        
        fx.logout()


# Trade entries to verify
TRADES = [
    {
        'instrument': 'EUR/JPY',
        'entry_time': '2026-04-17 10:53:00',
        'logged_values': {
            'plus_di': 18.6,
            'minus_di': 15.8,
            'adx': 27.4,
            'rsi': 64.4,
            'swing_high': 187.68800,
            'swing_low': 187.08800,
        }
    },
    {
        'instrument': 'GBP/JPY',
        'entry_time': '2026-04-17 13:05:00',
        'logged_values': {
            'plus_di': 13.7,
            'minus_di': 22.9,
            'adx': 24.6,
            'rsi': 42.0,
            'swing_high': 215.89700,
            'swing_low': 215.09800,
        }
    },
]


if __name__ == '__main__':
    for trade in TRADES:
        verify_trade_entry(
            trade['instrument'],
            trade['entry_time'],
            trade['logged_values']
        )
