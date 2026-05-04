#!/usr/bin/env python3
"""
Market Regime Analysis
=======================
Analyzes historical data to determine regime distribution per instrument.
Regimes: Strong Trend, Weak Trend, Range, Volatile, Calm

Usage:
    python regime_analysis.py --timeframe H1 --start 2024-01-01 --end 2025-01-01
"""

import argparse
import sys
import os
from datetime import datetime, timedelta
import pandas as pd
import numpy as np

from forexconnect import ForexConnect

PAIRS_CONFIG = {
    'EUR/JPY': {'pip_mult': 0.01},
    'GBP/JPY': {'pip_mult': 0.01},
    'AUD/JPY': {'pip_mult': 0.01},
    'NZD/USD': {'pip_mult': 0.0001},
    'USD/CHF': {'pip_mult': 0.0001},
}

ADX_TREND_THRESHOLD = 25
ATR_PERIOD = 14


def calculate_adx(df, period=14):
    """Calculate ADX (Average Directional Index)"""
    high = df['High']
    low = df['Low']
    close = df['Close']
    
    plus_dm = high.diff()
    minus_dm = -low.diff()
    
    plus_dm[plus_dm < 0] = 0
    minus_dm[minus_dm < 0] = 0
    
    tr1 = high - low
    tr2 = abs(high - close.shift())
    tr3 = abs(low - close.shift())
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    
    atr = tr.rolling(window=period).mean()
    
    plus_di = 100 * (plus_dm.rolling(window=period).mean() / atr)
    minus_di = 100 * (minus_dm.rolling(window=period).mean() / atr)
    
    dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di)
    adx = dx.rolling(window=period).mean()
    
    df['ADX'] = adx
    df['PLUS_DI'] = plus_di
    df['MINUS_DI'] = minus_di
    
    return df


def calculate_atr(df, period=14):
    """Calculate ATR (Average True Range)"""
    high = df['High']
    low = df['Low']
    close = df['Close']
    
    tr1 = high - low
    tr2 = abs(high - close.shift())
    tr3 = abs(low - close.shift())
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    
    df['ATR'] = tr.rolling(window=period).mean()
    df['ATR_PCT'] = (df['ATR'] / df['Close']) * 100
    
    return df


def calculate_sma(df, period=20):
    df['SMA_20'] = df['Close'].rolling(window=period).mean()
    return df


def classify_regime(df):
    """
    Classify each bar into regime:
    - STRONG_TREND: ADX > 25, clear direction
    - WEAK_TREND: ADX 15-25, uncertain direction
    - RANGE: ADX < 20, price between SMA
    - VOLATILE: ATR% > 0.5% (JPY) or > 0.3% (others)
    - CALM: ATR% < 0.2%
    """
    df = calculate_adx(df, 14)
    df = calculate_atr(df, 14)
    df = calculate_sma(df, 20)
    
    regimes = []
    
    for i in range(len(df)):
        row = df.iloc[i]
        
        if pd.isna(row['ADX']) or pd.isna(row['ATR_PCT']):
            regimes.append('UNKNOWN')
            continue
        
        adx = row['ADX']
        atr_pct = row['ATR_PCT']
        close = row['Close']
        sma = row['SMA_20']
        
        if pd.isna(sma):
            regimes.append('UNKNOWN')
            continue
        
        if atr_pct > 0.5:
            regime = 'VOLATILE'
        elif atr_pct < 0.2:
            regime = 'CALM'
        elif adx > 25:
            if row['PLUS_DI'] > row['MINUS_DI']:
                regime = 'STRONG_UP'
            else:
                regime = 'STRONG_DOWN'
        elif adx > 15:
            regime = 'WEAK_TREND'
        else:
            regime = 'RANGE'
        
        regimes.append(regime)
    
    df['REGIME'] = regimes
    return df


def analyze_regimes(df, instrument):
    """Analyze regime distribution"""
    total = len(df[df['REGIME'] != 'UNKNOWN'])
    
    if total == 0:
        return None
    
    counts = df['REGIME'].value_counts()
    pct = (counts / total * 100).to_dict()
    
    return {
        'total_bars': total,
        'counts': counts.to_dict(),
        'percentages': pct
    }


def analyze_rsi_signals(df, instrument, rsi_oversold=30, rsi_overbought=70):
    """Analyze RSI signal distribution by regime"""
    close_col = 'Close'
    delta = df[close_col].diff()
    gain = delta.where(delta > 0, 0).rolling(window=14).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
    rs = gain / loss
    df['RSI'] = 100 - (100 / (1 + rs))
    
    results = {}
    
    for regime in df['REGIME'].unique():
        if regime == 'UNKNOWN':
            continue
        
        regime_df = df[df['REGIME'] == regime]
        total = len(regime_df)
        
        if total < 10:
            continue
        
        rsi_signals = {
            'LONG': len(regime_df[regime_df['RSI'] < rsi_oversold]),
            'SHORT': len(regime_df[regime_df['RSI'] > rsi_overbought]),
            'NEUTRAL': len(regime_df[(regime_df['RSI'] >= rsi_oversold) & (regime_df['RSI'] <= rsi_overbought)])
        }
        
        results[regime] = {
            'total': total,
            'signals': rsi_signals,
            'signal_rate': {
                'LONG': rsi_signals['LONG'] / total * 100,
                'SHORT': rsi_signals['SHORT'] / total * 100,
            }
        }
    
    return results


def analyze_trend_alignment(df):
    """Analyze D1 vs H4 trend alignment"""
    df_h4 = df.copy()
    
    df_h4['SMA_20'] = df_h4['Close'].rolling(window=20).mean()
    df_h4['H4_TREND'] = 'NEUTRAL'
    
    for i in range(3, len(df_h4)):
        recent = df_h4.iloc[i-3:i+1]
        if all(recent['Close'] > recent['SMA_20']):
            df_h4.iloc[i, df_h4.columns.get_loc('H4_TREND')] = 'UP'
        elif all(recent['Close'] < recent['SMA_20']):
            df_h4.iloc[i, df_h4.columns.get_loc('H4_TREND')] = 'DOWN'
    
    counts = df_h4['H4_TREND'].value_counts()
    return counts.to_dict()


def run_analysis(instrument, timeframe, start_date, end_date):
    """Run analysis for one instrument"""
    print(f"\n{'='*60}")
    print(f"Analyzing {instrument} | {timeframe} | {start_date} to {end_date}")
    print(f"{'='*60}")
    
    fx = ForexConnect()
    fx.login(user_id='D103537483', password='gUy7p', 
             url='www.fxcorporate.com/Hosts.jsp', connection='Demo')
    
    date_from = datetime.strptime(start_date, '%Y-%m-%d')
    date_to = datetime.strptime(end_date, '%Y-%m-%d')
    
    data = fx.get_history(instrument=instrument, timeframe=timeframe,
                         date_from=date_from, date_to=date_to)
    
    df = pd.DataFrame(data)
    df['datetime'] = pd.to_datetime(df['Date'])
    df.set_index('datetime', inplace=True)
    df = df.sort_index()
    df = df.rename(columns={'BidClose': 'Close', 'BidOpen': 'Open',
                           'BidHigh': 'High', 'BidLow': 'Low'})
    
    print(f"Total bars: {len(df)}")
    
    df = classify_regime(df)
    
    regime_stats = analyze_regimes(df, instrument)
    
    print(f"\n📊 Regime Distribution:")
    print(f"-" * 40)
    for regime, pct in sorted(regime_stats['percentages'].items(), key=lambda x: -x[1]):
        count = regime_stats['counts'].get(regime, 0)
        print(f"  {regime:15s}: {pct:5.1f}% ({count:4d} bars)")
    
    print(f"\n📈 RSI Signal Distribution by Regime:")
    print(f"-" * 40)
    
    rsi_stats = analyze_rsi_signals(df, instrument)
    for regime, stats in rsi_stats.items():
        print(f"  {regime}:")
        print(f"    Total: {stats['total']}")
        print(f"    RSI < 30 (LONG):  {stats['signal_rate']['LONG']:.1f}%")
        print(f"    RSI > 70 (SHORT): {stats['signal_rate']['SHORT']:.1f}%")
    
    fx.logout()
    
    return {
        'instrument': instrument,
        'timeframe': timeframe,
        'regime_stats': regime_stats,
        'rsi_stats': rsi_stats
    }


def print_summary(all_results):
    """Print summary across all instruments"""
    print(f"\n{'='*80}")
    print(f"OVERALL SUMMARY")
    print(f"{'='*80}")
    
    all_regimes = {}
    
    for result in all_results:
        instrument = result['instrument']
        print(f"\n{instrument}:")
        
        for regime, pct in sorted(result['regime_stats']['percentages'].items(), key=lambda x: -x[1]):
            print(f"  {regime:15s}: {pct:5.1f}%")
            
            if regime not in all_regimes:
                all_regimes[regime] = []
            all_regimes[regime].append(pct)
    
    print(f"\n{'='*80}")
    print(f"AVERAGE REGIME DISTRIBUTION (ALL PAIRS):")
    print(f"{'='*80}")
    
    for regime, pct_list in sorted(all_regimes.items(), key=lambda x: -np.mean(x[1])):
        avg = np.mean(pct_list)
        print(f"  {regime:15s}: {avg:5.1f}% (avg)")


def main():
    parser = argparse.ArgumentParser(description='Market Regime Analysis')
    parser.add_argument('--timeframe', default='H1', choices=['H1', 'H4', 'D1'], help='Timeframe')
    parser.add_argument('--start', default='2024-01-01', help='Start date')
    parser.add_argument('--end', default='2025-01-01', help='End date')
    parser.add_argument('--pairs', nargs='+', default=['EUR/JPY', 'GBP/JPY', 'AUD/JPY', 'NZD/USD', 'USD/CHF'],
                        help='Pairs to analyze')
    
    args = parser.parse_args()
    
    all_results = []
    
    for pair in args.pairs:
        try:
            result = run_analysis(pair, args.timeframe, args.start, args.end)
            all_results.append(result)
        except Exception as e:
            print(f"Error analyzing {pair}: {e}")
    
    if all_results:
        print_summary(all_results)


if __name__ == '__main__':
    main()