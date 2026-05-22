"""
INVESTIGATION: Why didn't order 542971615 fill at 184.763?

Step 1: Read order details from FXCM (debug column layout)
Step 2: Fetch price data to find minimum Ask
Step 3: Determine if order should have filled
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from forexconnect import ForexConnect, fxcorepy, Common
import pandas as pd
import numpy as np
from datetime import datetime, timedelta

FXCM_USER_ID = os.environ.get('FXCM_USER_ID')
FXCM_PASSWORD = os.environ.get('FXCM_PASSWORD')
FXCM_URL = os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp')
FXCM_CONNECTION = os.environ.get('FXCM_CONNECTION', 'Demo')

ORDER_ID = '542971615'
INSTRUMENT = 'EUR/JPY'
ENTRY_RATE = 184.763
PIP = 0.01

print("=" * 60)
print("INVESTIGATION: Order 542971615")
print("=" * 60)

fx = ForexConnect()
fx.login(user_id=FXCM_USER_ID, password=FXCM_PASSWORD, url=FXCM_URL, connection=FXCM_CONNECTION)

# === STEP 1: Read order details ===
print("\n=== STEP 1: Order Details from FXCM ===")
orders = fx.get_table(ForexConnect.ORDERS)
found = False
for k in range(orders.size):
    row = orders.get_row(k)
    oid = str(row.get_cell(0))
    if ORDER_ID in oid or ORDER_ID == oid:
        found = True
        # Print all columns to understand layout
        print(f"  ALL COLUMNS:")
        for ci in range(40):
            try:
                val = row.get_cell(ci)
                print(f"    [{ci:>2}] = {val}")
            except:
                pass
        break

if not found:
    print(f"  Order {ORDER_ID} not found")

# Current offer
offers = fx.get_table(ForexConnect.OFFERS)
current_offer = None
for k in range(offers.size):
    row = offers.get_row(k)
    instr = str(row.get_cell(1))
    if 'EUR/JPY' in instr:
        current_offer = row
        break

if current_offer:
    bid = float(current_offer.get_cell(5))
    ask = float(current_offer.get_cell(6))
    spread_pips = (ask - bid) / PIP
    ask_gap = (ask - ENTRY_RATE) / PIP
    print(f"\n  LIVE {INSTRUMENT}:")
    print(f"    Bid={bid:.5f}  Ask={ask:.5f}  Spread={spread_pips:.1f}p")
    print(f"    Current Ask gap to entry ({ENTRY_RATE:.5f}) = {ask_gap:.1f}p")
    if ask <= ENTRY_RATE:
        print(f"    ❗️ ASK ≤ ENTRY → ORDER SHOULD HAVE TRIGGERED!")
    else:
        print(f"    ✅ Ask above entry — order correctly unfilled")

# === STEP 2: Fetch price history ===
print("\n=== STEP 2: Price History ===")

ORDER_TIME_UTC = datetime(2026, 5, 22, 16, 51, 49)  # From order column [15]

print("  Fetching M1 data (last 6h) for precise timestamps...")
history = fx.get_history(INSTRUMENT, 'm1', ORDER_TIME_UTC - timedelta(hours=1), datetime.now())

if history is None or len(history) == 0:
    print("  M1 empty, trying M5...")
    history = fx.get_history(INSTRUMENT, 'm5', ORDER_TIME_UTC - timedelta(hours=1), datetime.now())

if history is not None and len(history) > 0:
    df = pd.DataFrame(history)
    df['datetime'] = pd.to_datetime(df['Date'])
    df.set_index('datetime', inplace=True)
    df = df.sort_index()
    
    print(f"  Bars: {len(df)}")
    print(f"  Order placed at: {ORDER_TIME_UTC}")
    print(f"  From: {df.index[0]}")
    print(f"  To:   {df.index[-1]}")
    
    print(f"\n  --- BARS BEFORE ORDER PLACEMENT ---")
    before = df[df.index < ORDER_TIME_UTC]
    print(f"  {len(before)} bars before order:")
    if len(before) > 0:
        for dt, row in before.iterrows():
            flag = " <<< BELOW ENTRY" if float(row['AskLow']) <= ENTRY_RATE else ""
            print(f"    {dt}: AskLow={row['AskLow']:.5f} AskHigh={row['AskHigh']:.5f}{flag}")
    
    print(f"\n  --- BARS AFTER ORDER PLACEMENT ---")
    after = df[df.index >= ORDER_TIME_UTC]
    print(f"  {len(after)} bars after order:")
    if len(after) > 0:
        min_ask = float(pd.to_numeric(after['AskLow'], errors='coerce').min())
        max_ask = float(pd.to_numeric(after['AskHigh'], errors='coerce').max())
        
        triggered = pd.to_numeric(after['AskLow'], errors='coerce') <= ENTRY_RATE
        has_trigger = triggered.any()
        
        print(f"  Min AskLow after order: {min_ask:.5f}")
        print(f"  Entry rate: {ENTRY_RATE:.5f}")
        print(f"  Gap: {(min_ask - ENTRY_RATE) / PIP:.2f}p")
        
        if has_trigger:
            print(f"  ❗️❗️❗️ Ask dropped BELOW entry AFTER order placement!")
            first = after[triggered].iloc[0]
            print(f"  First trigger: {first.name} (AskLow={first['AskLow']:.5f})")
            print(f"  → ORDER SHOULD HAVE FILLED!")
            print(f"  → THIS IS AN FXCM EXECUTION BUG OR OUR ORDER IS WRONG")
        else:
            print(f"  ✅ Ask NEVER dropped to entry after order placement")
            closest = after.loc[pd.to_numeric(after['AskLow'], errors='coerce').idxmin()]
            print(f"  Closest AskLow: {closest['AskLow']:.5f} at {closest.name}")
            print(f"  Remaining gap: {(float(closest['AskLow']) - ENTRY_RATE) / PIP:.2f}p")
            print(f"  → Order correctly unfilled (price hasn't pulled back)")
        
        print(f"\n  All bars after order:")
        for dt, row in after.iterrows():
            flag = " <<< WOULD TRIGGER" if float(row['AskLow']) <= ENTRY_RATE else ""
            print(f"  {dt}: AskLow={row['AskLow']:.5f} AskHigh={row['AskHigh']:.5f}{flag}")
    else:
        print("  No bars after order placement!")
else:
    print("  No M1/M5 data available")

fx.logout()
print("\n" + "=" * 60)
print("INVESTIGATION COMPLETE")
print("=" * 60)
