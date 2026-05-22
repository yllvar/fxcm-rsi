"""
Check current account state: open orders, balance, P/L.
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from forexconnect import ForexConnect

FXCM_USER_ID = os.environ.get('FXCM_USER_ID', 'D103537483')
FXCM_PASSWORD = os.environ.get('FXCM_PASSWORD', 'gUy7p')
FXCM_URL = os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp')
FXCM_CONNECTION = os.environ.get('FXCM_CONNECTION', 'Demo')

fx = ForexConnect()
fx.login(user_id=FXCM_USER_ID, password=FXCM_PASSWORD, url=FXCM_URL, connection=FXCM_CONNECTION)

# Account info
accounts = fx.get_table(ForexConnect.ACCOUNTS)
acct = accounts.get_row(0)
print('=== ACCOUNT ===')
acct_id = str(acct.account_id)
print('  Account:  %s' % acct_id)
print('  Balance:  $%.2f' % float(acct.balance))
print('  Equity:   $%.2f' % float(acct.equity))

print()
print('=== PENDING ORDERS (ORDERS table) ===')
orders = fx.get_table(ForexConnect.ORDERS)
print('  Count: %d' % orders.size)
for k in range(orders.size):
    o = orders.get_row(k)
    cols = o.columns
    cn = {cols.get(j).id: j for j in range(cols.size)}
    oid = str(o.get_cell(cn['order_id']))
    otype = str(o.get_cell(cn['type']))
    bs = str(o.get_cell(cn['buy_sell']))
    ooffer = str(o.get_cell(cn['offer_id']))
    oamount = str(o.get_cell(cn['amount']))
    orate = str(o.get_cell(cn['rate']))
    # Map offer ID to instrument
    offers = fx.get_table(ForexConnect.OFFERS)
    inst = '?'
    for j in range(offers.size):
        off = offers.get_row(j)
        if str(off.offer_id) == ooffer:
            inst = str(off.instrument)
            break
    
    dir_str = 'LONG' if bs.upper() == 'B' else 'SHORT'
    amt_val = int(oamount) if oamount and oamount != 'None' else 0
    rate_val = float(orate) if orate and orate != 'None' else 0
    amt_display = abs(amt_val)
    otype_label = {'LE': 'LIMIT_ENTRY', 'S': 'STOP', 'L': 'LIMIT', 'SE': 'STOP_ENTRY'}.get(otype, otype)
    print('  %s: %s %s %s %d @ %.3f (type=%s)' % (oid, inst, dir_str, otype_label, amt_display, rate_val, otype))

print()
print('=== OPEN TRADES ===')
trades = fx.get_table(ForexConnect.TRADES)
print('  Count: %d' % trades.size)
for k in range(trades.size):
    t = trades.get_row(k)
    cols = t.columns
    cn = {cols.get(j).id: j for j in range(cols.size)}
    tid = str(t.get_cell(cn['trade_id']))
    inst = str(t.get_cell(cn['instrument']))
    bs = str(t.get_cell(cn['buy_sell']))
    amt = str(t.get_cell(cn['amount']))
    entry = str(t.get_cell(cn['open_rate']))
    sl = str(t.get_cell(cn['stop']))
    tp = str(t.get_cell(cn['limit']))
    pl = str(t.get_cell(cn['pl']))
    sl_oid = str(t.get_cell(cn['stop_order_id']))
    dir_str = 'LONG' if bs.upper() == 'B' else 'SHORT'
    print('  TID=%s %s %s amt=%s entry=%s SL=%s TP=%s pl=%s stop_order_id=%s' % (
        tid, inst, dir_str, amt, entry, sl, tp, pl, sl_oid))

print()
print('=== RECENT CLOSED TRADES (bot only, 100K units) ===')
closed = fx.get_table(ForexConnect.CLOSED_TRADES)
bot_count = 0
for k in range(closed.size):
    t = closed.get_row(k)
    cols = t.columns
    cn = {cols.get(j).id: j for j in range(cols.size)}
    amt = abs(int(t.get_cell(cn['amount'])))
    if amt < 100000:
        continue
    bot_count += 1
    tid = str(t.get_cell(cn['trade_id']))
    inst = str(t.get_cell(cn['instrument']))
    bs = 'LONG' if str(t.get_cell(cn['buy_sell'])).upper() == 'B' else 'SHORT'
    entry = float(t.get_cell(cn['open_rate']))
    close = float(t.get_cell(cn['close_rate']))
    otime = str(t.get_cell(cn['open_time']))
    ctime = str(t.get_cell(cn['close_time']))
    pl = float(t.get_cell(cn['pl']) or 0)
    pip_mult = 0.01
    direction = 1 if bs == 'LONG' else -1
    pips = (close - entry) / pip_mult * direction
    outcome = 'TP' if pips > 0 else 'SL' if pips < 0 else 'MANUAL'
    print('  TID=%s %s %s entry=%.3f close=%.3f pips=%+.1f %s  opened=%s  closed=%s' % (
        tid, inst, bs, entry, close, pips, outcome, otime[:19], ctime[:19]))

print()
print('Bot trades today: %d' % bot_count)
fx.logout()
