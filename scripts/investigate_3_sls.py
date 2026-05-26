#!/usr/bin/env python3
"""
Investigate the 3 BO LIMIT entries that hit SL on May 26, 2026.
Reconstructs H1 signal conditions at the time each LIMIT was placed.
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pandas as pd, numpy as np
from datetime import datetime, timedelta
from forexconnect import ForexConnect

RSI_PERIOD = 14
PAIRS_CONFIG = {
    'EUR/JPY': {'pip_mult': 0.01, 'breakout_conf_pips': 1.5},
    'GBP/JPY': {'pip_mult': 0.01, 'breakout_conf_pips': 1.5},
    'AUD/JPY': {'pip_mult': 0.01, 'breakout_conf_pips': 5.0},
}
PIP_MULT_MAP = {p: c['pip_mult'] for p, c in PAIRS_CONFIG.items()}

ENTRIES = [
    {'pair': 'GBP/JPY', 'direction': 'LONG',  'entry_price': 214.482, 'entry_time': datetime(2026,5,25,9,57),  'sl_price': 214.282, 'signal': 'BO_LONG'},
    {'pair': 'AUD/JPY', 'direction': 'LONG',  'entry_price': 114.006, 'entry_time': datetime(2026,5,25,11,57), 'sl_price': 113.806, 'signal': 'BO_LONG'},
    {'pair': 'EUR/JPY', 'direction': 'SHORT', 'entry_price': 184.902, 'entry_time': datetime(2026,5,25,21,43), 'sl_price': 185.102, 'signal': 'BO_SHORT'},
]

USER_ID = os.environ.get('FXCM_USER_ID', 'D103537483')
PASSWORD = os.environ.get('FXCM_PASSWORD', 'gUy7p')
URL = os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp')
CONNECTION = os.environ.get('FXCM_CONNECTION', 'Demo')


def fetch_h1(instrument, days=8):
    fx = ForexConnect()
    try:
        fx.login(user_id=USER_ID, password=PASSWORD, url=URL, connection=CONNECTION)
    except Exception as e:
        print(f"  Login failed: {e}")
        return None
    date_to = datetime.now()
    date_from = date_to - timedelta(days=days)
    try:
        arr = fx.get_history(instrument=instrument, timeframe='H1', date_from=date_from, date_to=date_to)
        if arr is None or len(arr) == 0:
            print(f"  No data returned")
            return None
        df = pd.DataFrame(arr)
        df['datetime'] = pd.to_datetime(df['Date'])
        df.set_index('datetime', inplace=True)
        df = df.sort_index()
        df = df.rename(columns={'BidClose': 'Close', 'BidOpen': 'Open', 'BidHigh': 'High', 'BidLow': 'Low'})
        return df
    except Exception as e:
        print(f"  Error: {e}")
        return None
    finally:
        try:
            fx.logout()
        except:
            pass


def calc_rsi(df, p=14):
    d = df['Close'].diff()
    g = d.where(d > 0, 0).rolling(window=p).mean()
    l = (-d.where(d < 0, 0)).rolling(window=p).mean()
    df['RSI'] = 100 - 100 / (1 + g / l)
    return df


def calc_swings(df):
    df['SwingHigh'] = (
        (df['High'] > df['High'].shift(1)) &
        (df['High'] > df['High'].shift(2)) &
        (df['High'] >= df['High'].shift(-1)) &
        (df['High'] >= df['High'].shift(-2))
    )
    df['SwingLow'] = (
        (df['Low'] < df['Low'].shift(1)) &
        (df['Low'] < df['Low'].shift(2)) &
        (df['Low'] <= df['Low'].shift(-1)) &
        (df['Low'] <= df['Low'].shift(-2))
    )
    return df


def trend_6h1(df):
    if len(df) < 6:
        return False, False
    c = df.tail(6)['Close'].values
    a = sum(1 for x in c[1:] if x > c[0])
    return a >= 4, a <= 2


def analyze(entry):
    pip = PIP_MULT_MAP[entry['pair']]
    df = fetch_h1(entry['pair'])
    if df is None:
        return print(f"\n{entry['pair']}: SKIPPED\n")

    # Bars up to entry time
    df_before = df[df.index <= entry['entry_time']].copy()
    if len(df_before) < 25:
        return print(f"\n{entry['pair']}: INSUFFICIENT DATA\n")

    df_before = calc_rsi(calc_swings(df_before))
    last_bar = df_before.iloc[-1]
    r = last_bar['RSI']
    ut, dt = trend_6h1(df_before)

    # Get all swing levels (for matching entry_price)
    swing_highs = df_before[df_before['SwingHigh']]['High']
    swing_lows  = df_before[df_before['SwingLow']]['Low']

    # Work backwards: entry_price ≈ swing + buffer (for BO LONG)
    # or entry_price ≈ swing - buffer (for BO SHORT)
    buffer = max(pip * 0.5, pip * 0.5)  # 0.005 pips

    print(f"\n{'='*60}")
    print(f"  {entry['pair']} {entry['direction']} ({entry['signal']})")
    print(f"  Entry = {entry['entry_price']:.3f} at {entry['entry_time']}")
    print(f"{'='*60}")
    print(f"  Last completed H1: {last_bar.name}")
    print(f"  Close={last_bar['Close']:.3f}  High={last_bar['High']:.3f}  Low={last_bar['Low']:.3f}")
    print(f"  RSI(14)={r:.1f}  Trend={'UP' if ut else 'DOWN' if dt else 'NEUTRAL'}")
    print(f"\n  All Swing Highs (pips from entry):")
    for sh in sorted(swing_highs.unique()):
        dist = (entry['entry_price'] - sh)
        print(f"    {sh:.3f}  (entry-sw={dist/pip:.1f}p)")
    print(f"  All Swing Lows (pips from entry):")
    for sl in sorted(swing_lows.unique()):
        dist = (entry['entry_price'] - sl)
        print(f"    {sl:.3f}  (entry-sw={dist/pip:.1f}p)")

    # Find best candidate swing level
    best_swing = None
    best_swing_type = None
    best_matches = []

    if entry['signal'] == 'BO_LONG':
        # Entry = swing_high + buffer. Look for swing_high near entry - buffer
        for sh in sorted(swing_highs.unique()):
            diff = abs(entry['entry_price'] - sh)
            if diff / pip < 2.0:  # within 2 pips
                best_matches.append(('high', sh, diff / pip))
        # Also try wider: entry should be above swing (price broke out)
        for sh in sorted(swing_highs.unique()):
            if entry['entry_price'] > sh:
                diff = entry['entry_price'] - sh
                best_matches.append(('high_wide', sh, diff / pip))
    else:
        # Entry = swing_low - buffer. Look for swing_low near entry + buffer
        for sl in sorted(swing_lows.unique()):
            diff = abs(entry['entry_price'] - sl)
            if diff / pip < 2.0:
                best_matches.append(('low', sl, diff / pip))
        for sl in sorted(swing_lows.unique()):
            if entry['entry_price'] < sl:
                diff = sl - entry['entry_price']
                best_matches.append(('low_wide', sl, diff / pip))

    print(f"\n  Best swing matches (diff < 50p):")
    for typ, sw, dist in sorted(best_matches, key=lambda x: x[2])[:5]:
        match_str = "EXACT" if dist < 2 else f"{dist:.1f}p diff"
        print(f"    {sw:.3f} ({typ}) — {match_str}")

    # Signal checks (using H1 close as proxy for current price)
    # NOTE: The bot uses LIVE BID price, not H1 close. The live price
    # can be above/below the completed H1 bar's range (especially during
    # the Asian open at 7PM-12AM NY time).
    print(f"\n  Signal Validation (using last H1 close={last_bar['Close']:.3f}):")
    if entry['signal'] == 'BO_LONG':
        valid_conditions = []
        invalid_reasons = []
        # Condition 1: current_price > nearest_swing_high
        nh = df_before['SwingHigh'].idxmax() if df_before['SwingHigh'].any() else None
        if nh:
            sh_val = df_before.loc[nh, 'High']
            if last_bar['Close'] > sh_val:
                valid_conditions.append(f"price({last_bar['Close']:.3f}) > swing_high({sh_val:.3f})")
            else:
                invalid_reasons.append(f"price({last_bar['Close']:.3f}) <= swing_high({sh_val:.3f})")
        # Condition 2: RSI > 40
        if r > 40:
            valid_conditions.append(f"RSI({r:.1f}) > 40")
        else:
            invalid_reasons.append(f"RSI({r:.1f}) <= 40")
        # Condition 3: not downtrend
        if not dt:
            valid_conditions.append("not downtrend")
        else:
            invalid_reasons.append("downtrend blocks")

        print(f"    Passed: {', '.join(valid_conditions) if valid_conditions else 'NONE'}")
        print(f"    Failed: {', '.join(invalid_reasons) if invalid_reasons else 'NONE'}")
        verdict = len(invalid_reasons) == 0
    else:
        valid_conditions = []
        invalid_reasons = []
        nl = df_before['SwingLow'].idxmin() if df_before['SwingLow'].any() else None
        if nl:
            sl_val = df_before.loc[nl, 'Low']
            if last_bar['Close'] < sl_val:
                valid_conditions.append(f"price({last_bar['Close']:.3f}) < swing_low({sl_val:.3f})")
            else:
                invalid_reasons.append(f"price({last_bar['Close']:.3f}) >= swing_low({sl_val:.3f})")
        if r < 60:
            valid_conditions.append(f"RSI({r:.1f}) < 60")
        else:
            invalid_reasons.append(f"RSI({r:.1f}) >= 60")
        if not ut:
            valid_conditions.append("not uptrend")
        else:
            invalid_reasons.append("uptrend blocks")

        print(f"    Passed: {', '.join(valid_conditions) if valid_conditions else 'NONE'}")
        print(f"    Failed: {', '.join(invalid_reasons) if invalid_reasons else 'NONE'}")
        verdict = len(invalid_reasons) == 0

    print(f"\n  H1-CLOSE-BASED VERDICT: {'VALID' if verdict else 'INVALID'}")
    print(f"  NOTE: Live bid price differs from H1 close. The bot uses live bid,")
    print(f"  so conditions may differ from H1-close-based reconstruction.")

    # Work backwards from entry price to determine actual swing level used
    if entry['signal'] == 'BO_LONG':
        implied_swing = entry['entry_price']  # swing_high ≈ entry_price (buffer is tiny for JPY)
        print(f"\n  Implied swing_high from entry price: ~{implied_swing:.3f}")
        nearby = swing_highs[(swing_highs - implied_swing).abs() / pip < 5]
        if len(nearby):
            for v in sorted(nearby.unique()):
                print(f"    → Match: swing_high at {v:.3f} ({abs(implied_swing-v)/pip:.1f}p from entry)")
        else:
            print(f"    → No swing_high within 5p of entry price")
    else:
        implied_swing = entry['entry_price']
        print(f"\n  Implied swing_low from entry price: ~{implied_swing:.3f}")
        nearby = swing_lows[(swing_lows - implied_swing).abs() / pip < 5]
        if len(nearby):
            for v in sorted(nearby.unique()):
                print(f"    → Match: swing_low at {v:.3f} ({abs(implied_swing-v)/pip:.1f}p from entry)")
        else:
            print(f"    → No swing_low within 5p of entry price")

    # Price action check: what happened after entry
    df_after = df[df.index > entry['entry_time']].copy()
    if len(df_after) > 0:
        print(f"\n  Price action AFTER entry ({len(df_after)} H1 bars):")
        low_after = df_after['Low'].min()
        high_after = df_after['High'].max()
        current_close = df_after['Close'].iloc[-1] if len(df_after) > 0 else "N/A"
        sl_reached = low_after <= entry['sl_price'] if entry['direction'] == 'LONG' else high_after >= entry['sl_price']
        print(f"    Low={low_after:.3f}  High={high_after:.3f}  Last Close={current_close}")
        print(f"    SL at {entry['sl_price']:.3f}: {'REACHED ✓' if sl_reached else 'NOT YET'}")


def main():
    print("=" * 60)
    print("  3 SL Investigation — Signal Reconstruction")
    print("  May 26, 2026")
    print("=" * 60)

    for e in ENTRIES:
        analyze(e)

    print(f"\n{'='*60}")
    print("  KEY INSIGHT")
    print("="*60)
    print("""
  The bot uses LIVE BID price to determine if price is above/below
  a swing level. My reconstruction uses the H1 CLOSE as proxy — the 
  live price can differ significantly from the H1 close, especially 
  during active market hours (both gaps are normal).

  Entry price matching to swing levels is the most reliable check:
  if the LIMIT entry was placed at swing+buffer, the swing level
  existed at the time. That confirms the signal was real.
""")


if __name__ == '__main__':
    main()
