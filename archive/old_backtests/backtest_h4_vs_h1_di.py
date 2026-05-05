#!/usr/bin/env python3
"""
Backtest: H4 DI vs H1 DI for Trend Direction
=============================================

This backtest compares:
1. Current strategy: H4 DI for trend direction
2. Proposed fix: H1 DI for trend direction

Expected outcome: H1 DI should have higher win rate
"""

import argparse
import sys
import os
from datetime import datetime, timedelta
import pandas as pd
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from forexconnect import ForexConnect, fxcorepy

PAIRS_CONFIG = {
    'EUR/JPY': {'pip_mult': 0.01},
    'GBP/JPY': {'pip_mult': 0.01},
    'AUD/JPY': {'pip_mult': 0.01},
    'USD/JPY': {'pip_mult': 0.01},
}

RSI_PERIOD = 14
RSI_OVERSOLD = 30
RSI_OVERBOUGHT = 70
TP_PIPS = 20
SL_PIPS = 20
ADX_STRONG_TREND = 40
ADX_RANGE = 25
LEVEL_DISTANCE_PIPS = 25


def calculate_rsi(df, period=14):
    """Calculate RSI"""
    delta = df['Close'].diff()
    gain = delta.where(delta > 0, 0).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss
    df['RSI'] = 100 - (100 / (1 + rs))
    return df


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


def backtest_strategy(instrument, days=90, use_h1_di=False):
    """
    Backtest strategy with either H4 or H1 DI for trend direction.
    
    Args:
        instrument: Currency pair
        days: Number of days to backtest
        use_h1_di: If True, use H1 DI for trend direction. If False, use H4 DI.
    
    Returns:
        dict with backtest results
    """
    strategy_name = "H1 DI (PROPOSED FIX)" if use_h1_di else "H4 DI (CURRENT)"
    
    print(f"\n{'='*60}")
    print(f"BACKTEST: {strategy_name}")
    print(f"Instrument: {instrument}")
    print(f"Days: {days}")
    print(f"{'='*60}\n")
    
    pip_mult = PAIRS_CONFIG.get(instrument, {}).get('pip_mult', 0.0001)
    
    # Get historical data
    end_date = datetime.now()
    start_date = end_date - timedelta(days=days)
    
    print(f"Fetching data from {start_date.date()} to {end_date.date()}...")
    
    with ForexConnect() as fx:
        fx.login(os.environ.get('FXCM_USER_ID', 'D103537483'),
                 os.environ.get('FXCM_PASSWORD', 'gUy7p'),
                 os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp'),
                 os.environ.get('FXCM_CONNECTION', 'Demo'))
        
        # Get H4 data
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
        
        # Get H1 data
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
    
    if df_h4 is None or len(df_h4) < 100:
        print(f"ERROR: Not enough H4 data (got {len(df_h4) if df_h4 is not None else 0} bars)")
        return None
    
    if df_h1 is None or len(df_h1) < 100:
        print(f"ERROR: Not enough H1 data (got {len(df_h1) if df_h1 is not None else 0} bars)")
        return None
    
    print(f"Got {len(df_h4)} H4 bars, {len(df_h1)} H1 bars")
    
    # Calculate indicators
    df_h4 = calculate_rsi(df_h4, RSI_PERIOD)
    df_h4 = calculate_adx(df_h4, 14)
    
    df_h1 = calculate_rsi(df_h1, RSI_PERIOD)
    df_h1 = calculate_adx(df_h1, 14)
    
    # Track trades
    trades = []
    wins = 0
    losses = 0
    total_pips = 0
    
    # Iterate through H4 bars
    print("\nRunning backtest...")
    
    for i in range(50, len(df_h4) - 2):
        h4_bar = df_h4.iloc[i]
        h4_next = df_h4.iloc[i+1:i+3]
        
        # Get H4 indicators
        h4_adx = h4_bar.get('ADX', 0)
        h4_plus_di = h4_bar.get('PLUS_DI', 0)
        h4_minus_di = h4_bar.get('MINUS_DI', 0)
        
        if pd.isna(h4_adx) or pd.isna(h4_plus_di) or pd.isna(h4_minus_di):
            continue
        
        # Determine regime from H4 ADX
        if h4_adx >= ADX_STRONG_TREND:
            regime = 'TREND'
        elif h4_adx <= ADX_RANGE:
            regime = 'RANGE'
        else:
            continue
        
        # Determine trend direction
        if use_h1_di:
            # PROPOSED FIX: Use H1 DI for trend direction
            # Find corresponding H1 bar
            h4_time = df_h4.index[i]
            h1_bars = df_h1[df_h1.index <= h4_time]
            
            if len(h1_bars) < 20:
                continue
            
            h1_bar = h1_bars.iloc[-1]
            h1_plus_di = h1_bar.get('PLUS_DI', 0)
            h1_minus_di = h1_bar.get('MINUS_DI', 0)
            
            if pd.isna(h1_plus_di) or pd.isna(h1_minus_di):
                continue
            
            trend_direction = 'UP' if h1_plus_di > h1_minus_di else 'DOWN'
            trend_source = 'H1'
        else:
            # CURRENT: Use H4 DI for trend direction
            trend_direction = 'UP' if h4_plus_di > h4_minus_di else 'DOWN'
            trend_source = 'H4'
        
        # Find levels
        support, resistance = find_swing_levels(df_h4.iloc[:i])
        
        current_price = h4_bar['Close']
        
        # Get H1 RSI for entry timing
        h4_time = df_h4.index[i]
        h1_bars = df_h1[df_h1.index <= h4_time]
        
        if len(h1_bars) < 20:
            continue
        
        h1_rsi = h1_bars.iloc[-1].get('RSI', 50)
        
        if pd.isna(h1_rsi):
            continue
        
        # Check for signals
        signal = None
        entry_level = None
        
        # TREND MODE
        if regime == 'TREND':
            if trend_direction == 'UP':
                for s in support:
                    dist = (current_price - s) / pip_mult
                    if 0 <= dist <= LEVEL_DISTANCE_PIPS:
                        signal = 'LONG'
                        entry_level = s
                        break
            elif trend_direction == 'DOWN':
                for r in resistance:
                    dist = (r - current_price) / pip_mult
                    if 0 <= dist <= LEVEL_DISTANCE_PIPS:
                        signal = 'SHORT'
                        entry_level = r
                        break
        
        # RANGE MODE
        elif regime == 'RANGE':
            if h1_rsi > RSI_OVERBOUGHT:
                for r in resistance:
                    dist = (r - current_price) / pip_mult
                    if 0 <= dist <= LEVEL_DISTANCE_PIPS:
                        signal = 'SHORT'
                        entry_level = r
                        break
            elif h1_rsi < RSI_OVERSOLD:
                for s in support:
                    dist = (current_price - s) / pip_mult
                    if 0 <= dist <= LEVEL_DISTANCE_PIPS:
                        signal = 'LONG'
                        entry_level = s
                        break
        
        if signal:
            # Simulate trade
            outcome, pips = simulate_trade(
                current_price, signal, h4_next, TP_PIPS, SL_PIPS, pip_mult
            )
            
            # Record trade
            trade = {
                'time': df_h4.index[i],
                'direction': signal,
                'entry_price': current_price,
                'trend_source': trend_source,
                'trend_direction': trend_direction,
                'h4_plus_di': h4_plus_di,
                'h4_minus_di': h4_minus_di,
                'h1_plus_di': h1_plus_di if use_h1_di else None,
                'h1_minus_di': h1_minus_di if use_h1_di else None,
                'h4_adx': h4_adx,
                'h1_rsi': h1_rsi,
                'regime': regime,
                'outcome': outcome,
                'pips': pips
            }
            
            trades.append(trade)
            
            if outcome == 'TP':
                wins += 1
            elif outcome == 'SL':
                losses += 1
            
            total_pips += pips
    
    # Calculate statistics
    total_trades = wins + losses
    win_rate = (wins / total_trades * 100) if total_trades > 0 else 0
    avg_pips = total_pips / total_trades if total_trades > 0 else 0
    
    print(f"\n{'='*60}")
    print(f"RESULTS: {strategy_name}")
    print(f"{'='*60}")
    print(f"\nTotal Trades: {total_trades}")
    print(f"Wins: {wins}")
    print(f"Losses: {losses}")
    print(f"Win Rate: {win_rate:.1f}%")
    print(f"Total Pips: {total_pips:.1f}")
    print(f"Average Pips/Trade: {avg_pips:.1f}")
    
    return {
        'strategy': strategy_name,
        'instrument': instrument,
        'days': days,
        'total_trades': total_trades,
        'wins': wins,
        'losses': losses,
        'win_rate': win_rate,
        'total_pips': total_pips,
        'avg_pips': avg_pips,
        'trades': trades
    }


def compare_strategies(instrument, days=90):
    """Compare H4 DI vs H1 DI strategies"""
    print(f"\n{'#'*80}")
    print(f"# COMPARING STRATEGIES FOR {instrument}")
    print(f"{'#'*80}")
    
    # Test current strategy (H4 DI)
    results_h4 = backtest_strategy(instrument, days, use_h1_di=False)
    
    # Test proposed fix (H1 DI)
    results_h1 = backtest_strategy(instrument, days, use_h1_di=True)
    
    # Compare results
    print(f"\n{'='*80}")
    print(f"COMPARISON SUMMARY: {instrument}")
    print(f"{'='*80}")
    
    if results_h4 and results_h1:
        print(f"\n{'Metric':<20} {'H4 DI (Current)':<20} {'H1 DI (Proposed)':<20} {'Difference':<20}")
        print("-" * 80)
        
        wr_diff = results_h1['win_rate'] - results_h4['win_rate']
        pips_diff = results_h1['total_pips'] - results_h4['total_pips']
        
        print(f"{'Win Rate':<20} {results_h4['win_rate']:.1f}%{'':<15} {results_h1['win_rate']:.1f}%{'':<15} {wr_diff:+.1f}%")
        print(f"{'Total Pips':<20} {results_h4['total_pips']:.1f}{'':<15} {results_h1['total_pips']:.1f}{'':<15} {pips_diff:+.1f}")
        print(f"{'Total Trades':<20} {results_h4['total_trades']:<20} {results_h1['total_trades']:<20}")
        print(f"{'Wins':<20} {results_h4['wins']:<20} {results_h1['wins']:<20}")
        print(f"{'Losses':<20} {results_h4['losses']:<20} {results_h1['losses']:<20}")
        
        # Recommendation
        print(f"\n{'='*80}")
        print("RECOMMENDATION")
        print(f"{'='*80}")
        
        if results_h1['win_rate'] > results_h4['win_rate'] + 5:
            print(f"\n✅ H1 DI is BETTER than H4 DI")
            print(f"   Win Rate Improvement: +{wr_diff:.1f}%")
            print(f"   Pips Improvement: +{pips_diff:.1f} pips")
            print(f"\n   RECOMMENDATION: Switch to H1 DI for trend direction")
        elif results_h4['win_rate'] > results_h1['win_rate'] + 5:
            print(f"\n❌ H4 DI is BETTER than H1 DI")
            print(f"   Win Rate Difference: {wr_diff:.1f}%")
            print(f"\n   RECOMMENDATION: Keep H4 DI for trend direction")
        else:
            print(f"\n⚠️  No significant difference between H4 DI and H1 DI")
            print(f"   Win Rate Difference: {wr_diff:.1f}%")
            print(f"\n   RECOMMENDATION: Either strategy is acceptable")
    
    return results_h4, results_h1


def main():
    parser = argparse.ArgumentParser(description='Backtest H4 DI vs H1 DI')
    parser.add_argument('--instrument', type=str, default='GBP/JPY', help='Instrument to test')
    parser.add_argument('--days', type=int, default=90, help='Number of days to backtest')
    
    args = parser.parse_args()
    
    compare_strategies(args.instrument, args.days)


if __name__ == '__main__':
    main()
