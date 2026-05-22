"""
Analyze closed trades from FXCM demo account.
Separates real bot trades (100K units) from manual test trades.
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
closed = fx.get_table(ForexConnect.CLOSED_TRADES)

all_trades = []
for k in range(closed.size):
    t = closed.get_row(k)
    cols = t.columns
    cn = {cols.get(j).id: j for j in range(cols.size)}
    tid = str(t.get_cell(cn['trade_id']))
    inst = str(t.get_cell(cn['instrument']))
    bs = 'LONG' if str(t.get_cell(cn['buy_sell'])).upper() == 'B' else 'SHORT'
    amt = abs(int(t.get_cell(cn['amount'])))
    entry = float(t.get_cell(cn['open_rate']))
    close_rate = float(t.get_cell(cn['close_rate']))
    otime = str(t.get_cell(cn['open_time']))
    ctime = str(t.get_cell(cn['close_time']))
    pl = float(t.get_cell(cn['pl']) or 0)
    net_pl = float(t.get_cell(cn['net_pl']) or 0)

    pip_mult = 0.01
    direction = 1 if bs == 'LONG' else -1
    pips = (close_rate - entry) / pip_mult * direction

    all_trades.append({
        'tid': tid, 'inst': inst, 'bs': bs, 'amt': amt,
        'entry': entry, 'close': close_rate, 'pips': pips,
        'pl': pl, 'net_pl': net_pl,
        'otime': otime, 'ctime': ctime,
        'is_bot': amt >= 100000
    })

bot_trades = [t for t in all_trades if t['is_bot']]
test_trades = [t for t in all_trades if not t['is_bot']]

print(f'CLOSED TRADES: {closed.size} total')
print()

print('=== BOT TRADES (100K units) ===')
print('  Count: %d' % len(bot_trades))
print()
for t in bot_trades:
    print('  TID=%-9s %-8s %-5s entry=%-8.3f close=%-8.3f pips=%+6.1f  pl=$%+8.2f  net=$%+8.2f' % (
        t['tid'], t['inst'], t['bs'], t['entry'], t['close'], t['pips'], t['pl'], t['net_pl']))

if bot_trades:
    tot_pips = sum(t['pips'] for t in bot_trades)
    tot_pl = sum(t['pl'] for t in bot_trades)
    wins = [t for t in bot_trades if t['pips'] > 0]
    losses = [t for t in bot_trades if t['pips'] <= 0]
    wr = len(wins) / len(bot_trades) * 100
    print()
    print('  Summary: %dW/%dL (%.0f%% WR)  %+.0f pips  $%+.2f total PL' % (
        len(wins), len(losses), wr, tot_pips, tot_pl))

    for pair in ['EUR/JPY', 'GBP/JPY', 'AUD/JPY']:
        pt = [t for t in bot_trades if t['inst'] == pair]
        if pt:
            pw = [t for t in pt if t['pips'] > 0]
            pp = sum(t['pips'] for t in pt)
            print('  %s: %d trades, %dW/%dL, %+.0f pips' % (
                pair, len(pt), len(pw), len(pt) - len(pw), pp))

print()
print('=== TEST TRADES (small size) ===')
print('  Count: %d' % len(test_trades))
for t in test_trades:
    print('  TID=%-9s %-8s %-5s amt=%-6d %+5.1fp pl=$%+7.2f  %s' % (
        t['tid'], t['inst'], t['bs'], t['amt'], t['pips'], t['pl'], t['otime'][:19]))

fx.logout()
