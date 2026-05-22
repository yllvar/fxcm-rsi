#!/usr/bin/env python3
"""
Phase 1 v3: Find the correct combination for trailing stops.
Tests PEG_OFFSET_STOP + PEG_TYPE_STOP + TRAIL_STEP combos.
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

def close_test_trade(trade_id, instrument):
    offer = get_offer(instrument)
    if not offer:
        return
    close_req = fx.create_order_request(
        order_type=fxcorepy.Constants.Orders.TRUE_MARKET_CLOSE,
        OFFER_ID=offer.offer_id,
        ACCOUNT_ID=account.account_id,
        BUY_SELL=fxcorepy.Constants.BUY,
        AMOUNT='1000',
        TRADE_ID=str(trade_id),
    )
    try:
        fx.send_request(close_req)
    except:
        pass

def delete_pending_order(order_id, instrument):
    offer = get_offer(instrument)
    if not offer:
        return
    del_req = fx.create_order_request(
        order_type=fxcorepy.Constants.Orders.LIMIT,
        command=fxcorepy.Constants.Commands.DELETE_ORDER,
        OFFER_ID=offer.offer_id,
        ACCOUNT_ID=account.account_id,
        ORDER_ID=str(order_id),
        BUY_SELL=fxcorepy.Constants.SELL,
        AMOUNT='1000',
        RATE='1.0',
    )
    try:
        fx.send_request(del_req)
    except:
        pass

instrument = 'EUR/JPY'
pip_mult = 0.01
amount = 1000

# Cleanup old test trades
trades = fx.get_table(ForexConnect.TRADES)
for k in range(trades.size):
    t = trades.get_row(k)
    tid = str(t.trade_id)
    if tid not in ('224831260',):
        close_test_trade(tid, t.instrument)

test_cases = [
    # MARKET_OPEN with PEG stop
    {
        'label': 'MARKET + PEG_OFFSET_STOP + PEG_TYPE_STOP',
        'order_type': fxcorepy.Constants.Orders.MARKET_OPEN,
        'extra': lambda o: {
            'PEG_OFFSET_STOP': str(15),
            'PEG_TYPE_STOP': fxcorepy.Constants.Peg.FROM_CLOSE,
        },
    },
    # MARKET_OPEN with PEG + TRAIL_STEP
    {
        'label': 'MARKET + PEG_OFFSET_STOP + PEG_TYPE_STOP + TRAIL_STEP=5',
        'order_type': fxcorepy.Constants.Orders.MARKET_OPEN,
        'extra': lambda o: {
            'PEG_OFFSET_STOP': str(15),
            'PEG_TYPE_STOP': fxcorepy.Constants.Peg.FROM_CLOSE,
            'TRAIL_STEP': '5',
        },
    },
    # LIMIT_TRAILING_ENTRY with PEG stop
    {
        'label': 'LIMIT_TRAILING_ENTRY + PEG_OFFSET_STOP + PEG_TYPE_STOP',
        'order_type': fxcorepy.Constants.Orders.LIMIT_TRAILING_ENTRY,
        'extra': lambda o: {
            'RATE': str(o.bid + 20 * pip_mult),  # entry above market
            'PEG_OFFSET_STOP': str(15),
            'PEG_TYPE_STOP': fxcorepy.Constants.Peg.FROM_CLOSE,
        },
    },
    # LIMIT_TRAILING_ENTRY with PEG + TRAIL_STEP
    {
        'label': 'LIMIT_TRAILING_ENTRY + PEG_OFFSET + PEG_TYPE + TRAIL_STEP=5',
        'order_type': fxcorepy.Constants.Orders.LIMIT_TRAILING_ENTRY,
        'extra': lambda o: {
            'RATE': str(o.bid + 20 * pip_mult),
            'PEG_OFFSET_STOP': str(15),
            'PEG_TYPE_STOP': fxcorepy.Constants.Peg.FROM_CLOSE,
            'TRAIL_STEP': '5',
        },
    },
    # LIMIT_ENTRY + PEG_OFFSET_STOP (test if PEG-only works without trailing entry)
    {
        'label': 'LIMIT_ENTRY + PEG_OFFSET_STOP + PEG_TYPE_STOP',
        'order_type': fxcorepy.Constants.Orders.LIMIT_ENTRY,
        'extra': lambda o: {
            'RATE': str(o.bid + 20 * pip_mult),
            'PEG_OFFSET_STOP': str(15),
            'PEG_TYPE_STOP': fxcorepy.Constants.Peg.FROM_CLOSE,
        },
    },
    # MARKET_OPEN with RATE_STOP + TRAIL_STEP (trying again with different format)
    {
        'label': 'MARKET + RATE_STOP + PEG_TYPE_STOP + PEG_OFFSET_STOP + TRAIL_STEP',
        'order_type': fxcorepy.Constants.Orders.MARKET_OPEN,
        'extra': lambda o: {
            'RATE_STOP': str(o.bid + 15 * pip_mult),
            'PEG_OFFSET_STOP': str(15),
            'PEG_TYPE_STOP': fxcorepy.Constants.Peg.FROM_CLOSE,
            'TRAIL_STEP': '5',
        },
    },
]

for tc in test_cases:
    logger.info(f"\n{'='*60}")
    logger.info(f"Test: {tc['label']}")
    logger.info(f"{'='*60}")

    offer = get_offer(instrument)
    if not offer:
        logger.error("Cannot get offer")
        continue

    kwargs = {
        'order_type': tc['order_type'],
        'command': fxcorepy.Constants.Commands.CREATE_ORDER,
        'OFFER_ID': offer.offer_id,
        'ACCOUNT_ID': account.account_id,
        'BUY_SELL': fxcorepy.Constants.SELL,
        'AMOUNT': str(amount),
    }
    # Add RATE for MARKET_OPEN (entry price)
    if tc['order_type'] == fxcorepy.Constants.Orders.MARKET_OPEN:
        kwargs['RATE'] = str(offer.bid)
        kwargs['RATE_LIMIT'] = str(offer.bid - 10 * pip_mult)  # TP

    extra = tc['extra'](offer)
    kwargs.update(extra)

    try:
        req = fx.create_order_request(**kwargs)
        resp = fx.send_request(req)

        if resp and resp.order_id:
            oid = str(resp.order_id)
            logger.info(f"  ✓ ACCEPTED: {oid}")

            if tc['order_type'] == fxcorepy.Constants.Orders.MARKET_OPEN:
                # Should be a trade now - check TRADES
                time.sleep(2)
                trades2 = fx.get_table(ForexConnect.TRADES)
                for kk in range(trades2.size):
                    tt = trades2.get_row(kk)
                    if str(tt.trade_id) == oid:
                        cols2 = tt.columns
                        cn2 = [cols2.get(j).id for j in range(cols2.size)]
                        ts = tt.get_cell(cn2.index('trail_step'))
                        tr = tt.get_cell(cn2.index('trail_rate'))
                        st = tt.get_cell(cn2.index('stop'))
                        logger.info(f"  Trade: Stop={st}, TrailStep={ts}, TrailRate={tr}")
                        if float(ts) > 0:
                            logger.info(f"  ★★ TRAIL_STEP ACTIVATED ★★")
                        break
                close_test_trade(oid, instrument)
            else:
                # Pending order - check ORDERS table
                time.sleep(1)
                orders = fx.get_table(ForexConnect.ORDERS)
                for kk in range(orders.size):
                    o = orders.get_row(kk)
                    cols_arr = o.columns
                    cn = [cols_arr.get(j).id for j in range(cols_arr.size)]
                    oo_id = str(o.get_cell(cn.index('order_id')))
                    if oo_id == oid:
                        logger.info(f"  Pending order found:")
                        for ci in range(cols_arr.size):
                            cname = cols_arr.get(ci).id
                            if any(x in cname.lower() for x in ['trail', 'peg', 'stop', 'type']):
                                try:
                                    logger.info(f"    [{ci}] {cname} = {o.get_cell(ci)}")
                                except:
                                    pass
                        break
                delete_pending_order(oid, instrument)
        else:
            logger.warning(f"  ✗ REJECTED: {resp}")
    except Exception as e:
        logger.warning(f"  ✗ ERROR: {e}")

# Final: check AUD/JPY still alive
trades = fx.get_table(ForexConnect.TRADES)
for k in range(trades.size):
    t = trades.get_row(k)
    if str(t.trade_id) == '224831260':
        cols = t.columns
        cn = [cols.get(j).id for j in range(cols.size)]
        ts = t.get_cell(cn.index('trail_step'))
        pnl = t.get_cell(cn.index('pl'))
        logger.info(f"\nAUD/JPY position preserved: TrailStep={ts}, PnL=${pnl}")

accounts = fx.get_table(ForexConnect.ACCOUNTS)
logger.info(f"Final balance: ${accounts.get_row(0).balance:.2f}")
fx.logout()
