#!/usr/bin/env python3
"""
Comprehensive 48-hour Forex Trading Analysis
Using historical data and current market conditions
"""

import os
import sys
import pandas as pd
import numpy as np
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from forexconnect import ForexConnect, fxcorepy, Common

USER_ID = os.environ.get('FXCM_USER_ID', 'D103537483')
PASSWORD = os.environ.get('FXCM_PASSWORD', 'gUy7p')
URL = os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp')
CONNECTION = os.environ.get('FXCM_CONNECTION', 'Demo')

def load_historical_data(instrument, timeframe='H1', days_back=2):
    """Load historical data from CSV files"""
    try:
        # Map instrument to data folder
        data_folder = f"data/{instrument.replace('/', '')}"
        
        if timeframe == 'H1':
            filename = f"{instrument.replace('/', '')}60.csv"
        elif timeframe == 'H4':
            filename = f"{instrument.replace('/', '')}240.csv"
        else:
            filename = f"{instrument.replace('/', '')}{timeframe}.csv"
        
        filepath = os.path.join(data_folder, filename)
        
        if not os.path.exists(filepath):
            # Try alternative filename format
            if timeframe == 'H1':
                filename = f"{instrument.replace('/', '')}-H1.csv"
            filepath = os.path.join(data_folder, filename)
        
        if not os.path.exists(filepath):
            return None
        
        # Load data
        df = pd.read_csv(filepath, sep='\t', header=None, 
                        names=['datetime', 'open', 'high', 'low', 'close', 'volume'])
        
        # Convert datetime
        df['datetime'] = pd.to_datetime(df['datetime'])
        
        # Filter for recent data
        cutoff_date = datetime.now() - timedelta(days=days_back*2)  # Get more data for analysis
        df = df[df['datetime'] > cutoff_date]
        
        # Sort by datetime
        df = df.sort_values('datetime')
        
        return df.tail(48) if timeframe == 'H1' else df.tail(12)  # Last 48 hours for H1, 12 for H4
        
    except Exception as e:
        print(f"Error loading {instrument} {timeframe} data: {e}")
        return None

def calculate_technical_indicators(df):
    """Calculate RSI and basic technical indicators"""
    if df is None or len(df) < 14:
        return {}
    
    # Calculate RSI
    delta = df['close'].diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=14).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
    rs = gain / loss
    rsi = 100 - (100 / (1 + rs))
    
    # Calculate moving averages
    sma_20 = df['close'].rolling(window=20).mean()
    sma_50 = df['close'].rolling(window=50).mean()
    
    # Calculate daily ranges
    df['range'] = df['high'] - df['low']
    
    return {
        'rsi': rsi.iloc[-1] if len(rsi) > 0 else 50,
        'rsi_series': rsi.tail(10),
        'sma_20': sma_20.iloc[-1] if len(sma_20) > 0 else df['close'].iloc[-1],
        'sma_50': sma_50.iloc[-1] if len(sma_50) > 0 else df['close'].iloc[-1],
        'avg_range': df['range'].mean(),
        'max_range': df['range'].max(),
        'min_range': df['range'].min(),
        'current_range': df['range'].iloc[-1]
    }

def analyze_market_conditions(df, current_price, instrument):
    """Analyze current market conditions and signals"""
    if df is None:
        return {}
    
    indicators = calculate_technical_indicators(df)
    
    # Price action analysis
    recent_closes = df['close'].tail(5).values
    price_trend = "NEUTRAL"
    if len(recent_closes) >= 3:
        if recent_closes[-1] > recent_closes[-3]:
            price_trend = "BULLISH"
        elif recent_closes[-1] < recent_closes[-3]:
            price_trend = "BEARISH"
    
    # RSI signals
    rsi_signal = "NEUTRAL"
    current_rsi = indicators.get('rsi', 50)
    if current_rsi < 30:
        rsi_signal = "OVERSOLD"
    elif current_rsi > 70:
        rsi_signal = "OVERBOUGHT"
    elif current_rsi < 40:
        rsi_signal = "WEAK"
    elif current_rsi > 60:
        rsi_signal = "STRONG"
    
    # Support/Resistance levels (simple pivot points)
    recent_data = df.tail(20)
    resistance = recent_data['high'].max()
    support = recent_data['low'].min()
    
    # Position relative to range
    range_position = (current_price - support) / (resistance - support) if resistance != support else 0.5
    
    return {
        'price_trend': price_trend,
        'rsi_signal': rsi_signal,
        'current_rsi': current_rsi,
        'support': support,
        'resistance': resistance,
        'range_position': range_position,
        'avg_range': indicators.get('avg_range', 0),
        'current_range': indicators.get('current_range', 0),
        'sma_20': indicators.get('sma_20', current_price),
        'sma_50': indicators.get('sma_50', current_price)
    }

def check_session_filter(timestamp_str, instrument):
    """Check if timestamp falls within Tokyo session for JPY pairs"""
    if 'JPY' not in instrument:
        return True
    
    try:
        # Parse timestamp (handle different formats)
        if 'T' in timestamp_str:
            dt = datetime.fromisoformat(timestamp_str.replace('Z', '+00:00'))
        else:
            dt = datetime.strptime(timestamp_str.split()[0], '%Y-%m-%d')
        
        utc_hour = dt.hour
        # Tokyo session: 00:00-09:00 UTC
        return 0 <= utc_hour < 9
    except:
        return True

def analyze_48h_trading():
    """Main analysis function"""
    print("="*80)
    print("COMPREHENSIVE 48-HOUR FOREX TRADING ANALYSIS")
    print(f"Analysis Time: {datetime.now()}")
    print("="*80)
    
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
        
        # Get current prices
        offers = fx.get_table(ForexConnect.OFFERS)
        current_prices = {}
        
        for i in range(offers.size):
            offer = offers.get_row(i)
            instrument = offer.instrument
            if instrument in ['EUR/JPY', 'GBP/JPY', 'AUD/JPY', 'USD/CHF']:
                current_prices[instrument] = {
                    'bid': offer.bid,
                    'ask': offer.ask,
                    'high': offer.high if hasattr(offer, 'high') else offer.bid,
                    'low': offer.low if hasattr(offer, 'low') else offer.ask
                }
        
        # Get current open positions
        trades = fx.get_table(ForexConnect.TRADES)
        print(f"\n{'='*80}")
        print("CURRENT OPEN POSITIONS ANALYSIS")
        print("="*80)
        
        open_positions = []
        total_pips = 0
        jpy_positions = []
        
        if trades.size > 0:
            for i in range(trades.size):
                trade = trades.get_row(i)
                instrument = trade.instrument
                direction = 'LONG' if str(trade.buy_sell) == 'B' else 'SHORT'
                entry = trade.open_rate
                amount = trade.amount
                
                # Get current price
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
                    'pnl_pips': pnl_pips,
                    'open_time': getattr(trade, 'open_time', 'N/A')
                }
                
                open_positions.append(position)
                total_pips += pnl_pips
                
                if 'JPY' in instrument:
                    jpy_positions.append(position)
                
                print(f"\n{instrument}:")
                print(f"  Direction: {direction}")
                print(f"  Entry: {entry:.5f}")
                print(f"  Current: {current_price:.5f}" if current_price else "  Current: N/A")
                print(f"  P/L: {pnl_pips:.1f} pips")
                
                # Check if this would pass session filter
                if 'JPY' in instrument:
                    session_ok = check_session_filter(str(getattr(trade, 'open_time', '')), instrument)
                    print(f"  Session Filter (v4.1): {'✓ PASS' if session_ok else '✗ FAIL'}")
        
        print(f"\nTotal Open P/L: {total_pips:.1f} pips")
        
        # Analyze JPY pairs
        print(f"\n{'='*80}")
        print("48-HOUR JPY PAIRS ANALYSIS")
        print("="*80)
        
        jpy_pairs = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY']
        
        for pair in jpy_pairs:
            print(f"\n📊 {pair} ANALYSIS")
            print("-" * 60)
            
            if pair not in current_prices:
                print(f"  ✗ No current price data available")
                continue
            
            current_data = current_prices[pair]
            current_mid = (current_data['bid'] + current_data['ask']) / 2
            
            print(f"  Current Price: {current_mid:.5f}")
            print(f"  Bid/Ask: {current_data['bid']:.5f} / {current_data['ask']:.5f}")
            print(f"  Spread: {(current_data['ask'] - current_data['bid'])*100:.1f} pips")
            
            # Load H1 data for last 48 hours
            h1_data = load_historical_data(pair, 'H1', 2)
            if h1_data is not None and len(h1_data) > 0:
                market_analysis = analyze_market_conditions(h1_data, current_mid, pair)
                
                print(f"\n  Technical Analysis (H1, 48h):")
                print(f"    ✓ Price Bars: {len(h1_data)}")
                print(f"    ✓ Price Trend: {market_analysis['price_trend']}")
                print(f"    ✓ RSI Signal: {market_analysis['rsi_signal']} ({market_analysis['current_rsi']:.1f})")
                print(f"    ✓ Support: {market_analysis['support']:.5f}")
                print(f"    ✓ Resistance: {market_analysis['resistance']:.5f}")
                print(f"    ✓ Range Position: {market_analysis['range_position']*100:.1f}%")
                print(f"    ✓ Avg Range: {market_analysis['avg_range']:.5f} ({market_analysis['avg_range']*100:.0f} pips)")
                print(f"    ✓ Current Range: {market_analysis['current_range']:.5f} ({market_analysis['current_range']*100:.0f} pips)")
                
                # Load H4 data for broader context
                h4_data = load_historical_data(pair, 'H4', 2)
                if h4_data is not None and len(h4_data) > 0:
                    h4_analysis = analyze_market_conditions(h4_data, current_mid, pair)
                    print(f"\n  Broader Context (H4, 48h):")
                    print(f"    ✓ Price Bars: {len(h4_data)}")
                    print(f"    ✓ RSI: {h4_analysis['current_rsi']:.1f}")
                    print(f"    ✓ Support: {h4_analysis['support']:.5f}")
                    print(f"    ✓ Resistance: {h4_analysis['resistance']:.5f}")
                    
                    # Calculate potential signals
                    current_rsi = market_analysis['current_rsi']
                    price_vs_sma20 = current_mid - market_analysis['sma_20']
                    
                    print(f"\n  Signal Analysis:")
                    
                    # RSI-based signals
                    if current_rsi < 30:
                        print(f"    🟢 OVERSOLD SIGNAL: RSI {current_rsi:.1f}")
                    elif current_rsi > 70:
                        print(f"    🔴 OVERBOUGHT SIGNAL: RSI {current_rsi:.1f}")
                    
                    # Price vs MA signals
                    if price_vs_sma20 > 0.001:
                        print(f"    🟢 ABOVE MA20: +{price_vs_sma20:.5f}")
                    elif price_vs_sma20 < -0.001:
                        print(f"    🔴 BELOW MA20: {price_vs_sma20:.5f}")
                    
                    # Range-based signals
                    if market_analysis['range_position'] < 0.2:
                        print(f"    🟢 NEAR SUPPORT: {market_analysis['range_position']*100:.1f}% of range")
                    elif market_analysis['range_position'] > 0.8:
                        print(f"    🔴 NEAR RESISTANCE: {market_analysis['range_position']*100:.1f}% of range")
                    
                    # Check if we have a position in this pair
                    pos = next((p for p in open_positions if p['instrument'] == pair), None)
                    if pos:
                        print(f"\n  Current Position Analysis:")
                        print(f"    Direction: {pos['direction']}")
                        print(f"    Entry: {pos['entry']:.5f}")
                        print(f"    P/L: {pos['pnl_pips']:.1f} pips")
                        
                        # Check if position aligns with signals
                        if pos['direction'] == 'LONG':
                            if current_rsi < 35 or market_analysis['range_position'] < 0.3:
                                print(f"    ✅ ALIGNED: Oversold conditions support LONG")
                            elif current_rsi > 65 or market_analysis['range_position'] > 0.7:
                                print(f"    ⚠️  REVERSE RISK: Overbought conditions may reverse")
                        else:  # SHORT
                            if current_rsi > 65 or market_analysis['range_position'] > 0.7:
                                print(f"    ✅ ALIGNED: Overbought conditions support SHORT")
                            elif current_rsi < 35 or market_analysis['range_position'] < 0.3:
                                print(f"    ⚠️  REVERSE RISK: Oversold conditions may reverse")
                    
                else:
                    print(f"  ✗ No H4 data available")
            else:
                print(f"  ✗ No H1 data available")
        
        # Session filter analysis
        print(f"\n{'='*80}")
        print("SESSION FILTER ANALYSIS (v4.1 - Tokyo Session)")
        print("="*80)
        
        current_hour = datetime.now().hour
        tokyo_active = 0 <= current_hour < 9
        
        print(f"\nCurrent UTC Time: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
        print(f"Tokyo Session Status: {'🟢 ACTIVE' if tokyo_active else '🔴 INACTIVE'} (00:00-09:00 UTC)")
        print(f"Current Hour: {current_hour}:00 UTC")
        
        # Analyze recent signals that would have been filtered
        for pair in jpy_pairs:
            print(f"\n{pair} Session Analysis:")
            
            # Check if we have recent data
            h1_data = load_historical_data(pair, 'H1', 2)
            if h1_data is not None and len(h1_data) > 0:
                # Count signals in last 48 hours
                oversold_signals = 0
                overbought_signals = 0
                tokyo_signals = 0
                total_signals = 0
                
                for i, row in h1_data.iterrows():
                    # Simple signal detection based on RSI-like calculation
                    if i >= 14:  # Need enough data for RSI
                        recent_data = h1_data.iloc[max(0, i-14):i+1]
                        if len(recent_data) >= 14:
                            # Simple momentum calculation
                            price_change = (row['close'] - recent_data['close'].iloc[0]) / recent_data['close'].iloc[0]
                            
                            if price_change < -0.005:  # 0.5% down
                                total_signals += 1
                                if check_session_filter(str(row['datetime']), pair):
                                    tokyo_signals += 1
                                    if price_change < -0.01:  # 1% down
                                        oversold_signals += 1
                            elif price_change > 0.005:  # 0.5% up
                                total_signals += 1
                                if check_session_filter(str(row['datetime']), pair):
                                    tokyo_signals += 1
                                    if price_change > 0.01:  # 1% up
                                        overbought_signals += 1
                
                print(f"  Potential Signals (48h): {total_signals}")
                print(f"  Tokyo Session Signals: {tokyo_signals}")
                print(f"  Filtered Out Signals: {total_signals - tokyo_signals}")
                if total_signals > 0:
                    print(f"  Filter Efficiency: {(tokyo_signals/total_signals*100):.1f}%")
                
                # Current session status
                if tokyo_active:
                    print(f"  ✅ TOKYO SESSION ACTIVE - Signals allowed")
                else:
                    print(f"  ⚠️  TOKYO SESSION INACTIVE - Signals filtered")
        
        # Performance analysis
        print(f"\n{'='*80}")
        print("PERFORMANCE ANALYSIS")
        print("="*80)
        
        # Get closed trades for last 48 hours
        try:
            closed_trades = fx.get_table(ForexConnect.CLOSED_TRADES)
            if closed_trades.size > 0:
                recent_closed = []
                cutoff_time = datetime.now() - timedelta(hours=48)
                
                for i in range(closed_trades.size):
                    trade = closed_trades.get_row(i)
                    if hasattr(trade, 'close_time'):
                        try:
                            close_time_str = str(trade.close_time)
                            # Check if recent (last 48 hours)
                            if '2026-04-15' in close_time_str or '2026-04-14' in close_time_str:
                                recent_closed.append(trade)
                        except:
                            continue
                
                if recent_closed:
                    print(f"\nClosed Trades (Last 48h): {len(recent_closed)}")
                    
                    total_pnl = 0
                    wins = 0
                    losses = 0
                    jpy_trades = 0
                    
                    for trade in recent_closed:
                        instrument = trade.instrument
                        pnl = getattr(trade, 'pl', 0)
                        direction = 'LONG' if str(trade.buy_sell) == 'B' else 'SHORT'
                        
                        total_pnl += pnl
                        if pnl > 0:
                            wins += 1
                        else:
                            losses += 1
                        
                        if 'JPY' in instrument:
                            jpy_trades += 1
                        
                        print(f"  {instrument} {direction}: ${pnl:,.2f}")
                    
                    win_rate = (wins / (wins + losses) * 100) if (wins + losses) > 0 else 0
                    print(f"\nSummary:")
                    print(f"  Total P/L: ${total_pnl:,.2f}")
                    print(f"  Win Rate: {win_rate:.1f}% ({wins}W / {losses}L)")
                    print(f"  JPY Trades: {jpy_trades}")
                    
                    if total_pnl < 0:
                        print(f"  🔴 NEGATIVE PERFORMANCE - Review strategy")
                    elif total_pnl > 20:
                        print(f"  🟢 POSITIVE PERFORMANCE - Good execution")
                    else:
                        print(f"  ⚪ NEUTRAL PERFORMANCE - Monitor closely")
                
        except Exception as e:
            print(f"Could not analyze closed trades: {e}")
        
        fx.logout()
        
        # Final recommendations
        print(f"\n{'='*80}")
        print("FINAL RECOMMENDATIONS")
        print("="*80)
        
        print(f"\n🎯 KEY FINDINGS:")
        print(f"  • Current Open P/L: {total_pips:.1f} pips")
        print(f"  • JPY Positions: {len(jpy_positions)}")
        print(f"  • Tokyo Session: {'Active' if tokyo_active else 'Inactive'}")
        
        if total_pips < -10:
            print(f"  • 🔴 HIGH DRAWDOWN DETECTED")
        elif total_pips > 5:
            print(f"  • 🟢 POSITIVE PERFORMANCE")
        else:
            print(f"  • ⚪ NEUTRAL PERFORMANCE")
        
        print(f"\n💡 IMMEDIATE ACTIONS:")
        
        # Specific recommendations for current positions
        for pos in open_positions:
            instrument = pos['instrument']
            if 'JPY' in instrument:
                if pos['pnl_pips'] < -10:
                    print(f"  • Consider reducing {instrument} position (loss: {pos['pnl_pips']:.1f} pips)")
                elif pos['pnl_pips'] > 5:
                    print(f"  • Monitor {instrument} for profit taking (gain: {pos['pnl_pips']:.1f} pips)")
                
                if not tokyo_active and pos['pnl_pips'] < 0:
                    print(f"  • ⚠️  {instrument}: Outside Tokyo session, consider exit")
        
        print(f"\n🎯 SIGNAL OPPORTUNITIES:")
        
        # Based on current market conditions
        for pair in jpy_pairs:
            if pair in current_prices:
                current_mid = (current_prices[pair]['bid'] + current_prices[pair]['ask']) / 2
                h1_data = load_historical_data(pair, 'H1', 2)
                
                if h1_data is not None and len(h1_data) > 0:
                    analysis = analyze_market_conditions(h1_data, current_mid, pair)
                    
                    if analysis['rsi_signal'] == 'OVERSOLD' and tokyo_active:
                        print(f"  • 🟢 {pair}: Oversold RSI + Tokyo session = BUY SIGNAL")
                    elif analysis['rsi_signal'] == 'OVERBOUGHT' and tokyo_active:
                        print(f"  • 🔴 {pair}: Overbought RSI + Tokyo session = SELL SIGNAL")
                    elif analysis['range_position'] < 0.3 and tokyo_active:
                        print(f"  • 🟢 {pair}: Near support + Tokyo session = WATCH FOR BOUNCE")
                    elif analysis['range_position'] > 0.8 and tokyo_active:
                        print(f"  • 🔴 {pair}: Near resistance + Tokyo session = WATCH FOR REVERSAL")
        
        print(f"\n⚠️  RISK MANAGEMENT:")
        if len(jpy_positions) >= 2:
            print(f"  • Multiple JPY exposure - monitor correlation risk")
        if abs(total_pips) > 15:
            print(f"  • High drawdown - consider position size reduction")
        if not tokyo_active and len(jpy_positions) > 0:
            print(f"  • Outside Tokyo session with JPY positions - monitor closely")
        
        print(f"\n📅 NEXT 24H WATCHLIST:")
        print(f"  • 00:00 UTC: Tokyo session begins (JPY signals active)")
        print(f"  • 09:00 UTC: Tokyo session ends (JPY signals filtered)")
        print(f"  • Monitor current positions for exit signals")
        print(f"  • Watch for RSI extremes on JPY pairs")
        
        print(f"\n{'='*80}")
        print("ANALYSIS COMPLETE")
        print("="*80)

if __name__ == '__main__':
    analyze_48h_trading()
