#!/usr/bin/env python
"""
Download Historical Data from FXCM API

Downloads M1 (1-minute) OHLCV data for EUR/USD, USD/JPY, GBP/JPY.
Ticks are not available via get_history API - only OHLCV data.

Usage:
    python download_historical.py --username D103537483 --password gUy7p --days 365
"""

import argparse
import csv
import datetime
import os
import time
import numpy as np
from forexconnect import ForexConnect, fxcorepy


def session_status_changed(session, status):
    print(f"Session status: {status}")


def create_dirs(base_path, pairs, data_types):
    """Create directory structure for data storage"""
    for pair in pairs:
        pair_dir = pair.replace('/', '')
        for dt in data_types:
            dir_path = os.path.join(base_path, pair_dir, dt)
            os.makedirs(dir_path, exist_ok=True)
    print(f"✓ Created directory structure under {base_path}")


def save_ohlcv_csv(history, filepath):
    """Save OHLCV data to CSV file - handles numpy structured arrays"""
    with open(filepath, 'w', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['datetime', 'open', 'high', 'low', 'close', 'volume'])
        
        if isinstance(history, np.ndarray) and history.dtype.names:
            # Structured numpy array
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
            # List of dictionaries
            for bar in history:
                writer.writerow([
                    bar['Date'],
                    bar['BidOpen'],
                    bar['BidHigh'],
                    bar['BidLow'],
                    bar['BidClose'],
                    bar['Volume']
                ])


def get_history_count(history):
    """Get count from history - handles numpy arrays safely"""
    if history is None:
        return 0
    if isinstance(history, np.ndarray):
        return history.size
    try:
        return len(history)
    except:
        count = 0
        for _ in history:
            count += 1
        return count


def download_ohlcv_data(fx, instrument, timeframe, date_from, date_to, output_dir, pair_name):
    """Download OHLCV data and save to monthly files"""
    print(f"\n{'='*60}")
    print(f"Downloading {instrument} - {timeframe}")
    print(f"Date range: {date_from.strftime('%Y-%m-%d')} to {date_to.strftime('%Y-%m-%d')}")
    print('='*60)
    
    # Download in monthly chunks to avoid memory issues
    current_start = date_from
    total_bars = 0
    
    while current_start < date_to:
        # Calculate end of month
        if current_start.month == 12:
            month_end = datetime.datetime(current_start.year + 1, 1, 1) - datetime.timedelta(days=1)
        else:
            month_end = datetime.datetime(current_start.year, current_start.month + 1, 1) - datetime.timedelta(days=1)
        
        chunk_end = min(month_end, date_to)
        
        try:
            history = fx.get_history(
                instrument=instrument,
                timeframe=timeframe,
                date_from=current_start,
                date_to=chunk_end
            )
            
            count = get_history_count(history)
            
            if count > 0:
                # Save to monthly file
                filename = f"{pair_name}-{timeframe}-{current_start.strftime('%Y-%m')}.csv"
                filepath = os.path.join(output_dir, pair_name, 'ohlcv', filename)
                save_ohlcv_csv(history, filepath)
                print(f"  ✓ {current_start.strftime('%Y-%m')}: {count} bars saved to {filename}")
                total_bars += count
            else:
                print(f"  - {current_start.strftime('%Y-%m')}: No data available")
            
        except Exception as e:
            print(f"  ✗ {current_start.strftime('%Y-%m')}: Error - {str(e)[:80]}")
        
        # Move to next month
        if current_start.month == 12:
            current_start = datetime.datetime(current_start.year + 1, 1, 1)
        else:
            current_start = datetime.datetime(current_start.year, current_start.month + 1, 1)
        
        # Rate limiting
        time.sleep(0.5)
    
    print(f"\n✓ Total {instrument} {timeframe}: {total_bars} bars downloaded")
    return total_bars


def main():
    parser = argparse.ArgumentParser(
        description='Download historical OHLCV data from FXCM',
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument('--username', default='D103537483', help='FXCM username')
    parser.add_argument('--password', default='gUy7p', help='FXCM password')
    parser.add_argument('--url', default='www.fxcorporate.com/Hosts.jsp')
    parser.add_argument('--connection', default='Demo')
    parser.add_argument('--pairs', nargs='+', default=['EUR/USD', 'USD/JPY', 'GBP/JPY'])
    parser.add_argument('--days', type=int, default=365, help='Number of days to download (max 365)')
    parser.add_argument('--timeframe', default='M1', choices=['M1', 'M5', 'M15', 'M30', 'H1', 'H4', 'D1', 'W1'],
                       help='OHLCV timeframe (default: M1)')
    parser.add_argument('--output', default='data', help='Output directory')
    args = parser.parse_args()
    
    # Limit days to available range
    download_days = min(args.days, 365)
    
    # Create output directories
    create_dirs(args.output, args.pairs, ['ohlcv', 'ticks'])
    
    with ForexConnect() as fx:
        try:
            print(f"Connecting to FXCM as {args.username}...")
            fx.login(
                user_id=args.username,
                password=args.password,
                url=args.url,
                connection=args.connection,
                session_status_callback=session_status_changed
            )
            print("✓ Connected\n")
            
            # Calculate date range
            date_to = datetime.datetime.now()
            date_from = date_to - datetime.timedelta(days=download_days)
            
            print(f"Download configuration:")
            print(f"  Date range: {date_from.strftime('%Y-%m-%d')} to {date_to.strftime('%Y-%m-%d')}")
            print(f"  Timeframe: {args.timeframe}")
            print(f"  Pairs: {', '.join(args.pairs)}")
            print(f"  Output: {args.output}/")
            
            # Download data for each pair
            results = {}
            for pair in args.pairs:
                pair_name = pair.replace('/', '')
                
                bars = download_ohlcv_data(
                    fx, pair, args.timeframe, date_from, date_to, args.output, pair_name
                )
                results[pair] = bars
            
            # Summary
            print("\n" + "="*60)
            print("DOWNLOAD SUMMARY")
            print("="*60)
            print(f"{'Pair':<12} {args.timeframe + ' Bars':<15}")
            print("-"*60)
            for pair, bars in results.items():
                print(f"{pair:<12} {bars:<15}")
            
            print(f"\n✓ Data saved to: {os.path.abspath(args.output)}/")
            
        except Exception as e:
            print(f"Error: {e}")
            import traceback
            traceback.print_exc()
        finally:
            try:
                fx.logout()
                print("\nDisconnected from FXCM")
            except:
                pass


if __name__ == "__main__":
    main()
