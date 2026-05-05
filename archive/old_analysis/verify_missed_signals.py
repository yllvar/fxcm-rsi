#!/usr/bin/env python3
"""
Verify missed signal opportunities - Would they have been profitable?
Check if the signals we missed would have hit TP or SL
"""

import os
import sys
from datetime import datetime, timedelta
import pandas as pd
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from forexconnect import ForexConnect, fxcorepy, Common

USER_ID = os.environ.get('FXCM_USER_ID', 'D103537483')
PASSWORD = os.environ.get('FXCM_PASSWORD', 'gUy7p')
URL = os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp')
CONNECTION = os.environ.get('FXCM_CONNECTION', 'Demo')

# Strategy parameters
TP_PIPS = 20
SL_PIPS = 20

def calculate_rsi(prices, period=14):
    """Calculate RSI"""
    deltas = np.diff(prices)
    seed = deltas[:period+1]
    up = seed[seed >= 0].sum()/period
    down = -seed[seed < 0].sum()/period
    rs = up/down if down != 0 else 0
    rsi = np.zeros_like(prices)
    rsi[:period] = 100. - 100./(1. + rs)
    
    for i in range(period, len(prices)):
        delta = deltas[i-1]
        if delta > 0:
            upval = delta
            downval = 0.
        else:
            upval = 0.
            downval = -delta
        
        up = (up*(period-1) + upval)/period
        down = (down*(period-1) + downval)/period
        rs = up/down if down != 0 else 0
        rsi[i] = 100. - 100./(1. + rs)
    
    return rsi

def simulate_trade(entry_price, direction, h1_data, entry_idx, pip_mult=0.01):
    """
    Simulate a trade from entry point
    Returns: (result, exit_price, bars_to_exit, pips)
    """
    tp_distance = TP_PIPS * pip_mult
    sl_distance = SL_PIPS * pip_mult
    
    if direction == 'LONG':
        tp_price = entry_price + tp_distance
        sl_price = entry_price - sl_distance
    else:  # SHORT
        tp_price = entry_price - tp_distance
        sl_price = entry_price + tp_distance
    
    # Simulate trade
    for i in range(entry_idx, len(h1_data)):
        high = h1_data['BidHigh'][i]
        low = h1_data['BidLow'][i]
        close = h1_data['BidClose'][i]
        
        if direction == 'LONG':
            # Check if TP hit
            if high >= tp_price:
                return 'WIN', tp_price, i - entry_idx, TP_PIPS
            # Check if SL hit
            if low <= sl_price:
                return 'LOSS', sl_price, i - entry_idx, -SL_PIPS
        else:  # SHORT
            # Check if TP hit
            if low <= tp_price:
                return 'WIN', tp_price, i - entry_idx, TP_PIPS
            # Check if SL hit
            if high >= sl_price:
                return 'LOSS', sl_price, i - entry_idx, -SL_PIPS
    
    # Trade still open
    current_price = h1_data['BidClose'][-1]
    pips = (entry_price - current_price) / pip_mult if direction == 'SHORT' else (current_price - entry_price) / pip_mult
    return 'OPEN', current_price, len(h1_data) - entry_idx, pips

def analyze_missed_signal(fx, instrument, signal_time, signal_rsi, signal_price, direction):
    """Analyze a specific missed signal"""
    print(f"\n{'='*60}")
    print(f"ANALYZING MISSED SIGNAL: {instrument}")
    print(f"{'='*60}")
    print(f"Signal Time: {signal_time}")
    print(f"Signal RSI: {signal_rsi:.1f}")
    print(f"Signal Price: {signal_price:.5f}")
    print(f"Direction: {direction}")
    
    # Get H1 data from signal time to now
    end_time = datetime.now()
    start_time = signal_time - timedelta(hours=5)  # Get some data before signal
    
    h1_data = fx.get_history(instrument, 'H1', start_time, end_time)
    
    if len(h1_data) == 0:
        print("ERROR: No data available")
        return None
    
    # Find the bar closest to signal time
    signal_idx = None
    for i in range(len(h1_data)):
        bar_time = pd.Timestamp(h1_data['Date'][i])
        if bar_time >= signal_time:
            signal_idx = i
            break
    
    if signal_idx is None:
        print("ERROR: Could not find signal bar")
        return None
    
    # Get entry price (use the close of the signal bar)
    entry_price = h1_data['BidClose'][signal_idx]
    print(f"\nEntry Price: {entry_price:.5f}")
    
    # Calculate TP and SL
    pip_mult = 0.01 if 'JPY' in instrument else 0.0001
    tp_price = entry_price - (TP_PIPS * pip_mult) if direction == 'SHORT' else entry_price + (TP_PIPS * pip_mult)
    sl_price = entry_price + (SL_PIPS * pip_mult) if direction == 'SHORT' else entry_price - (SL_PIPS * pip_mult)
    
    print(f"Take Profit: {tp_price:.5f} (+{TP_PIPS} pips)")
    print(f"Stop Loss: {sl_price:.5f} (-{SL_PIPS} pips)")
    
    # Simulate trade
    result, exit_price, bars, pips = simulate_trade(entry_price, direction, h1_data, signal_idx, pip_mult)
    
    print(f"\n{'='*60}")
    print(f"TRADE SIMULATION RESULT")
    print(f"{'='*60}")
    print(f"Result: {result}")
    print(f"Exit Price: {exit_price:.5f}")
    print(f"Bars to Exit: {bars}")
    print(f"Pips: {pips:+.1f}")
    
    if result == 'WIN':
        print(f"✅ WINNER - TP hit after {bars} bars")
    elif result == 'LOSS':
        print(f"❌ LOSER - SL hit after {bars} bars")
    else:
        print(f"⏸️ STILL OPEN - Current P/L: {pips:+.1f} pips")
    
    # Show price path
    print(f"\nPrice Path (first 10 bars after entry):")
    for i in range(signal_idx, min(signal_idx + 10, len(h1_data))):
        bar_time = pd.Timestamp(h1_data['Date'][i])
        high = h1_data['BidHigh'][i]
        low = h1_data['BidLow'][i]
        close = h1_data['BidClose'][i]
        
        # Check if TP or SL was hit in this bar
        hit = ""
        if direction == 'SHORT':
            if low <= tp_price:
                hit = " ← TP HIT!"
            elif high >= sl_price:
                hit = " ← SL HIT!"
        else:
            if high >= tp_price:
                hit = " ← TP HIT!"
            elif low <= sl_price:
                hit = " ← SL HIT!"
        
        print(f"  {bar_time}: H={high:.5f} L={low:.5f} C={close:.5f}{hit}")
    
    return {
        'instrument': instrument,
        'signal_time': signal_time,
        'entry_price': entry_price,
        'direction': direction,
        'result': result,
        'exit_price': exit_price,
        'bars': bars,
        'pips': pips
    }

def main():
    print("="*60)
    print("MISSED SIGNAL VERIFICATION")
    print(f"Time: {datetime.now()}")
    print("="*60)
    
    with ForexConnect() as fx:
        print(f"\nConnecting to FXCM...")
        fx.login(USER_ID, PASSWORD, URL, CONNECTION)
        print(f"Connected!")
        
        # Define missed signals to analyze
        missed_signals = [
            # AUD/JPY SHORT - Current signal (blocked by session filter)
            {
                'instrument': 'AUD/JPY',
                'signal_time': datetime.now() - timedelta(hours=2),  # 2 hours ago
                'signal_rsi': 73.79,
                'signal_price': 113.79150,
                'direction': 'SHORT'
            },
            # GBP/JPY SHORT - 27 bars ago (RSI 71.1)
            {
                'instrument': 'GBP/JPY',
                'signal_time': datetime.now() - timedelta(hours=27),  # 27 hours ago
                'signal_rsi': 71.1,
                'signal_price': 215.63300,
                'direction': 'SHORT'
            },
            # GBP/JPY SHORT - 26 bars ago (RSI 73.7)
            {
                'instrument': 'GBP/JPY',
                'signal_time': datetime.now() - timedelta(hours=26),  # 26 hours ago
                'signal_rsi': 73.7,
                'signal_price': 215.76000,
                'direction': 'SHORT'
            }
        ]
        
        results = []
        for signal in missed_signals:
            try:
                result = analyze_missed_signal(
                    fx,
                    signal['instrument'],
                    signal['signal_time'],
                    signal['signal_rsi'],
                    signal['signal_price'],
                    signal['direction']
                )
                if result:
                    results.append(result)
            except Exception as e:
                print(f"\nERROR analyzing {signal['instrument']}: {e}")
                import traceback
                traceback.print_exc()
        
        # Summary
        print(f"\n{'='*60}")
        print("SUMMARY - MISSED SIGNALS VERIFICATION")
        print("="*60)
        
        wins = 0
        losses = 0
        total_pips = 0
        
        for r in results:
            print(f"\n{r['instrument']} {r['direction']}:")
            print(f"  Entry: {r['entry_price']:.5f}")
            print(f"  Result: {r['result']}")
            print(f"  Pips: {r['pips']:+.1f}")
            
            if r['result'] == 'WIN':
                wins += 1
            elif r['result'] == 'LOSS':
                losses += 1
            total_pips += r['pips']
        
        print(f"\n{'='*60}")
        print("FINAL VERDICT")
        print("="*60)
        print(f"Total Signals: {len(results)}")
        print(f"Wins: {wins}")
        print(f"Losses: {losses}")
        print(f"Win Rate: {(wins/len(results)*100) if results else 0:.1f}%")
        print(f"Total Pips: {total_pips:+.1f}")
        
        if total_pips > 0:
            print(f"\n✅ MISSED SIGNALS WOULD HAVE BEEN PROFITABLE!")
            print(f"   We missed out on {total_pips:+.1f} pips")
        elif total_pips < 0:
            print(f"\n❌ MISSED SIGNALS WOULD HAVE BEEN UNPROFITABLE")
            print(f"   We avoided {abs(total_pips):.1f} pips loss")
        else:
            print(f"\n⚪ MISSED SIGNALS WOULD HAVE BEEN BREAK-EVEN")
        
        fx.logout()

if __name__ == '__main__':
    main()
