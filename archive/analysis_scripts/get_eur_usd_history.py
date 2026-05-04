# Copyright 2026 FXCM ForexConnectAPI Samples
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.

"""
EUR/USD Historical Price Data Fetcher

This script fetches historical OHLCV (Open, High, Low, Close, Volume) data
for EUR/USD from FXCM using the ForexConnectAPI.

Requirements:
1. Install forexconnect package:
   - Download from: http://www.fxcodebase.com/wiki/index.php/Download
   - Or install from wheel: pip install forexconnect-<version>-<platform>.whl

2. Valid FXCM demo account credentials

Usage:
    python get_eur_usd_history.py --username <YOUR_USERNAME> --password <YOUR_PASSWORD>
    
Example:
    python get_eur_usd_history.py --username D103537483 --password gUy7p --days 7 --timeframe H1
"""

import argparse
import datetime
from forexconnect import ForexConnect, fxcorepy
from forexconnect import Common


def session_status_changed(session, status):
    """Callback for session status changes"""
    print(f"Session status: {status}")


def parse_args():
    """Parse command line arguments"""
    parser = argparse.ArgumentParser(
        description='Fetch EUR/USD historical price data from FXCM',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Fetch last 7 days of H1 data
  python get_eur_usd_history.py --username D103537483 --password gUy7p --days 7 --timeframe H1
  
  # Fetch last 30 days of daily data
  python get_eur_usd_history.py --username D103537483 --password gUy7p --days 30 --timeframe D1
  
  # Fetch tick data for last day
  python get_eur_usd_history.py --username D103537483 --password gUy7p --days 1 --timeframe TICK
        """
    )
    parser.add_argument(
        '--username',
        required=True,
        help='FXCM account username'
    )
    parser.add_argument(
        '--password',
        required=True,
        help='FXCM account password'
    )
    parser.add_argument(
        '--url',
        default='www.fxcorporate.com/Hosts.jsp',
        help='FXCM server URL (default: www.fxcorporate.com/Hosts.jsp)'
    )
    parser.add_argument(
        '--connection',
        default='Demo',
        choices=['Demo', 'Real'],
        help='Connection type: Demo or Real (default: Demo)'
    )
    parser.add_argument(
        '--instrument',
        default='EUR/USD',
        help='Trading instrument (default: EUR/USD)'
    )
    parser.add_argument(
        '--timeframe',
        default='H1',
        choices=['M1', 'M5', 'M15', 'M30', 'H1', 'H4', 'D1', 'W1', 'MN1', 'TICK'],
        help='Timeframe for historical data (default: H1)'
    )
    parser.add_argument(
        '--days',
        type=int,
        default=7,
        help='Number of days to fetch history for (default: 7)'
    )
    parser.add_argument(
        '--max-bars',
        type=int,
        default=100,
        help='Maximum number of bars to fetch (default: 100)'
    )
    parser.add_argument(
        '--output',
        help='Optional: Save data to CSV file'
    )
    return parser.parse_args()


def save_to_csv(history, filename, timeframe):
    """Save historical data to CSV file"""
    import csv
    try:
        with open(filename, 'w', newline='') as csvfile:
            writer = csv.writer(csvfile)

            # Determine columns based on timeframe
            current_unit, _ = ForexConnect.parse_timeframe(timeframe)
            if current_unit == fxcorepy.O2GTimeFrameUnit.TICK:
                # Tick data columns
                writer.writerow(['Date', 'Bid', 'Ask'])
                for row in history:
                    writer.writerow([
                        str(row['Date']),
                        row['Bid'],
                        row['Ask']
                    ])
            else:
                # OHLCV columns
                writer.writerow(['Date', 'BidOpen', 'BidHigh', 'BidLow', 'BidClose', 'Volume'])
                for row in history:
                    writer.writerow([
                        str(row['Date']),
                        row['BidOpen'],
                        row['BidHigh'],
                        row['BidLow'],
                        row['BidClose'],
                        row['Volume']
                    ])

        print(f"✓ Data saved to {filename}")
        return True
    except Exception as e:
        print(f"✗ Error saving to CSV: {e}")
        return False


def fetch_historical_data():
    """Main function to fetch historical EUR/USD data"""
    args = parse_args()

    with ForexConnect() as fx:
        try:
            # Login to FXCM
            print(f"Connecting to FXCM as {args.username}...")
            fx.login(
                username=args.username,
                password=args.password,
                url=args.url,
                connection=args.connection,
                session_id=None,
                pin=None,
                session_status_callback=session_status_changed
            )
            print("✓ Connected to FXCM")

            # Verify instrument exists
            offer = Common.get_offer(fx, args.instrument)
            if not offer:
                raise Exception(f"Instrument '{args.instrument}' not found or not available")
            print(f"✓ Instrument verified: {args.instrument}")
            print(f"  Current Bid: {offer.bid:.5f}")
            print(f"  Current Ask: {offer.ask:.5f}")

            # Calculate date range
            date_to = datetime.datetime.now()
            date_from = date_to - datetime.timedelta(days=args.days)
            print(f"✓ Date range: {date_from.strftime('%Y-%m-%d')} to {date_to.strftime('%Y-%m-%d')}")

            # Fetch historical data
            print(f"✓ Fetching {args.timeframe} data...")
            history = fx.get_history(
                instrument=args.instrument,
                timeframe=args.timeframe,
                date_from=date_from,
                date_to=date_to,
                quotes_count=args.max-bars
            )

            # Process and display data
            if len(history) == 0:
                print("✗ No data returned for the specified parameters")
                return

            print(f"\n✓ Retrieved {len(history)} bars for {args.instrument}")
            print("=" * 90)
            print(f"{'Date':<20} | {'Open':<10} | {'High':<10} | {'Low':<10} | {'Close':<10} | {'Volume':<8}")
            print("=" * 90)

            # Check if it's tick data or OHLCV
            current_unit, _ = ForexConnect.parse_timeframe(args.timeframe)

            if current_unit == fxcorepy.O2GTimeFrameUnit.TICK:
                # Tick data: Date, Bid, Ask
                for i, row in enumerate(history[:20]):  # Show first 20 ticks
                    date_str = str(row['Date'])[:19]
                    bid = row['Bid']
                    ask = row['Ask']
                    print(f"{date_str:<20} | {bid:<10.5f} | {'-':<10} | {'-':<10} | {ask:<10.5f} | {'-':<8}")
            else:
                # OHLCV data
                for i, row in enumerate(history[:20]):  # Show first 20 bars
                    date_str = str(row['Date'])[:19]
                    bid_open = row['BidOpen']
                    bid_high = row['BidHigh']
                    bid_low = row['BidLow']
                    bid_close = row['BidClose']
                    volume = row['Volume']
                    print(f"{date_str:<20} | {bid_open:<10.5f} | {bid_high:<10.5f} | {bid_low:<10.5f} | {bid_close:<10.5f} | {volume:<8}")

            if len(history) > 20:
                print(f"... and {len(history) - 20} more bars")

            print("=" * 90)

            # Save to CSV if requested
            if args.output:
                save_to_csv(history, args.output, args.timeframe)

        except Exception as e:
            print(f"✗ Error: {e}")
        finally:
            try:
                fx.logout()
                print("✓ Disconnected from FXCM")
            except Exception as e:
                print(f"✗ Logout error: {e}")


if __name__ == "__main__":
    fetch_historical_data()
