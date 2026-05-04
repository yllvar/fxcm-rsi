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
        
        # Convert to list if it's an array
        if hasattr(history, 'size'):
            if history.size == 0:
                return []
            # Convert to list of dictionaries
            data_list = []
            for i in range(history.size):
                row = history.get_row(i)
                data_list.append({
                    'Date': getattr(row, 'date', getattr(row, 'Date', 'N/A')),
                    'BidOpen': getattr(row, 'bid_open', getattr(row, 'BidOpen', 0)),
                    'BidHigh': getattr(row, 'bid_high', getattr(row, 'BidHigh', 0)),
                    'BidLow': getattr(row, 'bid_low', getattr(row, 'BidLow', 0)),
                    'BidClose': getattr(row, 'bid_close', getattr(row, 'BidClose', 0)),
                    'Volume': getattr(row, 'volume', getattr(row, 'Volume', 0))
                })
            return data_list
        elif isinstance(history, list):
            return history
        else:
            return []
            
    except Exception as e:
        print(f"Error fetching {instrument} {timeframe} data: {e}")
        return []

def calculate_daily_ranges(history):
    """Calculate daily ranges and statistics from historical data"""
    if not history:
        return {}
    
    stats = {
        'total_bars': len(history),
        'avg_range': 0,
        'max_range': 0,
        'min_range': float('inf'),
        'ranges': [],
        'daily_stats': []
    }
    
    for i, row in enumerate(history):
        if 'BidHigh' in row and 'BidLow' in row:
            high_low_range = row['BidHigh'] - row['BidLow']
            open_close_range = abs(row['BidClose'] - row['BidOpen'])
            stats['ranges'].append(high_low_range)
            
            daily_stat = {
                'date': str(row['Date']),
                'open': row['BidOpen'],
                'high': row['BidHigh'],
                'low': row['BidLow'],
                'close': row['BidClose'],
                'range': high_low_range,
                'open_close_range': open_close_range,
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
    
    signals = {
        'instrument': instrument,
        'total_bars': len(history),
        'current_rsi': rsi[-1] if len(rsi) > 0 else None,
        'recent_closes': closes[-10:],
        'recent_highs': highs[-10:],
        'recent_lows': lows[-10:],
        'rsi_signals': [],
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
        total_pnl = 0
        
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
                total_pnl += pnl_pips
                
                print(f"\n{instrument}:")
                print(f"  Direction: {direction}")
                print(f"  Entry: {entry:.5f}")
                print(f"  Current: {current_price:.5f}" if current_price else "  Current: N/A")
                print(f"  P/L: {pnl_pips:.1f} pips")
                print(f"  Open Time: {open_time}")
                print(f"  Session Filter: {'✓ PASS' if session_allowed else '✗ FAIL'}")
        else:
            print("No open positions")
        
        print(f"\nTotal Open P/L: {total_pnl:.1f} pips")
        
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
                
                if len(history) > 0:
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
                    
                    if ranges and ranges['total_bars'] > 0:
                        print(f"    ✓ Average Range: {ranges['avg_range']:.5f}")
                        print(f"    ✓ Max Range: {ranges['max_range']:.5f}")
                        print(f"    ✓ Min Range: {ranges['min_range']:.5f}")
                        
                        # Show last few bars
                        if len(ranges['daily_stats']) > 0:
                            last_bar = ranges['daily_stats'][-1]
                            print(f"    ✓ Latest: O:{last_bar['open']:.5f} H:{last_bar['high']:.5f} L:{last_bar['low']:.5f} C:{last_bar['close']:.5f}")
                    
                    if signals:
                        print(f"    ✓ Current RSI: {signals['current_rsi']:.1f}" if signals['current_rsi'] else "    ✓ Current RSI: N/A")
                        print(f"    ✓ Trend Context: RSI-based analysis")
                        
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
                
                if current_rsi is not None:
                    print(f"  Current Conditions:")
                    print(f"    RSI: {current_rsi:.1f} ({'Oversold' if current_rsi < 30 else 'Overbought' if current_rsi > 70 else 'Neutral'})")
                    
                    # Signal conditions
                    if current_rsi < 30:
                        print(f"    🟢 BULLISH SIGNAL: Oversold RSI condition")
                    elif current_rsi > 70:
                        print(f"    🔴 BEARISH SIGNAL: Overbought RSI condition")
                    else:
                        print(f"    ⚪ NO CLEAR SIGNAL")
                
                # Show recent price action
                if h1_signals.get('recent_ranges'):
                    recent = h1_signals['recent_ranges'][-3:]
                    print(f"  Recent Price Action:")
                    for bar in recent:
                        print(f"    {bar['date'][:16]}: Range {bar['range']:.3f}, Close {bar['close']:.5f}")
        
        print(f"\n{'='*80}")
        print("SESSION FILTER ANALYSIS (v4.1)")
        print("="*80)
        
        # Analyze session filter impact
        for instrument in instruments:
            print(f"\n🕐 {instrument} Session Analysis:")
            
            if instrument in all_analysis:
                h1_data = all_analysis[instrument].get('H1', {})
                h1_signals = h1_data.get('signals', {})
                
                if h1_signals.get('rsi_signals'):
                    total_signals = len(h1_signals['rsi_signals'])
                    session_passed = sum(1 for sig in h1_signals['rsi_signals'] 
                                       if check_session_filter(sig['date'], instrument))
                    
                    print(f"  Total RSI Signals (48h): {total_signals}")
                    print(f"  Tokyo Session Signals: {session_passed}")
                    print(f"  Filtered Out Signals: {total_signals - session_passed}")
                    print(f"  Filter Efficiency: {(session_passed/total_signals*100):.1f}%" if total_signals > 0 else "  Filter Efficiency: N/A")
        
        fx.logout()
        print(f"\n{'='*80}")
        print("ANALYSIS COMPLETE")
        print("="*80)

if __name__ == '__main__':
    main()
