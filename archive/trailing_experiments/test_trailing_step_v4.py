#!/usr/bin/env python3
"""
Phase 1 v4: Test TRAIL_STEP_STOP (stop loss trailing) vs TRAIL_STEP (entry trailing).
Orders table has:
  [19] trail_step = entry trailing (NOT what we want)
  [44] stop_trail_step = stop loss trailing (WHAT WE WANT)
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

def show_order_details(o, cols):
    """Show relevant order columns."""
    cn = [cols.get(j).id for j in range(cols.size)]
    interesting = ['type', 'stop', 'limit', 'trail_step', 'trail_rate', 'stop_trail_step',
                   'stop_trail_rate', 'peg_type', 'peg_offset', 'type_stop', 'type_limit']
    for ci in range(cols.size):
        cname = cols.get(ci).id
        if cname in interesting:
            try:
                logger.info(f"    [{ci}] {cname} = {o.get_cell(ci)}")
            except:
                pass

def clean_trades():
    pass  # Skip cleanup of trades - let them close naturally over time

def clean_orders():
    try:
        orders = fx.get_table(ForexConnect.ORDERS)
        ids_to_delete = []
        for k in range(orders.size):
            o = orders.get_row(k)
            cols = o.columns
            cn = [cols.get(j).id for j in range(cols.size)]
            oid = str(o.get_cell(cn.index('order_id')))
            otype = str(o.get_cell(cn.index('type')))
            if otype in ('LE', 'SE'):
                ids_to_delete.append(oid)
        for oid in ids_to_delete:
            try:
                del_req = fx.create_order_request(
                    order_type=fxcorepy.Constants.Orders.LIMIT,
                    command=fxcorepy.Constants.Commands.DELETE_ORDER,
                    OFFER_ID='1',
                    ACCOUNT_ID=account.account_id,
                    ORDER_ID=oid,
                    BUY_SELL=fxcorepy.Constants.SELL,
                    AMOUNT='1000',
                    RATE='1.0',
                )
                fx.send_request(del_req)
            except:
                pass
    except:
        pass

# Cleanup
clean_trades()
clean_orders()

instrument = 'EUR/JPY'
pip_mult = 0.01
amount = 1000

# ═══════════════════════════════════════════════════════════
# Test 1: MARKET_OPEN with PEG + TRAIL_STEP_STOP
# ═══════════════════════════════════════════════════════════
logger.info(f"\n{'='*60}")
logger.info("Test 1: MARKET_OPEN + PEG + TRAIL_STEP_STOP=5")
logger.info(f"{'='*60}")

offer = get_offer(instrument)
kwargs = {
    'order_type': fxcorepy.Constants.Orders.MARKET_OPEN,
    'command': fxcorepy.Constants.Commands.CREATE_ORDER,
    'OFFER_ID': offer.offer_id,
    'ACCOUNT_ID': account.account_id,
    'BUY_SELL': fxcorepy.Constants.SELL,
    'AMOUNT': str(amount),
    'RATE': str(offer.bid),
    'RATE_LIMIT': str(offer.bid - 10 * pip_mult),
    'PEG_OFFSET_STOP': str(15),
    'PEG_TYPE_STOP': fxcorepy.Constants.Peg.FROM_CLOSE,
    'TRAIL_STEP_STOP': '5',
}
try:
    req = fx.create_order_request(**kwargs)
    resp = fx.send_request(req)
    if resp and resp.order_id:
        oid = str(resp.order_id)
        logger.info(f"  ✓ ACCEPTED: {oid}")
        time.sleep(2)
        trades2 = fx.get_table(ForexConnect.TRADES)
        for kk in range(trades2.size):
            tt = trades2.get_row(kk)
            if str(tt.trade_id) == oid:
                cs = tt.columns
                cnn = [cs.get(j).id for j in range(cs.size)]
                logger.info(f"  Trade found!")
                for ci in range(cs.size):
                    cname = cs.get(ci).id
                    try:
                        val = tt.get_cell(ci)
                        logger.info(f"    [{ci}] {cname} = {val}")
                    except:
                        pass
                break
        clean_trades()
    else:
        logger.warning(f"  ✗ REJECTED: {resp}")
except Exception as e:
    logger.warning(f"  ✗ ERROR: {e}")

# ═══════════════════════════════════════════════════════════
# Test 2: LIMIT_ENTRY with PEG + TRAIL_STEP_STOP (verify on pending order)
# ═══════════════════════════════════════════════════════════
logger.info(f"\n{'='*60}")
logger.info("Test 2: LIMIT_ENTRY + PEG + TRAIL_STEP_STOP=5")
logger.info(f"{'='*60}")

offer = get_offer(instrument)
entry_price = offer.bid + 20 * pip_mult
kwargs2 = {
    'order_type': fxcorepy.Constants.Orders.LIMIT_ENTRY,
    'command': fxcorepy.Constants.Commands.CREATE_ORDER,
    'OFFER_ID': offer.offer_id,
    'ACCOUNT_ID': account.account_id,
    'BUY_SELL': fxcorepy.Constants.SELL,
    'AMOUNT': str(amount),
    'RATE': str(entry_price),
    'PEG_OFFSET_STOP': str(15),
    'PEG_TYPE_STOP': fxcorepy.Constants.Peg.FROM_CLOSE,
    'TRAIL_STEP_STOP': '5',
}
try:
    req2 = fx.create_order_request(**kwargs2)
    resp2 = fx.send_request(req2)
    if resp2 and resp2.order_id:
        oid2 = str(resp2.order_id)
        logger.info(f"  ✓ ACCEPTED: {oid2}")
        time.sleep(1)
        orders = fx.get_table(ForexConnect.ORDERS)
        for kk in range(orders.size):
            o = orders.get_row(kk)
            cs = o.columns
            cnn = [cs.get(j).id for j in range(cs.size)]
            oo_id = str(o.get_cell(cnn.index('order_id')))
            if oo_id == oid2:
                logger.info(f"  Pending order columns:")
                interesting = ['type', 'stop', 'trail_step', 'trail_rate',
                               'stop_trail_step', 'stop_trail_rate', 'peg_type',
                               'peg_offset', 'type_stop', 'peg_type', 'peg_type_limit']
                for ci in range(cs.size):
                    cname = cs.get(ci).id
                    if any(x == cname for x in interesting):
                        try:
                            logger.info(f"    [{ci}] {cname} = {o.get_cell(ci)}")
                        except:
                            pass
                break
        clean_orders()
    else:
        logger.warning(f"  ✗ REJECTED: {resp2}")
except Exception as e:
    logger.warning(f"  ✗ ERROR: {e}")

# ═══════════════════════════════════════════════════════════
# Test 3: MARKET_OPEN with RATE_STOP + TRAIL_STEP_STOP (instead of PEG)
# ═══════════════════════════════════════════════════════════
logger.info(f"\n{'='*60}")
logger.info("Test 3: MARKET_OPEN + RATE_STOP + TRAIL_STEP_STOP=5")
logger.info(f"{'='*60}")

offer = get_offer(instrument)
kwargs3 = {
    'order_type': fxcorepy.Constants.Orders.MARKET_OPEN,
    'command': fxcorepy.Constants.Commands.CREATE_ORDER,
    'OFFER_ID': offer.offer_id,
    'ACCOUNT_ID': account.account_id,
    'BUY_SELL': fxcorepy.Constants.SELL,
    'AMOUNT': str(amount),
    'RATE': str(offer.bid),
    'RATE_STOP': str(offer.bid + 15 * pip_mult),
    'RATE_LIMIT': str(offer.bid - 10 * pip_mult),
    'TRAIL_STEP_STOP': '5',
}
try:
    req3 = fx.create_order_request(**kwargs3)
    resp3 = fx.send_request(req3)
    if resp3 and resp3.order_id:
        oid3 = str(resp3.order_id)
        logger.info(f"  ✓ ACCEPTED: {oid3}")
        time.sleep(2)
        trades3 = fx.get_table(ForexConnect.TRADES)
        for kk in range(trades3.size):
            tt = trades3.get_row(kk)
            if str(tt.trade_id) == oid3:
                cs = tt.columns
                cnn = [cs.get(j).id for j in range(cs.size)]
                ts = tt.get_cell(cnn.index('trail_step'))
                tr = tt.get_cell(cnn.index('trail_rate'))
                st = tt.get_cell(cnn.index('stop'))
                logger.info(f"  Trade: Stop={st}, TrailStep={ts}, TrailRate={tr}")
                # Also check for stop_trail_step
                if 'stop_trail_step' in cnn:
                    sts = tt.get_cell(cnn.index('stop_trail_step'))
                    logger.info(f"  StopTrailStep={sts}")
                break
        clean_trades()
    else:
        logger.warning(f"  ✗ REJECTED: {resp3}")
except Exception as e:
    logger.warning(f"  ✗ ERROR: {e}")

# Final: AUD/JPY check
trades = fx.get_table(ForexConnect.TRADES)
for k in range(trades.size):
    t = trades.get_row(k)
    if str(t.trade_id) == '224831260':
        cs = t.columns
        cnn = [cs.get(j).id for j in range(cs.size)]
        ts = t.get_cell(cnn.index('trail_step'))
        sts = t.get_cell(cnn.index('stop_trail_step')) if 'stop_trail_step' in cnn else 'N/A'
        pnl = t.get_cell(cnn.index('pl'))
        logger.info(f"\nAUD/JPY: TrailStep={ts}, StopTrailStep={sts}, PnL=${pnl}")

accounts = fx.get_table(ForexConnect.ACCOUNTS)
logger.info(f"Final balance: ${accounts.get_row(0).balance:.2f}")
fx.logout()
