# Copyright 2026 FXCM ForexConnectAPI Samples
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.

import argparse
import time
import sys
from forexconnect import ForexConnect, fxcorepy, Common


def session_status_changed(session, status):
    """Callback for session status changes"""
    print(f"Session status: {status}")


class EURUSDPriceListener:
    """Listener for EUR/USD price updates"""

    def __init__(self, instrument="EUR/USD", verbose=False):
        self.instrument = instrument
        self.verbose = verbose
        self.update_count = 0
        self.last_bid = None
        self.last_ask = None

    def on_price_update(self, table_listener, row_id, row):
        """Callback function for price updates"""
        try:
            # Check if this is the instrument we're interested in
            if (row.table_type == fxcorepy.O2GTableType.OFFERS and
                    row.instrument == self.instrument):

                bid = getattr(row, 'bid', None)
                ask = getattr(row, 'ask', None)

                if bid is not None and ask is not None:
                    self.update_count += 1

                    # Always print first update, then only if price changes significantly
                    if (self.last_bid is None or
                        abs(bid - self.last_bid) > 0.00005 or
                        self.last_ask is None or
                        abs(ask - self.last_ask) > 0.00005 or
                        self.verbose):

                        timestamp = getattr(row, 'time', '')
                        if timestamp:
                            # Format timestamp if available
                            try:
                                # Try to parse and format the timestamp
                                timestamp_str = str(timestamp)[:19]
                            except:
                                timestamp_str = str(timestamp)
                        else:
                            timestamp_str = time.strftime("%Y-%m-%d %H:%M:%S")

                        print(f"[{timestamp_str}] {self.instrument} - "
                              f"Bid: {bid:.5f}, Ask: {ask:.5f} "
                              f"(Spread: {ask - bid:.5f})")

                        self.last_bid = bid
                        self.last_ask = ask

        except Exception as e:
            print(f"Error in price callback: {e}")


def parse_args():
    """Parse command line arguments"""
    parser = argparse.ArgumentParser(
        description='Subscribe to real-time EUR/USD price updates from FXCM'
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
        help='Connection type: Demo or Real (default: Demo)'
    )
    parser.add_argument(
        '--instrument',
        default='EUR/USD',
        help='Trading instrument to subscribe to (default: EUR/USD)'
    )
    parser.add_argument(
        '--duration',
        type=int,
        default=0,
        help='Duration in seconds to run (0 for unlimited, Ctrl+C to stop)'
    )
    parser.add_argument(
        '--verbose',
        action='store_true',
        help='Show all updates, not just price changes'
    )
    return parser.parse_args()


def subscribe_to_realtime_prices():
    """Main function to subscribe to real-time price updates"""
    args = parse_args()

    # Create price listener
    listener = EURUSDPriceListener(args.instrument, args.verbose)
    offers_listener = None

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
            print(f"  Spread: {offer.ask - offer.bid:.5f}")

            # Get OFFERS table and subscribe
            print(f"\n✓ Subscribing to {args.instrument} real-time updates...")
            offers_table = fx.get_table(ForexConnect.OFFERS)
            offers_listener = Common.subscribe_table_updates(
                offers_table,
                on_change_callback=listener.on_price_update
            )

            print("✓ Subscription active")
            print("Press Ctrl+C to stop\n")
            print("-" * 60)
            print(f"{'Time':<20} | {'Instrument':<10} | {'Bid':<10} | {'Ask':<10} | {'Spread':<10}")
            print("-" * 60)

            # Keep receiving updates
            start_time = time.time()
            try:
                if args.duration > 0:
                    # Run for specified duration
                    while time.time() - start_time < args.duration:
                        time.sleep(0.1)
                    print(f"\n✓ Duration of {args.duration} seconds completed")
                else:
                    # Run indefinitely until interrupted
                    while True:
                        time.sleep(0.1)
            except KeyboardInterrupt:
                print("\n✓ Stopping subscription...")

        except Exception as e:
            print(f"✗ Error: {e}")
        finally:
            # Cleanup
            if offers_listener:
                offers_listener.unsubscribe()
                print("✓ Unsubscribed from price updates")

            try:
                fx.logout()
                print("✓ Disconnected from FXCM")
            except Exception as e:
                print(f"✗ Logout error: {e}")

            # Summary
            print(f"\n✓ Total updates received: {listener.update_count}")


if __name__ == "__main__":
    subscribe_to_realtime_prices()
