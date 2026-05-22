#!/usr/bin/env python3
"""Clean up all leftover test trades, then validate PEG trailing stop."""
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

# STEP 1: Close ALL EUR/JPY trades (leave AUD/JPY untouched)
logger.info("\n=== Cleaning up leftover EUR/JPY trades ===")
trades = fx.get_table(ForexConnect.TRADES)
to_close = []
for k in range(trades.size):
    t = trades.get_row(k)
    if t and t.instrument == 'EUR/JPY':
        to_close.append((str(t.trade_id), t.instrument, abs(t.amount), str(t.buy_sell)))
for tid, instr, amt, bs in to_close:
    offer = get_offer(instr)
    if not offer:
        continue
    direction = fxcorepy.Constants.BUY if 'S' in bs else fxcorepy.Constants.SELL
    close_req = fx.create_order_request(
        order_type=fxcorepy.Constants.Orders.TRUE_MARKET_CLOSE,
        OFFER_ID=offer.offer_id,
        ACCOUNT_ID=account.account_id,
        BUY_SELL=direction,
        AMOUNT=str(amt),
        TRADE_ID=tid,
    )
    try:
        fx.send_request(close_req)
        logger.info(f"  Closed TID={tid} ({instr})")
    except Exception as e:
        logger.warning(f"  Close TID={tid} failed: {e}")
    time.sleep(1)

# Also cancel all pending orders
logger.info("\n=== Cancelling pending orders ===")
orders = fx.get_table(ForexConnect.ORDERS)
to_cancel = []
for k in range(orders.size):
    o = orders.get_row(k)
    cols = o.columns
    cn = [cols.get(j).id for j in range(cols.size)]
    oid = str(o.get_cell(cn.index('order_id')))
    otype = str(o.get_cell(cn.index('type')))
    if otype in ('LE', 'SE', 'EL'):
        to_cancel.append((oid, otype))
for oid, otype in to_cancel:
    try:
        order_type_val = fxcorepy.Constants.Orders.STOP if 'S' in otype else fxcorepy.Constants.Orders.LIMIT
        del_req = fx.create_order_request(
            order_type=order_type_val,
            command=fxcorepy.Constants.Commands.DELETE_ORDER,
            OFFER_ID='1',
            ACCOUNT_ID=account.account_id,
            ORDER_ID=oid,
            BUY_SELL=fxcorepy.Constants.SELL,
            AMOUNT='1000',
            RATE='1.0',
        )
        fx.send_request(del_req)
        logger.info(f"  Cancelled OID={oid} ({otype})")
    except Exception as e:
        logger.warning(f"  Cancel OID={oid} failed: {e}")

# Verify clean state
trades = fx.get_table(ForexConnect.TRADES)
remaining = [(str(t.trade_id), t.instrument) for k in range(trades.size) for t in [trades.get_row(k)]]
logger.info(f"\nRemaining trades: {remaining}")

# ═══════════════════════════════════════════════════════════
# PHASE 2: Verify PEG trailing via MARKET_OPEN
# Find the trade by checking TRADES before and after
# ═══════════════════════════════════════════════════════════
logger.info("\n" + "="*60)
logger.info("PHASE 2: MARKET_OPEN + PEG, cross-check TRADE ID")
logger.info("="*60)

instrument = 'EUR/JPY'
pip_mult = 0.01
amount = 1000

# Count trades BEFORE placing order
pre_trades = {}
trades = fx.get_table(ForexConnect.TRADES)
for k in range(trades.size):
    t = trades.get_row(k)
    pre_trades[str(t.trade_id)] = t

# Place MARKET_OPEN with PEG
offer = get_offer(instrument)
logger.info(f"{instrument}: Bid={offer.bid:.5f}")

resp = None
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
            PEG_OFFSET_STOP=str(15),
            PEG_TYPE_STOP=fxcorepy.Constants.Peg.FROM_CLOSE,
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

# Wait for fill, then look for new trade
time.sleep(3)
post_trades = {}
trades = fx.get_table(ForexConnect.TRADES)
for k in range(trades.size):
    t = trades.get_row(k)
    post_trades[str(t.trade_id)] = t

new_trades = []
for tid, t in post_trades.items():
    if tid not in pre_trades:
        new_trades.append((tid, t))

if new_trades:
    logger.info(f"\nNew trade detected: TID={new_trades[0][0]}")
    trade_id, trade = new_trades[0]

    # Monitor for 60 seconds
    logger.info(f"{'t':>8s} {'Bid':>10s} {'Stop':>10s} {'Delta(p)':>8s}")
    readings = []
    for tick in range(12):
        time.sleep(5)
        offer = get_offer(instrument)
        trades = fx.get_table(ForexConnect.TRADES)
        for k in range(trades.size):
            t = trades.get_row(k)
            if str(t.trade_id) == trade_id:
                cols = t.columns
                cn = [cols.get(j).id for j in range(cols.size)]
                stop = float(t.get_cell(cn.index('stop')))
                bid = offer.bid
                delta = (stop - bid) / pip_mult
                readings.append((stop, bid))
                logger.info(f"{tick*5:>4}s {bid:>10.5f} {stop:>10.5f} {delta:>+8.1f}")
                break
        else:
            logger.info(f"  T+{tick*5}s: Trade not found (closed)")
            break

    # Analyze
    if len(readings) >= 3:
        deltas = []
        for i in range(1, len(readings)):
            deltas.append((readings[i][0] - readings[i-1][0], readings[i][1] - readings[i-1][1]))
        stop_moved = any(abs(s) > 0.0001 for s, _ in deltas)
        bid_moved = any(abs(b) > 0.0001 for _, b in deltas)
        if stop_moved and bid_moved:
            logger.info(f"\n✓ CONFIRMED: Server-side trailing WORKS on MARKET_OPEN")
        elif bid_moved and not stop_moved:
            logger.info(f"\n✗ FAILED: Market moved but stop was static")
        else:
            logger.info(f"\n? Market was flat ({sum(abs(b) for _,b in deltas)/pip_mult:.1f}p)")

    # Close
    logger.info("Closing...")
    try:
        close_req = fx.create_order_request(
            order_type=fxcorepy.Constants.Orders.TRUE_MARKET_CLOSE,
            OFFER_ID=offer.offer_id,
            ACCOUNT_ID=account.account_id,
            BUY_SELL=fxcorepy.Constants.BUY,
            AMOUNT=str(amount),
            TRADE_ID=str(trade_id),
        )
        fx.send_request(close_req)
        logger.info("Closed")
    except Exception as e:
        logger.warning(f"Close error: {e}")
else:
    logger.warning("No new trade appeared in TRADES (order didn't fill on demo)")
    logger.info("This is a demo limitation — orders are accepted but not always executed")

# Final
accounts = fx.get_table(ForexConnect.ACCOUNTS)
logger.info(f"\nFinal balance: ${accounts.get_row(0).balance:.2f}")
fx.logout()
