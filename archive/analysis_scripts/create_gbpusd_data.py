"""
Create synthetic GBP/USD data from GBP/JPY and USD/JPY

GBP/USD = GBP/JPY / USD/JPY
"""

import pandas as pd
import numpy as np
import os

def create_gbpusd():
    """Create synthetic GBP/USD data"""
    
    # Load GBP/JPY and USD/JPY
    gbpjpy = pd.read_csv('data/GBPJPY/ohlcv/GBPJPY-H1-COMBINED.csv')
    usdjpy = pd.read_csv('data/USDJPY/ohlcv/USDJPY-H1-COMBINED.csv')
    
    # Parse datetime
    gbpjpy['datetime'] = pd.to_datetime(gbpjpy['datetime'])
    usdjpy['datetime'] = pd.to_datetime(usdjpy['datetime'])
    
    # Set datetime as index
    gbpjpy = gbpjpy.set_index('datetime')
    usdjpy = usdjpy.set_index('datetime')
    
    # Align data (forward fill for missing values)
    aligned = pd.merge_asof(
        gbpjpy.sort_index(),
        usdjpy.sort_index(),
        left_index=True,
        right_index=True,
        direction='backward',
        suffixes=('_gbpjpy', '_usdjpy')
    )
    
    # Calculate GBP/USD prices
    aligned['open'] = aligned['open_gbpjpy'] / aligned['open_usdjpy']
    aligned['high'] = aligned['high_gbpjpy'] / aligned['high_usdjpy']
    aligned['low'] = aligned['low_gbpjpy'] / aligned['low_usdjpy']
    aligned['close'] = aligned['close_gbpjpy'] / aligned['close_usdjpy']
    aligned['volume'] = (aligned['volume_gbpjpy'] + aligned['volume_usdjpy']) / 2
    
    # Create output DataFrame
    output = pd.DataFrame({
        'datetime': aligned.index,
        'open': aligned['open'],
        'high': aligned['high'],
        'low': aligned['low'],
        'close': aligned['close'],
        'volume': aligned['volume']
    })
    
    # Drop NaN
    output = output.dropna()
    
    # Save
    output.to_csv('data/GBPUSD/ohlcv/GBPUSD-H1-COMBINED.csv', index=False)
    
    print(f"Created GBP/USD data: {len(output)} bars")
    print(f"Date range: {output['datetime'].min()} to {output['datetime'].max()}")
    print(f"Price range: {output['close'].min():.5f} to {output['close'].max():.5f}")
    
    return output

if __name__ == "__main__":
    # Create directory if it doesn't exist
    os.makedirs('data/GBPUSD/ohlcv', exist_ok=True)
    
    create_gbpusd()