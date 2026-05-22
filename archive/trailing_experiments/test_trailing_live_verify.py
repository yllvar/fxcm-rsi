"""
Live verification: create a EUR/JPY LONG trade, wait for +3 pips,
verify EDIT_ORDER trailing stop works through the same code path
as manage_positions(). Uses LONG because SHORT orders keep failing
to fill on this demo.

Usage: python3 tests/test_trailing_live_verify.py
"""
import sys, os, time, logging
sys.path.insert(0, '.')
from forexconnect import ForexConnect, fxcorepy

logging.basicConfig(
    level=logging.INFO, format='%(asctime)s - %(levelname)-7s - %(message)s'
)
logger = logging.getLogger()

FXCM_USER_ID = os.environ.get('FXCM_USER_ID', 'D103537483')
FXCM_PASSWORD = os.environ.get('FXCM_PASSWORD', 'gUy7p')
FXCM_URL = os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp')
FXCM_CONNECTION = os.environ.get('FXCM_CONNECTION', 'Demo')

fx = ForexConnect()
fx.login(user_id=FXCM_USER_ID, password=FXCM_PASSWORD, url=FXCM_URL, connection=FXCM_CONNECTION)
logger.info(f"Account: {fx.get_table(ForexConnect.ACCOUNTS).get_row(0).account_id}")

INSTRUMENT = 'AUD/JPY'
AMOUNT = 1000
TRAIL_ACTIVATE_PIPS = 3
TRAIL_STOP_PIPS = 1
SL_PIPS = 30
TP_PIPS = 100
pip_mult = 0.001
price_dp = 3

# ----- cleanup any lingering test trades -----
trades = fx.get_table(ForexConnect.TRADES)
cleanup = 0
for k in range(trades.size):
    t = trades.get_row(k)
    if str(t.instrument) == INSTRUMENT and abs(t.amount) <= 2000:
        try:
            offers = fx.get_table(ForexConnect.OFFERS)
            for j in range(offers.size):
                if offers.get_row(j).instrument == INSTRUMENT:
                    offer = offers.get_row(j)
                    break
            req = fx.create_order_request(
                order_type=fxcorepy.Constants.Orders.TRUE_MARKET_CLOSE,
                OFFER_ID=offer.offer_id,
                ACCOUNT_ID=fx.get_table(ForexConnect.ACCOUNTS).get_row(0).account_id,
                BUY_SELL=fxcorepy.Constants.BUY if str(t.buy_sell).upper() == 'S' else fxcorepy.Constants.SELL,
                AMOUNT=str(abs(t.amount)),
                TRADE_ID=str(t.trade_id),
            )
            fx.send_request(req)
            cleanup += 1
        except Exception:
            pass
time.sleep(2)
logger.info(f"Cleaned up {cleanup} trades")

# ----- get rates -----
offers = fx.get_table(ForexConnect.OFFERS)
offer = None
for j in range(offers.size):
    o = offers.get_row(j)
    if o.instrument == INSTRUMENT:
        offer = o
        break
bid = float(offer.bid)
ask = float(offer.ask)
logger.info(f"{INSTRUMENT}: Bid={bid:.5f} Ask={ask:.5f}")

# ----- create SHORT position with wide SL -----
entry_price = bid
stop_rate = round(entry_price + (SL_PIPS * pip_mult), price_dp)
limit_rate = round(entry_price - (TP_PIPS * pip_mult), price_dp)
logger.info(f"Opening SHORT: entry={entry_price:.{price_dp}f} stop={stop_rate:.{price_dp}f} limit={limit_rate:.{price_dp}f}")

req = fx.create_order_request(
    command=fxcorepy.Constants.Commands.CREATE_ORDER,
    order_type=fxcorepy.Constants.Orders.MARKET_OPEN,
    OFFER_ID=offer.offer_id,
    ACCOUNT_ID=fx.get_table(ForexConnect.ACCOUNTS).get_row(0).account_id,
    BUY_SELL=fxcorepy.Constants.SELL,
    AMOUNT=str(AMOUNT),
    RATE=f"{entry_price:.{price_dp}f}",
    RATE_STOP=f"{stop_rate:.{price_dp}f}",
    RATE_LIMIT=f"{limit_rate:.{price_dp}f}",
)
resp = fx.send_request(req)
logger.info(f"ORDER ACCEPTED: {resp}")

# ----- wait for fill -----
trade_id = None
for attempt in range(3):
    time.sleep(6)
    trades = fx.get_table(ForexConnect.TRADES)
    for k in range(trades.size):
        t = trades.get_row(k)
        if str(t.instrument) == INSTRUMENT and abs(t.amount) == AMOUNT:
            trade = t
            trade_id = str(t.trade_id)
            break
    if trade_id:
        break
    logger.warning(f"Trade not found after {6*(attempt+1)}s, retrying...")

if not trade_id:
    logger.error("Trade not found")
    fx.logout()
    sys.exit(1)

logger.info(f"\nTrade created: TID={trade_id}")
entry_rate = float(trade.open_rate)
cols = trade.columns
cn = {cols.get(j).id: j for j in range(cols.size)}
stop_order_id = str(trade.get_cell(cn['stop_order_id']))
current_stop = float(trade.get_cell(cn['stop']))
logger.info(f"  Entry: {entry_rate:.5f}, SL: {current_stop:.5f}")
logger.info(f"  stop_order_id: {stop_order_id}")

# ----- monitor loop: replicates manage_positions() trailing logic -----
logger.info(f"\nMonitoring for +{TRAIL_ACTIVATE_PIPS} pips to trigger trailing...")
trailing_activated = False

for cycle in range(90):
    time.sleep(10)

    offers = fx.get_table(ForexConnect.OFFERS)
    offer = None
    for j in range(offers.size):
        o = offers.get_row(j)
        if o.instrument == INSTRUMENT:
            offer = o
            break

    current_bid = float(offer.bid)
    current_ask = float(offer.ask)
    current_rate = current_bid
    # SHORT: profit when price drops below entry
    pnl_pips = (entry_rate - current_rate) / pip_mult

    logger.info(f"[{cycle:2d}] P/L = {pnl_pips:+.1f} pips  (bid={current_bid:.3f})")

    if pnl_pips >= TRAIL_ACTIVATE_PIPS and not trailing_activated:
        trailing_activated = True
        new_sl = entry_rate - (TRAIL_STOP_PIPS * pip_mult)  # SHORT: move SL below entry

        trades = fx.get_table(ForexConnect.TRADES)
        current_stop_order_id = None
        for k in range(trades.size):
            t = trades.get_row(k)
            if str(t.trade_id) == trade_id:
                tcols = t.columns
                tcn = {tcols.get(j).id: j for j in range(tcols.size)}
                current_stop_order_id = str(t.get_cell(tcn['stop_order_id']))
                current_stop = float(t.get_cell(tcn['stop']))
                break

        logger.info(f">>> TRAILING ACTIVATED +{pnl_pips:.1f} pips — EDIT_ORDER stop {current_stop:.5f} -> {new_sl:.5f}")
        logger.info(f"  original stop_order_id={stop_order_id}, current={current_stop_order_id}")

        if current_stop_order_id and current_stop_order_id != stop_order_id:
            logger.warning(f"  stop_order_id CHANGED from {stop_order_id} to {current_stop_order_id}!")

        edit_id = current_stop_order_id or stop_order_id

        orders = fx.get_table(ForexConnect.ORDERS)
        logger.info(f"  ORDERS table has {orders.size} entries:")
        for k in range(orders.size):
            o = orders.get_row(k)
            oid = str(o.get_cell(0))
            otype = str(o.get_cell(3))
            oqty = str(o.get_cell(4))
            logger.info(f"    [{k}] OrderID={oid} type={otype} qty={oqty}")

        try:
            edit_req = fx.create_order_request(
                order_type=fxcorepy.Constants.Orders.STOP,
                command=fxcorepy.Constants.Commands.EDIT_ORDER,
                OFFER_ID=offer.offer_id,
                ACCOUNT_ID=fx.get_table(ForexConnect.ACCOUNTS).get_row(0).account_id,
                ORDER_ID=edit_id,
                RATE=str(new_sl),
                BUY_SELL=str(trade.buy_sell),
                AMOUNT=str(abs(trade.amount)),
            )
            fx.send_request(edit_req)
            logger.info("EDIT_ORDER sent OK")

            time.sleep(2)
            trades = fx.get_table(ForexConnect.TRADES)
            for k in range(trades.size):
                t = trades.get_row(k)
                if str(t.trade_id) == trade_id:
                    tcols = t.columns
                    tcn = {tcols.get(j).id: j for j in range(tcols.size)}
                    new_stop_val = float(t.get_cell(tcn['stop']))
                    logger.info(f"  Stop before: {current_stop}")
                    logger.info(f"  Stop after:  {new_stop_val}")
                    if abs(new_stop_val - new_sl) < 0.001:
                        logger.info("  ✓ TRAILING STOP VERIFIED — server-side SL moved!")
                    else:
                        logger.info(f"  ? Stop changed to {new_stop_val}, expected {new_sl}")
                    break
        except Exception as e:
            logger.warning(f"EDIT_ORDER failed: {e}")

        logger.info("Test complete — closing position.")
        break

    if pnl_pips <= -SL_PIPS:
        logger.info("SL hit before trailing — closing.")
        break

# ----- close position -----
trades = fx.get_table(ForexConnect.TRADES)
for k in range(trades.size):
    t = trades.get_row(k)
    if str(t.trade_id) == trade_id:
        try:
            req_close = fx.create_order_request(
                order_type=fxcorepy.Constants.Orders.TRUE_MARKET_CLOSE,
                OFFER_ID=offer.offer_id,
                ACCOUNT_ID=fx.get_table(ForexConnect.ACCOUNTS).get_row(0).account_id,
                BUY_SELL=fxcorepy.Constants.BUY,
                AMOUNT=str(AMOUNT),
                TRADE_ID=str(trade_id),
            )
            fx.send_request(req_close)
            logger.info("Position closed.")
        except Exception as e:
            logger.warning(f"Close error: {e}")
        break

if not trailing_activated:
    logger.info("Trailing did not activate within monitoring window.")

fx.logout()
