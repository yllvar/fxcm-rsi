"""
Combine monthly H1 data for all currency pairs
"""

import pandas as pd
import os
import glob

def combine_pair_data(pair: str):
    """Combine monthly H1 data for a currency pair"""
    
    pattern = f"data/{pair}/ohlcv/{pair}-H1-*.csv"
    files = sorted(glob.glob(pattern))
    
    if not files:
        print(f"No H1 files found for {pair}")
        return None
    
    dfs = []
    for file in files:
        df = pd.read_csv(file)
        dfs.append(df)
    
    combined = pd.concat(dfs, ignore_index=True)
    combined['datetime'] = pd.to_datetime(combined['datetime'], format='mixed')
    combined = combined.sort_values('datetime').reset_index(drop=True)
    
    # Remove duplicates
    combined = combined.drop_duplicates(subset=['datetime'], keep='first')
    
    # Save combined file
    output_file = f"data/{pair}/ohlcv/{pair}-H1-COMBINED.csv"
    combined.to_csv(output_file, index=False)
    
    print(f"Combined {len(files)} files for {pair}: {len(combined)} bars")
    print(f"  Date range: {combined['datetime'].min()} to {combined['datetime'].max()}")
    
    return combined

def main():
    """Combine data for all pairs"""
    
    print("Combining H1 data for all currency pairs...")
    print("=" * 60)
    
    pairs = ['EURUSD', 'USDJPY', 'GBPJPY']
    
    for pair in pairs:
        print(f"\n{pair}:")
        combine_pair_data(pair)
    
    print("\n" + "=" * 60)
    print("Done!")

if __name__ == "__main__":
    main()