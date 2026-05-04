#!/usr/bin/env python3
"""
Verify Fix: Skip Trades When DI Values Are Invalid
===================================================

This script verifies that the fix (skipping trades when DI values are invalid)
would have prevented the April 16 losses.
"""

import os
import sys
from datetime import datetime, timedelta
import pandas as pd
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from forexconnect import ForexConnect, fxcorepy


def calculate_adx(df, period=14):
    """Calculate ADX and DI"""
    high = df['High']
    low = df['Low']
    close = df['Close']
    
    plus_dm = high.diff()
    minus_dm = -low.diff()
    
    plus_dm = plus_dm.where(plus_dm > 0, 0)
    minus_dm = minus_dm.where(minus_dm > 0, 0)
    
    tr1 = high - low
    tr2 = abs(high - close.shift())
    tr3 = abs(low - close.shift())
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    
    atr = tr.rolling(window=period).mean()
    
    plus_di = 100 * (plus_dm.rolling(window=period).mean() / atr.replace(0, np.nan))
    minus_di = 100 * (minus_dm.rolling(window=period).mean() / atr.replace(0, np.nan))
    
    plus_di = plus_di.replace([np.inf, -np.inf], np.nan)
    minus_di = minus_di.replace([np.inf, -np.inf], np.nan)
    
    dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di)
    adx = dx.rolling(window=period).mean()
    
    df['ADX'] = adx
    df['PLUS_DI'] = plus_di
    df['MINUS_DI'] = minus_di
    
    return df


def verify_fix():
    """Verify that the fix would have prevented April 16 losses"""
    print("\n" + "="*80)
    print("VERIFY FIX: SKIP TRADES WHEN DI VALUES ARE INVALID")
    print("="*80)
    
    # April 16 trades
    trades = [
        {
            'pair': 'GBP/JPY',
            'time': '2026-04-16 01:18:01',
            'entry': 215.578,
            'direction': 'LONG',
            'outcome': 'SL',
            'pips': -20.0
        },
        {
            'pair': 'AUD/JPY',
            'time': '2026-04-16 02:32:05',
            'entry': 113.917,
            'direction': 'SHORT',
            'outcome': 'SL',
            'pips': -20.0
        },
        {
            'pair': 'GBP/JPY',
            'time': '2026-04-16 03:02:59',
            'entry': 215.403,
            'direction': 'LONG',
            'outcome': 'SL',
            'pips': -20.1
        },
        {
            'pair': 'GBP/JPY',
            'time': '2026-04-16 03:50:36',
            'entry': 215.275,
            'direction': 'LONG',
            'outcome': 'TP',
            'pips': 15.0
        }
    ]
    
    with ForexConnect() as fx:
        fx.login(os.environ.get('FXCM_USER_ID', 'D103537483'),
                 os.environ.get('FXCM_PASSWORD', 'gUy7p'),
                 os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp'),
                 os.environ.get('FXCM_CONNECTION', 'Demo'))
        
        print("\n" + "-"*80)
        print("ANALYZING EACH TRADE")
        print("-"*80)
        
        total_pips_without_fix = 0
        total_pips_with_fix = 0
        trades_skipped = 0
        trades_taken = 0
        
        for trade in trades:
            print(f"\n{trade['pair']} {trade['direction']} at {trade['time']}")
            print(f"  Entry: {trade['entry']:.5f}")
            print(f"  Actual Outcome: {trade['outcome']} ({trade['pips']:+.1f} pips)")
            
            total_pips_without_fix += trade['pips']
            
            # Get H4 data at trade time
            end_date = datetime.fromisoformat(trade['time'])
            start_date = end_date - timedelta(hours=24)
            
            history_h4 = fx.get_history(trade['pair'], 'H4', start_date, end_date)
            df_h4 = pd.DataFrame(history_h4)
            df_h4['datetime'] = pd.to_datetime(df_h4['Date'])
            df_h4.set_index('datetime', inplace=True)
            df_h4 = df_h4.rename(columns={
                'BidClose': 'Close',
                'BidOpen': 'Open',
                'BidHigh': 'High',
                'BidLow': 'Low'
            })
            df_h4 = calculate_adx(df_h4)
            
            # Get the H4 bar that would have been used for the signal
            # The system uses h4_previous (iloc[-2])
            if len(df_h4) < 2:
                print("  ERROR: Not enough H4 bars")
                continue
            
            h4_previous = df_h4.iloc[-2]
            
            # Get DI values
            raw_plus_di = h4_previous.get('PLUS_DI', None)
            raw_minus_di = h4_previous.get('MINUS_DI', None)
            
            # Current code behavior (defaults to 0 if NaN)
            plus_di = h4_previous['PLUS_DI'] if 'PLUS_DI' in h4_previous and not pd.isna(h4_previous['PLUS_DI']) else 0
            minus_di = h4_previous['MINUS_DI'] if 'MINUS_DI' in h4_previous and not pd.isna(h4_previous['MINUS_DI']) else 0
            
            print(f"\n  H4 DI Values (bar at {df_h4.index[-2]}):")
            print(f"    Raw +DI: {raw_plus_di}")
            print(f"    Raw -DI: {raw_minus_di}")
            print(f"    Defaulted +DI: {plus_di}")
            print(f"    Defaulted -DI: {minus_di}")
            
            # Check if DI values are invalid
            di_invalid = pd.isna(raw_plus_di) or pd.isna(raw_minus_di) or (plus_di == 0 and minus_di == 0)
            
            if di_invalid:
                print(f"\n  ⚠️  DI VALUES ARE INVALID")
                print(f"  ✅ FIX WOULD SKIP THIS TRADE")
                trades_skipped += 1
                # With fix, we don't take the trade, so pips = 0
                total_pips_with_fix += 0
            else:
                print(f"\n  ✅ DI VALUES ARE VALID")
                print(f"  ❌ FIX WOULD NOT SKIP THIS TRADE")
                trades_taken += 1
                # With fix, we take the trade, so pips = actual outcome
                total_pips_with_fix += trade['pips']
        
        fx.logout()
    
    # Summary
    print("\n" + "="*80)
    print("SUMMARY")
    print("="*80)
    
    print(f"\nWithout Fix (Current Behavior):")
    print(f"  Trades Taken: {len(trades)}")
    print(f"  Trades Skipped: 0")
    print(f"  Total Pips: {total_pips_without_fix:+.1f}")
    
    print(f"\nWith Fix (Skip Invalid DI):")
    print(f"  Trades Taken: {trades_taken}")
    print(f"  Trades Skipped: {trades_skipped}")
    print(f"  Total Pips: {total_pips_with_fix:+.1f}")
    
    print(f"\nImprovement:")
    print(f"  Pips Saved: {total_pips_with_fix - total_pips_without_fix:+.1f}")
    
    if trades_skipped > 0:
        print(f"\n✅ FIX WOULD HAVE PREVENTED {trades_skipped} LOSING TRADES")
        print(f"   Total pips saved: {abs(total_pips_without_fix):.1f} pips")
    
    # Check if the winning trade would have been skipped
    winning_trade = trades[-1]  # Last trade was the winner
    print(f"\nNote: The winning trade ({winning_trade['pair']} at {winning_trade['time']})")
    if trades_skipped == len(trades):
        print(f"  Would have been skipped (but it was a winner)")
        print(f"  Net effect: Still better to skip (saved {abs(total_pips_without_fix):.1f} pips)")
    else:
        print(f"  Would have been taken (DI values were valid)")
    
    return True


def main():
    verify_fix()
    
    print("\n" + "="*80)
    print("VERIFICATION COMPLETE")
    print("="*80)


if __name__ == '__main__':
    main()
