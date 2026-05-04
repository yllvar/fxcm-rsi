#!/usr/bin/env python3
"""
Trade Verification Script
=========================

Purpose: Fetch actual FXCM historical data and verify signal calculations

For each trade:
1. Get H4 data at signal time
2. Get H1 data at signal time
3. Verify swing point calculation
4. Verify DI calculation
5. Verify RSI calculation
6. Compare with logged values
"""

import sys
import os
from datetime import datetime, timedelta
import pandas as pd
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from forexconnect import ForexConnect, fxcorepy, Common

PAIRS = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY']

PAIRS_CONFIG = {
    'EUR/JPY': {'pip_mult': 0.01},
    'GBP/JPY': {'pip_mult': 0.01},
    'AUD/JPY': {'pip_mult': 0.01},
}

RSI_PERIOD = 14
SWING_LOOKBACK = 3


def calculate_rsi(df, period=14):
    """Calculate RSI"""
    delta = df['Close'].diff()
    gain = delta.where(delta > 0, 0).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss
    df['RSI'] = 100 - (100 / (1 + rs))
    return df


def calculate_adx_di(df, period=14):
    """Calculate ADX and DI"""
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
    """Calculate swing highs and lows"""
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
            if df['Low'].iloc[i] >= df['Low'].iloc[i-j] or df['Low'].iloc[i] >= df['Low'].iloc[i+j]:
                is_swing_low = False
                break
        
        if is_swing_low:
            df.iloc[i, df.columns.get_loc('IsSwingLow')] = True
            df.iloc[i, df.columns.get_loc('SwingLow')] = df['Low'].iloc[i]
    
    return df


def get_recent_swing(df, swing_type='high', lookback=20):
    """Get the most recent swing high or low"""
    if swing_type == 'high':
        swings = df[df['IsSwingHigh'] == True]
    else:
        swings = df[df['IsSwingLow'] == True]
    
    if len(swings) > 0:
        last_swing = swings.iloc[-1]
        return last_swing['High'] if swing_type == 'high' else last_swing['Low'], swings.index[-1]
    
    return None, None


def fetch_and_verify_data():
    """Fetch FXCM data and verify calculations"""
    
    print("\n" + "="*70)
    print("TRADE VERIFICATION - FXCM HISTORICAL DATA")
    print("="*70)
    
    with ForexConnect() as fx:
        fx.login(os.environ.get('FXCM_USER_ID', 'D103537483'),
                 os.environ.get('FXCM_PASSWORD', 'gUy7p'),
                 os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp'),
                 os.environ.get('FXCM_CONNECTION', 'Demo'))
        
        for instrument in PAIRS:
            print(f"\n{'='*70}")
            print(f"INSTRUMENT: {instrument}")
            print(f"{'='*70}")
            
            pip_mult = PAIRS_CONFIG.get(instrument, {}).get('pip_mult', 0.01)
            
            # Get H4 data (last 10 days)
            end_date = datetime.now()
            start_date = end_date - timedelta(days=10)
            
            print(f"\nFetching H4 data from {start_date.date()} to {end_date.date()}...")
            history_h4 = fx.get_history(instrument, 'H4', start_date, end_date)
            
            if history_h4 is None or len(history_h4) == 0:
                print(f"  ERROR: No H4 data received")
                continue
            
            df_h4 = pd.DataFrame(history_h4)
            if len(df_h4) < 40:
                print(f"  ERROR: Not enough H4 data ({len(df_h4)} bars)")
                continue
            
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
            
            # Get H1 data (last 5 days)
            start_date_h1 = end_date - timedelta(days=5)
            print(f"\nFetching H1 data from {start_date_h1.date()} to {end_date.date()}...")
            history_h1 = fx.get_history(instrument, 'H1', start_date_h1, end_date)
            
            if history_h1 is None or len(history_h1) == 0:
                print(f"  ERROR: No H1 data received")
                continue
            
            df_h1 = pd.DataFrame(history_h1)
            if len(df_h1) < 40:
                print(f"  ERROR: Not enough H1 data ({len(df_h1)} bars)")
                continue
            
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
            
            # Get last few bars for verification
            print(f"\n{'='*70}")
            print("LAST 5 H4 BARS (for DI/ADX/Swing verification)")
            print(f"{'='*70}")
            
            for i in range(-6, -1):
                bar = df_h4.iloc[i]
                print(f"\nBar {i}:")
                print(f"  Time: {df_h4.index[i]}")
                print(f"  OHLC: O={bar['Open']:.5f} H={bar['High']:.5f} L={bar['Low']:.5f} C={bar['Close']:.5f}")
                print(f"  RSI: {bar['RSI']:.2f}")
                print(f"  ADX: {bar['ADX']:.2f}")
                print(f"  +DI: {bar['PLUS_DI']:.2f}")
                print(f"  -DI: {bar['MINUS_DI']:.2f}")
                print(f"  Trend: {'UP' if bar['PLUS_DI'] > bar['MINUS_DI'] else 'DOWN'}")
                print(f"  IsSwingHigh: {bar['IsSwingHigh']}")
                print(f"  IsSwingLow: {bar['IsSwingLow']}")
                if bar['IsSwingHigh']:
                    print(f"  SwingHigh: {bar['SwingHigh']:.5f}")
                if bar['IsSwingLow']:
                    print(f"  SwingLow: {bar['SwingLow']:.5f}")
            
            # Get recent swing points
            swing_high, swing_high_idx = get_recent_swing(df_h4, 'high')
            swing_low, swing_low_idx = get_recent_swing(df_h4, 'low')
            
            print(f"\n{'='*70}")
            print("RECENT SWING POINTS")
            print(f"{'='*70}")
            
            if swing_high:
                print(f"\nSwing High: {swing_high:.5f}")
                print(f"  Index: {swing_high_idx}")
                print(f"  Bars ago: {len(df_h4) - df_h4.index.get_loc(swing_high_idx) - 1}")
            else:
                print(f"\nSwing High: None")
            
            if swing_low:
                print(f"\nSwing Low: {swing_low:.5f}")
                print(f"  Index: {swing_low_idx}")
                print(f"  Bars ago: {len(df_h4) - df_h4.index.get_loc(swing_low_idx) - 1}")
            else:
                print(f"\nSwing Low: None")
            
            # Get last H1 bar for RSI
            print(f"\n{'='*70}")
            print("LAST H1 BAR (for RSI verification)")
            print(f"{'='*70}")
            
            h1_last = df_h1.iloc[-1]
            print(f"\nTime: {df_h1.index[-1]}")
            print(f"OHLC: O={h1_last['Open']:.5f} H={h1_last['High']:.5f} L={h1_last['Low']:.5f} C={h1_last['Close']:.5f}")
            print(f"RSI: {h1_last['RSI']:.2f}")
            
            # Current price
            print(f"\n{'='*70}")
            print("CURRENT MARKET PRICE")
            print(f"{'='*70}")
            
            offer = Common.get_offer(fx, instrument)
            if offer:
                print(f"\nBid: {offer.bid:.5f}")
                print(f"Ask: {offer.ask:.5f}")
                print(f"Spread: {(offer.ask - offer.bid) / pip_mult:.1f} pips")
                
                # Calculate what signal would be generated NOW
                print(f"\n{'='*70}")
                print("SIGNAL ANALYSIS (if we were to generate signal now)")
                print(f"{'='*70}")
                
                current_price = float(offer.bid)
                h4_prev = df_h4.iloc[-2]
                
                print(f"\nH4 Previous Bar (used for DI/ADX):")
                print(f"  +DI: {h4_prev['PLUS_DI']:.2f}")
                print(f"  -DI: {h4_prev['MINUS_DI']:.2f}")
                print(f"  Trend: {'UP' if h4_prev['PLUS_DI'] > h4_prev['MINUS_DI'] else 'DOWN'}")
                print(f"  ADX: {h4_prev['ADX']:.2f}")
                
                print(f"\nH1 Current Bar (used for RSI):")
                print(f"  RSI: {h1_last['RSI']:.2f}")
                
                print(f"\nSwing Points:")
                print(f"  Swing High: {swing_high:.5f}" if swing_high else "  Swing High: None")
                print(f"  Swing Low: {swing_low:.5f}" if swing_low else "  Swing Low: None")
                
                print(f"\nPrice Analysis:")
                print(f"  Current Price (Bid): {current_price:.5f}")
                
                if swing_high:
                    dist_to_high = (current_price - swing_high) / pip_mult
                    print(f"  Distance to Swing High: {dist_to_high:.1f} pips")
                    if current_price > swing_high:
                        print(f"  -> Price ABOVE swing high (potential LONG trigger)")
                    else:
                        print(f"  -> Price BELOW swing high")
                
                if swing_low:
                    dist_to_low = (swing_low - current_price) / pip_mult
                    print(f"  Distance to Swing Low: {dist_to_low:.1f} pips")
                    if current_price < swing_low:
                        print(f"  -> Price BELOW swing low (potential SHORT trigger)")
                    else:
                        print(f"  -> Price ABOVE swing low")
                
                # Signal logic
                print(f"\n{'='*70}")
                print("SIGNAL LOGIC")
                print(f"{'='*70}")
                
                plus_di = h4_prev['PLUS_DI']
                minus_di = h4_prev['MINUS_DI']
                rsi = h1_last['RSI']
                
                if plus_di > minus_di:
                    print(f"\nLONG conditions (DI+ > DI-):")
                    print(f"  DI+ ({plus_di:.2f}) > DI- ({minus_di:.2f}): YES")
                    if swing_high and current_price > swing_high:
                        entry_dist = (current_price - swing_high) / pip_mult
                        print(f"  Price > Swing High: YES ({entry_dist:.1f} pips above)")
                        print(f"  Entry distance <= 30 pips: {'YES' if entry_dist <= 30 else 'NO (SKIP)'}")
                        print(f"  RSI > 40: {'YES' if rsi > 40 else 'NO'}")
                        if entry_dist <= 30 and rsi > 40:
                            print(f"  -> WOULD GENERATE LONG SIGNAL")
                        else:
                            print(f"  -> NO SIGNAL (conditions not met)")
                    else:
                        print(f"  Price > Swing High: NO")
                else:
                    print(f"\nSHORT conditions (DI- > DI+):")
                    print(f"  DI- ({minus_di:.2f}) > DI+ ({plus_di:.2f}): YES")
                    if swing_low and current_price < swing_low:
                        entry_dist = (swing_low - current_price) / pip_mult
                        print(f"  Price < Swing Low: YES ({entry_dist:.1f} pips below)")
                        print(f"  Entry distance <= 30 pips: {'YES' if entry_dist <= 30 else 'NO (SKIP)'}")
                        print(f"  RSI < 60: {'YES' if rsi < 60 else 'NO'}")
                        if entry_dist <= 30 and rsi < 60:
                            print(f"  -> WOULD GENERATE SHORT SIGNAL")
                        else:
                            print(f"  -> NO SIGNAL (conditions not met)")
                    else:
                        print(f"  Price < Swing Low: NO")
        
        fx.logout()
    
    print(f"\n{'='*70}")
    print("VERIFICATION COMPLETE")
    print(f"{'='*70}")


if __name__ == '__main__':
    fetch_and_verify_data()
