#!/usr/bin/env python3
"""Market Analysis - Check if entries are too soon"""

import warnings
warnings.filterwarnings('ignore')

from live_trading_production import RSILiveTrader
import pandas as pd

def analyze_market():
    print("="*70)
    print("MARKET ANALYSIS - Entry Timing Check")
    print("="*70)
    
    trader = RSILiveTrader()
    
    # Our entries from logs
    our_entries = {
        'EUR/JPY': {'entry': 187.24700, 'direction': 'LONG', 'pip_mult': 0.01},
        'GBP/JPY': {'entry': 215.00800, 'direction': 'SHORT', 'pip_mult': 0.01},
        'AUD/JPY': {'entry': 112.69200, 'direction': 'SHORT', 'pip_mult': 0.01},
    }
    
    print("\nOur Current Positions:")
    print("-"*50)
    for pair, data in our_entries.items():
        print(f"  {pair}: {data['direction']} @ {data['entry']}")
    
    print("\n" + "="*70)
    print("Checking Current Market vs Entry Levels")
    print("="*70)
    
    for instrument in ['EUR/JPY', 'GBP/JPY', 'AUD/JPY']:
        data = our_entries[instrument]
        entry = data['entry']
        direction = data['direction']
        pip_mult = data['pip_mult']
        
        print(f"\n>>> {instrument}")
        print(f"    Our Entry: {entry}")
        
        offer = trader.get_offer(instrument)
        if offer:
            bid = float(offer.bid)
            ask = float(offer.ask)
            spread = (ask - bid) / pip_mult
            print(f"    Current Bid: {bid}")
            print(f"    Current Ask: {ask}")
            print(f"    Spread: {spread:.1f} pips")
            
            if direction == 'LONG':
                pnl = (bid - entry) / pip_mult
                print(f"    P/L: {pnl:+.1f} pips")
            else:
                pnl = (entry - ask) / pip_mult
                print(f"    P/L: {pnl:+.1f} pips")
        
        df = trader.get_historical_data(instrument, 'H4', days=10)
        if df is not None and len(df) > 20:
            current_price = float(df.iloc[-2]['Close'])
            levels = trader.get_price_levels(instrument)
            fib_support, fib_resistance = trader.calculate_fibonacci(df.tail(50), 50)
            
            print(f"    H4 Close: {current_price}")
            
            if direction == 'LONG':
                all_supports = list(levels['support']) + fib_support
                valid_supports = [s for s in all_supports if s < entry]
                if valid_supports:
                    nearest_supp = max(valid_supports)
                    dist_from_supp = (entry - nearest_supp) / pip_mult
                    print(f"    Nearest Support: {nearest_supp:.5f}")
                    print(f"    Entry was {dist_from_supp:.1f} pips above support")
            else:
                all_resistances = list(levels['resistance']) + fib_resistance
                valid_resistances = [r for r in all_resistances if r > entry]
                if valid_resistances:
                    nearest_res = min(valid_resistances)
                    dist_from_res = (nearest_res - entry) / pip_mult
                    print(f"    Nearest Resistance: {nearest_res:.5f}")
                    print(f"    Entry was {dist_from_res:.1f} pips below resistance")
    
    print("\n" + "="*70)
    trader.disconnect()

if __name__ == '__main__':
    analyze_market()
