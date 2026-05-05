#!/usr/bin/env python3
"""
Volume-Enhanced Strategy Backtest

Tests the following improvements:
1. OBV Divergence Detection
2. Volume Confirmation for Breakouts
3. Volume Profile for Key Levels
4. Spread Filter
5. Multi-Timeframe (H4 + H1)

Compares baseline vs enhanced strategy performance.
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
VOLUME_LOOKBACK = 20  # For average volume calculation
VOLUME_MULTIPLIER = 1.5  # Volume must be 1.5x average for breakout confirmation
SPREAD_MULTIPLIER = 2.0  # Skip if spread > 2x average
OBV_DIVERGENCE_LOOKBACK = 10  # Bars to check for divergence

# Pullback Filter
PULLBACK_MIN_DISTANCE = 5
PULLBACK_RETURN_PIPS = 10
PULLBACK_LOOKBACK = 20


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
    """Calculate On-Balance Volume"""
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
    """
    Detect OBV divergence:
    - Bullish divergence: Price making lower lows, OBV making higher lows
    - Bearish divergence: Price making higher highs, OBV making lower highs
    
    Returns: 'BULLISH', 'BEARISH', or None
    """
    if len(df) < lookback + 5:
        return None
    
    recent = df.iloc[-lookback:]
    
    # Find price peaks and troughs
    price_highs = recent['High'].values
    price_lows = recent['Low'].values
    obv_values = recent['OBV'].values
    
    # Check for bearish divergence (price up, OBV down)
    price_high1 = max(price_highs[:lookback//2])
    price_high2 = max(price_highs[lookback//2:])
    
    obv_high1 = max(obv_values[:lookback//2])
    obv_high2 = max(obv_values[lookback//2:])
    
    if price_high2 > price_high1 and obv_high2 < obv_high1:
        return 'BEARISH'
    
    # Check for bullish divergence (price down, OBV up)
    price_low1 = min(price_lows[:lookback//2])
    price_low2 = min(price_lows[lookback//2:])
    
    obv_low1 = min(obv_values[:lookback//2])
    obv_low2 = min(obv_values[lookback//2:])
    
    if price_low2 < price_low1 and obv_low2 > obv_low1:
        return 'BULLISH'
    
    return None


def calculate_volume_profile(df, lookback=100, num_bins=20):
    """
    Calculate volume profile - where most volume occurred at each price level.
    Returns dict of price -> volume.
    """
    if len(df) < lookback:
        return {}
    
    recent = df.iloc[-lookback:]
    
    # Create price bins
    price_min = recent['Low'].min()
    price_max = recent['High'].max()
    bin_size = (price_max - price_min) / num_bins
    
    volume_profile = defaultdict(float)
    
    for _, row in recent.iterrows():
        # Distribute volume across the candle's range
        low = row['Low']
        high = row['High']
        volume = row['Volume']
        
        # Assign volume to price bins
        for i in range(num_bins):
            bin_low = price_min + i * bin_size
            bin_high = bin_low + bin_size
            
            # Check if candle overlaps with this bin
            if high >= bin_low and low <= bin_high:
                overlap = min(high, bin_high) - max(low, bin_low)
                if overlap > 0:
                    volume_profile[bin_low + bin_size/2] += volume * (overlap / (high - low))
    
    return dict(volume_profile)


def get_high_volume_nodes(volume_profile, threshold_pct=0.7):
    """
    Get high volume nodes - price levels with significant volume.
    These act as strong support/resistance.
    """
    if not volume_profile:
        return []
    
    volumes = list(volume_profile.values())
    max_volume = max(volumes)
    avg_volume = sum(volumes) / len(volumes)
    threshold = max_volume * threshold_pct
    
    hvn = [price for price, vol in volume_profile.items() if vol >= threshold]
    return sorted(hvn)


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


def check_pullback_filter(df, bar_idx, level, direction, pip_mult):
    """Check if pullback happened in past PULLBACK_LOOKBACK bars"""
    start_bar = max(0, bar_idx - PULLBACK_LOOKBACK)
    
    for j in range(start_bar, bar_idx):
        if j >= len(df):
            break
        bar = df.iloc[j]
        bar_price = float(bar['Close'])
        
        if direction == 'LONG':
            if bar_price > level:
                move_pips = (bar_price - level) / pip_mult
                if move_pips >= PULLBACK_MIN_DISTANCE:
                    for k in range(j+1, bar_idx+1):
                        if k >= len(df):
                            break
                        future_bar = df.iloc[k]
                        future_price = float(future_bar['Close'])
                        future_dist = abs(future_price - level) / pip_mult
                        if future_dist <= PULLBACK_RETURN_PIPS:
                            return True
        else:
            if bar_price < level:
                move_pips = (level - bar_price) / pip_mult
                if move_pips >= PULLBACK_MIN_DISTANCE:
                    for k in range(j+1, bar_idx+1):
                        if k >= len(df):
                            break
                        future_bar = df.iloc[k]
                        future_price = float(future_bar['Close'])
                        future_dist = abs(future_price - level) / pip_mult
                        if future_dist <= PULLBACK_RETURN_PIPS:
                            return True
    return False


def get_data(fx, instrument, timeframe, days=60):
    """Get historical data and process it"""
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


def backtest_baseline(df_h4, instrument, pip_mult):
    """
    Baseline strategy: H4 only, previous candle for signals
    """
    df = df_h4.copy()
    df = calculate_rsi(df, RSI_PERIOD)
    df = calculate_adx(df, 14)
    df = calculate_sma(df, SMA_PERIOD)
    
    support, resistance = find_swing_levels(df.tail(50), 5)
    
    trades = []
    
    for i in range(30, len(df) - 5):  # Need 5 bars ahead to check outcome
        # Use PREVIOUS candle (baseline approach)
        bar = df.iloc[i-1]
        current_price = bar['Close']
        rsi = bar['RSI']
        adx = bar['ADX']
        
        if pd.isna(rsi) or pd.isna(adx):
            continue
        
        # Regime detection
        if adx >= ADX_STRONG_TREND:
            regime = 'TREND'
        elif adx <= ADX_RANGE:
            regime = 'RANGE'
        else:
            continue  # Skip transition
        
        # Check levels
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
            # Check outcome
            future = df.iloc[i:i+5]
            entry_price = current_price
            
            if signal == 'LONG':
                max_move = (future['High'].max() - entry_price) / pip_mult
                min_move = (entry_price - future['Low'].min()) / pip_mult
            else:
                max_move = (entry_price - future['Low'].min()) / pip_mult
                min_move = (future['High'].max() - entry_price) / pip_mult
            
            # Check if TP or SL hit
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
                'time': df.index[i],
                'signal': signal,
                'entry': entry_price,
                'rsi': rsi,
                'adx': adx,
                'regime': regime,
                'result': result,
                'pnl': pnl
            })
    
    return trades


def backtest_enhanced(df_h4, df_h1, instrument, pip_mult):
    """
    Enhanced strategy:
    - H4 for regime/levels
    - H1 for RSI/entry timing
    - OBV divergence detection
    - Volume confirmation
    - Volume profile levels
    - Spread filter
    """
    df_h4_processed = df_h4.copy()
    df_h4_processed = calculate_rsi(df_h4_processed, RSI_PERIOD)
    df_h4_processed = calculate_adx(df_h4_processed, 14)
    df_h4_processed = calculate_sma(df_h4_processed, SMA_PERIOD)
    df_h4_processed = calculate_obv(df_h4_processed)
    
    df_h1_processed = df_h1.copy()
    df_h1_processed = calculate_rsi(df_h1_processed, RSI_PERIOD)
    df_h1_processed = calculate_obv(df_h1_processed)
    
    # Get levels from H4
    support, resistance = find_swing_levels(df_h4_processed.tail(50), 5)
    
    # Get volume profile levels
    volume_profile = calculate_volume_profile(df_h4_processed, lookback=100)
    hvn_levels = get_high_volume_nodes(volume_profile)
    
    # Add HVN levels to support/resistance
    for hvn in hvn_levels:
        for s in support:
            if abs(hvn - s) / pip_mult < 10:  # Within 10 pips of existing level
                break
        else:
            support.append(hvn)
        
        for r in resistance:
            if abs(hvn - r) / pip_mult < 10:
                break
        else:
            resistance.append(hvn)
    
    trades = []
    
    # Iterate through H1 candles
    for i in range(30, len(df_h1_processed) - 5):
        h1_bar = df_h1_processed.iloc[i]
        h1_time = df_h1_processed.index[i]
        
        # Find corresponding H4 bar
        h4_idx = df_h4_processed.index.get_indexer([h1_time], method='pad')[0]
        if h4_idx < 5 or h4_idx >= len(df_h4_processed) - 1:
            continue
        
        h4_bar = df_h4_processed.iloc[h4_idx]
        
        # Get H4 regime
        adx = h4_bar['ADX']
        if pd.isna(adx):
            continue
        
        if adx >= ADX_STRONG_TREND:
            regime = 'TREND'
        elif adx <= ADX_RANGE:
            regime = 'RANGE'
        else:
            continue
        
        # Use H1 RSI (more responsive)
        rsi = h1_bar['RSI']
        if pd.isna(rsi):
            continue
        
        current_price = h1_bar['Close']
        
        # Check spread (using ATR as proxy)
        atr = h4_bar['ATR']
        avg_spread = atr * 0.1  # Estimate spread as 10% of ATR
        current_spread = (h1_bar['High'] - h1_bar['Low']) * 0.1  # Estimate
        
        if current_spread > avg_spread * SPREAD_MULTIPLIER:
            continue  # Skip - wide spread
        
        # Check volume
        volume = h1_bar['Volume']
        avg_volume = df_h1_processed['Volume'].iloc[i-VOLUME_LOOKBACK:i].mean()
        
        # Check levels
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
        filters_passed = []
        
        # Check trend direction using DI
        plus_di = h4_bar['PLUS_DI'] if 'PLUS_DI' in h4_bar else 0
        minus_di = h4_bar['MINUS_DI'] if 'MINUS_DI' in h4_bar else 0
        trend_direction = 'UP' if plus_di > minus_di else 'DOWN'
        
        # Check OBV divergence
        obv_divergence = detect_obv_divergence(df_h4_processed.iloc[:h4_idx+1], OBV_DIVERGENCE_LOOKBACK)
        
        # TREND MODE (ADX >= 40): Follow the trend
        if regime == 'TREND':
            if trend_direction == 'UP' and near_support:
                # Buy dips in uptrend
                if obv_divergence == 'BULLISH':
                    filters_passed.append('OBV_DIVERGENCE')
                if volume > avg_volume * VOLUME_MULTIPLIER:
                    filters_passed.append('VOLUME_CONFIRM')
                signal = 'LONG'
                entry_level = near_support
                
            elif trend_direction == 'DOWN' and near_resistance:
                # Sell rallies in downtrend
                if obv_divergence == 'BEARISH':
                    filters_passed.append('OBV_DIVERGENCE')
                if volume > avg_volume * VOLUME_MULTIPLIER:
                    filters_passed.append('VOLUME_CONFIRM')
                signal = 'SHORT'
                entry_level = near_resistance
        
        # RANGE MODE (ADX <= 25): Mean reversion with trend filter
        elif regime == 'RANGE':
            if rsi > RSI_OVERBOUGHT and near_resistance:
                # Only SHORT if trend is DOWN
                if trend_direction == 'DOWN':
                    if obv_divergence == 'BEARISH':
                        filters_passed.append('OBV_DIVERGENCE')
                    if volume > avg_volume * VOLUME_MULTIPLIER:
                        filters_passed.append('VOLUME_CONFIRM')
                    signal = 'SHORT'
                    entry_level = near_resistance
                    
            elif rsi < RSI_OVERSOLD and near_support:
                # Only LONG if trend is UP
                if trend_direction == 'UP':
                    if obv_divergence == 'BULLISH':
                        filters_passed.append('OBV_DIVERGENCE')
                    if volume > avg_volume * VOLUME_MULTIPLIER:
                        filters_passed.append('VOLUME_CONFIRM')
                    signal = 'LONG'
                    entry_level = near_support
        
        if signal:
            # Check outcome
            future = df_h1_processed.iloc[i:i+20]  # 20 H1 bars = 20 hours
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
                'volume': volume,
                'avg_volume': avg_volume,
                'obv_divergence': obv_divergence,
                'filters': filters_passed,
                'result': result,
                'pnl': pnl
            })
    
    return trades


def analyze_results(trades, name):
    """Analyze backtest results"""
    if not trades:
        return None
    
    df = pd.DataFrame(trades)
    
    total_trades = len(df)
    wins = len(df[df['pnl'] > 0])
    losses = len(df[df['pnl'] < 0])
    win_rate = wins / total_trades * 100 if total_trades > 0 else 0
    
    total_pnl = df['pnl'].sum()
    avg_win = df[df['pnl'] > 0]['pnl'].mean() if wins > 0 else 0
    avg_loss = df[df['pnl'] < 0]['pnl'].mean() if losses > 0 else 0
    
    tp_hits = len(df[df['result'] == 'TP'])
    sl_hits = len(df[df['result'] == 'SL'])
    
    # Filter analysis
    with_obv = df[df['filters'].apply(lambda x: 'OBV_DIVERGENCE' in x)] if 'filters' in df.columns else pd.DataFrame()
    with_volume = df[df['filters'].apply(lambda x: 'VOLUME_CONFIRM' in x)] if 'filters' in df.columns else pd.DataFrame()
    
    return {
        'name': name,
        'total_trades': total_trades,
        'wins': wins,
        'losses': losses,
        'win_rate': win_rate,
        'total_pnl': total_pnl,
        'avg_win': avg_win,
        'avg_loss': avg_loss,
        'tp_hits': tp_hits,
        'sl_hits': sl_hits,
        'with_obv_trades': len(with_obv),
        'with_obv_pnl': with_obv['pnl'].sum() if len(with_obv) > 0 else 0,
        'with_volume_trades': len(with_volume),
        'with_volume_pnl': with_volume['pnl'].sum() if len(with_volume) > 0 else 0
    }


def main():
    print("="*70)
    print("VOLUME-ENHANCED STRATEGY BACKTEST")
    print(f"Time: {datetime.now()}")
    print("="*70)
    
    all_baseline = []
    all_enhanced = []
    
    with ForexConnect() as fx:
        print(f"\nConnecting to FXCM...")
        fx.login(USER_ID, PASSWORD, URL, CONNECTION)
        print(f"Connected!")
        
        for pair in PAIRS:
            print(f"\n{'='*70}")
            print(f"TESTING: {pair}")
            print(f"{'='*70}")
            
            pip_mult = 0.01 if 'JPY' in pair else 0.0001
            
            # Get data
            print(f"Fetching H4 data...")
            df_h4 = get_data(fx, pair, 'H4', days=90)
            
            print(f"Fetching H1 data...")
            df_h1 = get_data(fx, pair, 'H1', days=90)
            
            if df_h4 is None or df_h1 is None:
                print(f"ERROR: Could not get data for {pair}")
                continue
            
            print(f"H4 bars: {len(df_h4)}, H1 bars: {len(df_h1)}")
            
            # Baseline backtest
            print(f"\nRunning baseline backtest...")
            baseline_trades = backtest_baseline(df_h4, pair, pip_mult)
            baseline_results = analyze_results(baseline_trades, f"{pair} Baseline")
            
            # Enhanced backtest
            print(f"Running enhanced backtest...")
            enhanced_trades = backtest_enhanced(df_h4, df_h1, pair, pip_mult)
            enhanced_results = analyze_results(enhanced_trades, f"{pair} Enhanced")
            
            all_baseline.append(baseline_results)
            all_enhanced.append(enhanced_results)
            
            # Print results
            if baseline_results:
                print(f"\n--- BASELINE RESULTS ---")
                print(f"Trades: {baseline_results['total_trades']}")
                print(f"Win Rate: {baseline_results['win_rate']:.1f}%")
                print(f"Total P/L: {baseline_results['total_pnl']:.1f} pips")
                print(f"TP Hits: {baseline_results['tp_hits']}, SL Hits: {baseline_results['sl_hits']}")
            
            if enhanced_results:
                print(f"\n--- ENHANCED RESULTS ---")
                print(f"Trades: {enhanced_results['total_trades']}")
                print(f"Win Rate: {enhanced_results['win_rate']:.1f}%")
                print(f"Total P/L: {enhanced_results['total_pnl']:.1f} pips")
                print(f"TP Hits: {enhanced_results['tp_hits']}, SL Hits: {enhanced_results['sl_hits']}")
                print(f"With OBV Divergence: {enhanced_results['with_obv_trades']} trades, {enhanced_results['with_obv_pnl']:.1f} pips")
                print(f"With Volume Confirm: {enhanced_results['with_volume_trades']} trades, {enhanced_results['with_volume_pnl']:.1f} pips")
        
        fx.logout()
    
    # Summary
    print(f"\n{'='*70}")
    print("SUMMARY")
    print(f"{'='*70}")
    
    total_baseline_pnl = sum(r['total_pnl'] for r in all_baseline if r)
    total_enhanced_pnl = sum(r['total_pnl'] for r in all_enhanced if r)
    
    avg_baseline_wr = np.mean([r['win_rate'] for r in all_baseline if r])
    avg_enhanced_wr = np.mean([r['win_rate'] for r in all_enhanced if r])
    
    print(f"\nBASELINE:")
    print(f"  Total P/L: {total_baseline_pnl:.1f} pips")
    print(f"  Avg Win Rate: {avg_baseline_wr:.1f}%")
    
    print(f"\nENHANCED:")
    print(f"  Total P/L: {total_enhanced_pnl:.1f} pips")
    print(f"  Avg Win Rate: {avg_enhanced_wr:.1f}%")
    
    improvement = total_enhanced_pnl - total_baseline_pnl
    print(f"\nIMPROVEMENT: {improvement:+.1f} pips ({improvement/total_baseline_pnl*100:+.1f}%)" if total_baseline_pnl != 0 else "\nIMPROVEMENT: N/A")


if __name__ == '__main__':
    main()
