#!/usr/bin/env python3
"""
Get FXCM trade history for last 48 hours
"""

import os
import sys
from datetime import datetime, timedelta
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from forexconnect import ForexConnect, fxcorepy, Common

USER_ID = os.environ.get('FXCM_USER_ID', 'D103537483')
PASSWORD = os.environ.get('FXCM_PASSWORD', 'gUy7p')
URL = os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp')
CONNECTION = os.environ.get('FXCM_CONNECTION', 'Demo')

def main():
    print("="*60)
    print("FXCM TRADE HISTORY - LAST 48 HOURS")
    print(f"Time: {datetime.now()}")
    print("="*60)
    
    with ForexConnect() as fx:
        print(f"\nConnecting to FXCM...")
        fx.login(USER_ID, PASSWORD, URL, CONNECTION)
        print(f"Connected!")
        
        # Get account info
        accounts = fx.get_table(ForexConnect.ACCOUNTS)
        if accounts.size > 0:
            account = accounts.get_row(0)
            print(f"\nAccount: {account.account_id}")
            print(f"Balance: ${account.balance:,.2f}")
            print(f"Equity: ${account.equity:,.2f}")
        
        # Get current open positions
        print(f"\n{'='*60}")
        print("CURRENT OPEN POSITIONS")
        print("="*60)
        
        trades = fx.get_table(ForexConnect.TRADES)
        if trades.size == 0:
            print("No open positions")
        else:
            for i in range(trades.size):
                trade = trades.get_row(i)
                instrument = trade.instrument
                direction = 'LONG' if str(trade.buy_sell) == 'B' else 'SHORT'
                entry = trade.open_rate
                amount = trade.amount
                open_time = trade.open_time if hasattr(trade, 'open_time') else 'N/A'
                
                # Get current price
                offers = fx.get_table(ForexConnect.OFFERS)
                current_price = None
                for j in range(offers.size):
                    o = offers.get_row(j)
                    if o.instrument == instrument:
                        current_price = o.bid if direction == 'LONG' else o.ask
                        break
                
                pip_mult = 0.01 if 'JPY' in instrument else 0.0001
                pnl_pips = 0
                if current_price:
                    if direction == 'LONG':
                        pnl_pips = (current_price - entry) / pip_mult
                    else:
                        pnl_pips = (entry - current_price) / pip_mult
                
                print(f"\n{instrument}:")
                print(f"  Direction: {direction}")
                print(f"  Entry: {entry:.5f}")
                print(f"  Current: {current_price:.5f}" if current_price else "  Current: N/A")
                print(f"  Amount: {amount}")
                print(f"  P/L: {pnl_pips:.1f} pips")
                print(f"  Open Time: {open_time}")
        
        # Get closed trades (history)
        print(f"\n{'='*60}")
        print("CLOSED TRADES HISTORY")
        print("="*60)
        
        # Try to get closed trades
        try:
            closed_trades = fx.get_table(ForexConnect.CLOSED_TRADES)
            if closed_trades.size == 0:
                print("No closed trades found")
            else:
                print(f"\nFound {closed_trades.size} closed trades")
                
                for i in range(min(closed_trades.size, 20)):  # Show last 20
                    trade = closed_trades.get_row(i)
                    instrument = trade.instrument
                    direction = 'LONG' if str(trade.buy_sell) == 'B' else 'SHORT'
                    entry = trade.open_rate
                    close = trade.close_rate if hasattr(trade, 'close_rate') else 'N/A'
                    pnl = trade.pl if hasattr(trade, 'pl') else 0
                    close_time = trade.close_time if hasattr(trade, 'close_time') else 'N/A'
                    
                    pip_mult = 0.01 if 'JPY' in instrument else 0.0001
                    
                    print(f"\n{instrument}:")
                    print(f"  Direction: {direction}")
                    print(f"  Entry: {entry:.5f}")
                    print(f"  Close: {close:.5f}" if close != 'N/A' else f"  Close: {close}")
                    print(f"  P/L: ${pnl:,.2f}")
                    print(f"  Close Time: {close_time}")
                    
        except Exception as e:
            print(f"Could not get closed trades: {e}")
            print("\nTrying alternative method...")
            
            # Alternative: check orders table
            try:
                orders = fx.get_table(ForexConnect.ORDERS)
                print(f"\nOrders table has {orders.size} entries")
                
                for i in range(min(orders.size, 20)):
                    order = orders.get_row(i)
                    print(f"\nOrder {i+1}:")
                    print(f"  ID: {order.order_id}")
                    print(f"  Type: {order.type}")
                    print(f"  Instrument: {order.instrument}")
                    print(f"  Status: {order.status}")
                    
            except Exception as e2:
                print(f"Could not get orders: {e2}")
        
        fx.logout()
        print(f"\n{'='*60}")
        print("DONE")
        print("="*60)

if __name__ == '__main__':
    main()
