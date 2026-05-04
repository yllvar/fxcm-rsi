"""
Debug exit logic in backtest engine
"""

import pandas as pd
import numpy as np
import sys
import os
from datetime import datetime
import logging

# Add trading_system to path
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'trading_system'))

from models.logistic_model import ForexLogisticModel
from models.signal_generator import SignalGenerator
from backtesting.backtest_engine import BacktestEngine

# Configure logging
logging.basicConfig(level=logging.DEBUG, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

def debug_exit_logic():
    """Debug why positions aren't being closed"""
    
    print("\n" + "=" * 70)
    print("DEBUGGING EXIT LOGIC")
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
    
    print(f"Test data: {len(test_df)} bars from {test_df['datetime'].min()} to {test_df['datetime'].max()}")
    
    # Check price range in test data
    print(f"\nPrice Range in Test Data:")
    print(f"  Max High: {test_df['high'].max():.5f}")
    print(f"  Min Low: {test_df['low'].min():.5f}")
    print(f"  First Close: {test_df['close'].iloc[0]:.5f}")
    print(f"  Last Close: {test_df['close'].iloc[-1]:.5f}")
    print(f"  Max Move: {test_df['high'].max() - test_df['low'].min():.5f}")
    print(f"  Max Move in pips: {(test_df['high'].max() - test_df['low'].min()) * 10000:.1f}")
    
    # Check if stop loss/take profit would be hit
    # With 50 pips = 0.0050, 75 pips = 0.0075
    print(f"\nStop Loss/Take Profit Check:")
    print(f"  50 pips = 0.0050")
    print(f"  75 pips = 0.0075")
    print(f"  Can 50 pip move happen? {'YES' if (test_df['high'].max() - test_df['low'].min()) > 0.0050 else 'NO'}")
    print(f"  Can 75 pip move happen? {'YES' if (test_df['high'].max() - test_df['low'].min()) > 0.0075 else 'NO'}")
    
    # Sample a few bars to see typical ranges
    print(f"\nSample Bar Ranges (first 10 bars):")
    for i in range(min(10, len(test_df))):
        bar = test_df.iloc[i]
        range_pips = (bar['high'] - bar['low']) * 10000
        print(f"  {bar['datetime']}: High={bar['high']:.5f}, Low={bar['low']:.5f}, Range={range_pips:.1f} pips")
    
    # Check if we have enough movement for SL/TP
    bar_ranges = (test_df['high'] - test_df['low']) * 10000
    print(f"\nBar Range Statistics:")
    print(f"  Mean range: {bar_ranges.mean():.1f} pips")
    print(f"  Max range: {bar_ranges.max():.1f} pips")
    print(f"  Min range: {bar_ranges.min():.1f} pips")
    print(f"  Bars > 50 pips: {(bar_ranges > 50).sum()} ({(bar_ranges > 50).sum()/len(bar_ranges)*100:.1f}%)")
    print(f"  Bars > 75 pips: {(bar_ranges > 75).sum()} ({(bar_ranges > 75).sum()/len(bar_ranges)*100:.1f}%)")
    
    # Let's manually test the exit logic
    print(f"\n" + "-" * 70)
    print("MANUAL EXIT LOGIC TEST")
    print("-" * 70)
    
    # Create a test position
    from backtesting.backtest_engine import Trade
    
    # Simulate a position
    test_position = Trade(
        entry_time=test_df['datetime'].iloc[0],
        exit_time=test_df['datetime'].iloc[0],
        symbol="EURUSD",
        direction=1,  # Long
        entry_price=test_df['close'].iloc[0],
        exit_price=0,
        stop_loss=test_df['close'].iloc[0] - 0.0050,  # 50 pips below
        take_profit=test_df['close'].iloc[0] + 0.0075,  # 75 pips above
        size=0.1,
        confidence=0.6
    )
    
    print(f"Test Position:")
    print(f"  Entry Price: {test_position.entry_price:.5f}")
    print(f"  Stop Loss: {test_position.stop_loss:.5f} ({(test_position.entry_price - test_position.stop_loss) * 10000:.1f} pips)")
    print(f"  Take Profit: {test_position.take_profit:.5f} ({(test_position.take_profit - test_position.entry_price) * 10000:.1f} pips)")
    
    # Check if exit would be triggered on first bar
    first_bar = test_df.iloc[0]
    print(f"\nFirst Bar:")
    print(f"  High: {first_bar['high']:.5f}")
    print(f"  Low: {first_bar['low']:.5f}")
    print(f"  High >= Take Profit? {first_bar['high'] >= test_position.take_profit}")
    print(f"  Low <= Stop Loss? {first_bar['low'] <= test_position.stop_loss}")
    
    # Check multiple bars
    print(f"\nChecking Exit Conditions Over First 50 Bars:")
    exits_found = 0
    for i in range(min(50, len(test_df))):
        bar = test_df.iloc[i]
        
        # Check stop loss
        if bar['low'] <= test_position.stop_loss:
            print(f"  Bar {i}: Stop Loss hit! Low={bar['low']:.5f} <= SL={test_position.stop_loss:.5f}")
            exits_found += 1
            break
            
        # Check take profit
        if bar['high'] >= test_position.take_profit:
            print(f"  Bar {i}: Take Profit hit! High={bar['high']:.5f} >= TP={test_position.take_profit:.5f}")
            exits_found += 1
            break
    
    if exits_found == 0:
        print("  No exits found in first 50 bars")
    
    # Check if price ever reaches SL/TP
    print(f"\nChecking if Price Ever Reaches SL/TP:")
    print(f"  Min Low in test data: {test_df['low'].min():.5f}")
    print(f"  Max High in test data: {test_df['high'].max():.5f}")
    print(f"  Does min low ever go below SL? {test_df['low'].min() <= test_position.stop_loss}")
    print(f"  Does max high ever go above TP? {test_df['high'].max() >= test_position.take_profit}")
    
    # Calculate actual distance needed
    sl_distance = test_position.entry_price - test_position.stop_loss
    tp_distance = test_position.take_profit - test_position.entry_price
    
    # Check consecutive bars to see if price moves enough
    print(f"\nChecking Price Movement Over Time:")
    # Calculate rolling max/min from entry price
    test_df['price_move_up'] = test_df['high'] - test_position.entry_price
    test_df['price_move_down'] = test_position.entry_price - test_df['low']
    
    print(f"  Bars where high moved up > 0.0075 (75 pips): {(test_df['price_move_up'] > 0.0075).sum()}")
    print(f"  Bars where low moved down > 0.0050 (50 pips): {(test_df['price_move_down'] > 0.0050).sum()}")
    
    # Find when TP would be hit
    tp_hit_bars = test_df[test_df['high'] >= test_position.take_profit]
    if len(tp_hit_bars) > 0:
        print(f"\nTake Profit would be hit at:")
        print(f"  First occurrence: {tp_hit_bars.iloc[0]['datetime']}")
        print(f"  Number of bars until hit: {tp_hit_bars.index[0] + 1}")
        print(f"  Price at hit: {tp_hit_bars.iloc[0]['high']:.5f}")
    
    # Find when SL would be hit
    sl_hit_bars = test_df[test_df['low'] <= test_position.stop_loss]
    if len(sl_hit_bars) > 0:
        print(f"\nStop Loss would be hit at:")
        print(f"  First occurrence: {sl_hit_bars.iloc[0]['datetime']}")
        print(f"  Number of bars until hit: {sl_hit_bars.index[0] + 1}")
        print(f"  Price at hit: {sl_hit_bars.iloc[0]['low']:.5f}")

if __name__ == "__main__":
    debug_exit_logic()