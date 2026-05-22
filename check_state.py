#!/usr/bin/env python3
"""Check live system state — account, positions, orders, prices."""
import sys, os, logging
sys.path.insert(0, os.path.dirname(__file__))
logging.basicConfig(level=logging.WARNING)

from live_trading_production import RSILiveTrader, PAIRS, PAIRS_CONFIG
from forexconnect import ForexConnect

t = RSILiveTrader()
t.connect()

# Account
print(f"{'='*60}")
print(f"  ACCOUNT")
print(f"{'='*60}")
print(f"  Balance: ${t.account.balance:,.2f}")
print(f"  Equity:  ${t.account.equity:,.2f}")
print(f"  Float:   ${t.account.equity - t.account.balance:+,.2f}")

# Prices
print(f"\n{'='*60}")
print(f"  PRICES")
print(f"{'='*60}")
for p in PAIRS:
    o = t.get_offer(p)
    if o:
        spread = (o.ask - o.bid) * 100 if 'JPY' in p else (o.ask - o.bid) * 10000
        print(f"  {p:<10} Bid={o.bid:.5f}  Ask={o.ask:.5f}  Spread={spread:.1f}p")

# Open positions (TRADES)
trades = t.fx.get_table(ForexConnect.TRADES)
print(f"\n{'='*60}")
print(f"  OPEN POSITIONS ({trades.size})")
print(f"{'='*60}")
if trades.size > 0:
    for i in range(trades.size):
        tr = trades.get_row(i)
        d = 'LONG' if tr.buy_sell == 'B' else 'SHORT'
        amount_k = tr.amount // 1000
        print(f"  [{i+1}] {tr.instrument:<10} {d:<6} {amount_k:>6}k @ {tr.open_rate:.5f}  P/L=${tr.gross_pl:+,.2f}")
else:
    print(f"  None")

# Pending orders (ORDERS)
orders = t.fx.get_table(ForexConnect.ORDERS)
print(f"\n{'='*60}")
print(f"  PENDING ORDERS ({orders.size})")
print(f"{'='*60}")
if orders.size > 0:
    # Build offer_id → instrument map
    offers = t.fx.get_table(ForexConnect.OFFERS)
    om = {}
    for j in range(offers.size):
        off = offers.get_row(j)
        om[off.offer_id] = off.instrument
    
    # Read order columns
    o0 = orders.get_row(0)
    cn = [o0.columns.get(i).id for i in range(o0.columns.size)]
    oi = cn.index('offer_id')
    bi = cn.index('buy_sell')
    ai = cn.index('amount')
    ri = cn.index('rate')
    sti = cn.index('status')
    tyi = cn.index('type')
    
    for i in range(orders.size):
        o = orders.get_row(i)
        instr = om.get(str(o.get_cell(oi)), '?')
        d = 'BUY' if o.get_cell(bi) == 'B' else 'SELL'
        t_ = o.get_cell(tyi)
        s_ = o.get_cell(sti)
        print(f"  [{i+1}] {instr:<10} {d:<5} {o.get_cell(ai):>6}k @ {o.get_cell(ri):.5f}  type={t_} status={s_}")
else:
    print(f"  None")

t.disconnect()
