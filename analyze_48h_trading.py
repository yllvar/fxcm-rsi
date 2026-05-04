#!/usr/bin/env python3
"""
Comprehensive 48-hour Forex Trading Analysis
Analyzes trade history, market ranges, and signal opportunities for JPY pairs
"""

import os
import sys
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import argparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from forexconnect import ForexConnect, fxcorepy, Common

USER_ID = os.environ.get('FXCM_USER_ID', 'D103537483')
PASSWORD = os.environ.get('FXCM_PASSWORD', 'gUy7p')
URL = os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp')
CONNECTION = os.environ.get('FXCM_CONNECTION', 'Demo')

def get_historical_data(fx, instrument, timeframe, days=2):
    """Get historical price data for specified instrument and timeframe"""
    try:
        date_to = datetime.now()
        date_from = date_to - timedelta(days=days)
        
        history = fx.get_history(
            instrument=instrument,
            timeframe=timeframe,
            date_from=date_from,
            date_to=date_to,
            quotes_count=100
        )
        
        return history
    except Exception as e:
        print(f"Error fetching {instrument} {timeframe} data: {e}")
        return []

def calculate_daily_ranges(history):
    """Calculate daily ranges and statistics from historical data"""
    if not history:
        return {}
    
    # Convert to DataFrame for easier analysis
    df = pd.DataFrame(history)
    
    # Calculate ranges and statistics
    stats = {
        'total_bars': len(df),
        'avg_range': 0,
        'max_range': 0,
        'min_range': 0,
        'ranges': [],
        'daily_stats': []
    }
    
    for i, row in enumerate(history):
        if 'BidHigh' in row and 'BidLow' in row:
            high_low_range = row['BidHigh'] - row['BidLow']
            stats['ranges'].append(high_low_range)
            
            daily_stat = {
                'date': str(row['Date']),
                'open': row['BidOpen'],
                'high': row['BidHigh'],
                'low': row['BidLow'],
                'close': row['BidClose'],
                'range': high_low_range,
                'volume': row.get('Volume', 0)
            }
            stats['daily_stats'].append(daily_stat)
    
    if stats['ranges']:
        stats['avg_range'] = np.mean(stats['ranges'])
        stats['max_range'] = np.max(stats['ranges'])
        stats['min_range'] = np.min(stats['ranges'])
    
    return stats

def calculate_rsi(prices, period=14):
    """Calculate RSI for given price series"""
    if len(prices) < period:
        return []
    
    deltas = np.diff(prices)
    seed = deltas[:period]
    up = seed[seed >= 0].sum() / period
    down = -seed[seed < 0].sum() / period
    rs = up / down if down != 0 else 1
    rsi = np.zeros(len(prices))
    rsi[:period] = 100. - 100. / (1. + rs)
    
    for i in range(period, len(prices)):
        delta = deltas[i - 1]
        if delta > 0:
            upval = delta
            downval = 0.
        else:
            upval = 0.
            downval = -delta
        
        up = (up * (period - 1) + upval) / period
        down = (down * (period - 1) + downval) / period
        rs = up / down if down != 0 else 1
        rsi[i] = 100. - 100. / (1. + rs)
    
    return rsi

def calculate_adx(highs, lows, closes, period=14):
    """Calculate ADX for given price series"""
    if len(highs) < period * 2:
        return []
    
    tr_values = []
    plus_dm_values = []
    minus_dm_values = []
    
    for i in range(1, len(highs)):
        # True Range
        hl = highs[i] - lows[i]
        hpc = abs(highs[i] - closes[i-1])
        lpc = abs(lows[i] - closes[i-1])
        tr = max(hl, hpc, lpc)
        tr_values.append(tr)
        
        # Directional Movement
        up_move = highs[i] - highs[i-1]
        down_move = lows[i-1] - lows[i]
        
        if up_move > down_move and up_move > 0:
            plus_dm = up_move
        else:
            plus_dm = 0
            
        if down_move > up_move and down_move > 0:
            minus_dm = down_move
        else:
            minus_dm = 0
            
        plus_dm_values.append(plus_dm)
        minus_dm_values.append(minus_dm)
    
    # Calculate smoothed values
    tr_smooth = sum(tr_values[:period])
    plus_dm_smooth = sum(plus_dm_values[:period])
    minus_dm_smooth = sum(minus_dm_values[:period])
    
    adx_values = []
    
    for i in range(period, len(tr_values)):
        tr_smooth = tr_smooth - (tr_smooth / period) + tr_values[i]
        plus_dm_smooth = plus_dm_smooth - (plus_dm_smooth / period) + plus_dm_values[i]
        minus_dm_smooth = minus_dm_smooth - (minus_dm_smooth / period) + minus_dm_values[i]
        
        plus_di = 100 * (plus_dm_smooth / tr_smooth) if tr_smooth != 0 else 0
        minus_di = 100 * (minus_dm_smooth / tr_smooth) if tr_smooth != 0 else 0
        
        dx = 100 * abs(plus_di - minus_di) / (plus_di + minus_di) if (plus_di + minus_di) != 0 else 0
        
        if i == period:
            adx = dx
        else:
            adx = ((adx_values[-1] * (period - 1)) + dx) / period
            
        adx_values.append(adx)
    
    return adx_values

def analyze_signals(history, instrument):
    """Analyze trading signals based on technical indicators"""
    if not history or len(history) < 20:
        return {}
    
    # Extract price data
    closes = [row['BidClose'] for row in history]
    highs = [row['BidHigh'] for row in history]
    lows = [row['BidLow'] for row in history]
    
    # Calculate indicators
    rsi = calculate_rsi(closes)
    adx = calculate_adx(highs, lows, closes)
    
    signals = {
        'instrument': instrument,
        'total_bars': len(history),
        'current_rsi': rsi[-1] if len(rsi) > 0 else None,
        'current_adx': adx[-1] if len(adx) > 0 else None,
        'rsi_signals': [],
        'adx_trend': None,
        'recent_ranges': []
    }
    
    # Analyze RSI signals
    if len(rsi) > 0:
        for i, r in enumerate(rsi[-10:]):  # Last 10 bars
            if r < 30:
                signals['rsi_signals'].append({
                    'bar': len(history) - 10 + i,
                    'rsi': r,
                    'signal': 'OVERSOLD',
                    'date': str(history[len(history) - 10 + i]['Date'])
                })
            elif r > 70:
                signals['rsi_signals'].append({
                    'bar': len(history) - 10 + i,
                    'rsi': r,
                    'signal': 'OVERBOUGHT',
                    'date': str(history[len(history) - 10 + i]['Date'])
                })
    
    # Analyze ADX trend
    if len(adx) > 0:
        current_adx = adx[-1]
        if current_adx > 40:
            signals['adx_trend'] = 'STRONG_TREND'
        elif current_adx > 25:
            signals['adx_trend'] = 'TREND'
        else:
            signals['adx_trend'] = 'RANGE'
    
    # Recent ranges for level analysis
    for i in range(max(0, len(history)-10), len(history)):
        row = history[i]
        signals['recent_ranges'].append({
            'date': str(row['Date']),
            'high': row['BidHigh'],
            'low': row['BidLow'],
            'close': row['BidClose'],
            'range': row['BidHigh'] - row['BidLow']
        })
    
    return signals

def check_session_filter(timestamp, instrument):
    """Check if trade would pass session filter (v4.1)"""
    # Tokyo session: 00:00-09:00 UTC
    # For JPY pairs only
    
    if 'JPY' not in instrument:
        return True  # No session filter for non-JPY pairs
    
    # Convert timestamp to UTC hour
    if isinstance(timestamp, str):
        try:
            dt = datetime.fromisoformat(timestamp.replace('Z', '+00:00'))
            utc_hour = dt.hour
        except:
            return True  # Default to allowed if parsing fails
    else:
        utc_hour = timestamp.hour
    
    # Tokyo session: 00:00-09:00 UTC
    tokyo_start = 0
    tokyo_end = 9
    
    return tokyo_start <= utc_hour < tokyo_end

def main():
    print("="*80)
    print("COMPREHENSIVE 48-HOUR FOREX TRADING ANALYSIS")
    print(f"Analysis Time: {datetime.now()}")
    print("="*80)
    
    # Instruments to analyze
    instruments = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY']
    timeframes = ['H4', 'H1']
    
    with ForexConnect() as fx:
        print(f"\nConnecting to FXCM...")
        fx.login(USER_ID, PASSWORD, URL, CONNECTION)
        print(f"✓ Connected!")
        
        # Get account info
        accounts = fx.get_table(ForexConnect.ACCOUNTS)
        if accounts.size > 0:
            account = accounts.get_row(0)
            print(f"\nAccount: {account.account_id}")
            print(f"Balance: ${account.balance:,.2f}")
            print(f"Equity: ${account.equity:,.2f}")
        
        print(f"\n{'='*80}")
        print("CURRENT OPEN POSITIONS ANALYSIS")
        print("="*80)
        
        # Analyze current open positions
        trades = fx.get_table(ForexConnect.TRADES)
        open_positions = []
        
        if trades.size > 0:
            for i in range(trades.size):
                trade = trades.get_row(i)
                instrument = trade.instrument
                direction = 'LONG' if str(trade.buy_sell) == 'B' else 'SHORT'
                entry = trade.open_rate
                amount = trade.amount
                open_time = trade.open_time if hasattr(trade, 'open_time') else 'N/A'
                
                # Check session filter
                session_allowed = check_session_filter(open_time, instrument)
                
                # Get current price
                offers = fx.get_table(ForexConnect.OFFERS)
                current_price = None
                for j in range(offers.size):
                    o = offers.get_row(j)
                    if o.instrument == instrument:
                        current_price = o.bid if direction == 'LONG' else o.ask
                        break
                
                pip_mult = 0.01 if 'JPY' in instrument else 0.0001
                pnl_pips = 0
                if current_price:
                    if direction == 'LONG':
                        pnl_pips = (current_price - entry) / pip_mult
                    else:
                        pnl_pips = (entry - current_price) / pip_mult
                
                position = {
                    'instrument': instrument,
                    'direction': direction,
                    'entry': entry,
                    'current': current_price,
                    'amount': amount,
                    'pnl_pips': pnl_pips,
                    'open_time': open_time,
                    'session_allowed': session_allowed
                }
                open_positions.append(position)
                
                print(f"\n{instrument}:")
                print(f"  Direction: {direction}")
                print(f"  Entry: {entry:.5f}")
                print(f"  Current: {current_price:.5f}" if current_price else "  Current: N/A")
                print(f"  P/L: {pnl_pips:.1f} pips")
                print(f"  Open Time: {open_time}")
                print(f"  Session Filter: {'✓ PASS' if session_allowed else '✗ FAIL'}")
        else:
            print("No open positions")
        
        print(f"\n{'='*80}")
        print("MARKET DATA ANALYSIS - PAST 48 HOURS")
        print("="*80)
        
        # Analyze each instrument
        all_analysis = {}
        
        for instrument in instruments:
            print(f"\n📊 ANALYZING {instrument}")
            print("-" * 60)
            
            instrument_analysis = {}
            
            for tf in timeframes:
                print(f"\n  {tf} Analysis:")
                history = get_historical_data(fx, instrument, tf, days=2)
                
                if history:
                    # Calculate daily ranges
                    ranges = calculate_daily_ranges(history)
                    
                    # Analyze signals
                    signals = analyze_signals(history, instrument)
                    
                    instrument_analysis[tf] = {
                        'history': history,
                        'ranges': ranges,
                        'signals': signals
                    }
                    
                    print(f"    ✓ Retrieved {len(history)} bars")
                    
                    if ranges:
                        print(f"    ✓ Average Range: {ranges['avg_range']:.5f}")
                        print(f"    ✓ Max Range: {ranges['max_range']:.5f}")
                        print(f"    ✓ Min Range: {ranges['min_range']:.5f}")
                    
                    if signals:
                        print(f"    ✓ Current RSI: {signals['current_rsi']:.1f}" if signals['current_rsi'] else "    ✓ Current RSI: N/A")
                        print(f"    ✓ Current ADX: {signals['current_adx']:.1f}" if signals['current_adx'] else "    ✓ Current ADX: N/A")
                        print(f"    ✓ Trend Mode: {signals['adx_trend']}")
                        
                        if signals['rsi_signals']:
                            print(f"    ✓ Recent RSI Signals: {len(signals['rsi_signals'])}")
                            for sig in signals['rsi_signals'][-3:]:  # Show last 3
                                print(f"      {sig['signal']}: {sig['rsi']:.1f} ({sig['date'][:16]})")
                else:
                    print(f"    ✗ No data retrieved")
            
            all_analysis[instrument] = instrument_analysis
        
        print(f"\n{'='*80}")
        print("SIGNAL OPPORTUNITY ANALYSIS")
        print("="*80)
        
        # Analyze missed opportunities
        for instrument in instruments:
            print(f"\n🔍 {instrument} Opportunities:")
            
            if instrument in all_analysis:
                h1_data = all_analysis[instrument].get('H1', {})
                h4_data = all_analysis[instrument].get('H4', {})
                
                h1_signals = h1_data.get('signals', {})
                h4_signals = h4_data.get('signals', {})
                
                # Check for recent signals
                if h1_signals.get('rsi_signals'):
                    recent_signals = h1_signals['rsi_signals'][-5:]  # Last 5 signals
                    print(f"  Recent H1 RSI Signals:")
                    for sig in recent_signals:
                        session_ok = check_session_filter(sig['date'], instrument)
                        print(f"    {sig['signal']} @ {sig['rsi']:.1f} ({sig['date'][:16]}) - Session: {'✓' if session_ok else '✗'}")
                
                # Check current conditions
                current_rsi = h1_signals.get('current_rsi')
                current_adx = h1_signals.get('current_adx')
                adx_trend = h1_signals.get('adx_trend')
                
                if current_rsi is not None and current_adx is not None:
                    print(f"  Current Conditions:")
                    print(f"    RSI: {current_rsi:.1f} ({'Oversold' if current_rsi < 30 else 'Overbought' if current_rsi > 70 else 'Neutral'})")
                    print(f"    ADX: {current_adx:.1f} ({adx_trend})")
                    
                    # Signal conditions
                    if current_rsi < 30 and adx_trend in ['TREND', 'STRONG_TREND']:
                        print(f"    🟢 BULLISH SIGNAL: Oversold RSI + {adx_trend}")
                    elif current_rsi > 70 and adx_trend in ['TREND', 'STRONG_TREND']:
                        print(f"    🔴 BEARISH SIGNAL: Overbought RSI + {adx_trend}")
                    else:
                        print(f"    ⚪ NO CLEAR SIGNAL")
        
        fx.logout()
        print(f"\n{'='*80}")
        print("ANALYSIS COMPLETE")
        print("="*80)

if __name__ == '__main__':
    main()
