#!/usr/bin/env python3
"""Proper forensic analysis"""

from forexconnect import ForexConnect
import pandas as pd
import numpy as np
from datetime import datetime, timedelta

fx = ForexConnect()
fx.login('D103537483', 'gUy7p', 'www.fxcorporate.com/Hosts.jsp', 'Demo')

# Check each closing trade
trades = [
    ('GBP/JPY', '2026-04-27 14:03:28', 215.795),  # Trade 1
    ('GBP/JPY', '2026-04-27 10:03:28', 215.795),  # Trade with issue
]

for instrument, trade_time, entry_price in trades[:1]:
    # Get data BEFORE trade
    dt = datetime.strptime(trade_time, '%Y-%m-%d %H:%M:%S')
    
    # Get H4 data
    df = fx.get_history(instrument=instrument, timeframe='H4',
                date_from=dt - timedelta(days=3), date_to=dt)
    
    df = pd.DataFrame(df)
    df['Date'] = pd.to_datetime(df['Date'])
    df = df.sort_values('Date').set_index('Date')
    df = df.rename(columns={'BidClose': 'Close', 'BidOpen': 'Open', 'BidHigh': 'High', 'BidLow': 'Low'})
    
    # Calculate DI (same as code)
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
    atr = tr.replace(0, np.nan).rolling(14).mean()
    
    plus_di = 100 * (plus_dm.rolling(14).mean() / atr)
    minus_di = 100 * (minus_dm.rolling(14).mean() / atr)
    plus_di = plus_di.replace([np.inf, -np.inf], np.nan)
    minus_di = minus_di.replace([np.inf, -np.inf], np.nan)
    
    # iloc[-2]
    h4_prev = df.iloc[-2]
    pdi = plus_di.iloc[-2]
    mdi = minus_di.iloc[-2]
    
    # Swing calculation code does
    df['IsSwingHigh'] = False
    df['IsSwingLow'] = False
    for i in range(3, len(df) - 3):
        if df['High'].iloc[i] > df['High'].iloc[i-1] and df['High'].iloc[i] > df['High'].iloc[i-2]:
            if df['High'].iloc[i] > df['High'].iloc[i+1] and df['High'].iloc[i] > df['High'].iloc[i+2]:
                df.loc[df.index[i], 'IsSwingHigh'] = True
        if df['Low'].iloc[i] < df['Low'].iloc[i-1] and df['Low'].iloc[i] < df['Low'].iloc[i-2]:
            if df['Low'].iloc[i] < df['Low'].iloc[i+1] and df['Low'].iloc[i] < df['Low'].iloc[i+2]:
                df.loc[df.index[i], 'IsSwingLow'] = True
    
    swing_highs = df[df['IsSwingHigh']]['High']
    swing_lows = df[df['IsSwingLow']]['Low']
    
    swing_high = swing_highs.iloc[-1] if len(swing_highs) > 0 else None
    swing_low = swing_lows.iloc[-1] if len(swing_lows) > 0 else None
    
    # Current price from live system (would be offer.bid)
    current = df['Close'].iloc[-1]
    
    print(f"\n{instrument} @ {trade_time}:")
    print(f"  H4 bar used: {df.index[-2]}")
    print(f"  DI: +{pdi:.1f} -DI={mdi:.1f}")
    print(f"  Swing High: {swing_high}")
    print(f"  Swing Low: {swing_low}")
    print(f"  Current price: {current}")
    print(f"  Entry price: {entry_price}")
    print(f"")
    print(f"  LONG check (if DI UP):")
    print(f"    +DI > -DI? {pdi > mdi}")
    print(f"    price > swing_high? {current > swing_high}")
    print(f"    Would generate LONG? {pdi > mdi and current > swing_high}")
    print(f"")
    print(f"  SHORT check (if DI DOWN):")
    print(f"    -DI > +DI? {mdi > pdi}")
    print(f"    price < swing_low? {current < swing_low}")
    print(f"    Would generate SHORT? {mdi > pdi and current < swing_low}")

fx.logout()