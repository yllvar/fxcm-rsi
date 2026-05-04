"""
Check market trend during test period
"""

import pandas as pd
import numpy as np
import sys
import os

def check_market_trend():
    """Check if market was trending during test period"""
    
    print("\n" + "=" * 70)
    print("MARKET TREND ANALYSIS")
    print("=" * 70)
    
    # Load data
    data_path = 'data/EURUSD/ohlcv/EURUSD-H1-COMBINED.csv'
    df = pd.read_csv(data_path)
    df['datetime'] = pd.to_datetime(df['datetime'])
    df = df.sort_values('datetime').reset_index(drop=True)
    
    print(f"Loaded {len(df)} bars from {df['datetime'].min()} to {df['datetime'].max()}")
    
    # Get test data (last 30%)
    test_size = int(len(df) * 0.3)
    test_df = df.iloc[-test_size:].copy()
    
    print(f"\nTest Period: {test_df['datetime'].min()} to {test_df['datetime'].max()}")
    print(f"Test Period Duration: {len(test_df)} hours ({len(test_df)/24:.1f} days)")
    
    # Calculate price movement
    start_price = test_df['close'].iloc[0]
    end_price = test_df['close'].iloc[-1]
    price_change = end_price - start_price
    price_change_pips = price_change * 10000
    
    print(f"\nPrice Movement:")
    print(f"  Start Price: {start_price:.5f}")
    print(f"  End Price: {end_price:.5f}")
    print(f"  Change: {price_change:.5f} ({price_change_pips:.1f} pips)")
    print(f"  Direction: {'UP' if price_change > 0 else 'DOWN'}")
    
    # Calculate trend strength
    test_df['returns'] = test_df['close'].pct_change()
    test_df['cumulative'] = (1 + test_df['returns']).cumprod() - 1
    
    # Simple moving average trend
    test_df['sma_20'] = test_df['close'].rolling(20).mean()
    test_df['sma_50'] = test_df['close'].rolling(50).mean()
    
    # Count bars where price is above/below SMAs
    above_sma20 = (test_df['close'] > test_df['sma_20']).sum()
    above_sma50 = (test_df['close'] > test_df['sma_50']).sum()
    
    print(f"\nTrend Indicators:")
    print(f"  Bars above 20 SMA: {above_sma20}/{len(test_df)} ({above_sma20/len(test_df)*100:.1f}%)")
    print(f"  Bars above 50 SMA: {above_sma50}/{len(test_df)} ({above_sma50/len(test_df)*100:.1f}%)")
    
    # Calculate directional movement
    up_bars = (test_df['close'] > test_df['open']).sum()
    down_bars = (test_df['close'] < test_df['open']).sum()
    
    print(f"\nBar Directions:")
    print(f"  Up bars: {up_bars} ({up_bars/len(test_df)*100:.1f}%)")
    print(f"  Down bars: {down_bars} ({down_bars/len(test_df)*100:.1f}%)")
    
    # Calculate average bar range
    test_df['range'] = test_df['high'] - test_df['low']
    test_df['range_pips'] = test_df['range'] * 10000
    
    print(f"\nBar Range Statistics:")
    print(f"  Average range: {test_df['range_pips'].mean():.1f} pips")
    print(f"  Max range: {test_df['range_pips'].max():.1f} pips")
    print(f"  Min range: {test_df['range_pips'].min():.1f} pips")
    
    # Check for strong trends
    print(f"\nStrong Trend Bars (range > 50 pips):")
    strong_bars = test_df[test_df['range_pips'] > 50]
    print(f"  Count: {len(strong_bars)} ({len(strong_bars)/len(test_df)*100:.1f}%)")
    
    if len(strong_bars) > 0:
        strong_up = (strong_bars['close'] > strong_bars['open']).sum()
        strong_down = (strong_bars['close'] < strong_bars['open']).sum()
        print(f"  Strong up bars: {strong_up}")
        print(f"  Strong down bars: {strong_down}")
    
    # Sample some strong trend periods
    print(f"\nSample Trend Periods (first 10 strong bars):")
    for i, (idx, row) in enumerate(strong_bars.head(10).iterrows()):
        direction = "UP" if row['close'] > row['open'] else "DOWN"
        print(f"  {row['datetime']}: {direction} {row['range_pips']:.1f} pips "
              f"(O:{row['open']:.5f} C:{row['close']:.5f})")
    
    # Overall trend summary
    print(f"\n" + "-" * 70)
    print("TREND SUMMARY")
    print("-" * 70)
    
    if price_change_pips > 100:
        print(f"  Market was STRONGLY UP during test period (+{price_change_pips:.0f} pips)")
        print(f"  SHORT positions would lose significantly")
        print(f"  BUY signals should win, SELL signals should lose")
    elif price_change_pips > 20:
        print(f"  Market was MODERATELY UP during test period (+{price_change_pips:.0f} pips)")
        print(f"  SHORT positions would lose moderately")
    elif price_change_pips > -20:
        print(f"  Market was SIDEWAYS during test period ({price_change_pips:.0f} pips)")
        print(f"  Both LONG and SHORT positions would struggle")
    elif price_change_pips > -100:
        print(f"  Market was MODERATELY DOWN during test period ({price_change_pips:.0f} pips)")
        print(f"  LONG positions would lose moderately")
    else:
        print(f"  Market was STRONGLY DOWN during test period ({price_change_pips:.0f} pips)")
        print(f"  LONG positions would lose significantly")
        print(f"  SELL signals should win, BUY signals should lose")

if __name__ == "__main__":
    check_market_trend()