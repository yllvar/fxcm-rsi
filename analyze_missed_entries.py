#!/usr/bin/env python3
"""
Analyze missed entry opportunities for JPY pairs
Check market conditions, signals, and why no trades triggered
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
ADX_STRONG_TREND = 40
ADX_RANGE = 25
RSI_OVERSOLD = 30
RSI_OVERBOUGHT = 70
LEVEL_DISTANCE_PIPS = 25

PAIRS = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY']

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

def calculate_adx(high, low, close, period=14):
    """Calculate ADX"""
    high = np.array(high)
    low = np.array(low)
    close = np.array(close)
    
    plus_dm = high[1:] - high[:-1]
    minus_dm = low[:-1] - low[1:]
    
    plus_dm[plus_dm < 0] = 0
    minus_dm[minus_dm < 0] = 0
    
    tr = np.maximum(high[1:] - low[1:], 
                    np.maximum(abs(high[1:] - close[:-1]), 
                              abs(low[1:] - close[:-1])))
    
    atr = np.zeros(len(close))
    atr[period] = np.mean(tr[:period])
    
    for i in range(period+1, len(close)):
        atr[i] = (atr[i-1] * (period-1) + tr[i-1]) / period
    
    plus_di = 100 * (plus_dm / atr[1:])
    minus_di = 100 * (minus_dm / atr[1:])
    
    dx = 100 * np.abs(plus_di - minus_di) / (plus_di + minus_di + 0.0001)
    
    adx = np.zeros(len(close))
    adx[period*2] = np.mean(dx[:period])
    
    for i in range(period*2+1, len(close)):
        adx[i] = (adx[i-1] * (period-1) + dx[i-period]) / period
    
    return adx, plus_di, minus_di

def find_levels(df, lookback=10):
    """Find support and resistance levels"""
    highs = df['high'].values
    lows = df['low'].values
    
    # Swing highs (resistance)
    resistance = []
    for i in range(lookback, len(highs)-lookback):
        if highs[i] == max(highs[i-lookback:i+lookback+1]):
            resistance.append(highs[i])
    
    # Swing lows (support)
    support = []
    for i in range(lookback, len(lows)-lookback+1):
        if lows[i] == min(lows[i-lookback:i+lookback+1]):
            support.append(lows[i])
    
    # If no levels found, use recent highs/lows
    if not support:
        support = [min(lows[-20:])]  # Recent low
    if not resistance:
        resistance = [max(highs[-20:])]  # Recent high
    
    return support[-5:] if len(support) > 5 else support, resistance[-5:] if len(resistance) > 5 else resistance

def analyze_pair(fx, instrument):
    """Analyze a single pair for missed opportunities"""
    print(f"\n{'='*60}")
    print(f"ANALYZING {instrument}")
    print(f"{'='*60}")
    
    # Get H4 data (for regime and levels) - need more data for ADX
    h4_data = fx.get_history(instrument, 'H4', datetime.now() - timedelta(days=30), datetime.now())
    
    # Get H1 data (for RSI and entry timing)
    h1_data = fx.get_history(instrument, 'H1', datetime.now() - timedelta(days=2), datetime.now())
    
    # Get current price
    offers = fx.get_table(ForexConnect.OFFERS)
    current_price = None
    for i in range(offers.size):
        offer = offers.get_row(i)
        if offer.instrument == instrument:
            current_price = (offer.bid + offer.ask) / 2
            print(f"Current Price: {current_price:.5f}")
            print(f"Bid: {offer.bid:.5f} | Ask: {offer.ask:.5f}")
            print(f"Spread: {(offer.ask - offer.bid) * 100:.1f} pips")
            break
    
    if current_price is None:
        print("ERROR: Could not get current price")
        return
    
    # Analyze H4 data
    print(f"\n--- H4 Analysis (Regime & Levels) ---")
    h4_close = h4_data['BidClose']
    h4_high = h4_data['BidHigh']
    h4_low = h4_data['BidLow']
    
    adx, plus_di, minus_di = calculate_adx(h4_high, h4_low, h4_close)
    current_adx = adx[-1] if len(adx) > 0 else 0
    current_plus_di = plus_di[-1] if len(plus_di) > 0 else 0
    current_minus_di = minus_di[-1] if len(minus_di) > 0 else 0
    
    print(f"ADX: {current_adx:.1f}")
    print(f"+DI: {current_plus_di:.1f} | -DI: {current_minus_di:.1f}")
    
    if current_adx >= ADX_STRONG_TREND:
        regime = "TREND"
        trend_dir = "UP" if current_plus_di > current_minus_di else "DOWN"
        print(f"Regime: {regime} ({trend_dir})")
    elif current_adx < ADX_RANGE:
        regime = "RANGE"
        print(f"Regime: {regime}")
    else:
        regime = "TRANSITION"
        print(f"Regime: {regime}")
    
    # Find levels
    h4_df = pd.DataFrame({
        'high': h4_high,
        'low': h4_low,
        'close': h4_close
    })
    support, resistance = find_levels(h4_df)
    
    print(f"\nSupport Levels: {len(support)}")
    for i, level in enumerate(support):
        distance = (current_price - level) * 100 if 'JPY' in instrument else (current_price - level) * 10000
        print(f"  {i+1}. {level:.5f} (distance: {distance:.1f} pips)")
    
    print(f"\nResistance Levels: {len(resistance)}")
    for i, level in enumerate(resistance):
        distance = (level - current_price) * 100 if 'JPY' in instrument else (level - current_price) * 10000
        print(f"  {i+1}. {level:.5f} (distance: {distance:.1f} pips)")
    
    # Analyze H1 data
    print(f"\n--- H1 Analysis (RSI & Entry Timing) ---")
    h1_close = h1_data['BidClose']
    
    rsi = calculate_rsi(np.array(h1_close))
    current_rsi = rsi[-1] if len(rsi) > 0 else 50
    
    print(f"RSI: {current_rsi:.2f}")
    
    if current_rsi < RSI_OVERSOLD:
        print(f"STATUS: OVERSOLD (RSI < {RSI_OVERSOLD}) - BUY SIGNAL")
    elif current_rsi > RSI_OVERBOUGHT:
        print(f"STATUS: OVERBOUGHT (RSI > {RSI_OVERBOUGHT}) - SELL SIGNAL")
    else:
        print(f"STATUS: NEUTRAL (RSI between {RSI_OVERSOLD}-{RSI_OVERBOUGHT})")
    
    # Check for missed opportunities in past 48h
    print(f"\n--- Missed Opportunities (Past 48h) ---")
    
    # Check H1 RSI extremes
    rsi_extremes = []
    for i in range(len(rsi)):
        if rsi[i] < RSI_OVERSOLD:
            rsi_extremes.append(('OVERSOLD', i, rsi[i], h1_close[i]))
        elif rsi[i] > RSI_OVERBOUGHT:
            rsi_extremes.append(('OVERBOUGHT', i, rsi[i], h1_close[i]))
    
    if rsi_extremes:
        print(f"Found {len(rsi_extremes)} RSI extremes in past 48h:")
        for status, idx, rsi_val, price in rsi_extremes[-5:]:  # Last 5
            time_ago = len(rsi) - idx
            print(f"  - {status}: RSI={rsi_val:.1f}, Price={price:.5f} ({time_ago} bars ago)")
    else:
        print("No RSI extremes found in past 48h")
    
    # Check if near levels
    print(f"\n--- Level Proximity Check ---")
    near_support = False
    near_resistance = False
    
    for level in support:
        distance = abs(current_price - level) * 100 if 'JPY' in instrument else abs(current_price - level) * 10000
        if distance <= LEVEL_DISTANCE_PIPS:
            near_support = True
            print(f"✅ NEAR SUPPORT: {level:.5f} (distance: {distance:.1f} pips)")
    
    for level in resistance:
        distance = abs(current_price - level) * 100 if 'JPY' in instrument else abs(current_price - level) * 10000
        if distance <= LEVEL_DISTANCE_PIPS:
            near_resistance = True
            print(f"✅ NEAR RESISTANCE: {level:.5f} (distance: {distance:.1f} pips)")
    
    if not near_support and not near_resistance:
        print(f"❌ NOT NEAR ANY LEVEL (min distance: {LEVEL_DISTANCE_PIPS} pips)")
    
    # Generate signal recommendation
    print(f"\n--- SIGNAL RECOMMENDATION ---")
    
    signal = None
    reason = ""
    
    if regime == "RANGE":
        if current_rsi < RSI_OVERSOLD and near_support:
            signal = "BUY"
            reason = f"RANGE mode + RSI oversold ({current_rsi:.1f}) + near support"
        elif current_rsi > RSI_OVERBOUGHT and near_resistance:
            signal = "SELL"
            reason = f"RANGE mode + RSI overbought ({current_rsi:.1f}) + near resistance"
        else:
            reason = f"RANGE mode but conditions not met (RSI={current_rsi:.1f}, near_support={near_support}, near_resistance={near_resistance})"
    
    elif regime == "TREND":
        if trend_dir == "UP" and near_support:
            signal = "BUY"
            reason = f"TREND UP + near support (buy the dip)"
        elif trend_dir == "DOWN" and near_resistance:
            signal = "SELL"
            reason = f"TREND DOWN + near resistance (sell the rally)"
        else:
            reason = f"TREND {trend_dir} but not near level (near_support={near_support}, near_resistance={near_resistance})"
    
    else:  # TRANSITION
        reason = f"TRANSITION zone (ADX={current_adx:.1f}) - waiting for clarity"
    
    if signal:
        print(f"🎯 SIGNAL: {signal}")
        print(f"   Reason: {reason}")
    else:
        print(f"⏸️ NO SIGNAL")
        print(f"   Reason: {reason}")
    
    return {
        'instrument': instrument,
        'price': current_price,
        'adx': current_adx,
        'rsi': current_rsi,
        'regime': regime,
        'signal': signal,
        'reason': reason,
        'near_support': near_support,
        'near_resistance': near_resistance
    }

def main():
    print("="*60)
    print("MISSED ENTRY OPPORTUNITIES ANALYSIS")
    print(f"Time: {datetime.now()}")
    print("="*60)
    
    with ForexConnect() as fx:
        print(f"\nConnecting to FXCM...")
        fx.login(USER_ID, PASSWORD, URL, CONNECTION)
        print(f"Connected!")
        
        # Get account info
        accounts = fx.get_table(ForexConnect.ACCOUNTS)
        if accounts.size > 0:
            account = accounts.get_row(0)
            print(f"\nAccount: {account.account_id}")
            print(f"Balance: ${account.balance:,.2f}")
            print(f"Equity: ${account.equity:,.2f}")
        
        # Check current positions
        print(f"\n{'='*60}")
        print("CURRENT POSITIONS")
        print("="*60)
        
        trades = fx.get_table(ForexConnect.TRADES)
        if trades.size == 0:
            print("No open positions")
        else:
            for i in range(trades.size):
                trade = trades.get_row(i)
                print(f"{trade.instrument}: {trade.amount} units @ {trade.openprice:.5f}")
        
        # Analyze each pair
        results = []
        for pair in PAIRS:
            try:
                result = analyze_pair(fx, pair)
                results.append(result)
            except Exception as e:
                print(f"\nERROR analyzing {pair}: {e}")
        
        # Summary
        print(f"\n{'='*60}")
        print("SUMMARY - MISSED OPPORTUNITIES")
        print("="*60)
        
        for result in results:
            print(f"\n{result['instrument']}:")
            print(f"  Price: {result['price']:.5f}")
            print(f"  ADX: {result['adx']:.1f} | RSI: {result['rsi']:.1f}")
            print(f"  Regime: {result['regime']}")
            print(f"  Signal: {result['signal'] or 'NONE'}")
            print(f"  Reason: {result['reason']}")
        
        print(f"\n{'='*60}")
        print("RECOMMENDATIONS")
        print("="*60)
        
        signals_available = [r for r in results if r['signal']]
        
        if signals_available:
            print(f"\n✅ {len(signals_available)} SIGNAL(S) AVAILABLE:")
            for r in signals_available:
                print(f"  - {r['instrument']}: {r['signal']} ({r['reason']})")
        else:
            print("\n❌ NO SIGNALS AVAILABLE")
            print("   Reasons:")
            for r in results:
                print(f"   - {r['instrument']}: {r['reason']}")
        
        fx.logout()

if __name__ == '__main__':
    main()
