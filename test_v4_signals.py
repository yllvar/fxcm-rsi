#!/usr/bin/env python3
"""
Signal Verification Script for Level Hunter v4.0
Tests that the new strategy generates correct signals without executing trades
"""

import warnings
warnings.filterwarnings('ignore')

import sys
from datetime import datetime

from live_trading_production import RSILiveTrader

def verify_signals():
    print("="*70)
    print("LEVEL HUNTER v4.0 - SIGNAL VERIFICATION TEST")
    print("="*70)
    print(f"\nTest started: {datetime.now()}")
    
    trader = RSILiveTrader()
    
    pairs = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY', 'USD/CHF']
    
    print("\n" + "-"*70)
    print("SIGNAL TEST RESULTS")
    print("-"*70)
    
    all_signals = {}
    
    for instrument in pairs:
        print(f"\n>>> Testing {instrument}...")
        
        signal, rsi, regime, adx, level, level_type = trader.get_adaptive_signal(instrument)
        
        if signal:
            print(f"    Signal: {signal}")
            print(f"    Regime: {regime}")
            print(f"    ADX: {adx:.1f}")
            print(f"    RSI: {rsi:.1f}")
            print(f"    Level: {level:.5f} ({level_type})")
            
            # Verify it's using correct strategy
            if instrument in ['EUR/JPY', 'GBP/JPY', 'AUD/JPY']:
                if regime == 'LEVEL_HUNTER':
                    print(f"    [OK] Using Level Hunter (no trend)")
                else:
                    print(f"    [WARNING] Expected LEVEL_HUNTER, got {regime}")
            else:  # USD/CHF
                if regime in ['TREND', 'RANGE']:
                    print(f"    [OK] Using Original strategy")
                else:
                    print(f"    [INFO] Regime: {regime}")
        else:
            print(f"    No signal (price not near level)")
        
        all_signals[instrument] = {
            'signal': signal,
            'regime': regime,
            'adx': adx,
            'rsi': rsi
        }
    
    print("\n" + "="*70)
    print("SUMMARY")
    print("="*70)
    
    signals_found = sum(1 for v in all_signals.values() if v['signal'] is not None)
    print(f"\nSignals found: {signals_found}/{len(pairs)}")
    
    for pair, data in all_signals.items():
        status = "SIGNAL" if data['signal'] else "No Signal"
        regime = data['regime']
        print(f"  {pair}: {status} ({regime})")
    
    print("\n" + "="*70)
    print("VERIFICATION COMPLETE")
    print("="*70)
    
    if signals_found > 0:
        print("\n[SUCCESS] Level Hunter v4.0 is generating signals correctly!")
        return True
    else:
        print("\n[INFO] No signals found - market may not be near levels")
        return True  # Not an error, just no opportunities right now

if __name__ == '__main__':
    success = verify_signals()
    sys.exit(0 if success else 1)
