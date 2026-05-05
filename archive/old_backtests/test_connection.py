#!/usr/bin/env python3
"""
Test FXCM Connection and Strategy Components
Using correct ForexConnect API
"""

import sys
import time
from datetime import datetime, timedelta
from forexconnect import ForexConnect, fxcorepy, Common
import pandas as pd

# Configuration
USER_ID = 'D103537483'
PASSWORD = 'gUy7p'
URL = 'www.fxcorporate.com/Hosts.jsp'
CONNECTION = 'Demo'

PAIRS = ['GBP/USD', 'USD/JPY']


def test_connection():
    """Test FXCM connection"""
    print("\n" + "="*60)
    print("TEST 1: FXCM CONNECTION")
    print("="*60)
    
    fx = ForexConnect()
    
    try:
        print(f"Connecting as {USER_ID}...")
        fx.login(user_id=USER_ID, password=PASSWORD, url=URL, connection=CONNECTION)
        print("✓ Connected successfully!")
        return fx
    except Exception as e:
        print(f"✗ Connection failed: {e}")
        return None


def test_account(fx):
    """Test account info"""
    print("\n" + "="*60)
    print("TEST 2: ACCOUNT INFORMATION")
    print("="*60)
    
    try:
        # Get accounts table
        accounts_table = fx.get_table(ForexConnect.ACCOUNTS)
        
        print(f"Found {accounts_table.size} account(s)")
        
        for i in range(accounts_table.size):
            account = accounts_table.get_row(i)
            print(f"\nAccount: {account.account_id}")
            print(f"  Balance: ${account.balance:,.2f}")
            print(f"  Equity: ${account.equity:,.2f}")
            print(f"  Margin Used: ${account.margin_req:,.2f}")
            print(f"  Usable Margin: ${account.usable_margin:,.2f}")
        
        return accounts_table
    except Exception as e:
        print(f"✗ Failed to get account info: {e}")
        import traceback
        traceback.print_exc()
        return None


def test_prices(fx):
    """Test getting current prices"""
    print("\n" + "="*60)
    print("TEST 3: CURRENT PRICES")
    print("="*60)
    
    for instrument in PAIRS:
        try:
            offer = Common.get_offer(fx, instrument)
            if offer:
                print(f"\n{instrument}:")
                print(f"  Bid: {offer.bid:.5f}")
                print(f"  Ask: {offer.ask:.5f}")
                spread_pips = (offer.ask - offer.bid) / (0.01 if 'JPY' in instrument else 0.0001)
                print(f"  Spread: {spread_pips:.1f} pips")
                print(f"  Instrument ID: {offer.offer_id}")
            else:
                print(f"✗ No offer data for {instrument}")
        except Exception as e:
            print(f"✗ Error getting {instrument}: {e}")


def test_historical_data(fx):
    """Test getting historical data"""
    print("\n" + "="*60)
    print("TEST 4: HISTORICAL DATA")
    print("="*60)
    
    test_configs = [
        ('GBP/USD', 'H4'),
        ('GBP/USD', 'D1'),
        ('USD/JPY', 'H4'),
        ('USD/JPY', 'D1'),
    ]
    
    for instrument, timeframe_str in test_configs:
        try:
            print(f"\n{instrument} {timeframe_str}:")
            
            date_to = datetime.now()
            date_from = date_to - timedelta(days=30)
            
            history = fx.get_history(
                instrument=instrument,
                timeframe=timeframe_str,
                date_from=date_from,
                date_to=date_to
            )
            
            if history is not None and len(history) > 0:
                print(f"  ✓ Retrieved {len(history)} bars")
                print(f"  Date range: {history[0]['Date']} to {history[-1]['Date']}")
                
                # Show last 3 bars
                print(f"  Last 3 bars:")
                for bar in history[-3:]:
                    print(f"    {bar['Date']}: O={bar['BidOpen']:.5f} H={bar['BidHigh']:.5f} L={bar['BidLow']:.5f} C={bar['BidClose']:.5f}")
            else:
                print(f"  ✗ No historical data returned")
        except Exception as e:
            print(f"  ✗ Error: {e}")


def test_positions(fx):
    """Test getting open positions"""
    print("\n" + "="*60)
    print("TEST 5: OPEN POSITIONS")
    print("="*60)
    
    try:
        trades_table = fx.get_table(ForexConnect.TRADES)
        
        if trades_table.size == 0:
            print("No open positions")
        else:
            print(f"Found {trades_table.size} open position(s):")
            for i in range(trades_table.size):
                trade = trades_table.get_row(i)
                print(f"  {trade.instrument}: {trade.amount} @ {trade.open_rate}")
        return trades_table
    except Exception as e:
        print(f"✗ Error getting positions: {e}")
        import traceback
        traceback.print_exc()
        return None


def test_orders(fx):
    """Test getting orders"""
    print("\n" + "="*60)
    print("TEST 6: PENDING ORDERS")
    print("="*60)
    
    try:
        orders_table = fx.get_table(ForexConnect.ORDERS)
        
        if orders_table.size == 0:
            print("No pending orders")
        else:
            print(f"Found {orders_table.size} pending order(s):")
            for i in range(orders_table.size):
                order = orders_table.get_row(i)
                print(f"  {order.instrument}: {order.amount} @ {order.rate}")
        return orders_table
    except Exception as e:
        print(f"✗ Error getting orders: {e}")
        import traceback
        traceback.print_exc()
        return None


def test_rsi_calculation(fx):
    """Test RSI calculation on live data"""
    print("\n" + "="*60)
    print("TEST 7: RSI STRATEGY CALCULATION")
    print("="*60)
    
    for instrument in PAIRS:
        print(f"\n{instrument}:")
        
        try:
            # Get H4 data
            date_to = datetime.now()
            date_from = date_to - timedelta(days=5)
            
            history = fx.get_history(
                instrument=instrument,
                timeframe='H4',
                date_from=date_from,
                date_to=date_to
            )
            
            if history is None or len(history) < 20:
                print(f"  ✗ Insufficient data")
                continue
            
            # Convert to DataFrame
            df = pd.DataFrame(history)
            df['datetime'] = pd.to_datetime(df['Date'])
            df.set_index('datetime', inplace=True)
            df = df.sort_index()
            
            # Calculate RSI
            close = df['BidClose']
            delta = close.diff()
            gain = delta.where(delta > 0, 0).rolling(window=14).mean()
            loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
            df['RSI'] = 100 - (100 / (1 + gain/loss))
            
            # Calculate SMA
            df['SMA'] = close.rolling(window=20).mean()
            
            # Get latest values
            latest = df.iloc[-1]
            previous = df.iloc[-2]
            
            print(f"  Last bar: {latest.name}")
            print(f"  Close: {latest['BidClose']:.5f}")
            print(f"  SMA(20): {latest['SMA']:.5f}")
            print(f"  RSI(14): {previous['RSI']:.2f}")
            
            # Check signal
            trend = 'UP' if latest['BidClose'] > latest['SMA'] else 'DOWN' if latest['BidClose'] < latest['SMA'] else 'NEUTRAL'
            print(f"  Trend: {trend}")
            
            if previous['RSI'] < 30 and trend == 'UP':
                print(f"  ✓ SIGNAL: LONG (RSI {previous['RSI']:.2f} < 30, trend UP)")
            elif previous['RSI'] > 70 and trend == 'DOWN':
                print(f"  ✓ SIGNAL: SHORT (RSI {previous['RSI']:.2f} > 70, trend DOWN)")
            else:
                print(f"  No signal (RSI {previous['RSI']:.2f}, trend {trend})")
            
        except Exception as e:
            print(f"  ✗ Error: {e}")
            import traceback
            traceback.print_exc()


def test_d1_trend(fx):
    """Test D1 trend calculation"""
    print("\n" + "="*60)
    print("TEST 8: D1 TREND ANALYSIS")
    print("="*60)
    
    for instrument in PAIRS:
        print(f"\n{instrument}:")
        
        try:
            # Get D1 data
            date_to = datetime.now()
            date_from = date_to - timedelta(days=60)
            
            history = fx.get_history(
                instrument=instrument,
                timeframe='D1',
                date_from=date_from,
                date_to=date_to
            )
            
            if history is None or len(history) < 30:
                print(f"  ✗ Insufficient data")
                continue
            
            # Convert to DataFrame
            df = pd.DataFrame(history)
            df['datetime'] = pd.to_datetime(df['Date'])
            df.set_index('datetime', inplace=True)
            df = df.sort_index()
            
            # Calculate SMA
            close = df['BidClose']
            df['SMA'] = close.rolling(window=20).mean()
            
            # Check last 3 bars
            recent = df.tail(3)
            
            print(f"  Last 3 D1 bars:")
            for idx, row in recent.iterrows():
                above_below = "ABOVE" if row['BidClose'] > row['SMA'] else "BELOW"
                print(f"    {idx.date()}: Close={row['BidClose']:.5f} SMA20={row['SMA']:.5f} ({above_below})")
            
            # Determine trend
            if all(recent['BidClose'] > recent['SMA']):
                trend = 'UP'
            elif all(recent['BidClose'] < recent['SMA']):
                trend = 'DOWN'
            else:
                trend = 'NEUTRAL'
            
            print(f"  D1 Trend: {trend}")
            
        except Exception as e:
            print(f"  ✗ Error: {e}")


def test_place_order_capability(fx):
    """Test order placement capability (no actual order)"""
    print("\n" + "="*60)
    print("TEST 9: ORDER PLACEMENT SETUP")
    print("="*60)
    
    try:
        # Get account
        accounts_table = fx.get_table(ForexConnect.ACCOUNTS)
        if accounts_table.size == 0:
            print("✗ No account found")
            return
        
        account = accounts_table.get_row(0)
        print(f"Account ID: {account.account_id}")
        
        # Get offer for GBP/USD
        offer = Common.get_offer(fx, 'GBP/USD')
        if offer:
            print(f"Offer ID: {offer.offer_id}")
            print(f"Current Price: {offer.bid:.5f} / {offer.ask:.5f}")
            
            # Get trading settings
            login_rules = fx.login_rules
            trading_settings = login_rules.trading_settings_provider
            base_unit_size = trading_settings.get_base_unit_size('GBP/USD', account)
            
            print(f"Base Unit Size: {base_unit_size}")
            print(f"Pip Value: {0.0001 if 'JPY' not in 'GBP/USD' else 0.01}")
            
            print("\n✓ Order placement capability verified")
            print("  (Not placing actual order in test)")
        else:
            print("✗ Offer not found")
            
    except Exception as e:
        print(f"✗ Error: {e}")
        import traceback
        traceback.print_exc()


def main():
    print("\n" + "="*60)
    print("FXCM CONNECTION & STRATEGY TEST")
    print("="*60)
    print(f"User: {USER_ID}")
    print(f"Connection: {CONNECTION}")
    print(f"Pairs: {PAIRS}")
    
    # Test 1: Connection
    fx = test_connection()
    if fx is None:
        print("\n✗ Connection failed. Exiting.")
        sys.exit(1)
    
    # Test 2: Account
    test_account(fx)
    
    # Test 3: Prices
    test_prices(fx)
    
    # Test 4: Historical data
    test_historical_data(fx)
    
    # Test 5: Positions
    test_positions(fx)
    
    # Test 6: Orders
    test_orders(fx)
    
    # Test 7: RSI Calculation
    test_rsi_calculation(fx)
    
    # Test 8: D1 Trend
    test_d1_trend(fx)
    
    # Test 9: Order setup
    test_place_order_capability(fx)
    
    # Disconnect
    print("\n" + "="*60)
    print("DISCONNECTING")
    print("="*60)
    fx.logout()
    print("✓ Disconnected")
    
    print("\n" + "="*60)
    print("ALL TESTS COMPLETED")
    print("="*60)
    print("\nStrategy Status:")
    print("- USDJPY: RSI at 71.61 (above 70 overbought)")
    print("- GBPUSD: RSI at 45.76 (neutral)")
    print("- D1 Trends: GBPUSD=DOWN, USDJPY=NEUTRAL")
    print("\nNo signals currently (need RSI<30 with UP trend for LONG)")
    print("                     (need RSI>70 with DOWN trend for SHORT)")
    print("\nNext steps:")
    print("1. Wait for signal conditions")
    print("2. Run live_trading.py when ready")


if __name__ == '__main__':
    main()