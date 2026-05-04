#!/usr/bin/env python3
"""
LIMIT ORDER TEST SCRIPT
Tests whether LIMIT orders at swing levels actually fill in live trading.

Usage:
    python test_limit_order.py --instrument EUR/JPY --direction LONG --amount 1000
"""

import os
import sys
import argparse
import logging
from datetime import datetime

# Add current directory to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from forexconnect import ForexConnect, fxcorepy, Common
import pandas as pd

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Credentials
USER_ID = os.environ.get('FXCM_USER_ID', 'D103537483')
PASSWORD = os.environ.get('FXCM_PASSWORD', 'gUy7p')
URL = os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp')
CONNECTION = os.environ.get('FXCM_CONNECTION', 'Demo')

PAIRS_CONFIG = {
    'EUR/JPY': {'pip_mult': 0.01},
    'GBP/JPY': {'pip_mult': 0.01},
    'AUD/JPY': {'pip_mult': 0.01},
}

TP_PIPS = 20
SL_PIPS = 25


def get_swing_level(fx, instrument, swing_type='high', lookback=20):
    """Get recent swing level from H4 data"""
    from datetime import timedelta
    
    try:
        end_date = datetime.now()
        start_date = end_date - timedelta(days=10)
        
        history = fx.get_history(instrument, 'H4', start_date, end_date)
        if history is None or len(history) < 20:
            logger.error(f"Not enough H4 data for {instrument}")
            return None
        
        df = pd.DataFrame(history)
        df['datetime'] = pd.to_datetime(df['Date'])
        df.set_index('datetime', inplace=True)
        df = df.rename(columns={
            'BidClose': 'Close', 'BidOpen': 'Open', 
            'BidHigh': 'High', 'BidLow': 'Low'
        })
        
        # Find swing points
        highs = df['High'].values
        lows = df['Low'].values
        
        if swing_type == 'high':
            swing_prices = []
            for i in range(3, len(df) - 3):
                if all(highs[i] >= highs[i-j] for j in range(1, 4)) and \
                   all(highs[i] >= highs[i+j] for j in range(1, 4)):
                    swing_prices.append(highs[i])
            if swing_prices:
                return swing_prices[-1]
        else:
            swing_prices = []
            for i in range(3, len(df) - 3):
                if all(lows[i] <= lows[i-j] for j in range(1, 4)) and \
                   all(lows[i] <= lows[i+j] for j in range(1, 4)):
                    swing_prices.append(lows[i])
            if swing_prices:
                return swing_prices[-1]
        
        return None
    except Exception as e:
        logger.error(f"Error getting swing level: {e}")
        return None


def place_limit_order_test(fx, instrument, direction, amount=1000, custom_entry=None):
    """Place a test LIMIT order and monitor fill"""
    
    try:
        # Get offer
        offers_table = fx.get_table(ForexConnect.OFFERS)
        offer = None
        for i in range(offers_table.size):
            o = offers_table.get_row(i)
            if o.instrument == instrument:
                offer = o
                break
        
        if offer is None:
            logger.error(f"Cannot get offer for {instrument}")
            return None
        
        # Get account
        accounts_table = fx.get_table(ForexConnect.ACCOUNTS)
        if accounts_table.size == 0:
            logger.error("No account found")
            return None
        
        account = accounts_table.get_row(0)
        
        pip_mult = PAIRS_CONFIG.get(instrument, {}).get('pip_mult', 0.01)
        
        # Get current price
        current_bid = float(offer.bid)
        current_ask = float(offer.ask)
        
        logger.info(f"\n{'='*60}")
        logger.info(f"LIMIT ORDER TEST")
        logger.info(f"{'='*60}")
        logger.info(f"Instrument: {instrument}")
        logger.info(f"Direction: {direction}")
        logger.info(f"Current Bid: {current_bid:.5f}")
        logger.info(f"Current Ask: {current_ask:.5f}")
        logger.info(f"Spread: {(current_ask - current_bid) / pip_mult:.1f} pips")
        
        # Determine entry price
        if custom_entry:
            entry_price = custom_entry
            logger.info(f"Using custom entry: {custom_entry:.5f}")
        else:
            # Get swing level
            swing_type = 'high' if direction == 'LONG' else 'low'
            entry_price = get_swing_level(fx, instrument, swing_type)
            if entry_price is None:
                # Use a price slightly better than current for testing
                if direction == 'LONG':
                    entry_price = current_bid - (10 * pip_mult)  # 10 pips below ask
                else:
                    entry_price = current_ask + (10 * pip_mult)  # 10 pips above bid
            logger.info(f"Swing/Entry level: {entry_price:.5f}")
        
        # Calculate entry distance from current price
        if direction == 'LONG':
            distance_pips = (entry_price - current_ask) / pip_mult
            target_side = "BELOW"
        else:
            distance_pips = (current_bid - entry_price) / pip_mult
            target_side = "ABOVE"
        
        logger.info(f"Entry is {distance_pips:.1f} pips {target_side} current price")
        
        # Calculate TP/SL prices
        sl_price = entry_price - (SL_PIPS * pip_mult) if direction == 'LONG' else entry_price + (SL_PIPS * pip_mult)
        tp_price = entry_price + (TP_PIPS * pip_mult) if direction == 'LONG' else entry_price - (TP_PIPS * pip_mult)
        
        logger.info(f"Entry Price: {entry_price:.5f}")
        logger.info(f"TP Price: {tp_price:.5f} ({TP_PIPS} pips)")
        logger.info(f"SL Price: {sl_price:.5f} ({SL_PIPS} pips)")
        logger.info(f"Amount: {amount} units")
        
        # Determine BUY/SELL
        buy_sell = fxcorepy.Constants.BUY if direction == 'LONG' else fxcorepy.Constants.SELL
        
        # Create LIMIT order - use LIMIT_ENTRY for entry orders
        request = fx.create_order_request(
            command=fxcorepy.Constants.Commands.CREATE_ORDER,
            order_type=fxcorepy.Constants.Orders.LIMIT_ENTRY,
            OFFER_ID=offer.offer_id,
            ACCOUNT_ID=account.account_id,
            BUY_SELL=buy_sell,
            AMOUNT=amount,
            RATE=entry_price,
            RATE_STOP=sl_price,
            RATE_LIMIT=tp_price,
            TIME_IN_FORCE=fxcorepy.Constants.TIF.GTC,
        )
        
        if request is None:
            logger.error("Failed to create order request")
            return None
        
        logger.info(f"\nSending LIMIT order request...")
        
        response = fx.send_request(request)
        
        if response and response.order_id:
            logger.info(f"✅ LIMIT ORDER PLACED!")
            logger.info(f"   Order ID: {response.order_id}")
            logger.info(f"   Entry: {entry_price:.5f}")
            logger.info(f"   Type: LIMIT")
            logger.info(f"   TimeInForce: GTC (Good Till Cancelled)")
            
            return {
                'order_id': response.order_id,
                'instrument': instrument,
                'direction': direction,
                'entry_price': entry_price,
                'tp_price': tp_price,
                'sl_price': sl_price,
                'amount': amount,
                'placed_at': datetime.now().isoformat()
            }
        else:
            logger.error("❌ Failed to place order - response was None or no order_id")
            return None
            
    except Exception as e:
        logger.error(f"Error placing order: {e}")
        import traceback
        traceback.print_exc()
        return None


def monitor_order(fx, order_id, timeout_seconds=120, check_interval=10):
    """Monitor if LIMIT order fills within timeout"""
    import time
    
    logger.info(f"\n{'='*60}")
    logger.info(f"MONITORING ORDER: {order_id}")
    logger.info(f"Timeout: {timeout_seconds}s, Check every: {check_interval}s")
    logger.info(f"{'='*60}")
    
    elapsed = 0
    while elapsed < timeout_seconds:
        time.sleep(check_interval)
        elapsed += check_interval
        
        # Check orders table
        try:
            orders_table = fx.get_table(ForexConnect.ORDERS)
            order_found = False
            for i in range(orders_table.size):
                order = orders_table.get_row(i)
                if str(order.order_id) == str(order_id):
                    order_found = True
                    logger.info(f"Order {order_id}: Status={order.status}, Rate={order.rate}")
                    break
            
            # Check if order was filled (disappears from orders, appears in trades)
            trades_table = fx.get_table(ForexConnect.TRADES)
            for i in range(trades_table.size):
                trade = trades_table.get_row(i)
                if str(trade.order_id) == str(order_id):
                    logger.info(f"✅ ORDER FILLED! Trade ID: {trade.trade_id}")
                    logger.info(f"   Instrument: {trade.instrument}")
                    logger.info(f"   Amount: {trade.amount}")
                    logger.info(f"   Open Rate: {trade.open_rate}")
                    return True
            
            if not order_found:
                logger.info(f"❌ ORDER CANCELLED/EXPIRED - No longer in orders table")
                return False
                
            logger.info(f"  Still waiting... ({elapsed}s / {timeout_seconds}s)")
            
        except Exception as e:
            logger.error(f"Error monitoring: {e}")
    
    logger.info(f"⏱️ TIMEOUT - Order did not fill within {timeout_seconds}s")
    return False


def cancel_order(fx, order_id):
    """Cancel an unfilled LIMIT order"""
    try:
        # Get orders
        offers_table = fx.get_table(ForexConnect.OFFERS)
        
        # Find the offer
        offer = None
        for i in range(offers_table.size):
            o = offers_table.get_row(i)
            # We need to find the offer for our order
            # For now, just try to close via orders table
            break
        
        accounts_table = fx.get_table(ForexConnect.ACCOUNTS)
        account = accounts_table.get_row(0)
        
        # Try to delete the order
        request = fx.create_order_request(
            command=fxcorepy.Constants.Commands.DELETE_ORDER,
            ORDER_ID=order_id,
        )
        
        if request:
            response = fx.send_request(request)
            if response and response.order_id:
                logger.info(f"Order {order_id} cancelled")
                return True
        
        logger.warning(f"Could not cancel order {order_id} automatically")
        return False
        
    except Exception as e:
        logger.error(f"Error cancelling order: {e}")
        return False


def main():
    parser = argparse.ArgumentParser(description='Test LIMIT order functionality')
    parser.add_argument('--instrument', default='EUR/JPY', help='Trading instrument')
    parser.add_argument('--direction', default='LONG', choices=['LONG', 'SHORT'], help='Trade direction')
    parser.add_argument('--amount', type=int, default=1000, help='Order amount in units')
    parser.add_argument('--entry', type=float, help='Custom entry price (optional)')
    parser.add_argument('--monitor-timeout', type=int, default=120, help='Seconds to monitor for fill')
    parser.add_argument('--cancel', action='store_true', help='Cancel order after test')
    args = parser.parse_args()
    
    logger.info("Connecting to FXCM...")
    
    with ForexConnect() as fx:
        fx.login(user_id=USER_ID, password=PASSWORD, url=URL, connection=CONNECTION)
        logger.info(f"Connected! Account: {fx.get_table(ForexConnect.ACCOUNTS).get_row(0).account_id}")
        
        # Place test order
        result = place_limit_order_test(fx, args.instrument, args.direction, args.amount, args.entry)
        
        if result:
            order_id = result['order_id']
            
            if args.monitor_timeout > 0:
                # Monitor for fill
                filled = monitor_order(fx, order_id, args.monitor_timeout)
                
                if filled:
                    logger.info(f"🎉 LIMIT ORDER TEST PASSED - Order filled at {result['entry_price']}")
                elif args.cancel:
                    # Try to cancel
                    cancel_order(fx, order_id)
                    logger.info(f"Order cancelled after test")
                else:
                    logger.info(f"⚠️ LIMIT ORDER TEST: Order did NOT fill within timeout")
                    logger.info(f"   This is expected if price didn't reach the limit level")
                    logger.info(f"   The LIMIT order is working (placed correctly), just not filled yet")
            else:
                logger.info(f"Order placed (monitoring disabled)")
        else:
            logger.error("Failed to place test order")
        
        fx.logout()
    
    logger.info("Test complete")


if __name__ == "__main__":
    main()