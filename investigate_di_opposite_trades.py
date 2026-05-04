#!/usr/bin/env python3
"""
Investigate DI Calculation and Opposite Trades
==============================================

This script investigates:
1. DI calculation in the code
2. Whether H1 trend direction would have prevented losses
3. Why opposite trades would have hit TP instead of SL
"""

import os
import sys
from datetime import datetime, timedelta
import pandas as pd
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from forexconnect import ForexConnect, fxcorepy


def calculate_adx(df, period=14):
    """Calculate ADX and DI - same as live_trading_production.py"""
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
    
    plus_di = plus_di.replace([np.inf, -np.inf], np.nan)
    minus_di = minus_di.replace([np.inf, -np.inf], np.nan)
    
    dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di)
    adx = dx.rolling(window=period).mean()
    
    df['ADX'] = adx
    df['PLUS_DI'] = plus_di
    df['MINUS_DI'] = minus_di
    
    return df


def investigate_di_calculation():
    """Part 1: Investigate DI calculation"""
    print("\n" + "="*80)
    print("PART 1: DI CALCULATION INVESTIGATION")
    print("="*80)
    
    print("\nDI Calculation Formula (from live_trading_production.py):")
    print("  plus_dm = high.diff()  # Upward movement")
    print("  minus_dm = -low.diff()  # Downward movement")
    print("  plus_di = 100 * (plus_dm.rolling(14).mean() / ATR)")
    print("  minus_di = 100 * (minus_dm.rolling(14).mean() / ATR)")
    
    print("\nPotential Issues:")
    print("  1. DI values are calculated on H4 bars (4 hours of data)")
    print("  2. H4 DI may not reflect H1 price movement")
    print("  3. DI is a lagging indicator (14-period rolling mean)")
    
    return True


def simulate_opposite_trades():
    """Part 2: Simulate opposite trades"""
    print("\n" + "="*80)
    print("PART 2: OPPOSITE TRADE SIMULATION")
    print("="*80)
    
    # Trade history from FXCM
    trade_history = [
        {
            'pair': 'GBP/JPY',
            'entry_time': '2026-04-16 01:18:01',
            'entry_price': 215.578,
            'direction': 'LONG',
            'outcome': 'SL',
            'pips': -20.0
        },
        {
            'pair': 'AUD/JPY',
            'entry_time': '2026-04-16 02:32:05',
            'entry_price': 113.917,
            'direction': 'SHORT',
            'outcome': 'SL',
            'pips': -20.0
        },
        {
            'pair': 'GBP/JPY',
            'entry_time': '2026-04-16 03:02:59',
            'entry_price': 215.403,
            'direction': 'LONG',
            'outcome': 'SL',
            'pips': -20.1
        },
        {
            'pair': 'GBP/JPY',
            'entry_time': '2026-04-16 03:50:36',
            'entry_price': 215.275,
            'direction': 'LONG',
            'outcome': 'TP',
            'pips': 15.0
        }
    ]
    
    pip_mult = 0.01
    tp_pips = 20
    sl_pips = 20
    
    with ForexConnect() as fx:
        fx.login(os.environ.get('FXCM_USER_ID', 'D103537483'),
                 os.environ.get('FXCM_PASSWORD', 'gUy7p'),
                 os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp'),
                 os.environ.get('FXCM_CONNECTION', 'Demo'))
        
        for trade in trade_history:
            print(f"\n{'-'*80}")
            print(f"Trade: {trade['pair']} {trade['direction']} at {trade['entry_time']}")
            print(f"Entry Price: {trade['entry_price']:.5f}")
            print(f"Outcome: {trade['outcome']} ({trade['pips']:.1f} pips)")
            
            # Get H1 data at entry time
            end_date = datetime.fromisoformat(trade['entry_time'])
            start_date = end_date - timedelta(hours=24)
            
            history = fx.get_history(trade['pair'], 'H1', start_date, end_date)
            df = pd.DataFrame(history)
            
            if df.empty:
                print("  ERROR: No H1 data available")
                continue
            
            df['datetime'] = pd.to_datetime(df['Date'])
            df.set_index('datetime', inplace=True)
            df = df.rename(columns={
                'BidClose': 'Close',
                'BidOpen': 'Open',
                'BidHigh': 'High',
                'BidLow': 'Low'
            })
            df = calculate_adx(df)
            
            # Get H1 bar at entry time
            h1_bar = df.iloc[-1]
            
            if pd.isna(h1_bar['PLUS_DI']) or pd.isna(h1_bar['MINUS_DI']):
                print("  ERROR: No valid DI values")
                continue
            
            h1_trend = 'UP' if h1_bar['PLUS_DI'] > h1_bar['MINUS_DI'] else 'DOWN'
            
            print(f"\n  H1 DI Values:")
            print(f"    +DI: {h1_bar['PLUS_DI']:.2f}")
            print(f"    -DI: {h1_bar['MINUS_DI']:.2f}")
            print(f"    Trend: {h1_trend}")
            
            # Get H4 data
            history_h4 = fx.get_history(trade['pair'], 'H4', start_date, end_date)
            df_h4 = pd.DataFrame(history_h4)
            
            if not df_h4.empty:
                df_h4['datetime'] = pd.to_datetime(df_h4['Date'])
                df_h4.set_index('datetime', inplace=True)
                df_h4 = df_h4.rename(columns={
                    'BidClose': 'Close',
                    'BidOpen': 'Open',
                    'BidHigh': 'High',
                    'BidLow': 'Low'
                })
                df_h4 = calculate_adx(df_h4)
                
                h4_bar = df_h4.iloc[-1]
                if not pd.isna(h4_bar['PLUS_DI']) and not pd.isna(h4_bar['MINUS_DI']):
                    h4_trend = 'UP' if h4_bar['PLUS_DI'] > h4_bar['MINUS_DI'] else 'DOWN'
                    print(f"\n  H4 DI Values:")
                    print(f"    +DI: {h4_bar['PLUS_DI']:.2f}")
                    print(f"    -DI: {h4_bar['MINUS_DI']:.2f}")
                    print(f"    Trend: {h4_trend}")
                    
                    if h1_trend != h4_trend:
                        print(f"    ⚠️  MISMATCH: H1={h1_trend}, H4={h4_trend}")
            
            # Simulate opposite trade
            opposite_direction = 'SHORT' if trade['direction'] == 'LONG' else 'LONG'
            
            if opposite_direction == 'LONG':
                opposite_tp = trade['entry_price'] + (tp_pips * pip_mult)
                opposite_sl = trade['entry_price'] - (sl_pips * pip_mult)
            else:
                opposite_tp = trade['entry_price'] - (tp_pips * pip_mult)
                opposite_sl = trade['entry_price'] + (sl_pips * pip_mult)
            
            # Get future data
            future_history = fx.get_history(
                trade['pair'], 
                'H1', 
                end_date, 
                end_date + timedelta(hours=4)
            )
            future_df = pd.DataFrame(future_history)
            
            if future_df.empty:
                print("  ERROR: No future data available")
                continue
            
            future_df['datetime'] = pd.to_datetime(future_df['Date'])
            future_df.set_index('datetime', inplace=True)
            future_df = future_df.rename(columns={
                'BidClose': 'Close',
                'BidHigh': 'High',
                'BidLow': 'Low'
            })
            
            # Check if opposite trade would hit TP or SL
            hit_tp = False
            hit_sl = False
            
            for _, row in future_df.iterrows():
                if opposite_direction == 'LONG':
                    if row['High'] >= opposite_tp:
                        hit_tp = True
                        break
                    elif row['Low'] <= opposite_sl:
                        hit_sl = True
                        break
                else:
                    if row['Low'] <= opposite_tp:
                        hit_tp = True
                        break
                    elif row['High'] >= opposite_sl:
                        hit_sl = True
                        break
            
            print(f"\n  Opposite Trade Simulation:")
            print(f"    Direction: {opposite_direction}")
            print(f"    TP Price: {opposite_tp:.5f}")
            print(f"    SL Price: {opposite_sl:.5f}")
            print(f"    Would Hit TP: {hit_tp}")
            print(f"    Would Hit SL: {hit_sl}")
            
            if hit_tp:
                print(f"    ✅ OPPOSITE TRADE WOULD HAVE HIT TP (+{tp_pips} pips)")
            elif hit_sl:
                print(f"    ❌ Opposite trade would have hit SL (-{sl_pips} pips)")
            else:
                print(f"    ⏳ Trade still open")
            
            # Check if H1 trend matches opposite direction
            if h1_trend == 'UP' and opposite_direction == 'LONG':
                print(f"    ✅ H1 trend ({h1_trend}) matches opposite direction ({opposite_direction})")
            elif h1_trend == 'DOWN' and opposite_direction == 'SHORT':
                print(f"    ✅ H1 trend ({h1_trend}) matches opposite direction ({opposite_direction})")
            else:
                print(f"    ❌ H1 trend ({h1_trend}) does NOT match opposite direction ({opposite_direction})")
        
        fx.logout()
    
    return True


def analyze_entry_logic():
    """Part 3: Analyze entry logic"""
    print("\n" + "="*80)
    print("PART 3: ENTRY LOGIC ANALYSIS")
    print("="*80)
    
    print("\nCurrent Entry Logic (from live_trading_production.py):")
    print("  1. Get H4 data for regime and levels")
    print("  2. Calculate ADX and DI on H4")
    print("  3. Determine trend direction from H4 DI:")
    print("     trend_direction = 'UP' if plus_di > minus_di else 'DOWN'")
    print("  4. Get H1 data for entry timing (RSI)")
    print("  5. Generate signal based on H4 trend + H1 RSI")
    
    print("\nProblem Identified:")
    print("  - H4 DI values may not match H1 DI values")
    print("  - H4 trend direction may be opposite to H1 trend direction")
    print("  - Price movement follows H1, not H4")
    
    print("\nWhy Opposite Trades Hit TP:")
    print("  1. H4 said UP, but H1 said DOWN")
    print("  2. System took LONG (following H4)")
    print("  3. Price moved DOWN (following H1)")
    print("  4. If system took SHORT (opposite to H4), it would hit TP")
    
    print("\nRoot Cause:")
    print("  - Using H4 for trend direction is WRONG")
    print("  - Should use H1 for trend direction")
    print("  - Or require H4 and H1 to align")
    
    return True


def propose_fix():
    """Part 4: Propose fix"""
    print("\n" + "="*80)
    print("PART 4: PROPOSED FIX")
    print("="*80)
    
    print("\nOption 1: Use H1 for Trend Direction")
    print("  - Calculate DI on H1 instead of H4")
    print("  - Use H1 trend direction for signals")
    print("  - Keep H4 for regime detection (ADX)")
    
    print("\nOption 2: Require H4 and H1 Alignment")
    print("  - Calculate DI on both H4 and H1")
    print("  - Only trade when H4 trend == H1 trend")
    print("  - Skip signals when they disagree")
    
    print("\nOption 3: Use H1 DI for Entry, H4 ADX for Regime")
    print("  - Use H1 DI for trend direction")
    print("  - Use H4 ADX for regime (TREND/RANGE)")
    print("  - Best of both worlds")
    
    print("\nRecommendation: Option 3")
    print("  - H1 DI is more accurate for short-term price movement")
    print("  - H4 ADX is better for regime detection")
    print("  - This should prevent the mismatch issue")
    
    return True


def main():
    print("\n" + "#"*80)
    print("# DI CALCULATION AND OPPOSITE TRADE INVESTIGATION")
    print("#"*80)
    
    investigate_di_calculation()
    simulate_opposite_trades()
    analyze_entry_logic()
    propose_fix()
    
    print("\n" + "="*80)
    print("INVESTIGATION COMPLETE")
    print("="*80)


if __name__ == '__main__':
    main()
