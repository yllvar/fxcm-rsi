#!/usr/bin/env python3
"""
Enhanced Live Performance Monitor - Real-time Data Analysis
Date: April 3, 2026
"""

import argparse
from datetime import datetime, timezone, timedelta
from forexconnect import ForexConnect, fxcorepy
import pandas as pd


def parse_args():
    parser = argparse.ArgumentParser(description='Monitor live trading performance')
    parser.add_argument('--username', default='D103537483', help='FXCM username')
    parser.add_argument('--password', default='gUy7p', help='FXCM password')
    parser.add_argument('--url', default='www.fxcorporate.com/Hosts.jsp', help='FXCM URL')
    parser.add_argument('--connection', default='Demo', help='Connection type')
    parser.add_argument('--days', type=int, default=5, help='Days of history to analyze')
    return parser.parse_args()


def calculate_rsi(closes, period=14):
    """Calculate RSI indicator"""
    df = pd.DataFrame({'close': closes})
    delta = df['close'].diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss
    rsi = 100 - (100 / (1 + rs))
    return rsi


def get_d1_trend_from_closes(closes, lookback=3):
    """
    Determine D1 trend based on last 'lookback' closed bars
    Returns: 'UP', 'DOWN', or 'NEUTRAL'
    """
    if len(closes) < lookback + 1:
        return 'NEUTRAL'
    
    # Need all 3 bars to close higher for UP, or all 3 bars to close lower for DOWN
    bar1_close = closes[-1]  # Last completed bar
    bar2_close = closes[-2]
    bar3_close = closes[-3]
    
    # UP trend: all 3 bars closed higher
    if bar1_close > bar2_close > bar3_close:
        return 'UP'
    
    # DOWN trend: all 3 bars closed lower
    if bar1_close < bar2_close < bar3_close:
        return 'DOWN'
    
    return 'NEUTRAL'


def extract_closes(history):
    """Extract close prices from history data"""
    closes = []
    if history is None or len(history) == 0:
        return closes
    
    # Convert to DataFrame like live_trading_production.py does
    df = pd.DataFrame(history)
    df['datetime'] = pd.to_datetime(df['Date'])
    df.set_index('datetime', inplace=True)
    df = df.sort_index()
    
    # Return closes
    closes = df['BidClose'].values.tolist()
    return closes


def main():
    args = parse_args()
    
    print("=" * 80)
    print("ENHANCED LIVE PERFORMANCE MONITOR")
    print("=" * 80)
    print(f"Time: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}")
    print(f"Today: April 3, 2026")
    print("=" * 80)
    
    with ForexConnect() as fx:
        # Login
        fx.login(args.username, args.password, args.url, args.connection)
        
        print("\n[1. ACCOUNT STATUS]")
        print("-" * 80)
        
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
            print(f"Return: {((equity / balance) - 1) * 100:.2f}%")
        
        # Get open positions
        print("\n[2. OPEN POSITIONS]")
        print("-" * 80)
        
        trades_table = fx.get_table(ForexConnect.TRADES)
        positions = list(trades_table)
        
        if not positions:
            print("✓ No open positions")
        else:
            print(f"Found {len(positions)} open position(s):")
            for trade in positions:
                print(f"\nTrade ID: {trade.trade_id}")
                print(f"  Pair: {trade.instrument}")
                print(f"  Side: {trade.buy_sell}")
                print(f"  Size: {trade.amount}K")
                print(f"  Open Rate: {trade.open_rate}")
                print(f"  Current P&L: ${float(trade.pl):,.2f}")
        
        # Get closed trades (today)
        print("\n[3. CLOSED TRADES - TODAY]")
        print("-" * 80)
        
        closed_table = fx.get_table(ForexConnect.CLOSED_TRADES)
        closed_trades = []
        for trade in closed_table:
            close_time = trade.close_time
            if close_time and '2026-04-03' in str(close_time):
                closed_trades.append(trade)
        
        if not closed_trades:
            print("✓ No trades closed today")
        else:
            print(f"Found {len(closed_trades)} closed trade(s) today:")
            total_pl = 0
            for trade in closed_trades:
                pl = float(trade.pl)
                total_pl += pl
                print(f"\nTrade {trade.trade_id}: {trade.instrument}")
                print(f"  Side: {trade.buy_sell}")
                print(f"  Size: {trade.amount}K")
                print(f"  Open: {trade.open_rate}")
                print(f"  Close: {trade.close_rate}")
                print(f"  P&L: ${pl:,.2f}")
            print(f"\nTotal P&L Today: ${total_pl:,.2f}")
        
        # Analyze current market conditions
        print("\n[4. CURRENT MARKET ANALYSIS]")
        print("-" * 80)
        
        pairs = ['GBP/USD', 'USD/JPY']
        
        for pair in pairs:
            print(f"\n{pair}:")
            print("─" * 40)
            
            # Get current price
            offers_table = fx.get_table(ForexConnect.OFFERS)
            for offer in offers_table:
                if offer.instrument == pair:
                    bid = float(offer.bid)
                    ask = float(offer.ask)
                    # Correct pip calculation
                    if 'JPY' in pair:
                        spread = (ask - bid) * 100
                        pip_value = 0.01
                    else:
                        spread = (ask - bid) * 10000
                        pip_value = 0.0001
                    
                    print(f"Current Price:")
                    print(f"  Bid: {bid:.5f}")
                    print(f"  Ask: {ask:.5f}")
                    print(f"  Spread: {spread:.1f} pips {'✗ TOO WIDE' if spread > 2 else '✓ OK'}")
            
            # Get H4 RSI
            h4_history = fx.get_history(pair, 'H4', datetime.now(timezone.utc) - timedelta(days=5), datetime.now(timezone.utc))
            
            if h4_history is not None:
                h4_closes = extract_closes(h4_history)
                
                if len(h4_closes) > 15:
                    h4_rsi = calculate_rsi(h4_closes)
                    current_h4_rsi = h4_rsi.iloc[-2]  # Last completed bar
                    
                    print(f"\nH4 RSI(14): {current_h4_rsi:.2f}")
                    
                    if current_h4_rsi < 30:
                        print(f"  Signal: LONG (oversold)")
                    elif current_h4_rsi > 70:
                        print(f"  Signal: SHORT (overbought)")
                    else:
                        print(f"  Signal: NONE (neutral zone)")
                    
                    # Show last 5 RSI values
                    print(f"\nRecent H4 RSI values (last 5 bars):")
                    for i in range(-6, -1):
                        rsi_val = h4_rsi.iloc[i]
                        print(f"  Bar {i}: RSI={rsi_val:.2f}")
            
            # Get D1 trend
            d1_history = fx.get_history(pair, 'D1', datetime.now(timezone.utc) - timedelta(days=10), datetime.now(timezone.utc))
            
            if d1_history is not None:
                d1_closes = extract_closes(d1_history)
                
                if len(d1_closes) >= 4:
                    d1_trend = get_d1_trend_from_closes(d1_closes, lookback=3)
                    
                    print(f"\nD1 Trend: {d1_trend}")
                    
                    if d1_trend == 'NEUTRAL':
                        print("  ✗ No clear trend (need 3 consecutive bars in same direction)")
                    else:
                        print(f"  ✓ Clear {d1_trend} trend (3 consecutive bars)")
            
            # Entry requirements
            print(f"\nEntry Requirements:")
            signal_type = 'LONG' if current_h4_rsi < 30 else ('SHORT' if current_h4_rsi > 70 else 'NONE')
            signal_met = signal_type != 'NONE'
            trend_met = d1_trend == signal_type and signal_type != 'NONE'
            spread_met = spread <= 2
            
            print(f"  1. RSI Signal: {signal_type} {'✓' if signal_met else '✗'}")
            print(f"  2. D1 Trend: {d1_trend} {'✓' if trend_met else '✗ NEEDS ' + signal_type if signal_met else ''}")
            print(f"  3. Spread ≤ 2 pips: {spread:.1f} {'✓' if spread_met else '✗'}")
            
            can_enter = signal_met and trend_met and spread_met
            print(f"\nResult: {'✓ CAN ENTER TRADE' if can_enter else '✗ CANNOT ENTER'}")
        
        print("\n[5. RECENT SIGNAL HISTORY]")
        print("-" * 80)
        print(f"Analyzing last {args.days} days of H4 data...")
        
        for pair in pairs:
            print(f"\n{pair}:")
            
            # Get H4 history for last N days
            h4_history = fx.get_history(pair, 'H4', datetime.now(timezone.utc) - timedelta(days=args.days), datetime.now(timezone.utc))
            
            if h4_history is not None:
                h4_closes = extract_closes(h4_history)
                
                if len(h4_closes) > 15:
                    # Get H4 history for last N days
                    d1_history = fx.get_history(pair, 'D1', datetime.now(timezone.utc) - timedelta(days=args.days+10), datetime.now(timezone.utc))
                    d1_closes_all = extract_closes(d1_history) if d1_history is not None and len(d1_history) > 0 else []
                    
                    # Calculate RSI for all bars
                    h4_rsi = calculate_rsi(h4_closes)
                    
                    # Count signals
                    long_signals = 0
                    short_signals = 0
                    long_with_trend = 0
                    short_with_trend = 0
                    
                    # Analyze each bar (skip first 15 for RSI warmup)
                    for i in range(15, len(h4_closes)):
                        rsi_val = h4_rsi.iloc[i]
                        
                        if rsi_val < 30:
                            long_signals += 1
                        elif rsi_val > 70:
                            short_signals += 1
                    
                    print(f"  Total H4 bars analyzed: {len(h4_closes) - 15}")
                    print(f"  LONG signals (RSI < 30): {long_signals}")
                    print(f"  SHORT signals (RSI > 70): {short_signals}")
                    print(f"  Valid entry opportunities: {long_signals + short_signals}")
        
        print("\n" + "=" * 80)
        print("MONITORING COMPLETE")
        print("=" * 80)
        
        fx.logout()


if __name__ == '__main__':
    try:
        main()
    except Exception as e:
        print(f"\nError: {e}")
        import traceback
        traceback.print_exc()