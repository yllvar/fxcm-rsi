#!/usr/bin/env python3
"""Simulate live signal logic to find bug"""

from forexconnect import ForexConnect
import pandas as pd
import numpy as np
from datetime import datetime, timedelta

fx = ForexConnect()
fx.login('D103537483', 'gUy7p', 'www.fxcorporate.com/Hosts.jsp', 'Demo')

# Problematic trade: AUD/JPY 2026-04-23 13:41 - BUY but DI said SELL
# Let's check exactly what the live system sees at that time

instrument = 'AUD/JPY'
dt = datetime(2026, 4, 23, 14, 0)  # Get data around trade time

df = fx.get_history(instrument=instrument, timeframe='H4', 
            date_from=dt - timedelta(days=5), date_to=dt)

df = pd.DataFrame(df)
df['Date'] = pd.to_datetime(df['Date'])
df = df.sort_values('Date').set_index('Date')
df = df.rename(columns={'BidClose': 'Close', 'BidOpen': 'Open', 'BidHigh': 'High', 'BidLow': 'Low'})

# Calculate swing points exactly like live system
def calculate_swing_points(df, lookback=3):
    df = df.copy()
    df['IsSwingHigh'] = False
    df['IsSwingLow'] = False
    
    for i in range(lookback, len(df) - lookback):
        # Swing high: higher than surrounding bars
        if df['High'].iloc[i] > df['High'].iloc[i-1] and df['High'].iloc[i] > df['High'].iloc[i-2]:
            if df['High'].iloc[i] > df['High'].iloc[i+1] and df['High'].iloc[i] > df['High'].iloc[i+2]:
                df.loc[df.index[i], 'IsSwingHigh'] = True
        # Swing low: lower than surrounding bars
        if df['Low'].iloc[i] < df['Low'].iloc[i-1] and df['Low'].iloc[i] < df['Low'].iloc[i-2]:
            if df['Low'].iloc[i] < df['Low'].iloc[i+1] and df['Low'].iloc[i] < df['Low'].iloc[i+2]:
                df.loc[df.index[i], 'IsSwingLow'] = True
    
    return df

df = calculate_swing_points(df, lookback=3)

# Calculate DI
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

# Get iloc[-2] values
df['PLUS_DI'] = plus_di
df['MINUS_DI'] = minus_di

h4_prev = df.iloc[-2]
pdi = h4_prev['PLUS_DI']
mdi = h4_prev['MINUS_DI']

# Get swing points
swing_highs = df[df['IsSwingHigh']]['High']
swing_lows = df[df['IsSwingLow']]['Low']

swing_high = swing_highs.iloc[-1] if len(swing_highs) > 0 else None
swing_low = swing_lows.iloc[-1] if len(swing_lows) > 0 else None

# Current price (latest close)
current_price = df['Close'].iloc[-1]

print(f"AUD/JPY @ {df.index[-1]}:")
print(f"  +DI={pdi:.1f}, -DI={mdi:.1f}")
print(f"  Current price: {current_price}")
print(f"  Swing high: {swing_high}")
print(f"  Swing low: {swing_low}")

# Signal logic from live system
if pdi > mdi:
    # Trend says UP - check LONG conditions
    if current_price > swing_high:
        print(f"  Signal: LONG (+{pdi:.0f} > -{mdi:.0f}, price broke high)")
    else:
        print(f"  No LONG: price {current_price} not > swing high {swing_high}")
elif mdi > pdi:
    # Trend says DOWN - check SHORT conditions
    if current_price < swing_low:
        print(f"  Signal: SHORT (-{mdi:.0f} > +{pdi:.0f}, price broke low)")
    else:
        print(f"  No SHORT: price {current_price} not < swing low {swing_low}")
else:
    print(f"  NO SIGNAL: DI equal")

print(f"\nExpected based on DI: {'BUY' if pdi > mdi else 'SELL'}")
print(f"Actual trade was: BUY")

fx.logout()