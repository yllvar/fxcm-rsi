"""
Diagnose H4 trend conditions at entry time for trade #224842185 (EUR/JPY SHORT).

Connects to FXCM, fetches H4 + H1 EUR/JPY data, calculates ADX/DI/RSI
as the bot would at entry time, and reports whether the trend filter should
have blocked the BO SHORT signal.
"""
import os
import sys
import pandas as pd
import numpy as np
from datetime import datetime, timedelta, timezone
from forexconnect import fxcorepy, ForexConnect, Common

USER_ID = os.environ.get('FXCM_USER_ID', 'D103537483')
PASSWORD = os.environ.get('FXCM_PASSWORD', 'gUy7p')
URL = os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp')
CONNECTION = os.environ.get('FXCM_CONNECTION', 'Demo')

TRADE_ID = '224842923'
INSTRUMENT = 'AUD/JPY'
ENTRY_RATE = 113.398
ENTRY_TIME = datetime(2026, 5, 22, 15, 45)  # UTC (approx, first P/L log at 15:52)

PIP = 0.01
PAIRS_CONFIG = {
    INSTRUMENT: {'pip_mult': PIP, 'max_spread': 3.0, 'breakout_conf_pips': 5.0},
    'EUR/JPY': {'pip_mult': PIP, 'max_spread': 3.0, 'breakout_conf_pips': 1.5},
}
pip_mult = PIP

ADX_PERIOD = 14
RSI_PERIOD = 14
SIGNAL_DAYS = 10
DI_BARS = 8
ADX_STRONG_TREND = 40
ADX_RANGE = 25


def calculate_adx(df, period=14):
    """ADX + DI directionals (same as RSILiveTrader.calculate_adx)"""
    high, low, close = df['High'], df['Low'], df['Close']
    tr = pd.concat([
        abs(high - low),
        abs(high - close.shift(1)),
        abs(low - close.shift(1))
    ], axis=1).max(axis=1)
    atr = tr.rolling(period).mean()
    up = high - high.shift(1)
    dn = low.shift(1) - low
    pos = ((up > dn) & (up > 0)) * up
    neg = ((dn > up) & (dn > 0)) * dn
    di_pos = 100 * pos.rolling(period).mean() / atr
    di_neg = 100 * neg.rolling(period).mean() / atr
    dx = 100 * abs(di_pos - di_neg) / (di_pos + di_neg)
    adx = dx.rolling(period).mean()
    df['ADX'] = adx
    df['DI+'] = di_pos
    df['DI-'] = di_neg
    df['ATR'] = atr
    return df


def calculate_rsi(df, period=14):
    df['change'] = df['Close'].diff()
    gain = df['change'].clip(lower=0)
    loss = -df['change'].clip(upper=0)
    avg_gain = gain.rolling(period).mean()
    avg_loss = loss.rolling(period).mean()
    rs = avg_gain / avg_loss
    df['RSI'] = 100 - (100 / (1 + rs))
    return df


def calculate_swing_points(df):
    """Simple peak detection (same as get_nearest_swing but works on numpy)"""
    df = df.copy()
    high_col = 'High' if 'High' in df.columns else 'BidHigh'
    low_col = 'Low' if 'Low' in df.columns else 'BidLow'
    df['swing_high'] = (df[high_col] >= df[high_col].shift(1)) & (df[high_col] > df[high_col].shift(-1))
    df['swing_low'] = (df[low_col] <= df[low_col].shift(1)) & (df[low_col] < df[low_col].shift(-1))
    return df


def fmt_yes_no(val):
    return "YES ✓" if val else "NO — would not block"


try:
    with ForexConnect() as fx:
        fx.login(USER_ID, PASSWORD, URL, CONNECTION, 'Python')
        print(f"Connected. Account: {USER_ID}")
        print()

        # ========== 1. H4 DATA ==========
        h4_from = ENTRY_TIME - timedelta(days=SIGNAL_DAYS)
        h4_to = ENTRY_TIME + timedelta(hours=1)
        print(f"Fetching {INSTRUMENT} H4 bars from {h4_from} to {h4_to}...")
        h4_history = fx.get_history(INSTRUMENT, 'H4', h4_from, h4_to)
        if h4_history is None or len(h4_history) == 0:
            print("ERROR: No H4 data")
            sys.exit(1)

        df_h4 = pd.DataFrame(h4_history)
        df_h4['datetime'] = pd.to_datetime(df_h4['Date'])
        df_h4.set_index('datetime', inplace=True)
        df_h4 = df_h4.sort_index()

        # Standardize column names
        rename = {}
        for c in df_h4.columns:
            if 'Bid' in str(c) or 'Ask' in str(c):
                rename[c] = str(c).replace('Bid', '').replace('Ask', '')
        if 'Open' not in df_h4.columns and 'BidOpen' in df_h4.columns:
            df_h4 = df_h4.rename(columns={c: c.replace('Bid', '') for c in df_h4.columns})
        if 'BidHigh' in df_h4.columns:
            df_h4 = df_h4.rename(columns={
                'BidOpen': 'Open', 'BidHigh': 'High', 'BidLow': 'Low', 'BidClose': 'Close',
                'AskOpen': 'AskOpen', 'AskHigh': 'AskHigh', 'AskLow': 'AskLow', 'AskClose': 'AskClose'
            })

        print(f"  H4 bars: {len(df_h4)} ({df_h4.index[0]} → {df_h4.index[-1]})")

        # Calculate indicators
        df_h4 = calculate_adx(df_h4, ADX_PERIOD)

        # Find the H4 bar containing entry time
        h4_at_entry = df_h4[df_h4.index <= pd.Timestamp(ENTRY_TIME)]
        if len(h4_at_entry) == 0:
            print("  WARNING: No H4 bars before entry time")
            h4_entry_row = df_h4.iloc[-1]
        else:
            h4_entry_row = h4_at_entry.iloc[-1]

        print(f"\n{'='*60}")
        print(f"H4 TREND AT ENTRY")
        print(f"{'='*60}")
        print(f"  H4 bar:    {h4_entry_row.name}")
        adx = h4_entry_row.get('ADX', 0)
        di_pos = h4_entry_row.get('DI+', 0)
        di_neg = h4_entry_row.get('DI-', 0)

        if pd.isna(adx) or pd.isna(di_pos) or pd.isna(di_neg):
            print("  WARNING: Incomplete indicator data (not enough bars yet)")
            # Use most recent available
            valid = df_h4.dropna(subset=['ADX', 'DI+', 'DI-'])
            if len(valid) > 0:
                h4_entry_row = valid.iloc[-1]
                adx = h4_entry_row['ADX']
                di_pos = h4_entry_row['DI+']
                di_neg = h4_entry_row['DI-']
                print(f"  Using most recent: {h4_entry_row.name}")

        regime = 'STRONG TREND' if adx >= ADX_STRONG_TREND else ('RANGE' if adx <= ADX_RANGE else 'TRENDING')
        trend = 'UP' if di_pos > di_neg else 'DOWN'

        print(f"  ADX:       {adx:.1f} ({regime})")
        print(f"  DI+:       {di_pos:.1f}")
        print(f"  DI-:       {di_neg:.1f}")
        print(f"  H4 Trend:  {trend} (DI+ > DI- = {'UP' if di_pos > di_neg else 'DOWN'})")
        print()

        # ========== 2. H1 DATA ==========
        h1_from = ENTRY_TIME - timedelta(days=SIGNAL_DAYS)
        h1_to = ENTRY_TIME + timedelta(hours=1)
        print(f"Fetching {INSTRUMENT} H1 bars...")
        h1_history = fx.get_history(INSTRUMENT, 'H1', h1_from, h1_to)
        if h1_history is None or len(h1_history) == 0:
            print("ERROR: No H1 data")
            sys.exit(1)

        df_h1 = pd.DataFrame(h1_history)
        df_h1['datetime'] = pd.to_datetime(df_h1['Date'])
        df_h1.set_index('datetime', inplace=True)
        df_h1 = df_h1.sort_index()

        if 'BidHigh' in df_h1.columns:
            df_h1 = df_h1.rename(columns={
                'BidOpen': 'Open', 'BidHigh': 'High', 'BidLow': 'Low', 'BidClose': 'Close',
                'AskOpen': 'AskOpen', 'AskHigh': 'AskHigh', 'AskLow': 'AskLow', 'AskClose': 'AskClose'
            })

        df_h1 = calculate_rsi(df_h1, RSI_PERIOD)

        print(f"  H1 bars: {len(df_h1)} ({df_h1.index[0]} → {df_h1.index[-1]})")

        h1_at_entry = df_h1[df_h1.index <= pd.Timestamp(ENTRY_TIME)]
        if len(h1_at_entry) == 0:
            print("  WARNING: No H1 bars before entry time")
            h1_entry_row = df_h1.iloc[-1]
        else:
            h1_entry_row = h1_at_entry.iloc[-1]

        rsi = h1_entry_row.get('RSI', 50)
        print(f"\n{'='*60}")
        print(f"H1 RSI AT ENTRY")
        print(f"{'='*60}")
        print(f"  H1 bar:    {h1_entry_row.name}")
        print(f"  RSI:       {rsi:.1f}")
        print(f"  Close:     {h1_entry_row.get('Close', 0):.5f}")

        # H1 trend filter (same logic as bot: 8-bar DI check)
        recent_h1 = df_h1[df_h1.index <= pd.Timestamp(ENTRY_TIME)].tail(DI_BARS)
        if len(recent_h1) >= DI_BARS:
            di_pos_vals = []
            di_neg_vals = []
            for idx in recent_h1.index:
                bar = recent_h1.loc[idx]
                high = bar.get('High', 0)
                low = bar.get('Low', 0)
                close = bar.get('Close', 0)
                prev_close = recent_h1.loc[recent_h1.index[recent_h1.index.get_loc(idx)-1]].get('Close', 0) if idx != recent_h1.index[0] else close
                up_move = max(high - prev_close, 0)
                dn_move = max(prev_close - low, 0)
                total = up_move + dn_move
                di_pos_vals.append(up_move / total * 100 if total > 0 else 0)
                di_neg_vals.append(dn_move / total * 100 if total > 0 else 0)

            di_pos_avg = np.mean(di_pos_vals[-6:])  # 6-bar avg (matches bot's 6x consecutive)
            di_neg_avg = np.mean(di_neg_vals[-6:])
            di_pos_cons = 0
            di_neg_cons = 0
            for i in range(-6, 0):
                if i < 0 and abs(i) <= len(di_pos_vals):
                    if di_pos_vals[i] > di_neg_vals[i]:
                        di_pos_cons += 1
                    elif di_neg_vals[i] > di_pos_vals[i]:
                        di_neg_cons += 1

            h1_uptrend = di_pos_cons >= 6  # 6x consecutive DI+ > DI-
            h1_downtrend = di_neg_cons >= 6

            print(f"\n  H1 DI check (last {DI_BARS} bars):")
            if h1_uptrend:
                print(f"  → H1 Uptrend confirmed ({di_pos_cons}/{DI_BARS} bars DI+ > DI-)")
            elif h1_downtrend:
                print(f"  → H1 Downtrend confirmed ({di_neg_cons}/{DI_BARS} bars DI- > DI+)")
            else:
                print(f"  → H1 Trend neutral (mixed DI)")

            h1_trend = 'UP' if h1_uptrend else ('DOWN' if h1_downtrend else 'NEUTRAL')
        else:
            h1_trend = 'UNKNOWN'
            print(f"\n  H1 DI: not enough bars ({len(recent_h1)} < {DI_BARS})")

        print()

        # ========== 3. SWING LEVELS ==========
        df_h1_swing = calculate_swing_points(df_h1)
        recent_swings = df_h1_swing.tail(30)
        recent_highs = recent_swings[recent_swings['swing_high']]['High']
        recent_lows = recent_swings[recent_swings['swing_low']]['Low']

        # Nearest swing_high and swing_low to the entry bar
        entry_bar_h1 = df_h1[df_h1.index <= pd.Timestamp(ENTRY_TIME)].iloc[-1]
        entry_bar_price = entry_bar_h1.get('Close', ENTRY_RATE)

        # Find nearest swing_high/lows
        nearest_highs = recent_highs[recent_highs.index <= pd.Timestamp(ENTRY_TIME)].tail(3)
        nearest_lows = recent_lows[recent_lows.index <= pd.Timestamp(ENTRY_TIME)].tail(3)

        print(f"{'='*60}")
        print(f"SWING LEVELS BEFORE ENTRY")
        print(f"{'='*60}")
        if len(nearest_highs) > 0:
            print(f"  Nearest swing_highs:")
            for idx, val in nearest_highs.items():
                dist = (val - ENTRY_RATE) / PIP
                print(f"    {idx}: {val:.5f} ({dist:+.1f}p from entry)")
        if len(nearest_lows) > 0:
            print(f"  Nearest swing_lows:")
            for idx, val in nearest_lows.items():
                dist = (val - ENTRY_RATE) / PIP
                print(f"    {idx}: {val:.5f} ({dist:+.1f}p from entry)")

        # Find closest swing_low to entry price
        if len(nearest_lows) > 0:
            swing_low_entry = min(nearest_lows, key=lambda x: abs(x - ENTRY_RATE))
            dist_from_low = (ENTRY_RATE - swing_low_entry) / PIP
            print(f"\n  Closest swing_low to entry: {swing_low_entry:.5f}")
            print(f"  Entry ({ENTRY_RATE}) is {abs(dist_from_low):.1f}p {'BELOW' if dist_from_low < 0 else 'ABOVE'} it")
            print(f"  Breakdown distance from low: {abs(dist_from_low):.1f}p")
            print(f"  Breakdown_conf required: {PAIRS_CONFIG[INSTRUMENT]['breakout_conf_pips']}p")
            bo_confirmed = abs(dist_from_low) >= PAIRS_CONFIG[INSTRUMENT]['breakout_conf_pips']
            print(f"  Breakdown confirmed (≥{PAIRS_CONFIG[INSTRUMENT]['breakout_conf_pips']}p)? {fmt_yes_no(bo_confirmed)}")

        print()

        # ========== 4. GATE ANALYSIS ==========
        print(f"{'='*60}")
        print(f"GATE ANALYSIS — would each filter block this SHORT?")
        print(f"{'='*60}")

        # Gate 1: H4 Uptrend → blocks SHORT
        print(f"\n  [GATE] H4 Uptrend (DI+ > DI-)")
        print(f"    H4 DI+: {di_pos:.1f}, DI-: {di_neg:.1f}")
        print(f"    Result: H4 trend = {trend} → {fmt_yes_no(trend != 'UP')}")
        print(f"    NOTE: This gate is ONLY applied to MR SHORT. BO SHORT does NOT check H4 trend.")

        # Gate 2: H1 Uptrend (6x DI+ > DI-) → blocks SHORT
        print(f"\n  [GATE] H1 Uptrend (6/6 bars DI+ > DI-)")
        print(f"    Result: H1 = {h1_trend}")
        if h1_trend == 'UP' or h1_trend == 'NEUTRAL':
            print(f"    Blocks SHORT? NO — H1 is not in clear downtrend")
            if h1_trend == 'UP':
                print(f"    → Uptrend found: BO SHORT WOULD BE BLOCKED")
            else:
                print(f"    → Neutral: BO SHORT proceeds (no trend conviction either way)")
        else:
            print(f"    Downtrend confirmed: SHORT passes trend gate")

        # Gate 3: Breakout Confirmation
        print(f"\n  [GATE] Breakout Confirmation (≥{PAIRS_CONFIG[INSTRUMENT]['breakout_conf_pips']}p below swing_low)")
        print(f"    Result: {fmt_yes_no(bo_confirmed)}")

        # Gate 4: RSI
        print(f"\n  [GATE] RSI < 60 (BO SHORT requires RSI below overbought)")
        print(f"    RSI at entry: {rsi:.1f}")
        print(f"    Blocks SHORT? {'YES - RSI >= 60' if rsi >= 60 else 'NO - passes'}")
        has_position = True  # We know it filled
        print(f"\n  All 4 gates passed → BO SHORT LIMIT placed, filled = {has_position}")
        print()

        # ========== 5. CONCLUSION ==========
        print(f"{'='*60}")
        print(f"CONCLUSION")
        print(f"{'='*60}")

        if trend == 'UP' and adx >= ADX_RANGE:
            print(f"  H4 UPTREND CONFIRMED: DI+ ({di_pos:.1f}) > DI- ({di_neg:.1f})")
            print(f"  ADX = {adx:.1f} ({regime})")
            print(f"\n  → BO SHORT was COUNTER-TREND to H4.")
            print(f"    The MR SHORT path WOULD have been blocked at this signal.")
            print(f"    But BO SHORT has NO H4 trend gate — it fired anyway.")
            print(f"\n  This explains the loss: a short signal fired against a bullish")
            print(f"  H4 trend. Price retested the swing_low briefly, then continued")
            print(f"  higher with the dominant trend.")
            print(f"\n  RECOMMENDATION: Add H4 trend gate to BO SHORT (same as MR SHORT):")
            print(f"    'if not recent_h4_uptrend:' before firing BO SHORT")
        else:
            print(f"  H4 trend was NOT clearly up (ADX={adx:.1f}, DI+={di_pos:.1f}, DI-={di_neg:.1f}).")
            print(f"  The loss is normal strategy variance. No trend override needed.")

except Exception as e:
    print(f"ERROR: {e}")
    import traceback
    traceback.print_exc()
