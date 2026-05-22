#!/usr/bin/env python3
"""
Phase 1 validation: Does PEG_OFFSET_STOP server-side trailing actually work?
Tests MARKET_OPEN and LIMIT_ENTRY, monitors the stop column in TRADES/ORDERS.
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
logger.info("Connected to FXCM Demo")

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

def read_trade_columns(trade, cols):
    """Return dict of key trade columns."""
    cn = [cols.get(j).id for j in range(cols.size)]
    keys = ['trade_id', 'offer_id', 'amount', 'buy_sell', 'open_rate',
            'stop', 'limit', 'close', 'trail_step', 'trail_rate',
            'stop_trail_step', 'stop_trail_rate', 'peg_type', 'peg_offset',
            'type_stop', 'type_limit', 'pl']
    out = {}
    for k in keys:
        try:
            out[k] = trade.get_cell(cn.index(k))
        except:
            out[k] = 'N/A'
    return out, cn

readings_market = []  # For Test 1
readings_limit = []   # For Test 2

# ═══════════════════════════════════════════════════════════
# TEST 1: MARKET_OPEN + PEG_OFFSET_STOP
# ═══════════════════════════════════════════════════════════
logger.info("\n" + "="*60)
logger.info("TEST 1: MARKET_OPEN with PEG_OFFSET_STOP + PEG_TYPE_STOP")
logger.info("="*60)

instrument = 'EUR/JPY'
pip_mult = 0.01
amount = 1000

offer = get_offer(instrument)
logger.info(f"{instrument}: Bid={offer.bid:.5f}, Ask={offer.ask:.5f}")

kwargs = {
    'order_type': fxcorepy.Constants.Orders.MARKET_OPEN,
    'command': fxcorepy.Constants.Commands.CREATE_ORDER,
    'OFFER_ID': offer.offer_id,
    'ACCOUNT_ID': account.account_id,
    'BUY_SELL': fxcorepy.Constants.SELL,
    'AMOUNT': str(amount),
    'RATE_LIMIT': str(offer.bid - 10 * pip_mult),   # 10p TP for safety
    'PEG_OFFSET_STOP': str(15),
    'PEG_TYPE_STOP': fxcorepy.Constants.Peg.FROM_CLOSE,
}

resp = None
for attempt in range(5):
    offer = get_offer(instrument)
    kwargs['RATE'] = str(offer.bid)
    req = fx.create_order_request(**kwargs)
    try:
        resp = fx.send_request(req)
        if resp and resp.order_id:
            logger.info(f"ORDER ACCEPTED on attempt {attempt+1}: {resp.order_id}")
            break
    except Exception as e:
        logger.warning(f"  Attempt {attempt+1} failed: {str(e)[:80]}...")
        time.sleep(1)

oid = str(resp.order_id) if resp and resp.order_id else None
if oid:
    logger.info(f"ORDER ACCEPTED: {oid}")

    logger.info(f"\nMonitoring stop movement for 45 seconds...")
    logger.info(f"{'t':>8s} {'Bid':>10s} {'Stop':>10s} {'Delta(p)':>8s} {'Delta($)':>8s}")

    for tick in range(9):
        time.sleep(5)
        offer = get_offer(instrument)
        trades = fx.get_table(ForexConnect.TRADES)
        found = False
        for k in range(trades.size):
            t = trades.get_row(k)
            if str(t.trade_id) == oid:
                cols = t.columns
                d, cn = read_trade_columns(t, cols)
                stop = float(d['stop'])
                bid = offer.bid
                delta_p = (stop - bid) / pip_mult
                pl = float(d['pl'])
                readings_market.append((stop, bid))
                logger.info(f"{tick*5:>4}s {bid:>10.5f} {stop:>10.5f} {delta_p:>+8.1f} ${pl:>+7.2f}")
                found = True
                break
        if not found:
            logger.info(f"  Trade not found at T+{tick*5}s (may have been closed)")
            break

    # Determine if trailing worked
    if len(readings_market) >= 3:
        first_stop, first_bid = readings_market[0]
        last_stop, last_bid = readings_market[-1]
        market_move = (last_bid - first_bid) / pip_mult
        stop_move = (last_stop - first_stop) / pip_mult
        logger.info(f"\nResults: Market moved {market_move:+.1f}p, Stop moved {stop_move:+.1f}p")
        if abs(stop_move) > 0.5 and abs(market_move) > 0.5:
            logger.info("✓ TRAILING CONFIRMED: Stop moves with market")
        else:
            logger.info("? Inconclusive: market didn't move enough during test window")

    # Close
    logger.info("\nClosing test position...")
    close_req = fx.create_order_request(
        order_type=fxcorepy.Constants.Orders.TRUE_MARKET_CLOSE,
        OFFER_ID=offer.offer_id,
        ACCOUNT_ID=account.account_id,
        BUY_SELL=fxcorepy.Constants.BUY,
        AMOUNT=str(amount),
        TRADE_ID=str(oid),
    )
    try:
        fx.send_request(close_req)
        logger.info("Closed")
    except Exception as e:
        logger.warning(f"Close error: {e}")
else:
    logger.warning(f"MARKET_OPEN failed after 5 retries, continuing to LIMIT test")
    logger.info(f"  Attempted: PEG_OFFSET_STOP=15, PEG_TYPE_STOP=FROM_CLOSE")
    logger.info(f"  Retries triggered by: market moved between rate read and submit")

# ═══════════════════════════════════════════════════════════
# TEST 2: STOP_ENTRY for immediate SHORT fill (PEG trailing)
# ═══════════════════════════════════════════════════════════
logger.info("\n" + "="*60)
logger.info("TEST 2: STOP_ENTRY for immediate fill with PEG trailing")
logger.info("="*60)

offer = get_offer(instrument)
entry_price = offer.bid - 1 * pip_mult  # 1 pip below market = fills immediately for STOP SHORT
logger.info(f"{instrument}: Bid={offer.bid:.5f}, Entry={entry_price:.5f} (-1p STOP)")

kwargs2 = {
    'order_type': fxcorepy.Constants.Orders.STOP_ENTRY,
    'command': fxcorepy.Constants.Commands.CREATE_ORDER,
    'OFFER_ID': offer.offer_id,
    'ACCOUNT_ID': account.account_id,
    'BUY_SELL': fxcorepy.Constants.SELL,
    'AMOUNT': str(amount),
    'RATE': str(entry_price),
    'RATE_LIMIT': str(entry_price - 10 * pip_mult),   # 10p TP safety  
    'PEG_OFFSET_STOP': str(15),
    'PEG_TYPE_STOP': fxcorepy.Constants.Peg.FROM_CLOSE,
}
resp2 = fx.send_request(fx.create_order_request(**kwargs2))

if resp2 and resp2.order_id:
    oid2 = str(resp2.order_id)
    logger.info(f"ORDER ACCEPTED: {oid2}")

    # Wait for fill
    time.sleep(3)
    trades = fx.get_table(ForexConnect.TRADES)
    filled = False
    for k in range(trades.size):
        t = trades.get_row(k)
        if str(t.trade_id) == oid2:
            filled = True
            break
    if not filled:
        # Try to find in TRADES with different ID
        for k in range(trades.size):
            t = trades.get_row(k)
            try:
                offer_match = get_offer(t.instrument)
                logger.info(f"  Found existing trade: TID={t.trade_id}, {t.instrument}")
            except:
                pass

    logger.info(f"\nMonitoring stop movement for 60 seconds...")
    logger.info(f"{'t':>8s} {'Bid':>10s} {'Stop':>10s} {'Delta(p)':>8s} {'Delta($)':>8s}")
    last_delta_p = 0.0

    for tick in range(12):
        time.sleep(5)
        offer = get_offer(instrument)
        trades = fx.get_table(ForexConnect.TRADES)
        found = False
        for k in range(trades.size):
            t = trades.get_row(k)
            if str(t.trade_id) == oid2:
                cols = t.columns
                d, cn = read_trade_columns(t, cols)
                stop = float(d['stop'])
                bid = offer.bid
                delta_p = (stop - bid) / pip_mult
                pl = float(d['pl'])
                readings_limit.append((stop, bid))
                logger.info(f"{tick*5:>4}s {bid:>10.5f} {stop:>10.5f} {delta_p:>+8.1f} ${pl:>+7.2f}")
                found = True
                last_delta_p = delta_p
                break
        if not found:
            logger.info(f"  Trade not found at T+{tick*5}s")
            break

    # Analysis
    if len(readings_limit) >= 3:
        deltas = []
        for i in range(1, len(readings_limit)):
            stop_d = (readings_limit[i][0] - readings_limit[i-1][0])
            bid_d = (readings_limit[i][1] - readings_limit[i-1][1])
            deltas.append((stop_d, bid_d))
        stop_moved = any(abs(s) > 0.0001 for s, _ in deltas)
        bid_moved = any(abs(b) > 0.0001 for _, b in deltas)
        if stop_moved and bid_moved:
            logger.info(f"\n✓ CONFIRMED: Stop moves with market (server-side trailing WORKS)")
            logger.info(f"  Stop-bid delta stayed at ~{last_delta_p:.1f}p (PEG offset)")
        elif bid_moved and not stop_moved:
            logger.info(f"\n✗ FAILED: Market moved {sum(abs(b) for _,b in deltas)/pip_mult:.1f}p but stop stayed static")
        else:
            logger.info(f"\n? Inconclusive: market was flat ({sum(abs(b) for _,b in deltas)/pip_mult:.1f}p movement)")

    if len(readings_limit) < 2:
        logger.warning("LIMIT did not fill — market may not have reached our level")

    # Close
    if readings_limit:
        logger.info("\nClosing LIMIT-filled position...")
        close_req = fx.create_order_request(
            order_type=fxcorepy.Constants.Orders.TRUE_MARKET_CLOSE,
            OFFER_ID=offer.offer_id,
            ACCOUNT_ID=account.account_id,
            BUY_SELL=fxcorepy.Constants.BUY,
            AMOUNT=str(amount),
            TRADE_ID=str(oid2),
        )
        try:
            fx.send_request(close_req)
            logger.info("Closed")
        except Exception as e:
            logger.warning(f"Close error: {e}")

    # Ensure order is cancelled if still pending
    time.sleep(2)
    orders = fx.get_table(ForexConnect.ORDERS)
    for k in range(orders.size):
        o = orders.get_row(k)
        cs = o.columns
        cn = [cs.get(j).id for j in range(cs.size)]
        cn = [cs.get(j).id for j in range(cs.size)]
        oo_id = str(o.get_cell(cn.index('order_id')))
        if oo_id == oid2:
            logger.info("Cancelling unfilled LIMIT...")
            del_req = fx.create_order_request(
                order_type=fxcorepy.Constants.Orders.STOP,
                command=fxcorepy.Constants.Commands.DELETE_ORDER,
                OFFER_ID=offer.offer_id,
                ACCOUNT_ID=account.account_id,
                ORDER_ID=str(oid2),
                BUY_SELL=fxcorepy.Constants.SELL,
                AMOUNT=str(amount),
                RATE=str(entry_price),
            )
            fx.send_request(del_req)
            logger.info("Deleted")
            break
else:
    logger.warning(f"ORDER REJECTED: {resp2}")
    logger.info(f"  Attempted with: LIMIT_ENTRY, PEG_OFFSET_STOP=15, PEG_TYPE_STOP=FROM_CLOSE")

# ═══════════════════════════════════════════════════════════
# Final summary
# ═══════════════════════════════════════════════════════════
accounts2 = fx.get_table(ForexConnect.ACCOUNTS)
logger.info(f"\n{'='*60}")
logger.info(f"Final balance: ${accounts2.get_row(0).balance:.2f}")

logger.info(f"\nTEST 1 (MARKET) trailing assessment:")
if len(readings_market) >= 3:
    moves = [(readings_market[i][0] - readings_market[i-1][0],
              readings_market[i][1] - readings_market[i-1][1])
             for i in range(1, len(readings_market))]
    stop_moved = any(abs(s) > 0.0001 for s, _ in moves)
    market_moved = any(abs(m) > 0.0001 for _, m in moves)
    if stop_moved and market_moved:
        logger.info("  ✓ CONFIRMED: Stop moves with market (server-side trailing WORKS)")
    elif market_moved and not stop_moved:
        logger.info("  ✗ FAILED: Market moved but stop stayed static")
    else:
        logger.info("  ? Market was flat during test")
else:
    logger.info(f"  Readings: {len(readings_market)} (insufficient to verify)")

logger.info(f"TEST 2 (LIMIT) assessment:")
if readings_limit:
    first_s, first_b = readings_limit[0]
    last_s, last_b = readings_limit[-1]
    stop_delta = (last_s - first_s) / pip_mult
    bid_delta = (last_b - first_b) / pip_mult
    logger.info(f"  Stop moved {stop_delta:+.1f}p vs Bid moved {bid_delta:+.1f}p")
    logger.info(f"  LIMIT filled with PEG stop ({stop_delta:+.1f}p)")
else:
    logger.info(f"  LIMIT did not fill during window")

fx.logout()
logger.info("done")
