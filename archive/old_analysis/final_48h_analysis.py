#!/usr/bin/env python3
"""
Final 48-hour Forex Trading Analysis
Using actual historical data and current market conditions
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

def load_recent_data(instrument, timeframe='H1', hours_back=48):
    """Load recent historical data from CSV files"""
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
            return None
        
        # Load data
        df = pd.read_csv(filepath, sep='\t', header=None, 
                        names=['datetime', 'open', 'high', 'low', 'close', 'volume'])
        
        # Convert datetime
        df['datetime'] = pd.to_datetime(df['datetime'])
        
        # Get recent data (last 48 hours worth)
        recent_cutoff = df['datetime'].max() - timedelta(hours=hours_back)
        recent_data = df[df['datetime'] > recent_cutoff]
        
        return recent_data.sort_values('datetime')
        
    except Exception as e:
        print(f"Error loading {instrument} {timeframe} data: {e}")
        return None

def calculate_rsi(prices, period=14):
    """Calculate RSI"""
    if len(prices) < period:
        return [50] * len(prices)  # Neutral RSI if not enough data
    
    deltas = np.diff(prices)
    seed = deltas[:period]
    up = seed[seed >= 0].sum() / period
    down = -seed[seed < 0].sum() / period
    rs = up / down if down != 0 else 1
    rsi = [100 - (100 / (1 + rs))] * period
    
    for i in range(period, len(deltas)):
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
        rsi.append(100 - (100 / (1 + rs)))
    
    return rsi

def analyze_price_action(df, current_price):
    """Analyze price action and calculate signals"""
    if df is None or len(df) < 5:
        return {}
    
    # Calculate indicators
    closes = df['close'].values
    highs = df['high'].values
    lows = df['low'].values
    
    # RSI calculation
    rsi_values = calculate_rsi(closes)
    current_rsi = rsi_values[-1] if rsi_values else 50
    
    # Price trend
    recent_closes = closes[-5:]
    price_trend = "NEUTRAL"
    if len(recent_closes) >= 3:
        if recent_closes[-1] > recent_closes[0]:
            price_trend = "BULLISH"
        elif recent_closes[-1] < recent_closes[0]:
            price_trend = "BEARISH"
    
    # Support/Resistance
    recent_20 = df.tail(20)
    resistance = recent_20['high'].max()
    support = recent_20['low'].min()
    
    # Range analysis
    df['range'] = df['high'] - df['low']
    avg_range = df['range'].mean()
    current_range = df['range'].iloc[-1]
    
    # Position in range
    range_position = (current_price - support) / (resistance - support) if resistance != support else 0.5
    
    # Moving averages
    ma_10 = df['close'].tail(10).mean()
    ma_20 = df['close'].tail(20).mean() if len(df) >= 20 else df['close'].mean()
    
    return {
        'current_rsi': current_rsi,
        'price_trend': price_trend,
        'support': support,
        'resistance': resistance,
        'avg_range': avg_range,
        'current_range': current_range,
        'range_position': range_position,
        'ma_10': ma_10,
        'ma_20': ma_20,
        'recent_high': highs[-1],
        'recent_low': lows[-1],
        'recent_close': closes[-1],
        'total_bars': len(df)
    }

def get_current_prices(fx):
    """Get current market prices"""
    offers = fx.get_table(ForexConnect.OFFERS)
    prices = {}
    
    for i in range(offers.size):
        offer = offers.get_row(i)
        instrument = offer.instrument
        if instrument in ['EUR/JPY', 'GBP/JPY', 'AUD/JPY']:
            prices[instrument] = {
                'bid': offer.bid,
                'ask': offer.ask,
                'mid': (offer.bid + offer.ask) / 2
            }
    
    return prices

def check_session_time():
    """Check current session and time"""
    current_time = datetime.now()
    current_hour = current_time.hour
    
    # Session definitions
    tokyo_start, tokyo_end = 0, 9
    london_start, london_end = 7, 16
    ny_start, ny_end = 13, 21
    
    sessions = []
    if tokyo_start <= current_hour < tokyo_end:
        sessions.append("TOKYO")
    if london_start <= current_hour < london_end:
        sessions.append("LONDON")
    if ny_start <= current_hour < ny_end:
        sessions.append("NEW_YORK")
    
    return {
        'current_time': current_time,
        'current_hour': current_hour,
        'active_sessions': sessions,
        'tokyo_active': tokyo_start <= current_hour < tokyo_end
    }

def main():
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
        
        # Get current open positions
        trades = fx.get_table(ForexConnect.TRADES)
        print(f"\n{'='*80}")
        print("CURRENT OPEN POSITIONS (LIVE)")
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
        
        print(f"\nTotal Open P/L: {total_pips:.1f} pips")
        
        # Get current market prices
        current_prices = get_current_prices(fx)
        
        # Check session timing
        session_info = check_session_time()
        
        print(f"\n{'='*80}")
        print("48-HOUR JPY PAIRS ANALYSIS")
        print("="*80)
        
        jpy_pairs = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY']
        
        for pair in jpy_pairs:
            print(f"\n📊 {pair} ANALYSIS")
            print("-" * 60)
            
            if pair not in current_prices:
                print(f"  ✗ No current price data")
                continue
            
            current_data = current_prices[pair]
            current_price = current_data['mid']
            
            print(f"  Current Price: {current_price:.5f}")
            print(f"  Bid/Ask: {current_data['bid']:.5f} / {current_data['ask']:.5f}")
            print(f"  Spread: {(current_data['ask'] - current_data['bid'])*100:.1f} pips")
            
            # Load recent H1 data
            h1_data = load_recent_data(pair, 'H1', 48)
            if h1_data is not None and len(h1_data) > 0:
                analysis = analyze_price_action(h1_data, current_price)
                
                print(f"\n  📈 Price Action (Last 48 Hours):")
                print(f"    ✓ H1 Bars Analyzed: {analysis['total_bars']}")
                print(f"    ✓ Current RSI: {analysis['current_rsi']:.1f}")
                print(f"    ✓ Price Trend: {analysis['price_trend']}")
                print(f"    ✓ Support Level: {analysis['support']:.5f}")
                print(f"    ✓ Resistance Level: {analysis['resistance']:.5f}")
                print(f"    ✓ Range Position: {analysis['range_position']*100:.1f}%")
                print(f"    ✓ Average Range: {analysis['avg_range']:.5f} ({analysis['avg_range']*100:.0f} pips)")
                print(f"    ✓ Current Range: {analysis['current_range']:.5f} ({analysis['current_range']*100:.0f} pips)")
                print(f"    ✓ MA(10): {analysis['ma_10']:.5f}")
                print(f"    ✓ MA(20): {analysis['ma_20']:.5f}")
                
                # Signal analysis
                print(f"\n  🎯 Signal Analysis:")
                
                # RSI signals
                if analysis['current_rsi'] < 30:
                    print(f"    🟢 OVERSOLD: RSI {analysis['current_rsi']:.1f} - Potential BUY")
                elif analysis['current_rsi'] > 70:
                    print(f"    🔴 OVERBOUGHT: RSI {analysis['current_rsi']:.1f} - Potential SELL")
                elif analysis['current_rsi'] < 40:
                    print(f"    🟡 WEAK: RSI {analysis['current_rsi']:.1f} - Caution")
                elif analysis['current_rsi'] > 60:
                    print(f"    🟢 STRONG: RSI {analysis['current_rsi']:.1f} - Momentum")
                else:
                    print(f"    ⚪ NEUTRAL: RSI {analysis['current_rsi']:.1f}")
                
                # Range signals
                if analysis['range_position'] < 0.2:
                    print(f"    🟢 NEAR SUPPORT: {analysis['range_position']*100:.1f}% - Watch for bounce")
                elif analysis['range_position'] > 0.8:
                    print(f"    🔴 NEAR RESISTANCE: {analysis['range_position']*100:.1f}% - Watch for reversal")
                elif analysis['range_position'] < 0.4:
                    print(f"    🟡 LOWER RANGE: {analysis['range_position']*100:.1f}% - Cautious")
                elif analysis['range_position'] > 0.6:
                    print(f"    🟢 UPPER RANGE: {analysis['range_position']*100:.1f}% - Strong")
                
                # Price vs MA signals
                if current_price > analysis['ma_10']:
                    print(f"    🟢 ABOVE MA10: Short-term bullish")
                else:
                    print(f"    🔴 BELOW MA10: Short-term bearish")
                
                if current_price > analysis['ma_20']:
                    print(f"    🟢 ABOVE MA20: Medium-term bullish")
                else:
                    print(f"    🔴 BELOW MA20: Medium-term bearish")
                
                # Check current position
                pos = next((p for p in open_positions if p['instrument'] == pair), None)
                if pos:
                    print(f"\n  📍 Current Position Analysis:")
                    print(f"    Direction: {pos['direction']}")
                    print(f"    Entry: {pos['entry']:.5f}")
                    print(f"    P/L: {pos['pnl_pips']:.1f} pips")
                    
                    # Position alignment with signals
                    if pos['direction'] == 'LONG':
                        if analysis['current_rsi'] < 40 and analysis['range_position'] < 0.5:
                            print(f"    ✅ ALIGNED: Oversold conditions support LONG")
                        elif analysis['current_rsi'] > 65 or analysis['range_position'] > 0.8:
                            print(f"    ⚠️  RISK: Overbought/High range may reverse")
                        else:
                            print(f"    ⚪ NEUTRAL: Mixed signals")
                    else:  # SHORT
                        if analysis['current_rsi'] > 60 and analysis['range_position'] > 0.5:
                            print(f"    ✅ ALIGNED: Overbought conditions support SHORT")
                        elif analysis['current_rsi'] < 35 or analysis['range_position'] < 0.2:
                            print(f"    ⚠️  RISK: Oversold/Low range may reverse")
                        else:
                            print(f"    ⚪ NEUTRAL: Mixed signals")
                
                # Load H4 data for broader context
                h4_data = load_recent_data(pair, 'H4', 48)
                if h4_data is not None and len(h4_data) > 0:
                    h4_analysis = analyze_price_action(h4_data, current_price)
                    print(f"\n  📊 Broader Context (H4, 48h):")
                    print(f"    ✓ H4 Bars: {h4_analysis['total_bars']}")
                    print(f"    ✓ RSI: {h4_analysis['current_rsi']:.1f}")
                    print(f"    ✓ Support: {h4_analysis['support']:.5f}")
                    print(f"    ✓ Resistance: {h4_analysis['resistance']:.5f}")
                    print(f"    ✓ Avg Range: {h4_analysis['avg_range']:.5f} ({h4_analysis['avg_range']*100:.0f} pips)")
                    
                else:
                    print(f"    ✗ No H4 data available")
                    
            else:
                print(f"  ✗ No recent H1 data available")
        
        # Session analysis
        print(f"\n{'='*80}")
        print("SESSION FILTER & TIMING ANALYSIS (v4.1)")
        print("="*80)
        
        print(f"\n🕐 Current Market Time:")
        print(f"  UTC Time: {session_info['current_time'].strftime('%Y-%m-%d %H:%M')}")
        print(f"  Hour: {session_info['current_hour']}:00 UTC")
        print(f"  Active Sessions: {', '.join(session_info['active_sessions']) if session_info['active_sessions'] else 'CLOSED'}")
        
        # Tokyo session analysis
        tokyo_active = session_info['tokyo_active']
        print(f"\n🗾 Tokyo Session Analysis:")
        print(f"  Status: {'🟢 ACTIVE' if tokyo_active else '🔴 INACTIVE'} (00:00-09:00 UTC)")
        
        if tokyo_active:
            time_remaining = (9 - session_info['current_hour'])
            print(f"  Time Remaining: {time_remaining} hours")
            print(f"  ✅ JPY signals are ACTIVE")
        else:
            if session_info['current_hour'] >= 21:
                hours_until = (24 - session_info['current_hour']) + 0
                print(f"  Next Session: {hours_until} hours")
            else:
                hours_until = 0 - session_info['current_hour']
                if hours_until < 0:
                    hours_until += 24
                print(f"  Next Session: {hours_until} hours")
            print(f"  ⚠️  JPY signals are FILTERED")
        
        # Analyze JPY positions vs session filter
        print(f"\n📊 Position vs Session Filter:")
        for pos in jpy_positions:
            instrument = pos['instrument']
            session_ok = tokyo_active  # Simple check
            
            print(f"  {instrument}:")
            print(f"    P/L: {pos['pnl_pips']:.1f} pips")
            print(f"    Session Filter: {'✅ PASS' if session_ok else '❌ FAIL'}")
            
            if not session_ok and pos['pnl_pips'] < 0:
                print(f"    ⚠️  RECOMMENDATION: Consider exit (outside Tokyo session)")
            elif session_ok and pos['pnl_pips'] < -5:
                print(f"    ⚠️  RECOMMENDATION: Monitor for exit signal")
            elif session_ok and pos['pnl_pips'] > 5:
                print(f"    💡 RECOMMENDATION: Consider profit taking")
        
        # Get recent closed trades
        print(f"\n{'='*80}")
        print("RECENT TRADING PERFORMANCE (48H)")
        print("="*80)
        
        try:
            closed_trades = fx.get_table(ForexConnect.CLOSED_TRADES)
            if closed_trades.size > 0:
                recent_trades = []
                
                for i in range(closed_trades.size):
                    trade = closed_trades.get_row(i)
                    if hasattr(trade, 'close_time'):
                        try:
                            close_time_str = str(trade.close_time)
                            # Look for recent trades (last 48 hours)
                            if any(date in close_time_str for date in ['2026-04-15', '2026-04-14']):
                                recent_trades.append(trade)
                        except:
                            continue
                
                if recent_trades:
                    print(f"\nRecent Closed Trades (48h): {len(recent_trades)}")
                    
                    total_pnl = 0
                    wins = 0
                    losses = 0
                    jpy_trades = 0
                    session_aligned = 0
                    
                    for trade in recent_trades:
                        instrument = trade.instrument
                        direction = 'LONG' if str(trade.buy_sell) == 'B' else 'SHORT'
                        pnl = getattr(trade, 'pl', 0)
                        close_time = getattr(trade, 'close_time', 'N/A')
                        
                        total_pnl += pnl
                        if pnl > 0:
                            wins += 1
                        else:
                            losses += 1
                        
                        if 'JPY' in instrument:
                            jpy_trades += 1
                            # Check if trade was in Tokyo session
                            if check_session_time()['tokyo_active'] or '00:' in str(close_time) or '01:' in str(close_time) or '02:' in str(close_time) or '03:' in str(close_time) or '04:' in str(close_time) or '05:' in str(close_time) or '06:' in str(close_time) or '07:' in str(close_time) or '08:' in str(close_time):
                                session_aligned += 1
                        
                        print(f"  {instrument} {direction}: ${pnl:,.2f}")
                    
                    win_rate = (wins / (wins + losses) * 100) if (wins + losses) > 0 else 0
                    print(f"\nPerformance Summary:")
                    print(f"    Total P/L: ${total_pnl:,.2f}")
                    print(f"    Win Rate: {win_rate:.1f}% ({wins}W / {losses}L)")
                    print(f"    JPY Trades: {jpy_trades}")
                    if jpy_trades > 0:
                        print(f"    Tokyo Aligned: {session_aligned}/{jpy_trades}")
                    
                    if total_pnl < -20:
                        print(f"    🔴 POOR PERFORMANCE - Strategy review needed")
                    elif total_pnl > 20:
                        print(f"    🟢 GOOD PERFORMANCE - Keep consistent")
                    else:
                        print(f"    ⚪ NEUTRAL PERFORMANCE - Monitor closely")
                else:
                    print(f"\nNo recent closed trades found")
            else:
                print(f"\nNo closed trades available")
                
        except Exception as e:
            print(f"Could not analyze closed trades: {e}")
        
        fx.logout()
        
        # Final comprehensive recommendations
        print(f"\n{'='*80}")
        print("COMPREHENSIVE RECOMMENDATIONS")
        print("="*80)
        
        print(f"\n🎯 EXECUTIVE SUMMARY:")
        print(f"  • Account Equity: ${account.equity:,.2f}")
        print(f"  • Open P/L: {total_pips:.1f} pips")
        print(f"  • JPY Positions: {len(jpy_positions)}")
        print(f"  • Tokyo Session: {'Active' if tokyo_active else 'Inactive'}")
        print(f"  • Current Hour: {session_info['current_hour']}:00 UTC")
        
        # Risk assessment
        risk_level = "LOW"
        if abs(total_pips) > 15:
            risk_level = "HIGH"
        elif abs(total_pips) > 8:
            risk_level = "MEDIUM"
        
        print(f"  • Risk Level: {risk_level}")
        
        print(f"\n💡 IMMEDIATE ACTIONS:")
        
        # Position-specific recommendations
        for pos in jpy_positions:
            instrument = pos['instrument']
            pnl = pos['pnl_pips']
            
            if pnl < -8:
                print(f"  • 🔴 {instrument}: High loss ({pnl:.1f} pips) - Consider immediate exit")
            elif pnl < -3:
                print(f"  • 🟡 {instrument}: Moderate loss ({pnl:.1f} pips) - Monitor closely")
            elif pnl > 5:
                print(f"  • 🟢 {instrument}: Good profit ({pnl:.1f} pips) - Consider taking profit")
            else:
                print(f"  • ⚪ {instrument}: Small P/L ({pnl:.1f} pips) - Hold and monitor")
            
            if not tokyo_active:
                print(f"  • ⚠️  {instrument}: Outside Tokyo session - Reduced signal reliability")
        
        # Market opportunity recommendations
        print(f"\n🎯 SIGNAL OPPORTUNITIES (Next 24H):")
        
        for pair in jpy_pairs:
            if pair in current_prices:
                current_price = current_prices[pair]['mid']
                h1_data = load_recent_data(pair, 'H1', 48)
                
                if h1_data is not None and len(h1_data) > 0:
                    analysis = analyze_price_action(h1_data, current_price)
                    
                    # Generate specific recommendations
                    if tokyo_active:
                        if analysis['current_rsi'] < 30 and analysis['range_position'] < 0.3:
                            print(f"  • 🟢 {pair}: STRONG BUY - Oversold + Low range + Tokyo active")
                        elif analysis['current_rsi'] < 40 and analysis['range_position'] < 0.5:
                            print(f"  • 🟡 {pair}: WATCH BUY - Weak RSI + Lower range")
                        elif analysis['current_rsi'] > 70 and analysis['range_position'] > 0.7:
                            print(f"  • 🔴 {pair}: STRONG SELL - Overbought + High range + Tokyo active")
                        elif analysis['current_rsi'] > 60 and analysis['range_position'] > 0.5:
                            print(f"  • 🟠 {pair}: WATCH SELL - Strong RSI + Upper range")
                        else:
                            print(f"  • ⚪ {pair}: NEUTRAL - Mixed signals, wait for clarity")
                    else:
                        print(f"  • ⚪ {pair}: FILTERED - Outside Tokyo session (wait for 00:00 UTC)")
        
        print(f"\n⚠️  RISK MANAGEMENT:")
        
        # Risk alerts
        if len(jpy_positions) >= 2:
            print(f"  • Multiple JPY exposure - monitor correlation risk")
        if abs(total_pips) > 15:
            print(f"  • High drawdown detected - consider position reduction")
        if not tokyo_active and len(jpy_positions) > 0:
            print(f"  • JPY positions outside Tokyo session - monitor for exit signals")
        if len(open_positions) >= 3:
            print(f"  • Multiple open positions - watch for overexposure")
        
        print(f"\n📅 24-HOUR WATCHLIST:")
        print(f"  • 00:00 UTC: Tokyo session begins (JPY signals activate)")
        print(f"  • 07:00 UTC: London session begins (EUR/GBP signals)")
        print(f"  • 09:00 UTC: Tokyo session ends (JPY signals filter)")
        print(f"  • 13:00 UTC: New York session begins (USD signals)")
        print(f"  • 21:00 UTC: New York session ends (reduced activity)")
        
        print(f"\n🔍 KEY LEVELS TO WATCH:")
        for pair in jpy_pairs:
            if pair in current_prices:
                current_price = current_prices[pair]['mid']
                h1_data = load_recent_data(pair, 'H1', 48)
                
                if h1_data is not None and len(h1_data) > 0:
                    analysis = analyze_price_action(h1_data, current_price)
                    
                    print(f"  • {pair}:")
                    print(f"    Support: {analysis['support']:.5f}")
                    print(f"    Resistance: {analysis['resistance']:.5f}")
                    print(f"    Current: {current_price:.5f}")
                    print(f"    RSI: {analysis['current_rsi']:.1f}")
        
        print(f"\n{'='*80}")
        print("ANALYSIS COMPLETE - MONITOR MARKETS CLOSELY")
        print("="*80)

if __name__ == '__main__':
    main()
