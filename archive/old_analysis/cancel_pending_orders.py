#!/usr/bin/env python3
"""
Cancel pending LIMIT orders using proper FXCM API
Run: python3 cancel_pending_orders.py
"""

import os
import sys

def cancel_pending_orders():
    from forexconnect import ForexConnect, fxcorepy
    
    USER_ID = os.environ.get('FXCM_USER_ID', 'D103537483')
    PASSWORD = os.environ.get('FXCM_PASSWORD', 'gUy7p')
    URL = os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp')
    CONN = os.environ.get('FXCM_CONNECTION', 'Demo')
    
    with ForexConnect() as fx:
        fx.login(USER_ID, PASSWORD, URL, CONN)
        
        # Get orders table
        orders_table = fx.get_table(ForexConnect.ORDERS)
        print(f"Total pending orders: {orders_table.size}")
        
        cancelled = 0
        for i in range(orders_table.size):
            order = orders_table.get_row(i)
            order_id = order.order_id
            offer_id = order.offer_id
            amount = order.amount
            buy_sell = order.buy_sell
            rate = order.rate
            status = order.status
            
            print(f"\nOrder {order_id}:")
            print(f"  Type: {'BUY' if buy_sell == 'B' else 'SELL'}")
            print(f"  Amount: {amount}")
            print(f"  Rate: {rate}")
            print(f"  Status: {status}")
            
            # Only cancel working (W) orders
            if status == 'W':
                print(f"  -> Attempting to cancel...")
                
                try:
                    # Use create_order_request with DELETE_ORDER command
                    accounts_table = fx.get_table(ForexConnect.ACCOUNTS)
                    account = accounts_table.get_row(0)
                    account_id = account.account_id
                    
                    # Create DELETE_ORDER request
                    request = fx.create_order_request(
                        command=fxcorepy.Constants.Commands.DELETE_ORDER,
                        order_type=fxcorepy.Constants.Orders.LIMIT,
                        OFFER_ID=offer_id,
                        ACCOUNT_ID=account_id,
                        ORDER_ID=order_id,
                        AMOUNT=amount,
                        BUY_SELL=buy_sell,
                        RATE=rate
                    )
                    
                    if request:
                        response = fx.send_request(request)
                        print(f"  -> SUCCESS: Order {order_id} cancelled")
                        cancelled += 1
                    else:
                        print(f"  -> FAILED: Could not create request")
                        
                except Exception as e:
                    print(f"  -> ERROR: {e}")
        
        print(f"\n=== RESULT ===")
        print(f"Total orders: {orders_table.size}")
        print(f"Cancelled: {cancelled}")
        print(f"Remaining: {orders_table.size - cancelled}")

if __name__ == "__main__":
    cancel_pending_orders()