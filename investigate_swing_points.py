#!/usr/bin/env python3
"""
Investigate swing point calculation
"""

from forexconnect import ForexConnect, fxcorepy
import config
import pandas as pd
import numpy as np

def calculate_swing_points(df, lookback=3):
    """Calculate swing highs and lows"""
    df = df.copy()
    
    df['IsSwingHigh'] = False
    df['IsSwingLow'] = False
    df['SwingHigh'] = np.nan
    df['SwingLow'] = np.nan
    
    for i in range(lookback, len(df) - lookback):
        # Check for swing high (peak)
        is_swing_high = True
        for j in range(1, lookback + 1):
            if df['High'].iloc[i] <= df['High'].iloc[i-j] or df['High'].iloc[i] <= df['High'].iloc[i+j]:
                is_swing_high = False
                break
        
        if is_swing_high:
            df.iloc[i, df.columns.get_loc('IsSwingHigh')] = True
            df.iloc[i, df.columns.get_loc('SwingHigh')] = df['High'].iloc[i]
        
        # Check for swing low (trough)
        is_swing_low = True
        for j in range(1, lookback + 1):
            if df['Low'].iloc[i] >= df['Low'].iloc[i-j] or df['Low'].iloc[i] >= df['Low'].iloc[i+j]:
                is_swing_low = False
                break
        
        if is_swing_low:
            df.iloc[i, df.columns.get_loc('IsSwingLow')] = True
            df.iloc[i, df.columns.get_loc('SwingLow')] = df['Low'].iloc[i]
    
    return df

def main():
    fxcm_config = config.get_demo_config()
    
    with ForexConnect() as fx:
        fx.login(fxcm_config.username, fxcm_config.password, fxcm_config.url, fxcm_config.connection)
        
        instrument = 'AUD/JPY'
        
        # Get H4 data
        from datetime import datetime, timedelta
        end_date = datetime.now()
        start_date = end_date - timedelta(days=10)
        
        data = fx.get_history(instrument, 'H4', start_date, end_date)
        
        df = pd.DataFrame(data, columns=['Date', 'BidOpen', 'BidHigh', 'BidLow', 'BidClose', 
                                         'AskOpen', 'AskHigh', 'AskLow', 'AskClose', 'Volume'])
        df['Date'] = pd.to_datetime(df['Date'])
        df['Open'] = df['BidOpen']
        df['High'] = df['BidHigh']
        df['Low'] = df['BidLow']
        df['Close'] = df['BidClose']
        df = df.set_index('Date')
        
        print("="*80)
        print("SWING POINT INVESTIGATION - AUD/JPY H4")
        print("="*80)
        print(f"Total bars: {len(df)}")
        print(f"Lookback: 3")
        print(f"Bars that CAN have swing points: {len(df) - 2*3} (from bar 3 to bar {len(df)-4})")
        print(f"Last 3 bars CANNOT have swing points (need 3 bars on each side)")
        print("="*80)
        
        # Calculate swing points
        df = calculate_swing_points(df, lookback=3)
        
        # Get swing points
        swing_highs = df[df['IsSwingHigh'] == True]
        swing_lows = df[df['IsSwingLow'] == True]
        
        print(f"\nSwing Highs found: {len(swing_highs)}")
        print(f"Swing Lows found: {len(swing_lows)}")
        
        # Show last 10 bars
        print(f"\n{'='*80}")
        print("LAST 10 BARS (with swing point status)")
        print("="*80)
        print(f"{'Date':<22} {'High':<12} {'Low':<12} {'Close':<12} {'SwingHigh':<12} {'SwingLow':<12}")
        print("-"*80)
        
        for i in range(-10, 0):
            bar = df.iloc[i]
            date = df.index[i]
            swing_high = bar['SwingHigh'] if not pd.isna(bar['SwingHigh']) else '-'
            swing_low = bar['SwingLow'] if not pd.isna(bar['SwingLow']) else '-'
            
            print(f"{str(date):<22} {bar['High']:<12.5f} {bar['Low']:<12.5f} {bar['Close']:<12.5f} {swing_high:<12} {swing_low:<12}")
        
        # Show most recent swing points
        print(f"\n{'='*80}")
        print("MOST RECENT SWING POINTS")
        print("="*80)
        
        if len(swing_highs) > 0:
            last_swing_high = swing_highs.iloc[-1]
            last_swing_high_date = swing_highs.index[-1]
            print(f"\nLast Swing High:")
            print(f"  Date: {last_swing_high_date}")
            print(f"  Price: {last_swing_high['High']:.5f}")
            print(f"  Bars ago: {len(df) - swing_highs.index.get_loc(last_swing_high_date) - 1}")
        
        if len(swing_lows) > 0:
            last_swing_low = swing_lows.iloc[-1]
            last_swing_low_date = swing_lows.index[-1]
            print(f"\nLast Swing Low:")
            print(f"  Date: {last_swing_low_date}")
            print(f"  Price: {last_swing_low['Low']:.5f}")
            print(f"  Bars ago: {len(df) - swing_lows.index.get_loc(last_swing_low_date) - 1}")
        
        # Current price
        offers = fx.get_table(ForexConnect.OFFERS)
        for i in range(offers.size):
            offer = offers.get_row(i)
            if offer.instrument == instrument:
                current_price = offer.bid
                print(f"\n{'='*80}")
                print(f"CURRENT PRICE: {current_price:.5f}")
                print("="*80)
                
                if len(swing_highs) > 0:
                    dist_to_swing_high = (current_price - last_swing_high['High']) / 0.01
                    print(f"Distance to Swing High: {dist_to_swing_high:+.1f} pips")
                
                if len(swing_lows) > 0:
                    dist_to_swing_low = (current_price - last_swing_low['Low']) / 0.01
                    print(f"Distance to Swing Low: {dist_to_swing_low:+.1f} pips")
                break
        
        # Show all swing highs
        print(f"\n{'='*80}")
        print("ALL SWING HIGHS (last 10)")
        print("="*80)
        for i in range(-10, 0):
            if len(swing_highs) >= abs(i):
                idx = swing_highs.index[i]
                price = swing_highs.iloc[i]['High']
                bars_ago = len(df) - swing_highs.index.get_loc(idx) - 1
                print(f"  {idx}: {price:.5f} ({bars_ago} bars ago)")
        
        # Show all swing lows
        print(f"\n{'='*80}")
        print("ALL SWING LOWS (last 10)")
        print("="*80)
        for i in range(-10, 0):
            if len(swing_lows) >= abs(i):
                idx = swing_lows.index[i]
                price = swing_lows.iloc[i]['Low']
                bars_ago = len(df) - swing_lows.index.get_loc(idx) - 1
                print(f"  {idx}: {price:.5f} ({bars_ago} bars ago)")

if __name__ == '__main__':
    main()
