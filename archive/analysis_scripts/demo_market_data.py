# Copyright 2026 FXCM ForexConnectAPI Samples
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.

"""
EUR/USD Market Data Demo

This script demonstrates both historical and real-time market data fetching
for EUR/USD using ForexConnectAPI.

Features:
1. Fetch historical OHLCV data
2. Subscribe to real-time price updates
3. Calculate technical indicators from historical data
4. Display summary statistics

Requirements:
- Install forexconnect package (see IMPLEMENTATION_README.md)
- Valid FXCM demo account credentials

Usage:
    python demo_market_data.py --username D103537483 --password gUy7p
"""

import argparse
import datetime
import time
from forexconnect import ForexConnect, fxcorepy
from forexconnect import Common


def session_status_changed(session, status):
    """Callback for session status changes"""
    print(f"Session status: {status}")


def calculate_sma(data, period):
    """Calculate Simple Moving Average"""
    if len(data) < period:
        return None
    return sum(data[-period:]) / period


def calculate_rsi(prices, period=14):
    """Calculate Relative Strength Index (RSI)"""
    if len(prices) < period + 1:
        return None

    gains = []
    losses = []

    for i in range(1, len(prices)):
        change = prices[i] - prices[i-1]
        if change > 0:
            gains.append(change)
            losses.append(0)
        else:
            gains.append(0)
            losses.append(abs(change))

    avg_gain = sum(gains[-period:]) / period
    avg_loss = sum(losses[-period:]) / period

    if avg_loss == 0:
        return 100
    rs = avg_gain / avg_loss
    rsi = 100 - (100 / (1 + rs))
    return rsi


class PriceMonitor:
    """Monitor real-time prices and update statistics"""

    def __init__(self, instrument):
        self.instrument = instrument
        self.update_count = 0
        self.bids = []
        self.asks = []
        self.last_update = None

    def on_price_update(self, table_listener, row_id, row):
        """Callback for price updates"""
        try:
            if (row.table_type == fxcorepy.O2GTableType.OFFERS and
                    row.instrument == self.instrument):

                bid = getattr(row, 'bid', None)
                ask = getattr(row, 'ask', None)

                if bid is not None and ask is not None:
                    self.update_count += 1
                    self.bids.append(bid)
                    self.asks.append(ask)
                    self.last_update = datetime.datetime.now()

                    # Keep only last 100 prices
                    if len(self.bids) > 100:
                        self.bids.pop(0)
                        self.asks.pop(0)

        except Exception as e:
            print(f"Error in price callback: {e}")

    def get_stats(self):
        """Get price statistics"""
        if not self.bids:
            return None

        return {
            'count': self.update_count,
            'last_bid': self.bids[-1] if self.bids else None,
            'last_ask': self.asks[-1] if self.asks else None,
            'bid_high': max(self.bids) if self.bids else None,
            'bid_low': min(self.bids) if self.bids else None,
            'avg_bid': sum(self.bids) / len(self.bids) if self.bids else None,
            'last_update': self.last_update
        }


def demo_market_data():
    """Main demo function"""
    parser = argparse.ArgumentParser(
        description='EUR/USD Market Data Demo - Historical and Real-time'
    )
    parser.add_argument('--username', required=True, help='FXCM username')
    parser.add_argument('--password', required=True, help='FXCM password')
    parser.add_argument('--url', default='www.fxcorporate.com/Hosts.jsp')
    parser.add_argument('--connection', default='Demo')
    parser.add_argument('--instrument', default='EUR/USD')
    parser.add_argument('--days', type=int, default=1, help='Days of history')
    parser.add_argument('--duration', type=int, default=30, help='Real-time monitor duration (seconds)')
    args = parser.parse_args()

    print("=" * 80)
    print("EUR/USD MARKET DATA DEMO")
    print("=" * 80)
    print(f"Instrument: {args.instrument}")
    print(f"Account: {args.username}")
    print(f"Connection: {args.connection}")
    print("-" * 80)

    with ForexConnect() as fx:
        try:
            # Login
            print("\n1. Connecting to FXCM...")
            fx.login(
                user_id=args.username,
                password=args.password,
                url=args.url,
                connection=args.connection,
                session_status_callback=session_status_changed
            )
            print("✓ Connected successfully")

            # Verify instrument - lookup directly without filtering by subscription status
            print(f"\n2. Verifying instrument: {args.instrument}...")
            offers_table = fx.get_table(ForexConnect.OFFERS)
            offer = None
            for i in range(offers_table.size):
                row = offers_table.get_row(i)
                if row.instrument == args.instrument:
                    offer = row
                    break
            
            if not offer:
                raise Exception(f"Instrument '{args.instrument}' not found")
            print(f"✓ Instrument verified")
            print(f"  Current Bid: {offer.bid:.5f}")
            print(f"  Current Ask: {offer.ask:.5f}")
            print(f"  Spread: {(offer.ask - offer.bid):.5f}")

            # Fetch historical data
            print(f"\n3. Fetching historical data (last {args.days} days)...")
            date_to = datetime.datetime.now()
            date_from = date_to - datetime.timedelta(days=args.days)

            history = fx.get_history(
                instrument=args.instrument,
                timeframe='H1',
                date_from=date_from,
                date_to=date_to
            )

            print(f"✓ Retrieved {len(history)} hourly bars")

            # Analyze historical data
            if len(history) > 0:
                print("\n4. Historical Data Analysis:")
                print("-" * 60)

                # Extract closing prices
                closes = [row['BidClose'] for row in history]

                # Calculate statistics
                latest_close = closes[-1]
                day_high = max(closes)
                day_low = min(closes)
                day_avg = sum(closes) / len(closes)

                # Calculate SMA
                sma_20 = calculate_sma(closes, 20) if len(closes) >= 20 else None
                sma_50 = calculate_sma(closes, 50) if len(closes) >= 50 else None

                # Calculate RSI
                rsi = calculate_rsi(closes, 14) if len(closes) >= 15 else None

                print(f"Latest Close: {latest_close:.5f}")
                print(f"Day High:     {day_high:.5f}")
                print(f"Day Low:      {day_low:.5f}")
                print(f"Day Average:  {day_avg:.5f}")
                print(f"SMA(20):      {sma_20:.5f}" if sma_20 else "SMA(20):      N/A")
                print(f"SMA(50):      {sma_50:.5f}" if sma_50 else "SMA(50):      N/A")
                print(f"RSI(14):      {rsi:.2f}" if rsi else "RSI(14):      N/A")

            # Subscribe to real-time updates
            print(f"\n5. Starting real-time price monitoring ({args.duration} seconds)...")
            print("-" * 60)

            monitor = PriceMonitor(args.instrument)
            offers_table = fx.get_table(ForexConnect.OFFERS)
            offers_listener = Common.subscribe_table_updates(
                offers_table,
                on_change_callback=monitor.on_price_update
            )

            # Monitor for specified duration
            start_time = time.time()
            while time.time() - start_time < args.duration:
                time.sleep(1)
                stats = monitor.get_stats()
                if stats and stats['last_bid'] and stats['last_ask']:
                    print(f"  Bid: {stats['last_bid']:.5f} | Ask: {stats['last_ask']:.5f} | "
                          f"Spread: {(stats['last_ask'] - stats['last_bid']):.5f} | "
                          f"Updates: {stats['count']}")

            # Stop monitoring
            offers_listener.unsubscribe()
            print("\n✓ Real-time monitoring complete")

            # Final statistics
            stats = monitor.get_stats()
            if stats:
                print("\n6. Real-time Statistics:")
                print("-" * 60)
                print(f"Total Updates: {stats['count']}")
                print(f"Last Bid: {stats['last_bid']:.5f}")
                print(f"Last Ask: {stats['last_ask']:.5f}")
                print(f"Bid Range: {stats['bid_low']:.5f} - {stats['bid_high']:.5f}")
                if stats['avg_bid']:
                    print(f"Average Bid: {stats['avg_bid']:.5f}")

        except Exception as e:
            print(f"\n✗ Error: {e}")
        finally:
            try:
                fx.logout()
                print("\n✓ Disconnected from FXCM")
            except:
                pass

    print("\n" + "=" * 80)
    print("DEMO COMPLETE")
    print("=" * 80)


if __name__ == "__main__":
    demo_market_data()
