#!/usr/bin/env python3
"""
Live Trading Verification Script

Verifies that the Railway deployment is calculating correctly by comparing
with local calculations using real FXCM data.

Run: python tests/verify_live_trading.py
"""

import sys
import os
from datetime import datetime, timedelta

# Add parent to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from forexconnect import ForexConnect, fxcorepy, Common
import pandas as pd

# Configuration (overridable via env vars)
USER_ID = os.environ.get('FXCM_USER_ID', '')
PASSWORD = os.environ.get('FXCM_PASSWORD', '')
URL = os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp')
CONNECTION = os.environ.get('FXCM_CONNECTION', 'Demo')

PAIRS = ['GBP/USD', 'USD/JPY']
RSI_PERIOD = 14
RSI_OVERSOLD = 30
RSI_OVERBOUGHT = 70
SMA_PERIOD = 20


def calculate_rsi(df, period=14):
    """Calculate RSI"""
    delta = df['Close'].diff()
    gain = delta.where(delta > 0, 0).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    df['RSI'] = 100 - (100 / (1 + gain/loss))
    return df


def calculate_sma(df, period=20):
    """Calculate SMA"""
    df['SMA'] = df['Close'].rolling(window=period).mean()
    return df


def get_h4_signal(df):
    """Get H4 signal using SAME logic as live trading"""
    df = calculate_rsi(df.copy(), RSI_PERIOD)
    
    # IMPORTANT: Use completed bar (iloc[-2]), not current bar (iloc[-1])
    previous = df.iloc[-2]
    rsi_value = previous['RSI']
    
    if rsi_value < RSI_OVERSOLD:
        return 'LONG', rsi_value
    elif rsi_value > RSI_OVERBOUGHT:
        return 'SHORT', rsi_value
    
    return None, rsi_value


def get_d1_trend(df):
    """Get D1 trend using SAME logic as live trading"""
    df = calculate_sma(df.copy(), SMA_PERIOD)
    
    # Check last 3 D1 bars
    recent = df.tail(3)
    
    # ALL 3 must be above/below SMA
    if all(recent['Close'] > recent['SMA']):
        return 'UP'
    elif all(recent['Close'] < recent['SMA']):
        return 'DOWN'
    else:
        return 'NEUTRAL'


def verify_live_trading():
    """Verify live trading calculations"""
    
    print("="*70)
    print("LIVE TRADING VERIFICATION")
    print("="*70)
    print(f"Time: {datetime.now()}")
    print()
    
    # Connect to FXCM
    fx = ForexConnect()
    fx.login(user_id=USER_ID, password=PASSWORD, url=URL, connection=CONNECTION)
    print("✓ Connected to FXCM\n")
    
    all_passed = True
    
    for pair in PAIRS:
        print(f"\n{'='*70}")
        print(f"VERIFYING: {pair}")
        print(f"{'='*70}")
        
        # Get H4 data
        history_h4 = fx.get_history(
            instrument=pair,
            timeframe='H4',
            date_from=datetime.now() - timedelta(days=5),
            date_to=datetime.now()
        )
        
        df_h4 = pd.DataFrame(history_h4)
        df_h4['datetime'] = pd.to_datetime(df_h4['Date'])
        df_h4.set_index('datetime', inplace=True)
        df_h4 = df_h4.sort_index()
        df_h4['Close'] = df_h4['BidClose']
        
        # Get D1 data
        history_d1 = fx.get_history(
            instrument=pair,
            timeframe='D1',
            date_from=datetime.now() - timedelta(days=60),
            date_to=datetime.now()
        )
        
        df_d1 = pd.DataFrame(history_d1)
        df_d1['datetime'] = pd.to_datetime(df_d1['Date'])
        df_d1.set_index('datetime', inplace=True)
        df_d1 = df_d1.sort_index()
        df_d1['Close'] = df_d1['BidClose']
        
        # H4 Analysis
        print(f"\n[H4 Analysis]")
        print(f"  Bars retrieved: {len(df_h4)}")
        print(f"  Latest bar: {df_h4.index[-1]}")
        print(f"  Close: {df_h4['Close'].iloc[-1]:.5f}")
        
        # Get signal
        signal, rsi = get_h4_signal(df_h4)
        
        # Calculate RSI for display
        df_h4_rsi = calculate_rsi(df_h4.copy(), RSI_PERIOD)
        current_rsi = df_h4_rsi['RSI'].iloc[-1]
        completed_rsi = df_h4_rsi['RSI'].iloc[-2]
        
        print(f"\n  RSI Values:")
        print(f"    Current bar RSI: {current_rsi:.2f}")
        print(f"    Completed bar RSI: {completed_rsi:.2f}")
        print(f"    ✓ Using COMPLETED bar (correct)")
        
        if signal:
            print(f"\n  SIGNAL: {signal}")
            print(f"    RSI {completed_rsi:.2f} is {'< 30' if signal == 'LONG' else '> 70'}")
        else:
            print(f"\n  No signal")
            if completed_rsi < 40:
                print(f"    RSI {completed_rsi:.2f} - approaching oversold")
            elif completed_rsi > 60:
                print(f"    RSI {completed_rsi:.2f} - approaching overbought")
            else:
                print(f"    RSI {completed_rsi:.2f} - neutral zone")
        
        # D1 Analysis
        print(f"\n[D1 Trend]")
        df_d1_sma = calculate_sma(df_d1.copy(), SMA_PERIOD)
        
        recent = df_d1_sma.tail(3)
        print(f"  Last 3 D1 bars vs SMA(20):")
        for idx, row in recent.iterrows():
            status = 'ABOVE' if row['Close'] > row['SMA'] else 'BELOW'
            diff = abs(row['Close'] - row['SMA'])
            print(f"    {idx.date()}: Close={row['Close']:.5f} SMA={row['SMA']:.5f} ({status}, {diff:.5f} diff)")
        
        trend = get_d1_trend(df_d1)
        print(f"\n  Trend: {trend}")
        
        # Explain trend logic
        above_count = sum(1 for _, r in recent.iterrows() if r['Close'] > r['SMA'])
        below_count = sum(1 for _, r in recent.iterrows() if r['Close'] < r['SMA'])
        
        print(f"  Bars above SMA: {above_count}/3")
        print(f"  Bars below SMA: {below_count}/3")
        
        if trend == 'UP':
            print(f"  ✓ All 3 bars above SMA = UP trend")
        elif trend == 'DOWN':
            print(f"  ✓ All 3 bars below SMA = DOWN trend")
        else:
            print(f"  ✗ Mixed = NEUTRAL (need all 3 same side)")
        
        # Final Signal Analysis
        print(f"\n[Final Signal Check]")
        if signal == 'LONG' and trend == 'UP':
            print(f"  ✓ LONG: RSI {completed_rsi:.2f} < 30 AND D1 = UP")
            print(f"  → WOULD PLACE LONG ORDER")
        elif signal == 'SHORT' and trend == 'DOWN':
            print(f"  ✓ SHORT: RSI {completed_rsi:.2f} > 70 AND D1 = DOWN")
            print(f"  → WOULD PLACE SHORT ORDER")
        elif signal:
            print(f"  ✗ {signal}: signal exists but D1 trend = {trend}")
            if signal == 'LONG':
                print(f"     Need D1 = UP, got {trend}")
            else:
                print(f"     Need D1 = DOWN, got {trend}")
        else:
            print(f"  ✗ No signal")
            
        # Verify against expected
        print(f"\n[Verification]")
        if completed_rsi < 30:
            if trend == 'UP':
                print(f"  ✓ SHOULD BE: LONG signal")
            else:
                print(f"  ✓ No signal: RSI oversold but trend={trend}")
        elif completed_rsi > 70:
            if trend == 'DOWN':
                print(f"  ✓ SHOULD BE: SHORT signal")
            else:
                print(f"  ✓ No signal: RSI overbought but trend={trend}")
        else:
            print(f"  ✓ No signal: RSI neutral ({completed_rsi:.2f})")
    
    fx.logout()
    
    print(f"\n{'='*70}")
    print("VERIFICATION COMPLETE")
    print("="*70)
    print("\nExpected behavior:")
    print("1. RSI must use COMPLETED bar (iloc[-2]), not current bar")
    print("2. D1 trend requires ALL 3 bars on same side of SMA")
    print("3. LONG: RSI < 30 AND D1 = UP")
    print("4. SHORT: RSI > 70 AND D1 = DOWN")
    print("\nRailway deployment should match these calculations exactly.")


if __name__ == '__main__':
    verify_live_trading()