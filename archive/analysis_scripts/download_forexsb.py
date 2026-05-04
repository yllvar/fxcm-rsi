#!/usr/bin/env python3
"""
Download Historical Data from ForexSB.com
Downloads M5 and M1 data for multiple currency pairs
"""

import requests
import pandas as pd
import os
import time
from datetime import datetime, timedelta

# Pairs to download - start with most important crosses
PAIRS = [
    'EURGBP', 'EURJPY', 'EURAUD', 'EURCHF', 'EURCAD',
    'GBPJPY', 'GBPAUD', 'GBPCHF', 'GBPCAD',
    'AUDJPY', 'AUDCHF', 'AUDCAD', 'AUDNZD',
    'NZDJPY', 'NZDCHF', 'NZDCAD',
    'CADJPY', 'CHFJPY',
    'USDJPY', 'USDCAD', 'USDCHF',
]

TIMEFRAMES = ['M5', 'M1']  # Download both timeframes

def download_forexsb_data(pair, timeframe, year_from=2024, year_to=2026):
    """Download data from ForexSB.com"""
    base_url = "https://data.forexsb.com"
    
    # Create directory
    pair_dir = f"data/{pair}"
    os.makedirs(pair_dir, exist_ok=True)
    
    all_data = []
    
    for year in range(year_from, year_to + 1):
        url = f"{base_url}/{pair}-{timeframe}-{year}.csv"
        print(f"  Downloading {pair} {timeframe} {year}...", end=" ")
        
        try:
            response = requests.get(url, timeout=30)
            if response.status_code == 200:
                # Save to file
                filename = f"{pair_dir}/{pair}{timeframe.lower()}.csv" if year == year_from else None
                if filename and year == year_from:
                    with open(filename, 'wb') as f:
                        f.write(response.content)
                    print(f"✓ Saved")
                else:
                    print(f"✓ Downloaded")
                
                # Parse for verification
                lines = response.text.strip().split('\n')
                print(f"    ({len(lines)} rows)")
                all_data.extend(lines)
            else:
                print(f"✗ Not available ({response.status_code})")
        except Exception as e:
            print(f"✗ Error: {e}")
        
        time.sleep(0.5)  # Rate limiting
    
    return all_data

def main():
    print("=" * 80)
    print("DOWNLOADING HISTORICAL DATA FROM FOREXSB.COM")
    print("=" * 80)
    print()
    
    # Check which pairs we already have
    existing = []
    for pair in PAIRS:
        for tf in TIMEFRAMES:
            filepath = f"data/{pair}/{pair}{tf.lower()}.csv"
            if os.path.exists(filepath):
                existing.append(f"{pair}-{tf}")
    
    print(f"Already have data for: {len(existing)} pair/timeframe combinations")
    print()
    
    # Download missing data
    for pair in PAIRS:
        print(f"\nProcessing {pair}:")
        for timeframe in TIMEFRAMES:
            filepath = f"data/{pair}/{pair}{timeframe.lower()}.csv"
            if os.path.exists(filepath):
                print(f"  {timeframe}: Already exists")
                continue
            
            download_forexsb_data(pair, timeframe)

if __name__ == "__main__":
    main()
