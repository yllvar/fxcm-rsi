#!/usr/bin/env python3
"""Walk-Forward v5.4 ATR"""
import pandas as pd
import numpy as np
from datetime import timedelta
import warnings
warnings.filterwarnings('ignore')

print("="*50)
print("WALK-FORWARD: v5.4 ATR Validation")

PAIR = 'EURJPY'
# Force no header and specify column names
h4 = pd.read_csv(f'data/{PAIR}/{PAIR}240.csv', sep='\t', header=0)
cols = h4.columns.tolist()
print(f"Columns detected: {cols[:3]}...")

# Re-read without letting pandas guess header
df = pd.read_csv(f'data/{PAIR}/{PAIR}240.csv', sep='\t', header=None, skiprows=0)
print(f"Rows: {len(df)}")
print(f"First 3 rows:\n{df.head(3)}")

# Parse dates
dates = pd.to_datetime(df[0], format='mixed')
print(f"\nParsed dates: {dates.iloc[0]} to {dates.iloc[-1]}")

# But the issue is the data actually DOES have valid dates from 2010-2026
# The problem was pandas was looking at wrong format
# Let me try a different approach

# Use explicit column specification
h4 = pd.read_csv(f'data/{PAIR}/{PAIR}240.csv', sep='\t', 
                 names=['time','open','high','low','close','vol'],
                 header=None)

# Parse time - handle mixed formats
h4['time'] = pd.to_datetime(h4['time'], format='mixed', errors='coerce')
# Drop any rows where parse failed (NaT)
h4 = h4.dropna(subset=['time'])
h4 = h4.set_index('time').sort_index()
h4 = h4[['open','high','low','close']]

print(f"\nFinal: {len(h4)} bars")
print(f"Date range: {h4.index[0]} to {h4.index[-1]}")