"""
Combine multiple months of historical data for better model training
"""

import pandas as pd
import glob
from pathlib import Path

def combine_data(
    pair: str,
    timeframe: str,
    months: list = None,
    output_path: str = None
) -> pd.DataFrame:
    """
    Combine multiple months of data into a single DataFrame
    
    Args:
        pair: Currency pair (e.g., "EURUSD")
        timeframe: "H1" or "D1"
        months: List of months to include (format: "YYYY-MM")
        output_path: Path to save combined data
        
    Returns:
        Combined DataFrame
    """
    
    if months is None:
        # Default: all available months
        months = [
            "2025-04", "2025-05", "2025-06", "2025-07", "2025-08", "2025-09",
            "2025-10", "2025-11", "2025-12", "2026-01", "2026-02", "2026-03"
        ]
    
    data_dir = f"data/{pair}/ohlcv"
    
    dfs = []
    for month in months:
        filename = f"{data_dir}/{pair}-{timeframe}-{month}.csv"
        try:
            df = pd.read_csv(filename)
            df['datetime'] = pd.to_datetime(df['datetime'])
            dfs.append(df)
            print(f"  Loaded: {filename} ({len(df)} rows)")
        except FileNotFoundError:
            print(f"  Not found: {filename}")
    
    if not dfs:
        raise ValueError("No data files found")
    
    # Combine all data
    combined = pd.concat(dfs, ignore_index=True)
    combined = combined.sort_values('datetime').reset_index(drop=True)
    combined = combined.drop_duplicates(subset=['datetime'])
    
    print(f"\n  Total rows: {len(combined)}")
    print(f"  Date range: {combined['datetime'].min()} to {combined['datetime'].max()}")
    
    # Save if output path specified
    if output_path:
        combined.to_csv(output_path, index=False)
        print(f"  Saved to: {output_path}")
    
    return combined


if __name__ == "__main__":
    
    # Combine EUR/USD H1 data
    print("Combining EUR/USD H1 data...")
    combined = combine_data(
        pair="EURUSD",
        timeframe="H1",
        output_path="data/EURUSD/ohlcv/EURUSD-H1-COMBINED.csv"
    )
    
    print("\nDone!")
