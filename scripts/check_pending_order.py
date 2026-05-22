"""
Diagnose pending order 542964285 (GBP/JPY Buy LIMIT at 213.491)

Connects to FXCM, fetches order details and H1 price data to determine
why the limit never triggered (price miss vs. spread blockage).
"""
import os
import sys
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from forexconnect import fxcorepy, ForexConnect, Common

USER_ID = os.environ.get('FXCM_USER_ID', 'D103537483')
PASSWORD = os.environ.get('FXCM_PASSWORD', 'gUy7p')
URL = os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp')
CONNECTION = os.environ.get('FXCM_CONNECTION', 'Demo')

ORDER_ID = '542964285'
INSTRUMENT = 'GBP/JPY'
ENTRY_RATE = 213.491
SL_RATE = 213.241
TP_RATE = 213.691

PIP = 0.01

def fmt_pips(rate, reference):
    return (rate - reference) / PIP

try:
    with ForexConnect() as fx:
        fx.login(USER_ID, PASSWORD, URL, CONNECTION, 'Python')
        print(f"Connected. Account: {USER_ID}")

        orders = fx.get_table(ForexConnect.ORDERS)
        target = None
        for o in orders:
            if str(o.order_id) == ORDER_ID:
                target = o
                break

        if target is None:
            print(f"\nOrder {ORDER_ID} not found.")
            print("All orders:")
            for o in orders:
                print(f"  [{o.order_id}] {o.instrument} type={o.type} rate={o.rate} status={o.status}")
            sys.exit(1)

        print(f"\n{'='*60}")
        print(f"ORDER {ORDER_ID} — {INSTRUMENT}")
        print(f"{'='*60}")
        print(f"  Type:       {target.type}")
        print(f"  Buy/Sell:   {target.buy_sell} ({'BUY (LONG)' if 'B' in str(target.buy_sell).upper() else 'SELL (SHORT)'})")
        print(f"  Rate:       {target.rate}")
        print(f"  Amount:     {target.amount}")
        print(f"  Stop (SL):  {target.stop} ({abs(target.stop - target.rate) / PIP:.0f}p)")
        print(f"  Limit (TP): {target.limit} ({abs(target.limit - target.rate) / PIP:.0f}p)")
        print(f"  Status:     {target.status} ({'WORKING (active)' if target.status == 'W' else str(target.status)})")
        print(f"  TimeInForce: {target.time_in_force}")
        print()

        # Check live offer first
        offers = fx.get_table(ForexConnect.OFFERS)
        current_offer = None
        for o in offers:
            if str(o.instrument) == INSTRUMENT:
                current_offer = o
                break
        if current_offer:
            pip_mult = 0.01
            spread_pips = (current_offer.ask - current_offer.bid) / pip_mult
            pips_away = (current_offer.ask - ENTRY_RATE) / pip_mult
            print(f"\n  LIVE GBP/JPY: Bid={current_offer.bid:.5f} Ask={current_offer.ask:.5f} Spread={spread_pips:.1f}p")
            print(f"  Ask is {pips_away:.1f}p above entry ({ENTRY_RATE})")
            print(f"  Need Ask to DROP {pips_away:.1f}p for LIMIT to trigger")
            print()

        # Fetch H1 data
        print("Fetching GBP/JPY H1 data (last 48 hours)...")
        now = datetime.now()
        history = fx.get_history(INSTRUMENT, 'H1', now - timedelta(hours=48), now)
        if history is None or len(history) == 0:
            print("ERROR: No historical data returned")
            sys.exit(1)

        df = pd.DataFrame(history)
        df['datetime'] = pd.to_datetime(df['Date'])
        df.set_index('datetime', inplace=True)
        df = df.sort_index()

        print(f"  Bars: {len(df)}")
        print(f"  From: {df.index[0]}")
        print(f"  To:   {df.index[-1]}")
        print()

        bid_low_col = 'BidLow' if 'BidLow' in df.columns else df.columns[3]
        bid_close_col = 'BidClose' if 'BidClose' in df.columns else df.columns[4]

        # Filter bars AFTER the order was placed (~16:58 UTC)
        order_time = pd.Timestamp('2026-05-22 16:58:50')
        df_since = df[df.index >= order_time]

        if len(df_since) == 0:
            print("H1 data ends before order placement (16:58 UTC).")
            print("Checking M1/more recent data...")
            history_m1 = fx.get_history(INSTRUMENT, 'm1', now - timedelta(hours=6), now)
            if history_m1 is not None and len(history_m1) > 0:
                df_m1 = pd.DataFrame(history_m1)
                df_m1['datetime'] = pd.to_datetime(df_m1['Date'])
                df_m1.set_index('datetime', inplace=True)
                df_m1 = df_m1.sort_index()
                df_since = df_m1[df_m1.index >= order_time]
                print(f"  M1 bars since order: {len(df_since)}")
                bid_low_col = 'BidLow' if 'BidLow' in df_m1.columns else df_m1.columns[3]
                bid_close_col = 'BidClose' if 'BidClose' in df_m1.columns else df_m1.columns[4]
            else:
                print("  M1 also unavailable. Using ALL H1 data for reference.")
                df_since = df

        lowest_low = df_since[bid_low_col].min()
        pips_above = fmt_pips(lowest_low, ENTRY_RATE)

        print(f"\n{'='*60}")
        if order_time in df.index or any(df.index >= order_time):
            print(f"PULLBACK ANALYSIS (since order placed ~{order_time})")
        else:
            print(f"PULLBACK ANALYSIS (no data since order — showing H1 history)")
        print(f"{'='*60}")

        top5 = df_since.nsmallest(5, bid_low_col)
        print(f"\n  Closest bars to entry level {ENTRY_RATE}:")
        print(f"  {'Time':<22} {'Low':<12} {'Close':<12} {'PipsFromEntry':<16}")
        print(f"  {'-'*62}")
        for idx, row in top5.iterrows():
            pips = fmt_pips(row[bid_low_col], ENTRY_RATE)
            print(f"  {str(idx):<22} {row[bid_low_col]:<12.5f} {row[bid_close_col]:<12.5f} {pips:<+16.1f}")

        print(f"\n  Lowest: {lowest_low:.5f} @ {df_since[bid_low_col].idxmin()}")
        print(f"  Distance from entry: {abs(pips_above):.1f}p {'BELOW' if pips_above < 0 else 'ABOVE'}")

        ask_low_col = 'AskLow' if 'AskLow' in df_since.columns else None
        if ask_low_col:
            tightest = fmt_pips((df_since[ask_low_col] - df_since[bid_low_col]).min(), 0)
            print(f"\n  Spread range: {tightest:.1f} - {fmt_pips((df_since[ask_low_col] - df_since[bid_low_col]).max(), 0):.1f}p")

        # Conclusion
        print(f"\n{'='*60}")
        print(f"CONCLUSION")
        print(f"{'='*60}")

        no_order_data = len(df_since) == len(df)
        if no_order_data:
            print(f"  H1 data ends at {df.index[-1]} (before order placed at {order_time}).")
            print(f"  Cannot analyze historical price action since order placement.")
            if current_offer and pips_away is not None:
                print(f"\n  LIVE Ask: {current_offer.ask:.5f} ({pips_away:.1f}p above entry)")
                print(f"  → Price must DROP {pips_away:.1f}p to trigger this Buy LIMIT.")
                print(f"  → If price ever came within 1-2p since 16:58, spread blocked fill.")
                print(f"  → If price never pulled back, this is normal LIMIT behavior.")
        elif pips_above < 0:
            print(f"  ✓ Bid crossed BELOW entry ({ENTRY_RATE}). LIMIT should have filled.")
        elif pips_above < 2.0:
            print(f"  Price came within {pips_above:.1f}p of entry — VERY CLOSE.")
            print(f"  → Spread likely blocked the fill by <1p.")
            print(f"  → RECOMMEND: Add 0.5-1.0p spread buffer to LIMIT placements")
        else:
            print(f"  Price stayed {pips_above:.1f}p above entry. No pullback to swing_high.")
            print(f"  This is normal — not all breakouts pull back to the swing level.")

except Exception as e:
    print(f"ERROR: {e}")
    import traceback
    traceback.print_exc()
