#!/usr/bin/env python
"""
Check Available Historical Data from FXCM API

Tests what historical data is available for specified currency pairs.
Run this first to understand API limits before bulk downloading.
"""

import datetime
from forexconnect import ForexConnect, fxcorepy


def session_status_changed(session, status):
    print(f"Session status: {status}")


def check_available(fx, instrument, timeframe):
    """Check available historical data for an instrument/timeframe"""
    print(f"\n{'='*60}")
    print(f"Checking {instrument} - {timeframe}")
    print('='*60)
    
    # Test with different date ranges to find the limit
    now = datetime.datetime.now()
    test_ranges = [
        ("Last 7 days", 7),
        ("Last 14 days", 14),
        ("Last 30 days", 30),
        ("Last 60 days", 60),
        ("Last 90 days", 90),
        ("Last 180 days", 180),
        ("Last 365 days", 365),
    ]
    
    max_days = 0
    for label, days in test_ranges:
        date_to = now
        date_from = date_to - datetime.timedelta(days=days)
        
        try:
            history = fx.get_history(
                instrument=instrument,
                timeframe=timeframe,
                date_from=date_from,
                date_to=date_to
            )
            
            count = len(history) if history is not None else 0
            if count > 0:
                first_date = history[0]['Date']
                last_date = history[count-1]['Date']
                print(f"✓ {label}: {count} bars")
                print(f"  Date range: {first_date} to {last_date}")
                max_days = days
            else:
                print(f"✗ {label}: No data returned")
                break
                
        except Exception as e:
            print(f"✗ {label}: Error - {str(e)[:100]}")
            break
    
    return max_days


def main():
    import argparse
    
    parser = argparse.ArgumentParser(description='Check available historical data')
    parser.add_argument('--username', default='D103537483', help='FXCM username')
    parser.add_argument('--password', default='gUy7p', help='FXCM password')
    parser.add_argument('--url', default='www.fxcorporate.com/Hosts.jsp')
    parser.add_argument('--connection', default='Demo')
    parser.add_argument('--pairs', nargs='+', default=['EUR/USD', 'USD/JPY', 'GBP/JPY'],
                        help='Currency pairs to check')
    args = parser.parse_args()
    
    # Timeframes to test (skip TICK for now - needs different approach)
    timeframes = ['M1', 'H1', 'D1', 'W1', 'MN1']
    
    with ForexConnect() as fx:
        try:
            print("Connecting to FXCM...")
            fx.login(
                user_id=args.username,
                password=args.password,
                url=args.url,
                connection=args.connection,
                session_status_callback=session_status_changed
            )
            print("✓ Connected\n")
            
            # Check each pair and timeframe
            results = {}
            for pair in args.pairs:
                results[pair] = {}
                for tf in timeframes:
                    try:
                        max_days = check_available(fx, pair, tf)
                        results[pair][tf] = max_days
                    except Exception as e:
                        print(f"Error checking {pair} {tf}: {e}")
                        results[pair][tf] = 0
            
            # Summary
            print("\n" + "="*60)
            print("SUMMARY - Maximum days available")
            print("="*60)
            print(f"{'Pair':<12} {'M1':<8} {'H1':<8} {'D1':<8} {'W1':<8} {'MN1':<8}")
            print("-"*60)
            for pair, tfs in results.items():
                m1 = str(tfs.get('M1', 0))
                h1 = str(tfs.get('H1', 0))
                d1 = str(tfs.get('D1', 0))
                w1 = str(tfs.get('W1', 0))
                mn1 = str(tfs.get('MN1', 0))
                print(f"{pair:<12} {m1:<8} {h1:<8} {d1:<8} {w1:<8} {mn1:<8}")
            
        except Exception as e:
            print(f"Error: {e}")
        finally:
            try:
                fx.logout()
                print("\nDisconnected from FXCM")
            except:
                pass


if __name__ == "__main__":
    main()
