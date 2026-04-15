#!/usr/bin/env python3
"""
A/B Testing for Volume-Enhanced Strategy Features

Tests each feature in isolation against baseline to measure impact.

Features to test:
1. H1 RSI vs H4 RSI (multi-timeframe)
2. Trend direction filter (DI from ADX)
3. TREND mode signals
4. Volume confirmation
5. OBV divergence detection
6. Spread filter
7. Volume profile levels

Methodology:
- Baseline: v3.6.3 logic (H4 only, previous candle, no volume)
- Test A: Baseline + H1 RSI
- Test B: Baseline + Trend direction filter
- Test C: Baseline + TREND mode signals
- Test D: Baseline + Volume confirmation
- Test E: Baseline + OBV divergence
- Test F: Baseline + Spread filter
- Test G: Baseline + Volume profile levels
- Test H: All features combined (v4.0)
"""

import os
import sys
from datetime import datetime, timedelta
import pandas as pd
import numpy as np
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from forexconnect import ForexConnect, fxcorepy, Common

USER_ID = os.environ.get('FXCM_USER_ID', 'D103537483')
PASSWORD = os.environ.get('FXCM_PASSWORD', 'gUy7p')
URL = os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp')
CONNECTION = os.environ.get('FXCM_CONNECTION', 'Demo')

PAIRS = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY']

# Strategy Parameters
RSI_PERIOD = 14
RSI_OVERSOLD = 30
RSI_OVERBOUGHT = 70
SMA_PERIOD = 20
ADX_STRONG_TREND = 40
ADX_RANGE = 25
LEVEL_DISTANCE_PIPS = 25
TP_PIPS = 20
SL_PIPS = 20

# Volume Parameters
VOLUME_LOOKBACK = 20
VOLUME_MULTIPLIER = 1.5
SPREAD_MULTIPLIER = 2.0
OBV_DIVERGENCE_LOOKBACK = 10


def calculate_rsi(df, period=14):
    delta = df['Close'].diff()
    gain = delta.where(delta > 0, 0).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    df['RSI'] = 100 - (100 / (1 + gain/loss))
    return df


def calculate_adx(df, period=14):
    high = df['High']
    low = df['Low']
    close = df['Close']
    
    plus_dm = high.diff()
    minus_dm = low.diff()
    plus_dm[plus_dm < 0] = 0
    minus_dm[minus_dm > 0] = 0
    
    tr1 = high - low
    tr2 = abs(high - close.shift())
    tr3 = abs(low - close.shift())
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    
    atr = tr.rolling(window=period).mean()
    plus_di = 100 * (plus_dm.rolling(window=period).mean() / atr)
    minus_di = 100 * (abs(minus_dm.rolling(window=period).mean()) / atr)
    
    dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di)
    df['ADX'] = dx.rolling(window=period).mean()
    df['ATR'] = atr
    df['PLUS_DI'] = plus_di
    df['MINUS_DI'] = minus_di
    return df


def calculate_sma(df, period=20):
    df['SMA'] = df['Close'].rolling(window=period).mean()
    return df


def calculate_obv(df):
    obv = [0]
    for i in range(1, len(df)):
        if df['Close'].iloc[i] > df['Close'].iloc[i-1]:
            obv.append(obv[-1] + df['Volume'].iloc[i])
        elif df['Close'].iloc[i] < df['Close'].iloc[i-1]:
            obv.append(obv[-1] - df['Volume'].iloc[i])
        else:
            obv.append(obv[-1])
    df['OBV'] = obv
    df['OBV_SMA'] = pd.Series(obv).rolling(window=20).mean()
    return df


def detect_obv_divergence(df, lookback=10):
    if len(df) < lookback + 5:
        return None
    
    recent = df.iloc[-lookback:]
    price_highs = recent['High'].values
    price_lows = recent['Low'].values
    obv_values = recent['OBV'].values
    
    price_high1 = max(price_highs[:lookback//2])
    price_high2 = max(price_highs[lookback//2:])
    obv_high1 = max(obv_values[:lookback//2])
    obv_high2 = max(obv_values[lookback//2:])
    
    if price_high2 > price_high1 and obv_high2 < obv_high1:
        return 'BEARISH'
    
    price_low1 = min(price_lows[:lookback//2])
    price_low2 = min(price_lows[lookback//2:])
    obv_low1 = min(obv_values[:lookback//2])
    obv_low2 = min(obv_values[lookback//2:])
    
    if price_low2 < price_low1 and obv_low2 > obv_low1:
        return 'BULLISH'
    
    return None


def calculate_volume_profile(df, lookback=100, num_bins=20):
    if len(df) < lookback:
        return {}
    
    recent = df.iloc[-lookback:]
    price_min = recent['Low'].min()
    price_max = recent['High'].max()
    bin_size = (price_max - price_min) / num_bins
    
    volume_profile = {}
    
    for _, row in recent.iterrows():
        low = row['Low']
        high = row['High']
        volume = row['Volume']
        
        for i in range(num_bins):
            bin_low = price_min + i * bin_size
            bin_high = bin_low + bin_size
            
            if high >= bin_low and low <= bin_high:
                overlap = min(high, bin_high) - max(low, bin_low)
                if overlap > 0:
                    bin_price = bin_low + bin_size/2
                    if bin_price not in volume_profile:
                        volume_profile[bin_price] = 0
                    volume_profile[bin_price] += volume * (overlap / (high - low))
    
    return volume_profile


def get_high_volume_nodes(volume_profile, threshold_pct=0.7):
    if not volume_profile:
        return []
    
    volumes = list(volume_profile.values())
    max_volume = max(volumes)
    threshold = max_volume * threshold_pct
    
    hvn = [price for price, vol in volume_profile.items() if vol >= threshold]
    return sorted(hvn)


def find_swing_levels(df, lookback=10):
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


def get_data(fx, instrument, timeframe, days=90):
    date_to = datetime.now()
    date_from = date_to - timedelta(days=days)
    
    history = fx.get_history(
        instrument=instrument,
        timeframe=timeframe,
        date_from=date_from,
        date_to=date_to
    )
    
    if history is None or len(history) == 0:
        return None
    
    df = pd.DataFrame(history)
    df['datetime'] = pd.to_datetime(df['Date'])
    df.set_index('datetime', inplace=True)
    df = df.sort_index()
    df = df.rename(columns={
        'BidClose': 'Close',
        'BidOpen': 'Open',
        'BidHigh': 'High',
        'BidLow': 'Low'
    })
    
    return df


def run_backtest(df_h4, df_h1, instrument, pip_mult, test_name, features):
    """
    Run backtest with specific features enabled.
    
    features: dict with keys:
        - use_h1_rsi: bool
        - use_trend_filter: bool
        - use_trend_mode: bool
        - use_volume_confirm: bool
        - use_obv_divergence: bool
        - use_spread_filter: bool
        - use_volume_profile: bool
    """
    df_h4_processed = df_h4.copy()
    df_h4_processed = calculate_rsi(df_h4_processed, RSI_PERIOD)
    df_h4_processed = calculate_adx(df_h4_processed, 14)
    df_h4_processed = calculate_sma(df_h4_processed, SMA_PERIOD)
    df_h4_processed = calculate_obv(df_h4_processed)
    
    df_h1_processed = df_h1.copy()
    df_h1_processed = calculate_rsi(df_h1_processed, RSI_PERIOD)
    df_h1_processed = calculate_obv(df_h1_processed)
    
    support, resistance = find_swing_levels(df_h4_processed.tail(50), 5)
    
    # Add volume profile levels if enabled
    if features.get('use_volume_profile', False):
        volume_profile = calculate_volume_profile(df_h4_processed, lookback=100)
        hvn_levels = get_high_volume_nodes(volume_profile)
        for hvn in hvn_levels:
            for s in support:
                if abs(hvn - s) / pip_mult < 10:
                    break
            else:
                support.append(hvn)
            for r in resistance:
                if abs(hvn - r) / pip_mult < 10:
                    break
            else:
                resistance.append(hvn)
    
    trades = []
    
    # Determine which timeframe to use for RSI
    if features.get('use_h1_rsi', False):
        # Use H1 for entry timing
        for i in range(30, len(df_h1_processed) - 20):
            h1_bar = df_h1_processed.iloc[i]
            h1_time = df_h1_processed.index[i]
            
            h4_idx = df_h4_processed.index.get_indexer([h1_time], method='pad')[0]
            if h4_idx < 5:
                continue
            
            h4_bar = df_h4_processed.iloc[h4_idx]
            
            rsi = h1_bar['RSI']
            adx = h4_bar['ADX']
            plus_di = h4_bar['PLUS_DI']
            minus_di = h4_bar['MINUS_DI']
            
            if pd.isna(rsi) or pd.isna(adx):
                continue
            
            current_price = h1_bar['Close']
            
            # Spread filter
            if features.get('use_spread_filter', False):
                spread = (h1_bar['High'] - h1_bar['Low']) / pip_mult * 0.1
                avg_spread = df_h4_processed['ATR'].iloc[h4_idx] / pip_mult * 0.1
                if spread > avg_spread * SPREAD_MULTIPLIER:
                    continue
            
            # Volume
            volume = h1_bar['Volume'] if 'Volume' in h1_bar else 0
            avg_volume = df_h1_processed['Volume'].iloc[i-VOLUME_LOOKBACK:i].mean() if 'Volume' in df_h1_processed.columns else 0
            
            # OBV divergence
            obv_divergence = None
            if features.get('use_obv_divergence', False):
                obv_divergence = detect_obv_divergence(df_h4_processed.iloc[:h4_idx+1], OBV_DIVERGENCE_LOOKBACK)
            
            # Regime
            if adx >= ADX_STRONG_TREND:
                regime = 'TREND'
            elif adx <= ADX_RANGE:
                regime = 'RANGE'
            else:
                continue  # Skip transition
            
            # Trend direction
            trend_direction = 'UP' if plus_di > minus_di else 'DOWN'
            
            # Find levels
            near_support = None
            near_resistance = None
            
            for s in support:
                dist = (current_price - s) / pip_mult
                if 0 <= dist <= LEVEL_DISTANCE_PIPS:
                    near_support = s
                    break
            
            for r in resistance:
                dist = (r - current_price) / pip_mult
                if 0 <= dist <= LEVEL_DISTANCE_PIPS:
                    near_resistance = r
                    break
            
            signal = None
            entry_level = None
            
            # TREND MODE
            if regime == 'TREND' and features.get('use_trend_mode', False):
                if trend_direction == 'UP' and near_support:
                    signal = 'LONG'
                    entry_level = near_support
                elif trend_direction == 'DOWN' and near_resistance:
                    signal = 'SHORT'
                    entry_level = near_resistance
            
            # RANGE MODE
            elif regime == 'RANGE':
                if rsi > RSI_OVERBOUGHT and near_resistance:
                    if features.get('use_trend_filter', False):
                        if trend_direction == 'DOWN':
                            signal = 'SHORT'
                            entry_level = near_resistance
                    else:
                        signal = 'SHORT'
                        entry_level = near_resistance
                        
                elif rsi < RSI_OVERSOLD and near_support:
                    if features.get('use_trend_filter', False):
                        if trend_direction == 'UP':
                            signal = 'LONG'
                            entry_level = near_support
                    else:
                        signal = 'LONG'
                        entry_level = near_support
            
            # Volume confirmation filter
            if signal and features.get('use_volume_confirm', False):
                if not (volume > avg_volume * VOLUME_MULTIPLIER):
                    signal = None  # Filter out
            
            # OBV divergence filter
            if signal and features.get('use_obv_divergence', False):
                if signal == 'SHORT' and obv_divergence != 'BEARISH':
                    signal = None  # Filter out
                elif signal == 'LONG' and obv_divergence != 'BULLISH':
                    signal = None  # Filter out
            
            if signal:
                future = df_h1_processed.iloc[i:i+20]
                entry_price = current_price
                
                if signal == 'LONG':
                    max_move = (future['High'].max() - entry_price) / pip_mult
                    min_move = (entry_price - future['Low'].min()) / pip_mult
                else:
                    max_move = (entry_price - future['Low'].min()) / pip_mult
                    min_move = (future['High'].max() - entry_price) / pip_mult
                
                if max_move >= TP_PIPS:
                    result = 'TP'
                    pnl = TP_PIPS
                elif min_move >= SL_PIPS:
                    result = 'SL'
                    pnl = -SL_PIPS
                else:
                    result = 'TIMEOUT'
                    if signal == 'LONG':
                        pnl = (future['Close'].iloc[-1] - entry_price) / pip_mult
                    else:
                        pnl = (entry_price - future['Close'].iloc[-1]) / pip_mult
                
                trades.append({
                    'time': h1_time,
                    'signal': signal,
                    'entry': entry_price,
                    'rsi': rsi,
                    'adx': adx,
                    'regime': regime,
                    'result': result,
                    'pnl': pnl
                })
    
    else:
        # Use H4 only (baseline)
        for i in range(30, len(df_h4_processed) - 5):
            bar = df_h4_processed.iloc[i-1]  # Previous candle
            current_price = bar['Close']
            rsi = bar['RSI']
            adx = bar['ADX']
            
            if pd.isna(rsi) or pd.isna(adx):
                continue
            
            if adx >= ADX_STRONG_TREND:
                regime = 'TREND'
            elif adx <= ADX_RANGE:
                regime = 'RANGE'
            else:
                continue
            
            # Find levels
            near_support = None
            near_resistance = None
            
            for s in support:
                dist = (current_price - s) / pip_mult
                if 0 <= dist <= LEVEL_DISTANCE_PIPS:
                    near_support = s
                    break
            
            for r in resistance:
                dist = (r - current_price) / pip_mult
                if 0 <= dist <= LEVEL_DISTANCE_PIPS:
                    near_resistance = r
                    break
            
            signal = None
            entry_level = None
            
            if regime == 'RANGE':
                if rsi > RSI_OVERBOUGHT and near_resistance:
                    signal = 'SHORT'
                    entry_level = near_resistance
                elif rsi < RSI_OVERSOLD and near_support:
                    signal = 'LONG'
                    entry_level = near_support
            
            if signal:
                future = df_h4_processed.iloc[i:i+5]
                entry_price = current_price
                
                if signal == 'LONG':
                    max_move = (future['High'].max() - entry_price) / pip_mult
                    min_move = (entry_price - future['Low'].min()) / pip_mult
                else:
                    max_move = (entry_price - future['Low'].min()) / pip_mult
                    min_move = (future['High'].max() - entry_price) / pip_mult
                
                if max_move >= TP_PIPS:
                    result = 'TP'
                    pnl = TP_PIPS
                elif min_move >= SL_PIPS:
                    result = 'SL'
                    pnl = -SL_PIPS
                else:
                    result = 'TIMEOUT'
                    if signal == 'LONG':
                        pnl = (future['Close'].iloc[-1] - entry_price) / pip_mult
                    else:
                        pnl = (entry_price - future['Close'].iloc[-1]) / pip_mult
                
                trades.append({
                    'time': df_h4_processed.index[i],
                    'signal': signal,
                    'entry': entry_price,
                    'rsi': rsi,
                    'adx': adx,
                    'regime': regime,
                    'result': result,
                    'pnl': pnl
                })
    
    return trades


def analyze_results(trades, test_name):
    if not trades:
        return {
            'test': test_name,
            'trades': 0,
            'win_rate': 0,
            'total_pnl': 0,
            'avg_pnl': 0,
            'tp_hits': 0,
            'sl_hits': 0
        }
    
    df = pd.DataFrame(trades)
    
    total_trades = len(df)
    wins = len(df[df['pnl'] > 0])
    win_rate = wins / total_trades * 100 if total_trades > 0 else 0
    total_pnl = df['pnl'].sum()
    avg_pnl = df['pnl'].mean()
    tp_hits = len(df[df['result'] == 'TP'])
    sl_hits = len(df[df['result'] == 'SL'])
    
    return {
        'test': test_name,
        'trades': total_trades,
        'win_rate': win_rate,
        'total_pnl': total_pnl,
        'avg_pnl': avg_pnl,
        'tp_hits': tp_hits,
        'sl_hits': sl_hits
    }


def main():
    print("="*80)
    print("A/B TESTING FOR VOLUME-ENHANCED STRATEGY FEATURES")
    print(f"Time: {datetime.now()}")
    print("="*80)
    
    # Define tests
    tests = [
        {
            'name': 'BASELINE (v3.6.3)',
            'features': {
                'use_h1_rsi': False,
                'use_trend_filter': False,
                'use_trend_mode': False,
                'use_volume_confirm': False,
                'use_obv_divergence': False,
                'use_spread_filter': False,
                'use_volume_profile': False
            }
        },
        {
            'name': 'TEST A: H1 RSI',
            'features': {
                'use_h1_rsi': True,
                'use_trend_filter': False,
                'use_trend_mode': False,
                'use_volume_confirm': False,
                'use_obv_divergence': False,
                'use_spread_filter': False,
                'use_volume_profile': False
            }
        },
        {
            'name': 'TEST B: Trend Filter',
            'features': {
                'use_h1_rsi': True,
                'use_trend_filter': True,
                'use_trend_mode': False,
                'use_volume_confirm': False,
                'use_obv_divergence': False,
                'use_spread_filter': False,
                'use_volume_profile': False
            }
        },
        {
            'name': 'TEST C: TREND Mode',
            'features': {
                'use_h1_rsi': True,
                'use_trend_filter': True,
                'use_trend_mode': True,
                'use_volume_confirm': False,
                'use_obv_divergence': False,
                'use_spread_filter': False,
                'use_volume_profile': False
            }
        },
        {
            'name': 'TEST D: Volume Confirm',
            'features': {
                'use_h1_rsi': True,
                'use_trend_filter': True,
                'use_trend_mode': True,
                'use_volume_confirm': True,
                'use_obv_divergence': False,
                'use_spread_filter': False,
                'use_volume_profile': False
            }
        },
        {
            'name': 'TEST E: OBV Divergence',
            'features': {
                'use_h1_rsi': True,
                'use_trend_filter': True,
                'use_trend_mode': True,
                'use_volume_confirm': False,
                'use_obv_divergence': True,
                'use_spread_filter': False,
                'use_volume_profile': False
            }
        },
        {
            'name': 'TEST F: Spread Filter',
            'features': {
                'use_h1_rsi': True,
                'use_trend_filter': True,
                'use_trend_mode': True,
                'use_volume_confirm': False,
                'use_obv_divergence': False,
                'use_spread_filter': True,
                'use_volume_profile': False
            }
        },
        {
            'name': 'TEST G: Volume Profile',
            'features': {
                'use_h1_rsi': True,
                'use_trend_filter': True,
                'use_trend_mode': True,
                'use_volume_confirm': False,
                'use_obv_divergence': False,
                'use_spread_filter': False,
                'use_volume_profile': True
            }
        },
        {
            'name': 'TEST H: ALL FEATURES (v4.0)',
            'features': {
                'use_h1_rsi': True,
                'use_trend_filter': True,
                'use_trend_mode': True,
                'use_volume_confirm': True,
                'use_obv_divergence': True,
                'use_spread_filter': True,
                'use_volume_profile': True
            }
        }
    ]
    
    all_results = []
    
    with ForexConnect() as fx:
        print(f"\nConnecting to FXCM...")
        fx.login(USER_ID, PASSWORD, URL, CONNECTION)
        print(f"Connected!")
        
        for test in tests:
            print(f"\n{'='*80}")
            print(f"RUNNING: {test['name']}")
            print(f"{'='*80}")
            
            test_results = {'test': test['name'], 'pairs': {}}
            total_trades = 0
            total_pnl = 0
            total_wins = 0
            
            for pair in PAIRS:
                pip_mult = 0.01 if 'JPY' in pair else 0.0001
                
                df_h4 = get_data(fx, pair, 'H4', days=90)
                df_h1 = get_data(fx, pair, 'H1', days=90)
                
                if df_h4 is None or df_h1 is None:
                    continue
                
                trades = run_backtest(df_h4, df_h1, pair, pip_mult, test['name'], test['features'])
                results = analyze_results(trades, test['name'])
                
                test_results['pairs'][pair] = results
                total_trades += results['trades']
                total_pnl += results['total_pnl']
                total_wins += results['tp_hits']
                
                print(f"  {pair}: {results['trades']} trades, {results['win_rate']:.1f}% WR, {results['total_pnl']:+.0f} pips")
            
            overall_wr = total_wins / total_trades * 100 if total_trades > 0 else 0
            test_results['total_trades'] = total_trades
            test_results['total_pnl'] = total_pnl
            test_results['overall_wr'] = overall_wr
            
            print(f"\n  TOTAL: {total_trades} trades, {overall_wr:.1f}% WR, {total_pnl:+.0f} pips")
            
            all_results.append(test_results)
        
        fx.logout()
    
    # Summary
    print(f"\n{'='*80}")
    print("A/B TEST SUMMARY")
    print(f"{'='*80}")
    print(f"\n{'Test':<35} {'Trades':>8} {'Win Rate':>10} {'P/L':>12} {'vs Baseline':>12}")
    print("-"*80)
    
    baseline_pnl = all_results[0]['total_pnl']
    
    for result in all_results:
        diff = result['total_pnl'] - baseline_pnl
        diff_str = f"{diff:+.0f}" if result['test'] != 'BASELINE (v3.6.3)' else "-"
        print(f"{result['test']:<35} {result['total_trades']:>8} {result['overall_wr']:>9.1f}% {result['total_pnl']:>+11.0f} {diff_str:>12}")
    
    print(f"\n{'='*80}")
    print("CONCLUSIONS")
    print(f"{'='*80}")
    
    # Analyze which features helped
    print("\nFeature Impact Analysis:")
    
    baseline = all_results[0]
    for i, result in enumerate(all_results[1:], 1):
        if result['total_pnl'] > baseline['total_pnl']:
            improvement = result['total_pnl'] - baseline['total_pnl']
            print(f"  ✅ {tests[i]['name']}: +{improvement:.0f} pips improvement")
        elif result['total_pnl'] < baseline['total_pnl']:
            decline = baseline['total_pnl'] - result['total_pnl']
            print(f"  ❌ {tests[i]['name']}: -{decline:.0f} pips decline")
        else:
            print(f"  ➖ {tests[i]['name']}: No change")


if __name__ == '__main__':
    main()
