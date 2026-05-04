#!/usr/bin/env python3
"""Verify trade signal generation using exact timestamps"""

from forexconnect import ForexConnect
import pandas as pd
import numpy as np
from datetime import datetime, timedelta

fx = ForexConnect()
fx.login('D103537483', 'gUy7p', 'www.fxcorporate.com/Hosts.jsp', 'Demo')

trades = [
    ('GBP/JPY', '2026-04-26 20:00', 'BUY'),
    ('EUR/JPY', '2026-04-26 20:00', 'SELL'),
    ('GBP/JPY', '2026-04-26 20:00', 'BUY'),
    ('GBP/JPY', '2026-04-27 04:00', 'SELL'),
    ('AUD/JPY', '2026-04-27 08:00', 'BUY'),
    ('AUD/JPY', '2026-04-27 08:00', 'SELL'),
]

for instrument, trade_time, actual in trades[:5]:
    print(f"\n=== {instrument} @ {trade_time} (actual: {actual}) ===")
    
    dt = datetime.strptime(trade_time, '%Y-%m-%d %H:%M') + timedelta(hours=2)
    df = fx.get_history(instrument=instrument, timeframe='H4', 
                date_from=dt - timedelta(days=5), date_to=dt)
    if df is None or len(df) < 10:
        continue
    
    df = pd.DataFrame(df)
    df['Date'] = pd.to_datetime(df['Date'])
    df = df.sort_values('Date').set_index('Date')
    df = df.rename(columns={'BidClose': 'Close', 'BidOpen': 'Open', 'BidHigh': 'High', 'BidLow': 'Low'})
    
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
    atr = tr.rolling(window=14).mean()
    
    plus_di = 100 * (plus_dm.rolling(window=14).mean() / atr.replace(0, np.nan))
    minus_di = 100 * (minus_dm.rolling(window=14).mean() / atr.replace(0, np.nan))
    
    h4_prev = df.iloc[-2]
    bar_time = h4_prev.name
    
    pdi = plus_di.loc[:bar_time].iloc[-1]
    mdi = minus_di.loc[:bar_time].iloc[-1]
    
    expected = 'LONG' if pdi > mdi else 'SHORT'
    match = 'OK' if expected == actual else 'MISMATCH'
    
    print(f"  H4 bar: {bar_time}")
    print(f"  +DI: {pdi:.1f}, -DI: {mdi:.1f} -> {expected} vs {actual} [{match}]")

fx.logout()