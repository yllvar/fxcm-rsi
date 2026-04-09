#!/usr/bin/env python3
"""
Monitor for trading signals and send alerts

Run this in the background to get alerts when trading signals appear.
Usage: python monitor_signals.py &
"""

import sys
import os
from pathlib import Path
import pandas as pd
import numpy as np
from datetime import datetime
import time
import urllib.request
import ssl
import json

os.chdir(Path(__file__).parent)

from forexconnect import ForexConnect
from config import get_demo_config

RSI_OVERSOLD = 30
RSI_OVERBOUGHT = 70
CHECK_INTERVAL = 300  # 5 minutes

PAIRS = ['USD/JPY', 'EUR/JPY', 'AUD/USD', 'USD/CAD']


def calculate_rsi(prices, period=14):
    prices = pd.Series(prices).astype(float)
    delta = prices.diff()
    gain = delta.where(delta > 0, 0.0)
    loss = -delta.where(delta < 0, 0.0)
    avg_gain = gain.rolling(window=period, min_periods=period).mean()
    avg_loss = loss.rolling(window=period, min_periods=period).mean()
    rs = avg_gain / avg_loss
    rsi = 100 - (100 / (1 + rs))
    return rsi


def fetch_dxy():
    try:
        now = datetime.now()
        period1 = int((now - pd.Timedelta(days=90)).timestamp())
        period2 = int((now + pd.Timedelta(days=1)).timestamp())
        
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/DX-Y.NYB?period1={period1}&period2={period2}&interval=1d"
        
        ctx = ssl.create_default_context()
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        response = urllib.request.urlopen(req, context=ctx, timeout=15)
        data = json.loads(response.read().decode())
        
        result = data['chart']['result'][0]
        timestamps = result['timestamp']
        closes = result['indicators']['quote'][0]['close']
        
        dxy_data = []
        for ts, c in zip(timestamps, closes):
            if c is not None:
                dxy_data.append((pd.Timestamp(ts, unit='s'), c))
        
        if not dxy_data:
            return None
        
        dxy_series = pd.Series([c for _, c in dxy_data], index=[t for t, _ in dxy_data])
        dxy_series.sort_index(inplace=True)
        return dxy_series
    except Exception as e:
        print(f"Error fetching DXY: {e}")
        return None


def check_signals(fx):
    """Check for trading signals"""
    
    # Fetch DXY
    dxy = fetch_dxy()
    if dxy is None:
        return []
    
    dxy_sma = dxy.rolling(window=10).mean()
    
    signals = []
    
    for pair in PAIRS:
        try:
            # Get H4 data
            data = fx.get_history(pair, 'H4', pd.Timestamp.now() - pd.Timedelta(days=20), pd.Timestamp.now())
            df = pd.DataFrame(data)
            df.columns = ['DateTime', 'BidOpen', 'BidHigh', 'BidLow', 'BidClose', 'AskOpen', 'AskHigh', 'AskLow', 'AskClose', 'Volume']
            
            # Calculate RSI
            rsi = calculate_rsi(df['BidClose'], 14)
            
            # Get last complete bar (index -2)
            if len(rsi) < 2:
                continue
            
            prev_rsi = rsi.iloc[-2]
            prev_price = df['BidClose'].iloc[-2]
            prev_time = pd.to_datetime(df['DateTime'].iloc[-2])
            
            if np.isnan(prev_rsi):
                continue
            
            # Align DXY
            dxy_aligned = dxy.reindex(df.index, method='ffill')
            dxy_sma_aligned = dxy_sma.reindex(df.index, method='ffill')
            
            dxy_val = dxy_aligned.iloc[-2]
            dxy_sma_val = dxy_sma_aligned.iloc[-2]
            
            if np.isnan(dxy_val) or np.isnan(dxy_sma_val):
                continue
            
            # Check for signals (DYNAMIC: both directions)
            signal = None
            
            if prev_rsi < RSI_OVERSOLD and dxy_val >= dxy_sma_val:
                signal = 'LONG'
                reason = f'RSI={prev_rsi:.2f} < {RSI_OVERSOLD}, DXY={dxy_val:.2f} >= SMA={dxy_sma_val:.2f}'
            elif prev_rsi > RSI_OVERBOUGHT and dxy_val <= dxy_sma_val:
                signal = 'SHORT'
                reason = f'RSI={prev_rsi:.2f} > {RSI_OVERBOUGHT}, DXY={dxy_val:.2f} <= SMA={dxy_sma_val:.2f}'
            
            if signal:
                signals.append({
                    'pair': pair,
                    'signal': signal,
                    'price': prev_price,
                    'rsi': prev_rsi,
                    'dxy': dxy_val,
                    'dxy_sma': dxy_sma_val,
                    'reason': reason,
                    'time': prev_time
                })
                
        except Exception as e:
            print(f"  Error checking {pair}: {e}")
    
    return signals


def main():
    config = get_demo_config()
    
    print(f"""
{'='*80}
SIGNAL MONITOR - Dynamic Direction Trading
{'='*80}
Monitoring {len(PAIRS)} pairs for LONG and SHORT signals
- LONG when RSI < {RSI_OVERSOLD} + DXY above SMA
- SHORT when RSI > {RSI_OVERBOUGHT} + DXY below SMA
Check interval: {CHECK_INTERVAL}s
Press Ctrl+C to stop
{'='*80}

""")
    
    fx = ForexConnect()
    fx.login(config.username, config.password, config.url, config.connection)
    
    try:
        while True:
            now = datetime.now()
            print(f"\n[{now.strftime('%Y-%m-%d %H:%M:%S')}] Checking signals...")
            
            signals = check_signals(fx)
            
            if signals:
                print(f"\n{'='*80}")
                print(f"⚠️  SIGNALS DETECTED!")
                print(f"{'='*80}\n")
                
                for sig in signals:
                    print(f"🔔 {sig['pair']} {sig['signal']}")
                    print(f"   Time: {sig['time']}")
                    print(f"   Price: {sig['price']:.5f}")
                    print(f"   Reason: {sig['reason']}")
                    
                    #.play sound alert (macOS)
                    os.system('afplay /System/Library/Sounds/Glass.aiff')
                
                print(f"\n{'='*80}\n")
            else:
                print("  No signals (all pairs neutral)")
            
            time.sleep(CHECK_INTERVAL)
            
    except KeyboardInterrupt:
        print("\n\nStopping monitor...")
    finally:
        fx.logout()
        print("Disconnected")


if __name__ == '__main__':
    main()