#!/usr/bin/env python3
"""
Download M5 Historical Data for Multiple Pairs
Uses FXCM ForexConnect API
"""

import sys
import os
import datetime
import time
import csv
import numpy as np

sys.path.insert(0, '.')
from forexconnect import ForexConnect

# All pairs we want to analyze
PAIRS = [
    'EUR/USD', 'GBP/USD', 'USD/JPY', 'GBP/JPY',
    'EUR/JPY', 'EUR/GBP', 'EUR/AUD', 'EUR/CAD', 'EUR/CHF',
    'GBP/AUD', 'GBP/CAD', 'GBP/CHF',
    'AUD/USD', 'AUD/JPY', 'AUD/CAD', 'AUD/CHF', 'AUD/NZD',
    'NZD/USD', 'NZD/JPY', 'NZD/CAD', 'NZD/CHF',
    'USD/CAD', 'USD/CHF',
    'CAD/JPY', 'CHF/JPY',
]

def save_m5_csv(history, filepath):
    """Save M5 data to CSV file"""
    with open(filepath, 'w', newline='') as f:
        writer = csv.writer(f, delimiter='\t')
        # No header - just data
        
        if isinstance(history, np.ndarray) and history.dtype.names:
            for row in history:
                writer.writerow([
                    str(row['Date']),
                    float(row['BidOpen']),
                    float(row['BidHigh']),
                    float(row['BidLow']),
                    float(row['BidClose']),
                    int(row['Volume'])
                ])
        else:
            for bar in history:
                writer.writerow([
                    bar['Date'],
                    bar['BidOpen'],
                    bar['BidHigh'],
                    bar['BidLow'],
                    bar['BidClose'],
                    bar['Volume']
                ])

def download_pair(fx, pair, timeframe='H1', days=365):
    """Download data for a single pair"""
    pair_dir = pair.replace('/', '')
    output_path = f"data/{pair_dir}/{pair_dir}-{timeframe}.csv"
    
    # Check if already exists
    if os.path.exists(output_path):
        print(f"  {pair}: Already exists, skipping")
        return True
    
    # Create directory
    os.makedirs(f"data/{pair_dir}", exist_ok=True)
    
    # Download data
    date_to = datetime.datetime.now()
    date_from = date_to - datetime.timedelta(days=days)
    
    try:
        print(f"  {pair}: Downloading {timeframe}...", end=" ", flush=True)
        history = fx.get_history(
            instrument=pair,
            timeframe=timeframe,
            date_from=date_from,
            date_to=date_to
        )
        
        # Count bars
        if isinstance(history, np.ndarray):
            count = history.size
        else:
            count = sum(1 for _ in history)
        
        if count > 0:
            save_m5_csv(history, output_path)
            print(f"✓ {count} bars saved")
            return True
        else:
            print("✗ No data")
            return False
            
    except Exception as e:
        print(f"✗ Error: {str(e)[:50]}")
        return False

def main():
    print("=" * 80)
    print("DOWNLOADING M5 DATA FOR ALL PAIRS")
    print("=" * 80)
    print()
    
    with ForexConnect() as fx:
        try:
            print("Connecting to FXCM...")
            fx.login(
                user_id='D103537483',
                password='gUy7p',
                url='www.fxcorporate.com/Hosts.jsp',
                connection='Demo',
                session_status_callback=lambda s, status: None
            )
            print("✓ Connected\n")
            
            # Download each pair
            success = 0
            failed = 0
            
            for pair in PAIRS:
                if download_pair(fx, pair):
                    success += 1
                else:
                    failed += 1
                
                time.sleep(0.5)  # Rate limiting
            
            print(f"\n{'='*80}")
            print(f"SUMMARY: {success} pairs downloaded, {failed} failed")
            print(f"{'='*80}")
            
        except Exception as e:
            print(f"Error: {e}")
            import traceback
            traceback.print_exc()
        finally:
            try:
                fx.logout()
                print("\nDisconnected")
            except:
                pass

if __name__ == "__main__":
    main()
