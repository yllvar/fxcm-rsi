#!/usr/bin/env python3
"""
Investigation: Entry Price Analysis
=====================================
Analyzes actual entry prices vs breakout levels from FXCM historical data.
This is a DATA-DRIVEN investigation, not assumptions.
"""

import argparse
import json
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
import pandas as pd
import numpy as np

from forexconnect import ForexConnect
from forexconnect import fxcorepy

# import common_samples

# Configuration
USER_ID = "D103537483"
PASSWORD = "gUy7p"
URL = "www.fxcorporate.com/Hosts.jsp"
CONNECTION = "Demo"

PAIRS = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY']
PAIRS_CONFIG = {
    'EUR/JPY': {'pip_mult': 0.01},
    'GBP/JPY': {'pip_mult': 0.01},
    'AUD/JPY': {'pip_mult': 0.01},
}

# Strategy parameters
SWING_LOOKBACK = 3
MAX_ENTRY_DISTANCE_PIPS = 30


def get_swing_levels(df: pd.DataFrame, lookback: int = 3) -> Tuple[float, float]:
    """Calculate swing high and swing low"""
    if len(df) < lookback + 2:
        return df['high'].iloc[-1], df['low'].iloc[-1]
    
    recent = df.tail(lookback + 1)
    swing_high = recent['high'].max()
    swing_low = recent['low'].min()
    
    return swing_high, swing_low


def calculate_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """Calculate RSI, ADX, DI indicators"""
    df = df.copy()
    
    # RSI
    delta = df['close'].diff()
    gain = delta.where(delta > 0, 0).rolling(window=14).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
    rs = gain / loss.replace(0, np.nan)
    df['RSI'] = 100 - (100 / (1 + rs))
    
    # ADX, DI
    high = df['high']
    low = df['low']
    close = df['close']
    
    plus_dm = high.diff()
    minus_dm = -low.diff()
    plus_dm = plus_dm.where(plus_dm > minus_dm, 0)
    minus_dm = minus_dm.where(minus_dm > plus_dm, 0)
    
    atr = (high - low).rolling(14).mean()
    
    plus_di = 100 * (plus_dm.rolling(14).mean() / atr.replace(0, np.nan))
    minus_di = 100 * (minus_dm.rolling(14).mean() / atr.replace(0, np.nan))
    plus_di = plus_di.replace([np.inf, -np.inf], np.nan)
    minus_di = minus_di.replace([np.inf, -np.inf], np.nan)
    
    dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di).replace(0, np.nan)
    adx = dx.rolling(14).mean()
    
    df['PLUS_DI'] = plus_di
    df['MINUS_DI'] = minus_di
    df['ADX'] = adx
    
    return df


def analyze_entry_prices(fx: ForexConnect, days_back: int = 30) -> pd.DataFrame:
    """Analyze entry prices vs breakout levels"""
    
    results = []
    
    for instrument in PAIRS:
        print(f"\n=== Analyzing {instrument} ===")
        
        pip_mult = PAIRS_CONFIG.get(instrument, {}).get('pip_mult', 0.0001)
        
        # Get historical data (use quotes_count for last N candles)
        try:
            # Get approximately 30 days * 6 H4 candles per day = 180
            history = fx.get_history(instrument, 'H4', quotes_count=200)
            
            if history is None or len(history) == 0:
                print(f"  Skipping {instrument} - no data")
                continue
            

            
            # Simulate signal detection and track entry prices
            for i in range(50, len(df) - 1):
                h4_current = df.iloc[i]
                h4_next = df.iloc[i + 1]
                
                # Get current values
                current_price = h4_current['close']
                rsi_value = h4_current['RSI']
                plus_di = h4_current.get('PLUS_DI', 0)
                minus_di = h4_current.get('MINUS_DI', 0)
                adx_value = h4_current.get('ADX', 0)
                
                # Skip if invalid
                if pd.isna(rsi_value) or pd.isna(plus_di) or pd.isna(minus_di):
                    continue
                
                # Calculate swing levels
                swing_high, swing_low = get_swing_levels(df.iloc[:i+1], SWING_LOOKBACK)
                
                # Debug: show conditions for last few
                if i >= len(df) - 3:
                    print(f"    i={i}: price={current_price:.5f}, swing_h={swing_high:.5f}, swing_l={swing_low:.5f}")
                    
                
                
                
                # LONG signal detection
                if current_price > swing_high and plus_di > minus_di and rsi_value > 40:
                    entry_distance = abs(current_price - swing_high) / pip_mult
                    
                    results.append({
                        'pair': instrument,
                        'date': h4_current.name,
                        'direction': 'LONG',
                        'swing_level': swing_high,
                        'entry_price': current_price,  # This is what market order would get
                        'entry_distance_pips': entry_distance,
                        'rsi': rsi_value,
                        'plus_di': plus_di,
                        'minus_di': minus_di,
                        'adx': adx_value,
                    })
                    
                    print(f"  Signal {h4_current.name}: LONG at {current_price:.5f}, "
                          f"swing_high={swing_high:.5f}, distance={entry_distance:.1f} pips")
                
                # SHORT signal detection  
                elif current_price < swing_low and minus_di > plus_di and rsi_value < 60:
                    entry_distance = abs(swing_low - current_price) / pip_mult
                    
                    results.append({
                        'pair': instrument,
                        'date': h4_current.name,
                        'direction': 'SHORT',
                        'swing_level': swing_low,
                        'entry_price': current_price,
                        'entry_distance_pips': entry_distance,
                        'rsi': rsi_value,
                        'plus_di': plus_di,
                        'minus_di': minus_di,
                        'adx': adx_value,
                    })
                    
                    print(f"  Signal {h4_current.name}: SHORT at {current_price:.5f}, "
                          f"swing_low={swing_low:.5f}, distance={entry_distance:.1f} pips")
        except Exception as e:
            print(f"  Error analyzing {instrument}: {e}")
    
    return pd.DataFrame(results)


def generate_report(df: pd.DataFrame):
    """Generate analysis report"""
    
    if df.empty:
        print("\nNo signals detected!")
        return
    
    print("\n" + "="*60)
    print("ENTRY PRICE ANALYSIS REPORT")
    print("="*60)
    
    print(f"\nTotal signals analyzed: {len(df)}")
    
    # Entry distance distribution
    print("\n--- Entry Distance Distribution ---")
    bins = [0, 10, 20, 30, 50, 100]
    labels = ['0-10', '10-20', '20-30', '30-50', '50+']
    df['distance_bucket'] = pd.cut(df['entry_distance_pips'], bins=bins, labels=labels)
    
    for bucket in labels:
        count = len(df[df['distance_bucket'] == bucket])
        pct = count / len(df) * 100
        print(f"  {bucket} pips: {count} ({pct:.1f}%)")
    
    # Average entry distance
    avg_distance = df['entry_distance_pips'].mean()
    median_distance = df['entry_distance_pips'].median()
    max_distance = df['entry_distance_pips'].max()
    min_distance = df['entry_distance_pips'].min()
    
    print(f"\n--- Statistics ---")
    print(f"  Average entry distance: {avg_distance:.1f} pips")
    print(f"  Median entry distance: {median_distance:.1f} pips")
    print(f"  Min entry distance: {min_distance:.1f} pips")
    print(f"  Max entry distance: {max_distance:.1f} pips")
    
    # By pair
    print("\n--- By Pair ---")
    for pair in df['pair'].unique():
        pair_df = df[df['pair'] == pair]
        avg = pair_df['entry_distance_pips'].mean()
        count = len(pair_df)
        print(f"  {pair}: avg={avg:.1f} pips, signals={count}")
    
    # Direction breakdown
    print("\n--- By Direction ---")
    for direction in df['direction'].unique():
        dir_df = df[df['direction'] == direction]
        avg = dir_df['entry_distance_pips'].mean()
        print(f"  {direction}: avg={avg:.1f} pips")
    
    # Quality assessment
    good_entries = len(df[df['entry_distance_pips'] <= 20])
    poor_entries = len(df[df['entry_distance_pips'] > 30])
    
    print("\n--- Quality Assessment ---")
    print(f"  Good entries (≤20 pips): {good_entries} ({good_entries/len(df)*100:.1f}%)")
    print(f"  Poor entries (>30 pips): {poor_entries} ({poor_entries/len(df)*100:.1f}%)")
    
    if avg_distance > 30:
        print("\n  ⚠️  CRITICAL: Average entry is >30 pips from breakout!")
        print("  This explains the SL hits and poor performance.")
        print("  Root cause: Detection delay + market order execution")
    
    print("\n" + "="*60)


def get_fxcm_closed_orders(fx: ForexConnect) -> List[Dict]:
    """Get closed orders from FXCM"""
    try:
        table = fx.get_table('CLOSED_ORDER')
        orders = []
        for row in table:
            orders.append({
                'order_id': row.order_id,
                'pair': row.offer_id,
                'direction': 'BUY' if row.buy_sell == 'B' else 'SELL',
                'amount': row.amount,
                'open_rate': row.rate,
                'close_rate': row.close_rate,
                'open_time': row.open_time,
                'close_time': row.close_time,
                'pl': row.pl,
            })
        return orders
    except Exception as e:
        print(f"Error getting closed orders: {e}")
        return []


def main():
    parser = argparse.ArgumentParser(description='Investigate entry price issue')
    parser.add_argument('--days', type=int, default=30, help='Days of history to analyze')
    parser.add_argument('--orders', action='store_true', help='Get actual FXCM closed orders')
    args = parser.parse_args()
    
    print("="*60)
    print("ENTRY PRICE INVESTIGATION")
    print("="*60)
    
    # Connect to FXCM
    fx = ForexConnect()
    try:
        fx.login(user_id=USER_ID, password=PASSWORD, url=URL, connection=CONNECTION)
        print(f"Connected to FXCM")
    except Exception as e:
        print(f"Failed to connect: {e}")
        return
    
    try:
        if args.orders:
            # Get actual closed orders
            print("\n=== Getting FXCM Closed Orders ===")
            orders = get_fxcm_closed_orders(fx)
            
            if orders:
                print(f"\nFound {len(orders)} closed orders")
                for order in orders[:5]:
                    print(f"  {order}")
                
                # Save to file
                with open('results/fxcm_closed_orders.json', 'w') as f:
                    json.dump(orders, f, indent=2)
                print(f"\nSaved to results/fxcm_closed_orders.json")
            else:
                print("No closed orders found")
        else:
            # Run signal simulation analysis
            print(f"\n=== Simulating Signals (last {args.days} days) ===")
            df = analyze_entry_prices(fx, args.days)
            
            if not df.empty:
                # Save data
                df.to_csv('results/entry_price_analysis.csv', index=False)
                print(f"\nSaved to results/entry_price_analysis.csv")
                
                # Generate report
                generate_report(df)
    
    finally:
        fx.logout()
        print("\nDisconnected from FXCM")


if __name__ == '__main__':
    main()