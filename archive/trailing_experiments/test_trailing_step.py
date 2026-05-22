#!/usr/bin/env python3
"""
Phase 1: Validate FXCM TRAIL_STEP on demo account.
Tests:
  A) EDIT existing position to add TRAIL_STEP
  B) Place NEW small order with TRAIL_STEP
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

# ═══════════════════════════════════════════════════════════
# TEST A: Try editing existing position (TID:224831260)
# ═══════════════════════════════════════════════════════════
logger.info("\n" + "="*60)
logger.info("TEST A: EDIT existing position with TRAIL_STEP")
logger.info("="*60)

trades = fx.get_table(ForexConnect.TRADES)
existing_trade = None
for i in range(trades.size):
    t = trades.get_row(i)
    if str(t.trade_id) in ('224831260',):
        existing_trade = t
        break

if existing_trade:
    cols = existing_trade.columns
    col_names = [cols.get(i).id for i in range(cols.size)]
    stop_val = existing_trade.get_cell(col_names.index('stop'))
    trail_step_val = existing_trade.get_cell(col_names.index('trail_step'))
    trail_rate_val = existing_trade.get_cell(col_names.index('trail_rate'))
    logger.info(f"Found existing: TID={existing_trade.trade_id}, {existing_trade.instrument}")
    logger.info(f"  Stop={stop_val}, TrailStep={trail_step_val}, TrailRate={trail_rate_val}")
    offer = get_offer(existing_trade.instrument)
    if offer:
        logger.info(f"  Current market bid={offer.bid:.5f}")
        pip_mult = 0.01
        try:
            edit_req = fx.create_order_request(
                order_type=fxcorepy.Constants.Orders.ENTRY,
                command=fxcorepy.Constants.Commands.EDIT_ORDER,
                OFFER_ID=offer.offer_id,
                ACCOUNT_ID=account.account_id,
                BUY_SELL=str(existing_trade.buy_sell),
                AMOUNT=str(abs(existing_trade.amount)),
                RATE_STOP=str(stop_val),
                TRADE_ID=str(existing_trade.trade_id),
                TRAIL_STEP='5',
            )
            logger.info(f"EDIT request created")
            edit_resp = fx.send_request(edit_req)
            if edit_resp:
                logger.info(f"EDIT SUCCESS: {edit_resp}")
            else:
                logger.warning("EDIT returned empty response (expected if unsupported)")
        except Exception as e:
            logger.warning(f"EDIT failed: {e}")

    # Re-read position to check if trail_step changed
    time.sleep(2)
    trades2 = fx.get_table(ForexConnect.TRADES)
    for i in range(trades2.size):
        t2 = trades2.get_row(i)
        if str(t2.trade_id) == '224831260':
            cols2 = t2.columns
            cn2 = [cols2.get(i).id for i in range(cols2.size)]
            ts2 = t2.get_cell(cn2.index('trail_step'))
            tr2 = t2.get_cell(cn2.index('trail_rate'))
            st2 = t2.get_cell(cn2.index('stop'))
            logger.info(f"After EDIT: Stop={st2}, TrailStep={ts2}, TrailRate={tr2}")
            if float(ts2) > 0:
                logger.info("✓ TRAIL_STEP successfully activated on existing position!")
            else:
                logger.info("✗ TRAIL_STEP unchanged — EDIT_ORDER does not modify filled positions")
            break
else:
    logger.info("No existing position found for editing")

# ═══════════════════════════════════════════════════════════
# TEST B: Test TRAIL_STEP with MARKET_OPEN (our actual use case)
# ═══════════════════════════════════════════════════════════
logger.info("\n" + "="*60)
logger.info("TEST B: MARKET_OPEN with TRAIL_STEP (position trailing)")
logger.info("="*60)

instrument = 'EUR/JPY'
offer = get_offer(instrument)
if not offer:
    logger.error("Cannot find EUR/JPY")
    fx.logout()
    sys.exit(1)

logger.info(f"{instrument}: Bid={offer.bid:.5f}, Ask={offer.ask:.5f}")
pip_mult = 0.01
amount = 1000

# Strategy: If we open a SHORT now, within 60s the price will move and
# we can check if trail_step column changes from 0 to 5

# B.1: Get current AUD/JPY position's trail_step as baseline
aud_offer = get_offer('AUD/JPY')
trades = fx.get_table(ForexConnect.TRADES)
for k in range(trades.size):
    t = trades.get_row(k)
    if str(t.trade_id) == '224831260':
        cols = t.columns
        cn = [cols.get(i).id for i in range(cols.size)]
        pre_trail_step = t.get_cell(cn.index('trail_step'))
        pre_stop = t.get_cell(cn.index('stop'))
        pre_trail_rate = t.get_cell(cn.index('trail_rate'))
        pre_close = t.get_cell(cn.index('close'))
        logger.info(f"AUD/JPY position: TrailStep={pre_trail_step}, Stop={pre_stop}, "
                    f"TrailRate={pre_trail_rate}, Close={pre_close}, Bid={aud_offer.bid:.5f}")
        break

# B.2: Place MARKET_OPEN with TRAIL_STEP on EUR/JPY
entry_price = offer.bid  # SHORT at bid
stop_price = entry_price + 15 * pip_mult
limit_price = entry_price - 10 * pip_mult

# Try WITHOUT TRAIL_STEP first (control), then WITH
for trail_val, label in [('', 'no trailing'), ('5', 'TRAIL_STEP=5')]:
    logger.info(f"\n--- Test: MARKET_OPEN {label} ---")
    offer = get_offer(instrument)
    kwargs = {
        'order_type': fxcorepy.Constants.Orders.MARKET_OPEN,
        'command': fxcorepy.Constants.Commands.CREATE_ORDER,
        'OFFER_ID': offer.offer_id,
        'ACCOUNT_ID': account.account_id,
        'BUY_SELL': fxcorepy.Constants.SELL,
        'AMOUNT': str(amount),
        'RATE': str(offer.bid),
        'RATE_STOP': str(offer.bid + 15 * pip_mult),
        'RATE_LIMIT': str(offer.bid - 10 * pip_mult),
    }
    if trail_val:
        kwargs['TRAIL_STEP'] = trail_val

    req = fx.create_order_request(**kwargs)
    resp = fx.send_request(req)

    if resp and resp.order_id:
        new_oid = str(resp.order_id)
        logger.info(f"✓ ACCEPTED {label}: {new_oid}")

        # Check TRADES for trail_step column
        time.sleep(2)
        trades2 = fx.get_table(ForexConnect.TRADES)
        for kk in range(trades2.size):
            tt = trades2.get_row(kk)
            if str(tt.trade_id) == new_oid:
                cols2 = tt.columns
                cn2 = [cols2.get(j).id for j in range(cols2.size)]
                ts = tt.get_cell(cn2.index('trail_step'))
                tr = tt.get_cell(cn2.index('trail_rate'))
                st = tt.get_cell(cn2.index('stop'))
                cl = tt.get_cell(cn2.index('close'))
                offer2 = get_offer(instrument)
                logger.info(f"  TrailStep={ts}, TrailRate={tr}, Stop={st}, "
                          f"Close={cl}, Bid={offer2.bid:.5f}")
                if trail_val and float(ts) > 0:
                    logger.info(f"  ✓ TRAIL_STEP ACTIVATED on trade!")
                elif trail_val:
                    logger.info(f"  ✗ TRAIL_STEP not seen (value={ts})")
                break

        # Close the position
        time.sleep(3)
        close_req = fx.create_order_request(
            order_type=fxcorepy.Constants.Orders.TRUE_MARKET_CLOSE,
            OFFER_ID=offer.offer_id,
            ACCOUNT_ID=account.account_id,
            BUY_SELL=fxcorepy.Constants.BUY,
            AMOUNT=str(amount),
            TRADE_ID=new_oid,
        )
        try:
            fx.send_request(close_req)
            logger.info(f"  Position {new_oid} closed")
        except Exception as e:
            logger.warning(f"  Close failed: {e}")
    else:
        logger.warning(f"✗ REJECTED {label}: {resp}")

# Check final balance
accounts = fx.get_table(ForexConnect.ACCOUNTS)
final_balance = accounts.get_row(0).balance
logger.info(f"\nFinal balance: ${final_balance:.2f}")
logger.info(f"Change: ${(final_balance - float(account.balance)):+.2f}")

fx.logout()
logger.info("Test complete")
