#!/usr/bin/env python3
"""
Analyze price action AFTER trade entry to understand why SL was hit.
"""

import argparse
from datetime import datetime, timedelta
import forexconnect
from forexconnect import fxcorepy, ForexConnect, Common


def parse_args():
    parser = argparse.ArgumentParser(description="Analyze price action after trade entry")
    parser.add_argument("--username", required=True)
    parser.add_argument("--password", required=True)
    parser.add_argument("--url", default="www.fxcorporate.com/Hosts.jsp")
    parser.add_argument("--connection", default="Demo")
    return parser.parse_args()


def to_datetime(dt):
    """Convert to datetime if needed."""
    import numpy as np
    import pandas as pd
    if isinstance(dt, np.datetime64):
        return pd.Timestamp(dt).to_pydatetime()
    if isinstance(dt, datetime):
        return dt
    if isinstance(dt, int):
        return datetime.fromtimestamp(dt)
    return datetime.fromtimestamp(int(dt))


def get_m1_data(fx, instrument, from_time, to_time):
    """Get M1 data for the specified time range."""
    try:
        history = fx.get_history(instrument, "m1", from_time, to_time, 500)
        return history
    except Exception as e:
        print(f"Error getting M1 data: {e}")
        return None


def analyze_eur_jpy(fx):
    """Analyze EUR/JPY price action after entry."""
    print("=" * 70)
    print("EUR/JPY PRICE ACTION ANALYSIS")
    print("Entry Time: 2026-04-17 10:53:00 UTC")
    print("Entry Price: 187.719 (logged)")
    print("SL: 187.519 (20 pips)")
    print("TP: 187.919 (20 pips)")
    print("=" * 70)
    
    entry_time = datetime(2026, 4, 17, 10, 53, 0)
    end_time = datetime(2026, 4, 17, 18, 0, 0)
    
    print("\nFetching M1 data from entry to 7 hours after...")
    m1_data = get_m1_data(fx, "EUR/JPY", entry_time - timedelta(minutes=30), end_time)
    
    if m1_data is None or len(m1_data) == 0:
        print("No M1 data available")
        return
    
    print(f"Got {len(m1_data)} M1 bars")
    
    # Debug: check first few bars
    print("\nFirst 3 bars (debug):")
    for i in range(min(3, len(m1_data))):
        row = m1_data[i]
        print(f"  Bar {i}: Date={row['Date']} (type={type(row['Date'])})")
    
    # Find entry bar
    entry_bar = None
    for i, row in enumerate(m1_data):
        bar_time = to_datetime(row['Date'])
        if bar_time >= entry_time and entry_bar is None:
            entry_bar = i
            break
    
    if entry_bar is None:
        print("Could not find entry bar, using closest bar")
        entry_bar = 0
    
    # Analyze price action after entry
    print("\n" + "=" * 70)
    print("PRICE MOVEMENT AFTER ENTRY (M1 bars)")
    print("=" * 70)
    
    entry_price = 187.719
    sl_price = 187.519
    tp_price = 187.919
    
    max_price = entry_price
    min_price = entry_price
    max_pips = 0
    min_pips = 0
    time_of_max = None
    time_of_min = None
    sl_hit_time = None
    tp_hit_time = None
    
    print(f"\n{'Time':<20} {'Open':<12} {'High':<12} {'Low':<12} {'Close':<12} {'Pips H/L':<15} {'Status'}")
    print("-" * 100)
    
    for i in range(entry_bar, min(entry_bar + 120, len(m1_data))):
        row = m1_data[i]
        bar_time = to_datetime(row['Date'])
        o = row['BidOpen']
        h = row['BidHigh']
        l = row['BidLow']
        c = row['BidClose']
        
        high_pips = (h - entry_price) * 100
        low_pips = (l - entry_price) * 100
        
        if h > max_price:
            max_price = h
            max_pips = high_pips
            time_of_max = bar_time
        if l < min_price:
            min_price = l
            min_pips = low_pips
            time_of_min = bar_time
        
        status = ""
        if l <= sl_price and sl_hit_time is None:
            sl_hit_time = bar_time
            status = "*** SL HIT ***"
        if h >= tp_price and tp_hit_time is None:
            tp_hit_time = bar_time
            status = "*** TP HIT ***"
        
        if i % 10 == 0 or status:
            print(f"{bar_time.strftime('%Y-%m-%d %H:%M'):<20} {o:<12.5f} {h:<12.5f} {l:<12.5f} {c:<12.5f} {high_pips:>6.1f}/{low_pips:>6.1f}  {status}")
    
    print("\n" + "=" * 70)
    print("SUMMARY")
    print("=" * 70)
    print(f"Entry Price: {entry_price:.5f}")
    print(f"Maximum Price: {max_price:.5f} (+{max_pips:.1f} pips) at {time_of_max}")
    print(f"Minimum Price: {min_price:.5f} ({min_pips:.1f} pips) at {time_of_min}")
    print(f"SL Price: {sl_price:.5f} (-20 pips)")
    print(f"TP Price: {tp_price:.5f} (+20 pips)")
    
    if sl_hit_time:
        print(f"\n*** SL HIT at {sl_hit_time} ***")
        duration = sl_hit_time - entry_time
        print(f"Time to SL: {duration}")
    
    if tp_hit_time:
        print(f"\n*** TP HIT at {tp_hit_time} ***")
    
    # H1 analysis
    print("\n" + "=" * 70)
    print("H1 BARS AFTER ENTRY")
    print("=" * 70)
    
    h1_data = fx.get_history("EUR/JPY", "H1", entry_time - timedelta(hours=6), end_time)
    
    if h1_data is not None:
        print(f"\n{'Time':<20} {'Open':<12} {'High':<12} {'Low':<12} {'Close':<12} {'Pips H/L':<15}")
        print("-" * 90)
        
        for row in h1_data:
            bar_time = to_datetime(row['Date'])
            if bar_time >= entry_time - timedelta(hours=1):
                o = row['BidOpen']
                h = row['BidHigh']
                l = row['BidLow']
                c = row['BidClose']
                
                high_pips = (h - entry_price) * 100
                low_pips = (l - entry_price) * 100
                
                print(f"{bar_time.strftime('%Y-%m-%d %H:%M'):<20} {o:<12.5f} {h:<12.5f} {l:<12.5f} {c:<12.5f} {high_pips:>6.1f}/{low_pips:>6.1f}")


def analyze_gbp_jpy(fx):
    """Analyze GBP/JPY price action after entry for comparison."""
    print("\n\n" + "=" * 70)
    print("GBP/JPY PRICE ACTION ANALYSIS (FOR COMPARISON)")
    print("Entry Time: 2026-04-17 13:05:00 UTC")
    print("Entry Price: 214.711 (logged)")
    print("Direction: SHORT")
    print("SL: 214.911 (20 pips)")
    print("TP: 214.511 (20 pips)")
    print("=" * 70)
    
    entry_time = datetime(2026, 4, 17, 13, 5, 0)
    end_time = datetime(2026, 4, 17, 20, 0, 0)
    
    print("\nFetching M1 data...")
    m1_data = get_m1_data(fx, "GBP/JPY", entry_time - timedelta(minutes=30), end_time)
    
    if m1_data is None or len(m1_data) == 0:
        print("No M1 data available")
        return
    
    print(f"Got {len(m1_data)} M1 bars")
    
    entry_bar = None
    for i, row in enumerate(m1_data):
        bar_time = to_datetime(row['Date'])
        if bar_time >= entry_time and entry_bar is None:
            entry_bar = i
            break
    
    if entry_bar is None:
        print("Could not find entry bar, using closest bar")
        entry_bar = 0
    
    entry_price = 214.711
    sl_price = 214.911
    tp_price = 214.511
    
    max_price = entry_price
    min_price = entry_price
    max_pips = 0
    min_pips = 0
    time_of_max = None
    time_of_min = None
    sl_hit_time = None
    tp_hit_time = None
    
    print(f"\n{'Time':<20} {'Open':<12} {'High':<12} {'Low':<12} {'Close':<12} {'Pips (H/L)':<15} {'Status'}")
    print("-" * 100)
    
    for i in range(entry_bar, min(entry_bar + 120, len(m1_data))):
        row = m1_data[i]
        bar_time = to_datetime(row['Date'])
        o = row['BidOpen']
        h = row['BidHigh']
        l = row['BidLow']
        c = row['BidClose']
        
        high_pips = (entry_price - l) * 100
        low_pips = (entry_price - h) * 100
        
        if h > max_price:
            max_price = h
            max_pips = low_pips
            time_of_max = bar_time
        if l < min_price:
            min_price = l
            min_pips = high_pips
            time_of_min = bar_time
        
        status = ""
        if h >= sl_price and sl_hit_time is None:
            sl_hit_time = bar_time
            status = "*** SL HIT ***"
        if l <= tp_price and tp_hit_time is None:
            tp_hit_time = bar_time
            status = "*** TP HIT ***"
        
        if i % 10 == 0 or status:
            print(f"{bar_time.strftime('%Y-%m-%d %H:%M'):<20} {o:<12.5f} {h:<12.5f} {l:<12.5f} {c:<12.5f} {high_pips:>6.1f}/{low_pips:>6.1f}  {status}")
    
    print("\n" + "=" * 70)
    print("SUMMARY")
    print("=" * 70)
    print(f"Entry Price: {entry_price:.5f} (SHORT)")
    print(f"Best Price (lowest): {min_price:.5f} (+{min_pips:.1f} pips profit) at {time_of_min}")
    print(f"Worst Price (highest): {max_price:.5f} ({max_pips:.1f} pips loss) at {time_of_max}")
    print(f"SL Price: {sl_price:.5f} (+20 pips loss)")
    print(f"TP Price: {tp_price:.5f} (-20 pips profit)")
    
    if tp_hit_time:
        print(f"\n*** TP HIT at {tp_hit_time} ***")
        duration = tp_hit_time - entry_time
        print(f"Time to TP: {duration}")


def main():
    args = parse_args()
    
    with ForexConnect() as fx:
        print("Connecting to FXCM...")
        fx.login(args.username, args.password, args.url, args.connection, "PriceActionAnalysis")
        
        try:
            analyze_eur_jpy(fx)
            analyze_gbp_jpy(fx)
        finally:
            fx.logout()


if __name__ == "__main__":
    main()
