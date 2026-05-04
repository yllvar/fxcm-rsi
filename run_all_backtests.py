#!/usr/bin/env python3
"""
Master Backtest Script
======================

Runs all 4 phases of the backtest investigation and generates a comprehensive report.

Phases:
1. RSI Filter - Test RSI neutral vs extreme signals
2. DI Verification - Test DI match vs mismatch
3. Entry Distance - Test optimal entry distance
4. Price Action - Test bounce confirmation

Usage:
    python run_all_backtests.py --pairs EUR/JPY GBP/JPY AUD/JPY --days 90
"""

import argparse
import sys
import os
from datetime import datetime
import json

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from backtest_rsi_filter import backtest_rsi_filter
from backtest_di_verification import backtest_di_verification
from backtest_entry_distance import backtest_entry_distance
from backtest_price_action import backtest_price_action


def run_all_backtests(pairs, days=90):
    """
    Run all 4 backtest phases for all pairs.
    
    Returns:
        dict with all results
    """
    print("\n" + "="*60)
    print("COMPREHENSIVE BACKTEST INVESTIGATION")
    print("="*60)
    print(f"Pairs: {pairs}")
    print(f"Days: {days}")
    print(f"Started: {datetime.now()}")
    print("="*60 + "\n")
    
    all_results = {}
    
    for pair in pairs:
        print(f"\n{'#'*60}")
        print(f"# TESTING: {pair}")
        print(f"{'#'*60}\n")
        
        pair_results = {}
        
        # Phase 1: RSI Filter
        print("\n" + "-"*60)
        print("PHASE 1: RSI FILTER")
        print("-"*60)
        try:
            rsi_results = backtest_rsi_filter(pair, days)
            pair_results['rsi_filter'] = rsi_results
        except Exception as e:
            print(f"ERROR in RSI filter: {e}")
            pair_results['rsi_filter'] = None
        
        # Phase 2: DI Verification
        print("\n" + "-"*60)
        print("PHASE 2: DI VERIFICATION")
        print("-"*60)
        try:
            di_results = backtest_di_verification(pair, days)
            pair_results['di_verification'] = di_results
        except Exception as e:
            print(f"ERROR in DI verification: {e}")
            pair_results['di_verification'] = None
        
        # Phase 3: Entry Distance
        print("\n" + "-"*60)
        print("PHASE 3: ENTRY DISTANCE")
        print("-"*60)
        try:
            distance_results = backtest_entry_distance(pair, days)
            pair_results['entry_distance'] = distance_results
        except Exception as e:
            print(f"ERROR in entry distance: {e}")
            pair_results['entry_distance'] = None
        
        # Phase 4: Price Action
        print("\n" + "-"*60)
        print("PHASE 4: PRICE ACTION")
        print("-"*60)
        try:
            price_action_results = backtest_price_action(pair, days)
            pair_results['price_action'] = price_action_results
        except Exception as e:
            print(f"ERROR in price action: {e}")
            pair_results['price_action'] = None
        
        all_results[pair] = pair_results
    
    # Generate comprehensive report
    print("\n" + "="*60)
    print("COMPREHENSIVE REPORT")
    print("="*60)
    
    generate_report(all_results)
    
    return all_results


def generate_report(results):
    """Generate comprehensive report from all backtest results"""
    
    print("\n" + "="*60)
    print("FINAL RECOMMENDATIONS")
    print("="*60)
    
    recommendations = []
    
    for pair, pair_results in results.items():
        print(f"\n{pair}:")
        
        # RSI Filter Recommendation
        if pair_results.get('rsi_filter'):
            rsi_data = pair_results['rsi_filter']
            neutral = rsi_data.get('neutral', {})
            if neutral.get('trades'):
                neutral_wr = (neutral.get('wins', 0) / len(neutral['trades']) * 100) if neutral['trades'] else 0
                if neutral_wr < 40:
                    print(f"  ⚠️  RSI Filter: Neutral has {neutral_wr:.1f}% WR - FILTER RECOMMENDED")
                    recommendations.append(f"{pair}: Add RSI filter (skip RSI 40-60)")
                else:
                    print(f"  ✅ RSI Filter: Neutral has {neutral_wr:.1f}% WR - NO FILTER NEEDED")
        
        # DI Verification Recommendation
        if pair_results.get('di_verification'):
            di_data = pair_results['di_verification']
            match = di_data.get('match', {})
            mismatch = di_data.get('mismatch', {})
            
            if match.get('trades') and mismatch.get('trades'):
                match_wr = (match.get('wins', 0) / len(match['trades']) * 100) if match['trades'] else 0
                mismatch_wr = (mismatch.get('wins', 0) / len(mismatch['trades']) * 100) if mismatch['trades'] else 0
                
                if match_wr > mismatch_wr + 10:
                    print(f"  ⚠️  DI Verification: Match {match_wr:.1f}% vs Mismatch {mismatch_wr:.1f}% - VERIFICATION RECOMMENDED")
                    recommendations.append(f"{pair}: Add DI verification")
                else:
                    print(f"  ✅ DI Verification: Match {match_wr:.1f}% vs Mismatch {mismatch_wr:.1f}% - NO VERIFICATION NEEDED")
        
        # Entry Distance Recommendation
        if pair_results.get('entry_distance'):
            dist_data = pair_results['entry_distance']
            close_categories = ['0-5', '5-10', '10-15']
            far_categories = ['15-20', '20-25']
            
            close_trades = []
            far_trades = []
            
            for cat in close_categories:
                if dist_data.get(cat, {}).get('trades'):
                    close_trades.extend(dist_data[cat]['trades'])
            
            for cat in far_categories:
                if dist_data.get(cat, {}).get('trades'):
                    far_trades.extend(dist_data[cat]['trades'])
            
            if close_trades and far_trades:
                close_wr = sum(1 for t in close_trades if t['outcome'] == 'TP') / len(close_trades) * 100
                far_wr = sum(1 for t in far_trades if t['outcome'] == 'TP') / len(far_trades) * 100
                
                if close_wr > far_wr + 10:
                    print(f"  ⚠️  Entry Distance: Close {close_wr:.1f}% vs Far {far_wr:.1f}% - TIGHTEN TO 15 PIPS")
                    recommendations.append(f"{pair}: Tighten LEVEL_DISTANCE_PIPS to 15")
                else:
                    print(f"  ✅ Entry Distance: Close {close_wr:.1f}% vs Far {far_wr:.1f}% - KEEP CURRENT")
        
        # Price Action Recommendation
        if pair_results.get('price_action'):
            pa_data = pair_results['price_action']
            bounce = pa_data.get('bounce_confirmed', {})
            no_bounce = pa_data.get('no_touch', {})
            
            if bounce.get('trades') and no_bounce.get('trades'):
                bounce_wr = (bounce.get('wins', 0) / len(bounce['trades']) * 100) if bounce['trades'] else 0
                no_bounce_wr = (no_bounce.get('wins', 0) / len(no_bounce['trades']) * 100) if no_bounce['trades'] else 0
                
                if bounce_wr > no_bounce_wr + 10:
                    print(f"  ⚠️  Price Action: Bounce {bounce_wr:.1f}% vs No Bounce {no_bounce_wr:.1f}% - ADD FILTER")
                    recommendations.append(f"{pair}: Add price action filter")
                else:
                    print(f"  ✅ Price Action: Bounce {bounce_wr:.1f}% vs No Bounce {no_bounce_wr:.1f}% - NO FILTER NEEDED")
    
    # Summary
    print("\n" + "="*60)
    print("SUMMARY OF RECOMMENDATIONS")
    print("="*60)
    
    if recommendations:
        print(f"\nTotal Recommendations: {len(recommendations)}")
        for i, rec in enumerate(recommendations, 1):
            print(f"{i}. {rec}")
    else:
        print("\nNo major changes recommended - current strategy is performing well.")
    
    print("\n" + "="*60)
    print("NEXT STEPS")
    print("="*60)
    print("\n1. Review recommendations above")
    print("2. Implement changes in live_trading_production.py")
    print("3. Test changes in demo account")
    print("4. Deploy to Railway if successful")
    print("5. Monitor performance for 1-2 days")
    print("\n" + "="*60)


def main():
    parser = argparse.ArgumentParser(description='Run all backtest phases')
    parser.add_argument('--pairs', nargs='+', default=['EUR/JPY', 'GBP/JPY', 'AUD/JPY'], help='Pairs to test')
    parser.add_argument('--days', type=int, default=90, help='Number of days to backtest')
    
    args = parser.parse_args()
    
    run_all_backtests(args.pairs, args.days)


if __name__ == '__main__':
    main()
