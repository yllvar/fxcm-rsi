#!/usr/bin/env python3
"""
Monitor Live Trading Performance - Real-time Data Analysis
Analyzes actual live data from FXCM (not synthetic/outdated data)
Date: April 3, 2026
"""

import argparse
from datetime import datetime, timezone
from forexconnect import ForexConnect, fxcorepy


def parse_args():
    parser = argparse.ArgumentParser(description='Monitor live trading performance')
    parser.add_argument('--username', default='D103537483', help='FXCM username')
    parser.add_argument('--password', default='gUy7p', help='FXCM password')
    parser.add_argument('--url', default='www.fxcorporate.com/Hosts.jsp', help='FXCM URL')
    parser.add_argument('--connection', default='Demo', help='Connection type')
    return parser.parse_args()


def get_current_time():
    """Get current time in UTC"""
    return datetime.now(timezone.utc)


def main():
    args = parse_args()
    
    print("=" * 60)
    print("LIVE PERFORMANCE MONITOR - ACTUAL DATA")
    print("=" * 60)
    print(f"Time: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}")
    print(f"Today's Date: April 3, 2026")
    print("=" * 60)
    
    with ForexConnect() as fx:
        # Login
        fx.login(args.username, args.password, args.url, args.connection)
        
        print("\n[ACCOUNT STATUS]")
        print("-" * 60)
        
        # Get account info
        accounts_table = fx.get_table(ForexConnect.ACCOUNTS)
        for account in accounts_table:
            account_id = account.account_id
            balance = float(account.balance)
            equity = float(account.equity) if account.equity else balance
            
            print(f"Account: {account_id}")
            print(f"Balance: ${balance:,.2f}")
            print(f"Equity: ${equity:,.2f}")
            print(f"P&L: ${equity - balance:,.2f}")
        
        # Get open positions
        print("\n[OPEN POSITIONS]")
        print("-" * 60)
        
        trades_table = fx.get_table(ForexConnect.TRADES)
        positions = list(trades_table)
        
        if not positions:
            print("No open positions")
        else:
            for trade in positions:
                print(f"Trade ID: {trade.trade_id}")
                print(f"  Pair: {trade.instrument}")
                print(f"  Side: {trade.buy_sell}")
                print(f"  Size: {trade.amount}")
                print(f"  Open: {trade.open_rate}")
                print(f"  Current P&L: ${float(trade.pl):,.2f}")
        
        # Get closed trades (today)
        print("\n[CLOSED TRADES - TODAY]")
        print("-" * 60)
        
        closed_table = fx.get_table(ForexConnect.CLOSED_TRADES)
        closed_trades = []
        for trade in closed_table:
            close_time = trade.close_time
            # Check if closed today (April 3, 2026)
            if close_time and '2026-04-03' in str(close_time):
                closed_trades.append(trade)
        
        if not closed_trades:
            print("No trades closed today (April 3, 2026)")
        else:
            total_pl = 0
            for trade in closed_trades:
                pl = float(trade.pl)
                total_pl += pl
                print(f"Trade {trade.trade_id}: {trade.instrument} {trade.buy_sell}")
                print(f"  Closed: {trade.close_rate}, P&L: ${pl:,.2f}")
            print(f"\nTotal P&L Today: ${total_pl:,.2f}")
        
        # Get current market data
        print("\n[CURRENT MARKET DATA]")
        print("-" * 60)
        
        pairs = ['GBP/USD', 'USD/JPY']
        
        for pair in pairs:
            offers_table = fx.get_table(ForexConnect.OFFERS)
            for offer in offers_table:
                if offer.instrument == pair:
                    bid = float(offer.bid)
                    ask = float(offer.ask)
                    # Correct pip calculation
                    if 'JPY' in pair:
                        spread = (ask - bid) * 100  # For JPY pairs: 1 pip = 0.01
                    else:
                        spread = (ask - bid) * 10000  # For non-JPY pairs: 1 pip =0.0001
                    
                    print(f"\n{pair}:")
                    print(f"  Bid: {bid:.5f}")
                    print(f"  Ask: {ask:.5f}")
                    print(f"  Spread: {spread:.1f} pips")
                    
                    # Get RSI on H4
                    history = fx.get_history(pair, 'H4', datetime.now() - timedelta(days=30), datetime.now())
                    if history is not None and len(history) > 15:
                        closes = [float(c['BidClose']) for c in history]
                        import pandas as pd
                        df = pd.DataFrame({'close': closes})
                        delta = df['close'].diff()
                        gain = (delta.where(delta > 0, 0)).rolling(window=14).mean()
                        loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
                        rs = gain / loss
                        rsi = 100 - (100 / (1 + rs))
                        current_rsi = rsi.iloc[-2]
                        
                        print(f"  RSI(14) H4: {current_rsi:.2f}")
                        
                        if current_rsi < 30:
                            print(f"  Signal: LONG (oversold)")
                        elif current_rsi > 70:
                            print(f"  Signal: SHORT (overbought)")
                        else:
                            print(f"  Signal: NONE (neutral)")
        
        # Get orders
        print("\n[PENDING ORDERS]")
        print("-" * 60)
        
        orders_table = fx.get_table(ForexConnect.ORDERS)
        orders = [o for o in orders_table if o.status == 'W']
        
        if not orders:
            print("No pending orders")
        else:
            for order in orders:
                print(f"Order {order.order_id}: {order.instrument} {order.buy_sell}")
                print(f"  Rate: {order.rate}")
                print(f"  Type: {order.type}")
        
        print("\n" + "=" * 60)
        print("MONITORING COMPLETE")
        print("=" * 60)
        
        fx.logout()


if __name__ == '__main__':
    from datetime import timedelta
    import pandas as pd
    
    try:
        main()
    except Exception as e:
        print(f"\nError: {e}")
        import traceback
        traceback.print_exc()