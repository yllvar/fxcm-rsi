#!/usr/bin/env python3
"""
TEST SCRIPT: Verify Broker-Level TP/SL behavior on FXCM Demo Account

Tests:
1. Place a small trade with TP/SL attached
2. Query the trade to verify TP/SL are set
3. Check if demo accounts support broker-level TP/SL

Usage: python test_broker_tp_sl.py
"""

import os
import sys
import argparse
import logging
from datetime import datetime
from time import sleep

from forexconnect import fxcorepy, ForexConnect, Common

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[logging.StreamHandler(sys.stdout)]
)
logger = logging.getLogger(__name__)

FXCM_USER = os.environ.get('FXCM_USER_ID', 'D103537483')
FXCM_PASS = os.environ.get('FXCM_PASSWORD', 'gUy7p')
FXCM_URL = os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp')
FXCM_CONN = os.environ.get('FXCM_CONNECTION', 'Demo')

PAIRS_CONFIG = {
    'EUR/JPY': {'pip_mult': 0.01},
    'GBP/JPY': {'pip_mult': 0.01},
    'AUD/JPY': {'pip_mult': 0.01},
    'USD/JPY': {'pip_mult': 0.01},
}


def check_order_tp_sl(fx, instrument, amount=1000):
    """Check if an order has TP/SL attached"""
    try:
        offers_table = fx.get_table(ForexConnect.OFFERS)
        trades_table = fx.get_table(ForexConnect.TRADES)
        accounts_table = fx.get_table(ForexConnect.ACCOUNTS)

        if accounts_table.size == 0:
            logger.error("No accounts found")
            return None

        account = accounts_table.get_row(0)
        account_id = account.account_id

        offer = Common.get_offer(fx, instrument)
        if not offer:
            logger.error(f"Offer not found for {instrument}")
            return None

        pip_mult = PAIRS_CONFIG.get(instrument, {}).get('pip_mult', 0.0001)
        current_ask = offer.ask
        current_bid = offer.bid

        entry_price = current_ask
        sl_price = entry_price - (30 * pip_mult)
        tp_price = entry_price + (20 * pip_mult)

        logger.info(f"\n{'='*60}")
        logger.info(f"CHECKING ORDER TP/SL for {instrument}")
        logger.info(f"{'='*60}")
        logger.info(f"  Current Bid: {current_bid:.5f}")
        logger.info(f"  Current Ask: {current_ask:.5f}")
        logger.info(f"  Entry Price (Ask): {entry_price:.5f}")
        logger.info(f"  SL Price: {sl_price:.5f} (30 pips below)")
        logger.info(f"  TP Price: {tp_price:.5f} (20 pips above)")
        logger.info(f"  Amount: {amount}")

        request = fx.create_order_request(
            command=fxcorepy.Constants.Commands.CREATE_ORDER,
            order_type=fxcorepy.Constants.Orders.TRUE_MARKET_OPEN,
            OFFER_ID=offer.offer_id,
            ACCOUNT_ID=account_id,
            BUY_SELL=fxcorepy.Constants.BUY,
            AMOUNT=amount,
            RATE_STOP=sl_price,
            RATE_LIMIT=tp_price,
            TIME_IN_FORCE=fxcorepy.Constants.TIF.GTC,
        )

        response = fx.send_request(request)

        if response and response.order_id:
            logger.info(f"Order placed successfully!")
            logger.info(f"  Order ID: {response.order_id}")

            sleep(2)

            trades_table = fx.get_table(ForexConnect.TRADES)
            for i in range(trades_table.size):
                trade = trades_table.get_row(i)
                if trade.instrument == instrument:
                    logger.info(f"\n  Trade Details:")
                    logger.info(f"    Trade ID: {trade.get_cell(0)}")
                    logger.info(f"    Instrument: {trade.instrument}")
                    logger.info(f"    Amount: {trade.amount}")
                    logger.info(f"    Open Rate: {trade.open_rate}")
                    logger.info(f"    Buy/Sell: {trade.buy_sell}")

                    if hasattr(trade, 'stop_rate') and trade.stop_rate:
                        logger.info(f"    Stop Rate: {trade.stop_rate}")
                    else:
                        logger.info(f"    Stop Rate: NOT SET")

                    if hasattr(trade, 'limit_rate') and trade.limit_rate:
                        logger.info(f"    Limit Rate: {trade.limit_rate}")
                    else:
                        logger.info(f"    Limit Rate: NOT SET")

                    return trade

            return response
        else:
            logger.error("Failed to place order")
            return None

    except Exception as e:
        logger.error(f"Error checking order: {e}")
        import traceback
        traceback.print_exc()
        return None


def check_all_trades_tp_sl(fx):
    """Check TP/SL status for all open trades"""
    try:
        trades_table = fx.get_table(ForexConnect.TRADES)

        if trades_table.size == 0:
            logger.info("No open trades")
            return []

        logger.info(f"\n{'='*60}")
        logger.info(f"CHECKING ALL OPEN TRADES TP/SL STATUS")
        logger.info(f"{'='*60}")

        trades_info = []

        for i in range(trades_table.size):
            trade = trades_table.get_row(i)
            instrument = trade.instrument

            if instrument not in PAIRS_CONFIG:
                continue

            trade_id = trade.get_cell(0)
            amount = trade.amount
            open_rate = trade.open_rate
            buy_sell = trade.buy_sell

            stop_rate = getattr(trade, 'stop_rate', None)
            limit_rate = getattr(trade, 'limit_rate', None)

            logger.info(f"\n  Trade {i+1}: {instrument}")
            logger.info(f"    Trade ID: {trade_id}")
            logger.info(f"    Direction: {buy_sell}")
            logger.info(f"    Amount: {amount}")
            logger.info(f"    Open Rate: {open_rate}")

            if stop_rate:
                logger.info(f"    Stop Rate: {stop_rate}")
            else:
                logger.info(f"    Stop Rate: NOT SET ❌")

            if limit_rate:
                logger.info(f"    Limit Rate: {limit_rate}")
            else:
                logger.info(f"    Limit Rate: NOT SET ❌")

            offers_table = fx.get_table(ForexConnect.OFFERS)
            offer = Common.get_offer(fx, instrument)
            if offer:
                current_bid = offer.bid
                pip_mult = PAIRS_CONFIG.get(instrument, {}).get('pip_mult', 0.01)

                if buy_sell and 'B' in str(buy_sell).upper():
                    pnl_pips = (current_bid - open_rate) / pip_mult
                else:
                    pnl_pips = (open_rate - current_bid) / pip_mult

                logger.info(f"    Current Bid: {current_bid}")
                logger.info(f"    P/L: {pnl_pips:+.1f} pips")

            trades_info.append({
                'trade_id': trade_id,
                'instrument': instrument,
                'amount': amount,
                'open_rate': open_rate,
                'stop_rate': stop_rate,
                'limit_rate': limit_rate,
            })

        return trades_info

    except Exception as e:
        logger.error(f"Error checking trades: {e}")
        import traceback
        traceback.print_exc()
        return []


def test_broker_tp_sl():
    """Main test function"""
    logger.info("TESTING BROKER-LEVEL TP/SL")
    logger.info(f"  User: {FXCM_USER}")
    logger.info(f"  Connection: {FXCM_CONN}")

    fx = ForexConnect()

    try:
        logger.info("Connecting to FXCM...")
        fx.login(
            user_id=FXCM_USER,
            password=FXCM_PASS,
            url=FXCM_URL,
            connection=FXCM_CONN
        )
        logger.info("Connected successfully!")

        sleep(2)

        logger.info("\n" + "="*60)
        logger.info("STEP 1: Check current open trades for TP/SL")
        logger.info("="*60)
        trades = check_all_trades_tp_sl(fx)

        if trades:
            logger.info(f"\nFound {len(trades)} open trade(s)")
            for t in trades:
                if t['stop_rate'] is None or t['limit_rate'] is None:
                    logger.warning(f"  ⚠️ Trade {t['instrument']} is MISSING TP/SL!")
                else:
                    logger.info(f"  ✓ Trade {t['instrument']} has TP/SL set")
        else:
            logger.info("No open trades to check")

        logger.info("\n" + "="*60)
        logger.info("STEP 2: Place test trade with TP/SL")
        logger.info("="*60)

        test_instrument = 'EUR/JPY'
        result = check_order_tp_sl(fx, test_instrument, amount=1000)

        if result:
            logger.info(f"\n✓ Test trade placed with TP/SL for {test_instrument}")

            sleep(2)

            logger.info("\n" + "="*60)
            logger.info("STEP 3: Verify TP/SL on new trade")
            logger.info("="*60)
            trades = check_all_trades_tp_sl(fx)
        else:
            logger.error(f"\n✗ Failed to place test trade")

        logger.info("\n" + "="*60)
        logger.info("SUMMARY")
        logger.info("="*60)
        logger.info("If Stop Rate and Limit Rate show NOT SET:")
        logger.info("  → Demo account does NOT support broker-level TP/SL")
        logger.info("  → We need Python-level monitoring (every 60s)")
        logger.info("If Stop Rate and Limit Rate show values:")
        logger.info("  → Broker-level TP/SL IS working")
        logger.info("  → No monitoring needed, FXCM handles it")

    except Exception as e:
        logger.error(f"Error: {e}")
        import traceback
        traceback.print_exc()
    finally:
        try:
            fx.logout()
            logger.info("Disconnected")
        except:
            pass


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Test Broker-Level TP/SL')
    parser.add_argument('--user', default=FXCM_USER, help='FXCM User ID')
    parser.add_argument('--password', default=FXCM_PASS, help='FXCM Password')
    parser.add_argument('--url', default=FXCM_URL, help='FXCM URL')
    parser.add_argument('--connection', default=FXCM_CONN, help='Connection type')
    args = parser.parse_args()

    FXCM_USER = args.user
    FXCM_PASS = args.password
    FXCM_URL = args.url
    FXCM_CONN = args.connection

    test_broker_tp_sl()