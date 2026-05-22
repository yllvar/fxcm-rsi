#!/usr/bin/env python3
"""
Validate: EDIT_ORDER on stop_order_id to modify SL server-side.
If this works, we can replace the fake manual trailing with real server-side SL editing.
"""
import sys, os, time, logging

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from forexconnect import ForexConnect, fxcorepy
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

FXCM_USER_ID = os.environ.get('FXCM_USER_ID', 'D103537483')
FXCM_PASSWORD = os.environ.get('FXCM_PASSWORD', 'gUy7p')
FXCM_URL = os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp')
FXCM_CONNECTION = os.environ.get('FXCM_CONNECTION', 'Demo')

fx = ForexConnect()
fx.login(user_id=FXCM_USER_ID, password=FXCM_PASSWORD, url=FXCM_URL, connection=FXCM_CONNECTION)

accounts = fx.get_table(ForexConnect.ACCOUNTS)
account = accounts.get_row(0)
logger.info(f"Account: {account.account_id}, Balance=${account.balance:.2f}")

def get_offer(instrument):
    offers = fx.get_table(ForexConnect.OFFERS)
    for i in range(offers.size):
        o = offers.get_row(i)
        if o.instrument == instrument:
            return o
    return None

# ═══════════════════════════════════════════════════════════
# STEP 1: Clean up leftover test trades
# ═══════════════════════════════════════════════════════════
logger.info("\n=== Cleanup ===")
trades = fx.get_table(ForexConnect.TRADES)
to_close = []
for k in range(trades.size):
    t = trades.get_row(k)
    if t and t.instrument != 'AUD/JPY':
        to_close.append((str(t.trade_id), t.instrument, abs(t.amount)))
for tid, instr, amt in to_close:
    offer = get_offer(instr)
    if not offer:
        continue
    try:
        close_req = fx.create_order_request(
            order_type=fxcorepy.Constants.Orders.TRUE_MARKET_CLOSE,
            OFFER_ID=offer.offer_id,
            ACCOUNT_ID=account.account_id,
            BUY_SELL=fxcorepy.Constants.BUY,
            AMOUNT=str(amt),
            TRADE_ID=tid,
        )
        fx.send_request(close_req)
        logger.info(f"  Closed TID={tid}")
    except Exception as e:
        logger.warning(f"  Close TID={tid} failed: {e}")
    time.sleep(1)

trades = fx.get_table(ForexConnect.TRADES)
remaining = []
for k in range(trades.size):
    t = trades.get_row(k)
    if t:
        remaining.append(f"{t.trade_id} {t.instrument}")
logger.info(f"Remaining: {remaining}")

# ═══════════════════════════════════════════════════════════
# STEP 2: Place a trade and verify EDIT_ORDER on stop_order_id
# ═══════════════════════════════════════════════════════════
logger.info("\n" + "="*60)
logger.info("TEST: EDIT_ORDER on stop_order_id")
logger.info("="*60)

instrument = 'EUR/JPY'
pip_mult = 0.01
amount = 1000

offer = get_offer(instrument)
logger.info(f"{instrument}: Bid={offer.bid:.5f}")

# Place MARKET_OPEN with RATE_STOP at 20 pips
for attempt in range(5):
    offer = get_offer(instrument)
    try:
        req = fx.create_order_request(
            order_type=fxcorepy.Constants.Orders.MARKET_OPEN,
            command=fxcorepy.Constants.Commands.CREATE_ORDER,
            OFFER_ID=offer.offer_id,
            ACCOUNT_ID=account.account_id,
            BUY_SELL=fxcorepy.Constants.SELL,
            AMOUNT=str(amount),
            RATE=str(offer.bid),
            RATE_LIMIT=str(offer.bid - 10 * pip_mult),
            RATE_STOP=str(offer.bid + 20 * pip_mult),
        )
        resp = fx.send_request(req)
        if resp and resp.order_id:
            logger.info(f"ORDER ACCEPTED: {resp.order_id}")
            break
    except Exception as e:
        logger.warning(f"  Attempt {attempt+1}: {str(e)[:60]}...")
        time.sleep(1)

if not (resp and resp.order_id):
    logger.error("All attempts failed")
    fx.logout()
    sys.exit(1)

# Find the trade in TRADES
time.sleep(3)
trades = fx.get_table(ForexConnect.TRADES)
trade = None
for k in range(trades.size):
    t = trades.get_row(k)
    if t and t.instrument == 'EUR/JPY' and str(t.trade_id) not in [x[0] for x in to_close]:
        # Find the newest EUR/JPY trade
        cols = t.columns
        cn = [cols.get(j).id for j in range(cols.size)]
        open_time = t.get_cell(cn.index('open_time'))
        logger.info(f"  Potential trade: TID={t.trade_id}, open_time={open_time}")
        if trade is None:
            trade = t
            cn_trade = cn
            trade_cols = cols
        else:
            # Keep the newest
            trade = t
            cn_trade = cn
            trade_cols = cols

if not trade:
    logger.error("Trade not found in TRADES")
    fx.logout()
    sys.exit(1)

trade_id = str(trade.trade_id)
logger.info(f"\nFound trade: TID={trade_id}")

# Read all columns
logger.info(f"\nTRADES table columns:")
for ci in range(trade_cols.size):
    try:
        val = trade.get_cell(ci)
        logger.info(f"  [{ci}] {trade_cols.get(ci).id} = {val}")
    except:
        pass

# Get the stop_order_id
stop_order_id = str(trade.get_cell(cn_trade.index('stop_order_id')))
current_stop = float(trade.get_cell(cn_trade.index('stop')))
current_rate = trade.open_rate

logger.info(f"\nStop Order ID: {stop_order_id}")
logger.info(f"Current Stop: {current_stop}")
logger.info(f"Entry Rate: {current_rate}")
logger.info(f"Current SL distance: {(current_stop - current_rate)/pip_mult:.1f} pips")

# ═══════════════════════════════════════════════════════════
# STEP 3a: EDIT stop order - move 10 pips closer (above entry)
# ═══════════════════════════════════════════════════════════
logger.info(f"\n=== TEST 1: Move SL from 20p to 10p (still above entry) ===")
new_stop_1 = current_rate + (10 * pip_mult)
logger.info(f"New stop: {new_stop_1:.5f} (10 pips above entry)")

offer = get_offer(instrument)
edit_req = fx.create_order_request(
    order_type=fxcorepy.Constants.Orders.STOP,
    command=fxcorepy.Constants.Commands.EDIT_ORDER,
    OFFER_ID=offer.offer_id,
    ACCOUNT_ID=account.account_id,
    ORDER_ID=stop_order_id,
    RATE=str(new_stop_1),
    BUY_SELL=str(trade.buy_sell),
    AMOUNT=str(abs(trade.amount)),
)
try:
    fx.send_request(edit_req)
    logger.info("EDIT_ORDER sent successfully (no response = success)")
except Exception as e:
    logger.warning(f"EDIT with RATE failed: {e}")

time.sleep(2)
trades = fx.get_table(ForexConnect.TRADES)
for k in range(trades.size):
    t = trades.get_row(k)
    if str(t.trade_id) == trade_id:
        cols = t.columns
        cn = [cols.get(j).id for j in range(cols.size)]
        new_stop_val = float(t.get_cell(cn.index('stop')))
        logger.info(f"\nVerification (Test 1):")
        logger.info(f"  Previous stop: {current_stop}")
        logger.info(f"  New stop: {new_stop_val}")
        if abs(new_stop_val - new_stop_1) < 0.001:
            logger.info("  ✓ STOP CHANGED SUCCESSFULLY - server-side SL modification WORKS!")
        elif abs(new_stop_val - current_stop) < 0.001:
            logger.info("  ✗ STOP UNCHANGED - EDIT_ORDER did not modify SL")
        else:
            logger.info(f"  ? Stop changed to unexpected value: {new_stop_val} (expected {new_stop_1})")
        break

# ═══════════════════════════════════════════════════════════
# STEP 3b: EDIT stop order - move BELOW entry (lock in profit for SHORT)
# ═══════════════════════════════════════════════════════════
logger.info(f"\n=== TEST 2: Move SL below entry (lock in +5 pips profit for SHORT) ===")
new_stop_2 = current_rate - (5 * pip_mult)  # Below entry -> lock in +5p for SHORT
logger.info(f"New stop: {new_stop_2:.5f} (5 pips below entry)")

edit_req2 = fx.create_order_request(
    order_type=fxcorepy.Constants.Orders.STOP,
    command=fxcorepy.Constants.Commands.EDIT_ORDER,
    OFFER_ID=offer.offer_id,
    ACCOUNT_ID=account.account_id,
    ORDER_ID=stop_order_id,
    RATE=str(new_stop_2),
    BUY_SELL=str(trade.buy_sell),
    AMOUNT=str(abs(trade.amount)),
)
try:
    fx.send_request(edit_req2)
    logger.info("EDIT_ORDER sent successfully (no response = success)")
except Exception as e:
    logger.warning(f"EDIT with RATE failed (below entry): {e}")

time.sleep(2)
trades = fx.get_table(ForexConnect.TRADES)
for k in range(trades.size):
    t = trades.get_row(k)
    if str(t.trade_id) == trade_id:
        new_stop_val2 = float(t.get_cell(cn.index('stop')))
        logger.info(f"\nVerification (Test 2):")
        logger.info(f"  Stop before: {new_stop_val}")
        logger.info(f"  Stop after:  {new_stop_val2}")
        if abs(new_stop_val2 - new_stop_2) < 0.001:
            logger.info("  ✓ SL MOVED BELOW ENTRY - trailing stop for SHORT WORKS!")
        elif abs(new_stop_val2 - new_stop_val) < 0.001:
            logger.info("  ✗ STOP UNCHANGED - FXCM rejected below-entry stop for SHORT")
        else:
            logger.info(f"  ? Stop changed to: {new_stop_val2} (expected {new_stop_2})")
        break

# ═══════════════════════════════════════════════════════════
# STEP 4: Clean up - close the position
# ═══════════════════════════════════════════════════════════
logger.info(f"\n=== Closing test position ===")
close_req = fx.create_order_request(
    order_type=fxcorepy.Constants.Orders.TRUE_MARKET_CLOSE,
    OFFER_ID=offer.offer_id,
    ACCOUNT_ID=account.account_id,
    BUY_SELL=fxcorepy.Constants.BUY,
    AMOUNT=str(amount),
    TRADE_ID=str(trade_id),
)
try:
    fx.send_request(close_req)
    logger.info("Closed")
except Exception as e:
    logger.warning(f"Close error: {e}")

accounts = fx.get_table(ForexConnect.ACCOUNTS)
logger.info(f"\nFinal balance: ${accounts.get_row(0).balance:.2f}")
fx.logout()
