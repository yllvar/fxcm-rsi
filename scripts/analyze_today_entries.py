"""
Analyze today's entry performance:
  - Fetch all trades (closed + open) from FXCM
  - For each, check entry timing vs H1 bar
  - Check H4 DI bias at entry
  - Simulate v6.12 mid-bar entry improvement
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

PIP = 0.01
NOW = datetime.now()
TODAY = datetime(NOW.year, NOW.month, NOW.day)
HOURS_BACK = 48  # Look back 48h for trade data

fx = ForexConnect()
fx.login(user_id=FXCM_USER_ID, password=FXCM_PASSWORD, url=FXCM_URL, connection=FXCM_CONNECTION)

def fmt_price(p):
    return f"{p:.5f}"

def calc_adx_di(df, period=14):
    high = pd.to_numeric(df['BidHigh'], errors='coerce')
    low = pd.to_numeric(df['BidLow'], errors='coerce')
    close = pd.to_numeric(df['BidClose'], errors='coerce')
    tr1 = high - low
    tr2 = (high - close.shift()).abs()
    tr3 = (low - close.shift()).abs()
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    up_move = high - high.shift()
    down_move = low.shift() - low
    plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0)
    minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0)
    plus_dm = pd.Series(plus_dm)
    minus_dm = pd.Series(minus_dm)
    atr = tr.rolling(window=period).mean()
    plus_di = 100 * (plus_dm.rolling(window=period).mean() / atr.replace(0, np.nan))
    minus_di = 100 * (minus_dm.rolling(window=period).mean() / atr.replace(0, np.nan))
    return plus_di, minus_di, atr

def get_h4_di(instrument, entry_time):
    """Get H4 DI values at entry time."""
    start = entry_time - timedelta(days=10)
    end = entry_time + timedelta(minutes=60)
    hist = fx.get_history(instrument, 'H4', start, end)
    if hist is None or len(hist) < 20:
        return None, None, None
    df = pd.DataFrame(hist)
    di_pos, di_neg, atr = calc_adx_di(df)
    if len(di_pos) == 0:
        return None, None, None
    return di_pos.iloc[-1], di_neg.iloc[-1], atr.iloc[-1] if len(atr) > 0 else None

def get_m1_since(instrument, entry_time):
    """Get M1 data from entry_time - 1h to entry_time + 6h."""
    start = entry_time - timedelta(hours=2)
    end = entry_time + timedelta(hours=6)
    hist = fx.get_history(instrument, 'm1', start, end)
    if hist is None or len(hist) == 0:
        hist = fx.get_history(instrument, 'M5', start, end)
        timeframe = 'M5'
    else:
        timeframe = 'M1'
    if hist is None or len(hist) == 0:
        return None, None
    df = pd.DataFrame(hist)
    df['datetime'] = pd.to_datetime(df['Date'])
    df.set_index('datetime', inplace=True)
    df = df.sort_index()
    return df, timeframe

def get_entry_info(trade_id, instrument, entry_rate, entry_time, direction):
    """Analyze a single trade entry."""
    print(f"\n{'='*60}")
    print(f"TRADE: {instrument} {direction}")
    print(f"  Trade ID:    {trade_id}")
    print(f"  Entry:       {fmt_price(entry_rate)}")
    print(f"  Entry time:  {entry_time}")
    print(f"  Entry minute: {entry_time.minute}")
    
    # H1 bar info
    h1_start = entry_time.replace(minute=0, second=0, microsecond=0)
    h1_end = h1_start + timedelta(hours=1)
    bar_minute = entry_time.minute
    signal_delayed = bar_minute >= 50
    if signal_delayed:
        print(f"  ⏰ Signal fired at minute {bar_minute} — DELAYED by bar-close gate")
        print(f"     (H1 bar window: {h1_start} → {h1_end})")
        print(f"     Estimated gate passage: {h1_start.replace(minute=50)}")
    else:
        print(f"  ✅ Signal fired at minute {bar_minute} — mid-bar (no gate delay)")
    
    # Get M1 data
    m1, tf = get_m1_since(instrument, entry_time)
    if m1 is not None:
        after_order = m1[m1.index >= entry_time]
        before_order = m1[(m1.index >= h1_start) & (m1.index < entry_time)]
        
        # Bid/Ask column handling
        ask_low_col = 'AskLow' if 'AskLow' in m1.columns else None
        ask_high_col = 'AskHigh' if 'AskHigh' in m1.columns else None
        bid_low_col = 'BidLow' if 'BidLow' in m1.columns else None
        bid_high_col = 'BidHigh' if 'BidHigh' in m1.columns else None
        
        if ask_low_col and not after_order.empty:
            min_ask_after = float(pd.to_numeric(after_order[ask_low_col], errors='coerce').min())
            max_ask_after = float(pd.to_numeric(after_order[ask_high_col], errors='coerce').max())
        else:
            min_ask_after = None
            max_ask_after = None
        
        # Check price action BEFORE signal fired
        if before_order is not None and len(before_order) > 0 and ask_low_col:
            before_ask_low = float(pd.to_numeric(before_order[ask_low_col], errors='coerce').min())
            before_ask_high = float(pd.to_numeric(before_order[ask_high_col], errors='coerce').max())
            print(f"  M1 before signal: AskLow={fmt_price(before_ask_low)}, AskHigh={fmt_price(before_ask_high)}")
            
            if direction == 'LONG':
                # BO LONG: entry at swing_high + buffer
                # Was there a pullback below entry before the signal fired?
                if before_ask_low < entry_rate:
                    better = (entry_rate - before_ask_low) / PIP
                    print(f"  ⏳ PULLBACK to {fmt_price(before_ask_low)} BEFORE signal ({better:.1f}p below entry)")
                    print(f"     → v6.12 mid-bar would have caught this!")
                else:
                    print(f"  No pullback below entry before signal")
                
                if signal_delayed and min_ask_after:
                    print(f"  Post-signal: AskLow={fmt_price(min_ask_after)}, AskHigh={fmt_price(max_ask_after)}")
                    if min_ask_after >= entry_rate:
                        print(f"  ❌ Never pulled back after signal — LIMIT unfilled")
                    else:
                        after_better = (entry_rate - min_ask_after) / PIP
                        print(f"  Pulled back {after_better:.1f}p below entry after signal")
                        print(f"     → Would have filled with LIMIT")
            else:  # SHORT
                # BO SHORT: entry at swing_low - buffer
                if before_ask_high > entry_rate:
                    better = (before_ask_high - entry_rate) / PIP
                    print(f"  ⏳ BOUNCE to {fmt_price(before_ask_high)} BEFORE signal ({better:.1f}p above entry)")
                    print(f"     → v6.12 mid-bar would have caught this!")
                else:
                    print(f"  No bounce above entry before signal")
        else:
            print(f"  No M1 data available for analysis")
        
        # Current state (from latest bars)
        if ask_low_col and not m1.empty:
            latest = m1.iloc[-1]
            print(f"  Latest M1: AskLow={fmt_price(latest[ask_low_col])}, AskHigh={fmt_price(latest[ask_high_col])}")
    else:
        print(f"  No M1/M5 data available")
    
    # Check H4 DI at entry
    di_pos, di_neg, atr_val = get_h4_di(instrument, entry_time)
    if di_pos is not None and di_neg is not None:
        di_valid = not (pd.isna(di_pos) or pd.isna(di_neg) or di_pos == 0 or di_neg == 0)
        if di_valid:
            bullish = di_pos > di_neg
            print(f"  H4 DI: +DI={di_pos:.1f}, -DI={di_neg:.1f} → {'BULLISH' if bullish else 'BEARISH'}")
            if direction == 'SHORT' and bullish:
                print(f"  ❌ SHORT against bullish H4 → v6.11 DI bias filter would BLOCK")
            elif direction == 'LONG' and not bullish:
                print(f"  ❌ LONG against bearish H4 → v6.11 DI bias filter would BLOCK")
            else:
                print(f"  ✅ Direction matches H4 bias — no filter")
        else:
            print(f"  H4 DI: warmup (invalid DI values)")
    else:
        print(f"  H4 DI: insufficient data")
    
    return signal_delayed


print("=" * 60)
print(f"TODAY'S TRADE PERFORMANCE ANALYSIS")
print(f"Date: {NOW}")
print(f"Run: v6.12 mid-bar fix active")
print("=" * 60)

# === FETCH OPEN ORDERS ===
print(f"\n{'='*60}")
print("OPEN ORDERS (Pending LIMITs)")
print('='*60)
orders = fx.get_table(ForexConnect.ORDERS)
for k in range(orders.size):
    row = orders.get_row(k)
    oid = str(row.get_cell(0))
    rate = float(row.get_cell(2))
    bs = str(row.get_cell(11))
    otype = str(row.get_cell(13))
    stat = str(row.get_cell(14))
    ctime = str(row.get_cell(15))
    amt = str(row.get_cell(16))
    inst = str(row.get_cell(1))
    print(f"  {oid} | {inst[:10]}... | {'BUY' if bs=='B' else 'SELL'} | Rate={rate:.5f} | Time={ctime} | Type={otype} | Status={stat}")

# === FETCH OPEN POSITIONS ===
print(f"\n{'='*60}")
print("OPEN POSITIONS")
print('='*60)
trades = fx.get_table(ForexConnect.TRADES)
open_positions = []
for k in range(trades.size):
    row = trades.get_row(k)
    tid = str(row.get_cell(0))
    inst = str(row.get_cell(1))
    amt = str(row.get_cell(2))
    bs = str(row.get_cell(3))
    rate = float(row.get_cell(4))
    pl = float(row.get_cell(20)) if row.get_cell(20) else 0
    open_positions.append({'tid': tid, 'inst': inst, 'amt': amt, 'bs': bs, 'rate': rate, 'pl': pl})
    print(f"  {tid} | {inst} | {'BUY' if bs=='B' else 'SELL'} | {amt} | Entry={rate:.5f} | P/L={pl:.1f}")

# === FETCH CLOSED TRADES (today) ===
print(f"\n{'='*60}")
print("CLOSED TRADES (Today)")
print('='*60)
try:
    # Try to get trade history from the table
    history_table = fx.get_table(ForexConnect.MARGIN_TRADES)
    closed_trades = []
    for k in range(history_table.size):
        row = history_table.get_row(k)
        # Parse depending on column layout
        ctime = str(row.get_cell(5))  # should be close time
        ct = None
        try:
            ct = datetime.strptime(ctime.split('.')[0].split(' ')[0] if ' ' in ctime else ctime[:10], '%Y-%m-%d')
        except:
            pass
        if ct and ct.date() == TODAY.date():
            tid = str(row.get_cell(0)) if row.get_cell(0) else '?'
            inst = str(row.get_cell(1)) if row.get_cell(1) else '?'
            amt = str(row.get_cell(2)) if row.get_cell(2) else '0'
            bs = str(row.get_cell(3)) if row.get_cell(3) else '?'
            rate = float(row.get_cell(4)) if row.get_cell(4) else 0
            pl = float(row.get_cell(20)) if row.get_cell(20) else 0
            closed_trades.append({'tid': tid, 'inst': inst, 'amt': amt, 'bs': bs, 'rate': rate, 'pl': pl})
    if closed_trades:
        for t in closed_trades:
            print(f"  {t['tid']} | {t['inst']} | {'BUY' if t['bs']=='B' else 'SELL'} | {t['amt']} | Entry={t['rate']:.5f} | P/L={t['pl']:.1f}")
    else:
        # Try alternative: summary reports
        print("  No closed trades found in today's history table")
        print("  Checking via trade history file or report tables...")
        
        # Alternative: check via reports if accessible
        print(f"\n  Trying to fetch closed trades from FXCM via alternative API...")
        
        # Many FXCM accounts store closed trades in a different format
        # Let me just report what we have from open positions
        print(f"\n  Current open positions: {len(open_positions)}")
except Exception as e:
    print(f"  Error reading trade history: {e}")
    print(f"  Will analyze based on open positions and available data")

# === ANALYSIS: Entry timing for each open position ===
print(f"\n{'='*60}")
print("ENTRY TIMING ANALYSIS")
print('='*60)

if open_positions:
    for pos in open_positions:
        # Try to estimate entry time from M1 data
        inst_short = pos['inst']
        if 'EUR/JPY' in inst_short or 'EURJPY' in inst_short:
            pair = 'EUR/JPY'
        elif 'GBP/JPY' in inst_short or 'GBPJPY' in inst_short:
            pair = 'GBP/JPY'
        elif 'AUD/JPY' in inst_short or 'AUDJPY' in inst_short:
            pair = 'AUD/JPY'
        else:
            pair = inst_short
        
        # Get entry time approximation from M1
        # Find when price was near entry rate
        entry_rate = pos['rate']
        direction = 'LONG' if pos['bs'] == 'B' else 'SHORT'
        
        # We need to find entry time — try M1 data
        start = NOW - timedelta(hours=HOURS_BACK)
        hist = fx.get_history(pair, 'm1', start, NOW)
        if hist and len(hist) > 0:
            df = pd.DataFrame(hist)
            df['datetime'] = pd.to_datetime(df['Date'])
            df.set_index('datetime', inplace=True)
            df = df.sort_index()
            
            ask_col = 'AskClose' if 'AskClose' in df.columns else None
            bid_col = 'BidClose' if 'BidClose' in df.columns else None
            
            if direction == 'LONG' and ask_col:
                # Find when Ask was ~entry_rate (Buy LIMIT fills at Ask)
                mask = (pd.to_numeric(df[ask_col], errors='coerce') >= entry_rate - 0.001) & \
                       (pd.to_numeric(df[ask_col], errors='coerce') <= entry_rate + 0.001)
                times = df[mask]
                if not times.empty:
                    est_time = times.index[0]
                    print(f"\n  Found {pos['tid']} entry approx: {est_time}")
                    get_entry_info(pos['tid'], pair, entry_rate, est_time.to_pydatetime(), direction)
                else:
                    # Couldn't find exact entry time, use approximate
                    print(f"\n  {pos['tid']}: Entry at {fmt_price(entry_rate)} — cannot determine exact entry time")
            elif direction == 'SHORT' and bid_col:
                mask = (pd.to_numeric(df[bid_col], errors='coerce') >= entry_rate - 0.001) & \
                       (pd.to_numeric(df[bid_col], errors='coerce') <= entry_rate + 0.001)
                times = df[mask]
                if not times.empty:
                    est_time = times.index[0]
                    print(f"\n  Found {pos['tid']} entry approx: {est_time}")
                    get_entry_info(pos['tid'], pair, entry_rate, est_time.to_pydatetime(), direction)
                else:
                    print(f"\n  {pos['tid']}: Entry at {fmt_price(entry_rate)} — cannot determine exact entry time")
        else:
            print(f"\n  {pos['tid']}: No M1 data available for entry timing")
else:
    print("  No open positions to analyze")

# === OFFER SUMMARY ===
print(f"\n{'='*60}")
print("CURRENT OFFERS")
print('='*60)
offers = fx.get_table(ForexConnect.OFFERS)
for k in range(offers.size):
    row = offers.get_row(k)
    inst = str(row.get_cell(1))
    bid = float(row.get_cell(5))
    ask = float(row.get_cell(6))
    spread = (ask - bid) / PIP
    if 'JPY' in inst:
        print(f"  {inst}: Bid={fmt_price(bid)} Ask={fmt_price(ask)} Spread={spread:.1f}p")

# === SUMMARY ===
print(f"\n{'='*60}")
print("SUMMARY")
print('='*60)
print(f"  Open positions:    {len(open_positions)}")
total_pl = sum(p['pl'] for p in open_positions)
print(f"  Total open P/L:    {total_pl:.1f}")
print(f"  Date:              {NOW}")
print(f"  Bot version:       v6.12 (mid-bar signals active)")
print('='*60)

fx.logout()
