#!/usr/bin/env python3
"""
Phase 1 v2: Test TRAIL_STEP on MARKET_OPEN with various parameter combos.
Find the correct approach by testing what FXCM accepts.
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

def close_trade(trade_id, instrument, amount):
    """Helper to close a trade by direct close."""
    offer = get_offer(instrument)
    if not offer:
        return
    close_req = fx.create_order_request(
        order_type=fxcorepy.Constants.Orders.TRUE_MARKET_CLOSE,
        OFFER_ID=offer.offer_id,
        ACCOUNT_ID=account.account_id,
        BUY_SELL=fxcorepy.Constants.BUY,  # Default BUY to close SHORT
        AMOUNT=str(amount),
        TRADE_ID=str(trade_id),
    )
    try:
        fx.send_request(close_req)
        logger.info(f"  Closed TID={trade_id}")
    except Exception as e:
        logger.warning(f"  Close TID={trade_id} failed: {e}")

def get_or_close_trade(trade_id, instrument, amount):
    """If trade still open, close it."""
    trades = fx.get_table(ForexConnect.TRADES)
    for k in range(trades.size):
        t = trades.get_row(k)
        if str(t.trade_id) == str(trade_id):
            close_trade(trade_id, instrument, amount)
            return True
    return False

# Clean up any leftover test positions first
logger.info("Cleaning up any leftover test trades...")
trades = fx.get_table(ForexConnect.TRADES)
leftover_ids = []
for k in range(trades.size):
    t = trades.get_row(k)
    tid = str(t.trade_id)
    if tid not in ('224831260',):  # Don't close existing AUD/JPY
        leftover_ids.append((tid, t.instrument, abs(t.amount)))
for tid, instr, amt in leftover_ids:
    close_trade(tid, instr, amt)

# ═══════════════════════════════════════════════════════════
# Test different parameter combinations
# ═══════════════════════════════════════════════════════════
instrument = 'EUR/JPY'
pip_mult = 0.01
amount = 1000  # small test size

test_cases = [
    {
        'label': 'A: RATE_STOP only (no TRAIL_STEP) — control',
        'trail_step': None,
        'rate_stop_offset': 15,
        'peg_offset': None,
    },
    {
        'label': 'B: RATE_STOP + TRAIL_STEP=5',
        'trail_step': '5',
        'rate_stop_offset': 15,
        'peg_offset': None,
    },
    {
        'label': 'C: No RATE_STOP, just TRAIL_STEP=5',
        'trail_step': '5',
        'rate_stop_offset': None,
        'peg_offset': None,
    },
    {
        'label': 'D: PEG_OFFSET_STOP=15 + TRAIL_STEP=5 (no RATE_STOP)',
        'trail_step': '5',
        'rate_stop_offset': None,
        'peg_offset': 15,
    },
    {
        'label': 'E: PEG_OFFSET_STOP=15 only (no TRAIL_STEP)',
        'trail_step': None,
        'rate_stop_offset': None,
        'peg_offset': 15,
    },
]

for tc in test_cases:
    logger.info(f"\n{'='*60}")
    logger.info(f"Test {tc['label']}")
    logger.info(f"{'='*60}")

    offer = get_offer(instrument)
    if not offer:
        logger.error("Cannot get offer")
        continue

    kwargs = {
        'order_type': fxcorepy.Constants.Orders.MARKET_OPEN,
        'command': fxcorepy.Constants.Commands.CREATE_ORDER,
        'OFFER_ID': offer.offer_id,
        'ACCOUNT_ID': account.account_id,
        'BUY_SELL': fxcorepy.Constants.SELL,
        'AMOUNT': str(amount),
        'RATE': str(offer.bid),
    }

    if tc['rate_stop_offset'] is not None:
        kwargs['RATE_STOP'] = str(offer.bid + tc['rate_stop_offset'] * pip_mult)
    if tc['trail_step'] is not None:
        kwargs['TRAIL_STEP'] = tc['trail_step']
    if tc['peg_offset'] is not None:
        kwargs['PEG_OFFSET_STOP'] = str(tc['peg_offset'] * pip_mult)

    try:
        req = fx.create_order_request(**kwargs)
        resp = fx.send_request(req)

        if resp and resp.order_id:
            order_id = str(resp.order_id)
            logger.info(f"  ✓ ACCEPTED: {order_id}")

            # Check TRADES table for trail_step
            time.sleep(2)
            trades2 = fx.get_table(ForexConnect.TRADES)
            found = False
            for kk in range(trades2.size):
                tt = trades2.get_row(kk)
                if str(tt.trade_id) == order_id:
                    cols2 = tt.columns
                    cn2 = [cols2.get(j).id for j in range(cols2.size)]
                    ts = tt.get_cell(cn2.index('trail_step'))
                    tr = tt.get_cell(cn2.index('trail_rate'))
                    st = tt.get_cell(cn2.index('stop'))
                    lim = tt.get_cell(cn2.index('limit'))
                    logger.info(f"  TrailStep={ts}, TrailRate={tr}, Stop={st}, Limit={lim}")
                    if tc['trail_step'] and float(ts) > 0:
                        logger.info(f"  ★★ TRAIL_STEP WORKS! ★★")
                    found = True
                    break

            if not found:
                logger.warning("  Trade not found in TRADES (may have been rejected/closed)")

            # Close the position
            closed = get_or_close_trade(order_id, instrument, amount)
            if closed:
                time.sleep(1)
        else:
            logger.warning(f"  ✗ REJECTED: {resp}")

    except Exception as e:
        logger.warning(f"  ✗ ERROR: {e}")

# Final: Check AUD/JPY position is still alive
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
