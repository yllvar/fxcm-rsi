#!/usr/bin/env python3
"""
Analyze H4 vs H1 DI Disagreement
=================================

This script specifically analyzes trades where H4 DI and H1 DI disagree,
to see which one is more accurate.
"""

import os
import sys
from datetime import datetime, timedelta
import pandas as pd
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from forexconnect import ForexConnect, fxcorepy

PAIRS_CONFIG = {
    'EUR/JPY': {'pip_mult': 0.01},
    'GBP/JPY': {'pip_mult': 0.01},
    'AUD/JPY': {'pip_mult': 0.01},
}

TP_PIPS = 20
SL_PIPS = 20
ADX_STRONG_TREND = 40
ADX_RANGE = 25
LEVEL_DISTANCE_PIPS = 25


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


def find_swing_levels(df, lookback=10):
    """Find swing highs and lows"""
    if df is None or len(df) < lookback * 2:
        return [], []
    
    highs = df['High'].values
    lows = df['Low'].values
    
    support = []
    resistance = []
    
    for i in range(lookback, len(df) - lookback):
        if all(highs[i] >= highs[i-j] for j in range(1, lookback+1)) and \
           all(highs[i] >= highs[i+j] for j in range(1, lookback+1)):
            resistance.append(highs[i])
        
        if all(lows[i] <= lows[i-j] for j in range(1, lookback+1)) and \
           all(lows[i] <= lows[i+j] for j in range(1, lookback+1)):
            support.append(lows[i])
    
    return support, resistance


def simulate_trade(entry_price, direction, df_future, tp_pips, sl_pips, pip_mult):
    """Simulate a trade and return outcome"""
    if direction == 'LONG':
        tp_price = entry_price + (tp_pips * pip_mult)
        sl_price = entry_price - (sl_pips * pip_mult)
    else:
        tp_price = entry_price - (tp_pips * pip_mult)
        sl_price = entry_price + (sl_pips * pip_mult)
    
    for i, row in df_future.iterrows():
        if direction == 'LONG':
            if row['High'] >= tp_price:
                return 'TP', tp_pips
            elif row['Low'] <= sl_price:
                return 'SL', -sl_pips
        else:
            if row['Low'] <= tp_price:
                return 'TP', tp_pips
            elif row['High'] >= sl_price:
                return 'SL', -sl_pips
    
    return 'OPEN', 0


def analyze_disagreement(instrument, days=90):
    """Analyze trades where H4 and H1 DI disagree"""
    print(f"\n{'='*80}")
    print(f"ANALYZING H4 vs H1 DI DISAGREEMENT: {instrument}")
    print(f"{'='*80}")
    
    pip_mult = PAIRS_CONFIG.get(instrument, {}).get('pip_mult', 0.0001)
    
    # Get historical data
    end_date = datetime.now()
    start_date = end_date - timedelta(days=days)
    
    with ForexConnect() as fx:
        fx.login(os.environ.get('FXCM_USER_ID', 'D103537483'),
                 os.environ.get('FXCM_PASSWORD', 'gUy7p'),
                 os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp'),
                 os.environ.get('FXCM_CONNECTION', 'Demo'))
        
        history_h4 = fx.get_history(instrument, 'H4', start_date, end_date)
        df_h4 = pd.DataFrame(history_h4)
        df_h4['datetime'] = pd.to_datetime(df_h4['Date'])
        df_h4.set_index('datetime', inplace=True)
        df_h4 = df_h4.sort_index()
        df_h4 = df_h4.rename(columns={
            'BidClose': 'Close',
            'BidOpen': 'Open',
            'BidHigh': 'High',
            'BidLow': 'Low'
        })
        
        history_h1 = fx.get_history(instrument, 'H1', start_date, end_date)
        df_h1 = pd.DataFrame(history_h1)
        df_h1['datetime'] = pd.to_datetime(df_h1['Date'])
        df_h1.set_index('datetime', inplace=True)
        df_h1 = df_h1.sort_index()
        df_h1 = df_h1.rename(columns={
            'BidClose': 'Close',
            'BidOpen': 'Open',
            'BidHigh': 'High',
            'BidLow': 'Low'
        })
        
        fx.logout()
    
    # Calculate indicators
    df_h4 = calculate_adx(df_h4, 14)
    df_h1 = calculate_adx(df_h1, 14)
    
    # Track trades
    agree_trades = []
    disagree_trades = []
    
    # Iterate through H4 bars
    for i in range(50, len(df_h4) - 2):
        h4_bar = df_h4.iloc[i]
        h4_next = df_h4.iloc[i+1:i+3]
        
        h4_adx = h4_bar.get('ADX', 0)
        h4_plus_di = h4_bar.get('PLUS_DI', 0)
        h4_minus_di = h4_bar.get('MINUS_DI', 0)
        
        if pd.isna(h4_adx) or pd.isna(h4_plus_di) or pd.isna(h4_minus_di):
            continue
        
        # Determine regime
        if h4_adx >= ADX_STRONG_TREND:
            regime = 'TREND'
        elif h4_adx <= ADX_RANGE:
            regime = 'RANGE'
        else:
            continue
        
        # Get H1 DI
        h4_time = df_h4.index[i]
        h1_bars = df_h1[df_h1.index <= h4_time]
        
        if len(h1_bars) < 20:
            continue
        
        h1_bar = h1_bars.iloc[-1]
        h1_plus_di = h1_bar.get('PLUS_DI', 0)
        h1_minus_di = h1_bar.get('MINUS_DI', 0)
        
        if pd.isna(h1_plus_di) or pd.isna(h1_minus_di):
            continue
        
        # Determine trends
        h4_trend = 'UP' if h4_plus_di > h4_minus_di else 'DOWN'
        h1_trend = 'UP' if h1_plus_di > h1_minus_di else 'DOWN'
        
        # Check for disagreement
        disagree = h4_trend != h1_trend
        
        # Find levels
        support, resistance = find_swing_levels(df_h4.iloc[:i])
        current_price = h4_bar['Close']
        
        # Generate signal based on H4 trend
        signal_h4 = None
        if regime == 'TREND':
            if h4_trend == 'UP':
                for s in support:
                    dist = (current_price - s) / pip_mult
                    if 0 <= dist <= LEVEL_DISTANCE_PIPS:
                        signal_h4 = 'LONG'
                        break
            elif h4_trend == 'DOWN':
                for r in resistance:
                    dist = (r - current_price) / pip_mult
                    if 0 <= dist <= LEVEL_DISTANCE_PIPS:
                        signal_h4 = 'SHORT'
                        break
        
        if not signal_h4:
            continue
        
        # Simulate H4-based trade
        outcome_h4, pips_h4 = simulate_trade(
            current_price, signal_h4, h4_next, TP_PIPS, SL_PIPS, pip_mult
        )
        
        # Generate signal based on H1 trend
        signal_h1 = None
        if regime == 'TREND':
            if h1_trend == 'UP':
                for s in support:
                    dist = (current_price - s) / pip_mult
                    if 0 <= dist <= LEVEL_DISTANCE_PIPS:
                        signal_h1 = 'LONG'
                        break
            elif h1_trend == 'DOWN':
                for r in resistance:
                    dist = (r - current_price) / pip_mult
                    if 0 <= dist <= LEVEL_DISTANCE_PIPS:
                        signal_h1 = 'SHORT'
                        break
        
        # Simulate H1-based trade
        if signal_h1:
            outcome_h1, pips_h1 = simulate_trade(
                current_price, signal_h1, h4_next, TP_PIPS, SL_PIPS, pip_mult
            )
        else:
            outcome_h1 = 'NO_SIGNAL'
            pips_h1 = 0
        
        # Record trade
        trade = {
            'time': df_h4.index[i],
            'h4_trend': h4_trend,
            'h1_trend': h1_trend,
            'disagree': disagree,
            'signal_h4': signal_h4,
            'signal_h1': signal_h1,
            'outcome_h4': outcome_h4,
            'pips_h4': pips_h4,
            'outcome_h1': outcome_h1,
            'pips_h1': pips_h1,
            'h4_plus_di': h4_plus_di,
            'h4_minus_di': h4_minus_di,
            'h1_plus_di': h1_plus_di,
            'h1_minus_di': h1_minus_di,
        }
        
        if disagree:
            disagree_trades.append(trade)
        else:
            agree_trades.append(trade)
    
    # Analyze results
    print(f"\n{'='*80}")
    print("RESULTS")
    print(f"{'='*80}")
    
    # Agree trades
    if agree_trades:
        agree_wins = sum(1 for t in agree_trades if t['outcome_h4'] == 'TP')
        agree_total = len(agree_trades)
        agree_wr = (agree_wins / agree_total * 100) if agree_total > 0 else 0
        agree_pips = sum(t['pips_h4'] for t in agree_trades)
        
        print(f"\nWhen H4 and H1 AGREE:")
        print(f"  Trades: {agree_total}")
        print(f"  Wins: {agree_wins}")
        print(f"  Win Rate: {agree_wr:.1f}%")
        print(f"  Total Pips: {agree_pips:.1f}")
    
    # Disagree trades
    if disagree_trades:
        disagree_wins_h4 = sum(1 for t in disagree_trades if t['outcome_h4'] == 'TP')
        disagree_wins_h1 = sum(1 for t in disagree_trades if t['outcome_h1'] == 'TP')
        disagree_total = len(disagree_trades)
        disagree_wr_h4 = (disagree_wins_h4 / disagree_total * 100) if disagree_total > 0 else 0
        disagree_wr_h1 = (disagree_wins_h1 / disagree_total * 100) if disagree_total > 0 else 0
        disagree_pips_h4 = sum(t['pips_h4'] for t in disagree_trades)
        disagree_pips_h1 = sum(t['pips_h1'] for t in disagree_trades)
        
        print(f"\nWhen H4 and H1 DISAGREE:")
        print(f"  Trades: {disagree_total}")
        print(f"\n  H4-based trades:")
        print(f"    Wins: {disagree_wins_h4}")
        print(f"    Win Rate: {disagree_wr_h4:.1f}%")
        print(f"    Total Pips: {disagree_pips_h4:.1f}")
        print(f"\n  H1-based trades:")
        print(f"    Wins: {disagree_wins_h1}")
        print(f"    Win Rate: {disagree_wr_h1:.1f}%")
        print(f"    Total Pips: {disagree_pips_h1:.1f}")
        
        # Show individual disagree trades
        print(f"\n  Individual Disagree Trades:")
        for t in disagree_trades[-10:]:  # Show last 10
            print(f"    {t['time']}: H4={t['h4_trend']}, H1={t['h1_trend']}")
            print(f"      H4 signal: {t['signal_h4']} → {t['outcome_h4']} ({t['pips_h4']:+.1f} pips)")
            print(f"      H1 signal: {t['signal_h1']} → {t['outcome_h1']} ({t['pips_h1']:+.1f} pips)")
    
    # Summary
    print(f"\n{'='*80}")
    print("SUMMARY")
    print(f"{'='*80}")
    
    if disagree_trades:
        diff_wr = disagree_wr_h1 - disagree_wr_h4
        diff_pips = disagree_pips_h1 - disagree_pips_h4
        
        if diff_wr > 5:
            print(f"\n✅ When H4 and H1 disagree, H1 is BETTER")
            print(f"   Win Rate: H1={disagree_wr_h1:.1f}% vs H4={disagree_wr_h4:.1f}% (+{diff_wr:.1f}%)")
            print(f"   Pips: H1={disagree_pips_h1:.1f} vs H4={disagree_pips_h4:.1f} (+{diff_pips:.1f})")
            print(f"\n   RECOMMENDATION: Use H1 DI when they disagree")
        elif diff_wr < -5:
            print(f"\n❌ When H4 and H1 disagree, H4 is BETTER")
            print(f"   Win Rate: H4={disagree_wr_h4:.1f}% vs H1={disagree_wr_h1:.1f}% (+{-diff_wr:.1f}%)")
            print(f"   Pips: H4={disagree_pips_h4:.1f} vs H1={disagree_pips_h1:.1f} (+{-diff_pips:.1f})")
            print(f"\n   RECOMMENDATION: Use H4 DI when they disagree")
        else:
            print(f"\n⚠️  No significant difference when H4 and H1 disagree")
            print(f"   Win Rate: H4={disagree_wr_h4:.1f}% vs H1={disagree_wr_h1:.1f}%")
            print(f"\n   RECOMMENDATION: Either is acceptable, or skip trades when they disagree")
    
    return agree_trades, disagree_trades


def main():
    print("\n" + "#"*80)
    print("# H4 vs H1 DI DISAGREEMENT ANALYSIS")
    print("#"*80)
    
    for instrument in ['GBP/JPY', 'EUR/JPY', 'AUD/JPY']:
        analyze_disagreement(instrument, days=90)
    
    print("\n" + "="*80)
    print("ANALYSIS COMPLETE")
    print("="*80)


if __name__ == '__main__':
    main()
