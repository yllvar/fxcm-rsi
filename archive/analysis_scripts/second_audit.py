#!/usr/bin/env python3
"""
SECOND AUDIT: Verify exit logic matches live trading code.

Uses the EXACT same signal generation as Phase 2 (RSI + DXY + H1 pattern),
but with the CORRECT exit logic from live code:
1. Scale out 50% at +30 pips
2. Trail remaining 50% with 10-pip trailing stop (updated at bar close)
3. SL at 10 pips

Compares with Phase 2 results to ensure no contradictions.
"""

import pandas as pd
import numpy as np
from pathlib import Path
import json
from datetime import datetime
import warnings
warnings.filterwarnings('ignore')

PIP_MULTIPLIERS = {'USDJPY': 100, 'EURJPY': 100, 'AUDUSD': 10000, 'USDCAD': 10000}
SPREADS = {'USDJPY': 1.3, 'EURJPY': 1.5, 'AUDUSD': 1.2, 'USDCAD': 1.5}


def load_h4(pair):
    path = Path(f"data/{pair}/{pair}240.csv")
    if not path.exists():
        return None
    df = pd.read_csv(path, sep='\t', header=None,
                     names=['datetime', 'open', 'high', 'low', 'close', 'volume'])
    df['datetime'] = pd.to_datetime(df['datetime'])
    df.set_index('datetime', inplace=True)
    df.sort_index(inplace=True)
    return df


def load_h1(pair):
    path = Path(f"data/{pair}/{pair}60.csv")
    if not path.exists():
        return None
    df = pd.read_csv(path, sep='\t', header=None,
                     names=['datetime', 'open', 'high', 'low', 'close', 'volume'])
    df['datetime'] = pd.to_datetime(df['datetime'])
    df.set_index('datetime', inplace=True)
    df.sort_index(inplace=True)
    return df


def compute_rsi(series, period=14):
    delta = series.diff()
    gain = delta.where(delta > 0, 0).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss
    return 100 - (100 / (1 + rs))


def compute_atr(df, period=14):
    high = df['high']
    low = df['low']
    close = df['close']
    tr = pd.concat([high - low, abs(high - close.shift(1)), abs(low - close.shift(1))], axis=1).max(axis=1)
    return tr.rolling(window=period).mean()


def fetch_dxy_data(start_date, end_date):
    import urllib.request, ssl
    try:
        period1 = int(datetime.strptime(start_date, '%Y-%m-%d').timestamp())
        period2 = int(datetime.strptime(end_date, '%Y-%m-%d').timestamp())
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/DX-Y.NYB?period1={period1}&period2={period2}&interval=1d"
        ctx = ssl.create_default_context()
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        response = urllib.request.urlopen(req, context=ctx, timeout=30)
        data = json.loads(response.read().decode())
        result = data['chart']['result'][0]
        timestamps = result['timestamp']
        closes = result['indicators']['quote'][0]['close']
        dxy_data = [(pd.Timestamp(ts, unit='s'), c) for ts, c in zip(timestamps, closes) if c is not None]
        if not dxy_data:
            return None
        return pd.Series([c for _, c in dxy_data], index=[t for t, _ in dxy_data])
    except:
        return None


def detect_patterns_at_index(df, idx):
    """Detect candlestick patterns at a specific H1 index"""
    if idx < 2:
        return False
    try:
        bar = df.iloc[idx]
        prev = df.iloc[idx-1]
        o, h, l, c = bar['open'], bar['high'], bar['low'], bar['close']
        body = c - o
        range_hl = h - l
        lower_wick = min(o, c) - l
        upper_wick = h - max(o, c)
        body_abs = abs(body)
        prev_body = prev['close'] - prev['open']
        safe_body = max(body_abs, 0.00001)
        safe_range = max(range_hl, 0.00001)

        # Check for any bullish reversal pattern
        if body > 0 and lower_wick > 1.5 * safe_body and upper_wick < 0.5 * safe_body:
            return True  # hammer
        if prev_body < 0 and body > 0 and c > prev['open'] and o < prev['close']:
            return True  # bullish engulfing
        if lower_wick > 0.66 * safe_range and upper_wick < 0.15 * safe_range:
            return True  # pin bar bull
        if body_abs < 0.1 * safe_range and prev_body < 0:
            return True  # doji reversal
        if idx >= 2:
            prev2 = df.iloc[idx-2]
            prev2_body = prev2['close'] - prev2['open']
            if prev2_body < 0 and body_abs < 0.3 * abs(prev2_body) and body > 0 and c > (prev2['open'] + prev2['close']) / 2:
                return True  # morning star
        if prev_body < 0 and body_abs < 0.5 * abs(prev_body) and o > prev['close'] and c < prev['open']:
            return True  # harami bull
        if idx >= 1:
            prev_range = df.iloc[idx-1]['high'] - df.iloc[idx-1]['low']
            if h >= df.iloc[idx-1]['high'] and l <= df.iloc[idx-1]['low'] and range_hl > prev_range:
                return True  # outside bar
        return False
    except:
        return False


def simulate_with_correct_exits(h4_df, h1_df, rsi_h4, dxy_aligned, dxy_sma10, atr_h4, pair,
                                 signal_type, atr_m2=0.8, atr_m3=1.6,
                                 tp_pips=30, sl_pips=10, max_bars=20):
    """
    Simulate with EXACT exit logic from live code:
    1. Scale out 50% at +30 pips
    2. Trail remaining 50% with 10-pip trailing stop (updated at H4 bar close)
    3. SL at 10 pips
    
    Uses same signal generation as Phase 2: RSI + DXY + H1 pattern (no ML filter)
    """
    pip_mult = PIP_MULTIPLIERS[pair]
    spread = SPREADS[pair]

    trades = []
    for sig_idx in range(11, len(h4_df)):
        prev_rsi = rsi_h4.iloc[sig_idx - 1]

        signal = False
        is_long = False
        if signal_type == 'long_only':
            if prev_rsi < 30:
                dxy_val = dxy_aligned.iloc[sig_idx - 1]
                dxy_ma = dxy_sma10.iloc[sig_idx - 1]
                if not pd.isna(dxy_val) and not pd.isna(dxy_ma) and dxy_val >= dxy_ma:
                    signal = True
                    is_long = True
        elif signal_type == 'short_only':
            if prev_rsi > 70:
                dxy_val = dxy_aligned.iloc[sig_idx - 1]
                dxy_ma = dxy_sma10.iloc[sig_idx - 1]
                if not pd.isna(dxy_val) and not pd.isna(dxy_ma) and dxy_val <= dxy_ma:
                    signal = True
                    is_long = False

        if not signal:
            continue

        h4_time = h4_df.index[sig_idx + 1] if sig_idx + 1 < len(h4_df) else None
        if h4_time is None:
            continue

        h1_window = h1_df[(h1_df.index >= h4_time) & (h1_df.index < h4_time + pd.Timedelta(hours=6))]
        if len(h1_window) < 2:
            continue

        # Check for pattern (same as Phase 2)
        pattern_found = False
        for j in range(min(3, len(h1_window))):
            h1_idx = h1_df.index.get_loc(h1_window.index[j])
            if detect_patterns_at_index(h1_df, h1_idx):
                pattern_found = True
                break

        if not pattern_found:
            continue

        # Entry with ATR scale-in
        market_price = h1_window.iloc[0]['open']
        current_atr = atr_h4.iloc[sig_idx]
        if pd.isna(current_atr) or current_atr == 0:
            continue
        tranche_pips = [0, -atr_m2 * current_atr * pip_mult, -atr_m3 * current_atr * pip_mult]

        entries = []
        for offset_pips in tranche_pips:
            if is_long:
                limit_price = market_price + offset_pips / pip_mult
            else:
                limit_price = market_price - offset_pips / pip_mult
            entries.append({'price': limit_price, 'filled': False, 'eff_entry': None})

        entries[0]['filled'] = True
        entries[0]['eff_entry'] = entries[0]['price'] + spread / pip_mult if is_long else entries[0]['price'] - spread / pip_mult

        h1_after = h1_df[h1_df.index >= h4_time]
        for e_idx in range(1, len(entries)):
            for j in range(1, min(max_bars * 6 + 1, len(h1_after))):
                bar = h1_after.iloc[j]
                if is_long and bar['low'] <= entries[e_idx]['price']:
                    entries[e_idx]['filled'] = True
                    entries[e_idx]['eff_entry'] = entries[e_idx]['price'] + spread / pip_mult
                    break
                if not is_long and bar['high'] >= entries[e_idx]['price']:
                    entries[e_idx]['filled'] = True
                    entries[e_idx]['eff_entry'] = entries[e_idx]['price'] - spread / pip_mult
                    break

        filled = [e for e in entries if e['filled']]
        if not filled:
            continue

        avg_entry = np.mean([e['eff_entry'] for e in filled])
        n_filled = len(filled)

        # === CORRECT EXIT LOGIC (matches live code) ===
        init_sl = avg_entry - sl_pips / pip_mult if is_long else avg_entry + sl_pips / pip_mult
        scaled_out = False
        first_pnl = 0
        peak_fav = 0
        trail_stop = avg_entry - sl_pips / pip_mult if is_long else avg_entry + sl_pips / pip_mult

        hit = False
        pnl = 0
        for j in range(1, min(max_bars + 1, len(h4_df) - sig_idx - 1)):
            bar = h4_df.iloc[sig_idx + 1 + j]
            if is_long:
                if bar['low'] <= init_sl:
                    pnl = (init_sl - avg_entry) * pip_mult * (n_filled / 3)
                    hit = True
                    break
                if bar['low'] <= trail_stop:
                    exit_p = (trail_stop - avg_entry) * pip_mult
                    pnl = first_pnl + exit_p * 0.5 * (n_filled / 3) if scaled_out else exit_p * (n_filled / 3)
                    hit = True
                    break
                close_fav = (bar['close'] - avg_entry) * pip_mult
                if close_fav > peak_fav:
                    peak_fav = close_fav
                    trail_stop = avg_entry + (peak_fav - sl_pips) / pip_mult
                if not scaled_out and close_fav >= tp_pips:
                    first_pnl = tp_pips * 0.5
                    scaled_out = True
            else:
                if bar['high'] >= init_sl:
                    pnl = (avg_entry - init_sl) * pip_mult * (n_filled / 3)
                    hit = True
                    break
                if bar['high'] >= trail_stop:
                    exit_p = (avg_entry - trail_stop) * pip_mult
                    pnl = first_pnl + exit_p * 0.5 * (n_filled / 3) if scaled_out else exit_p * (n_filled / 3)
                    hit = True
                    break
                close_fav = (avg_entry - bar['close']) * pip_mult
                if close_fav > peak_fav:
                    peak_fav = close_fav
                    trail_stop = avg_entry - (peak_fav - sl_pips) / pip_mult
                if not scaled_out and close_fav >= tp_pips:
                    first_pnl = tp_pips * 0.5
                    scaled_out = True

        if not hit:
            last = h4_df.iloc[min(sig_idx + 1 + max_bars, len(h4_df) - 1)]
            pnl = (last['close'] - avg_entry) * pip_mult * (n_filled / 3) if is_long else (avg_entry - last['close']) * pip_mult * (n_filled / 3)

        trades.append({'pnl': pnl, 'win': pnl > 0})

    return trades


def main():
    print("=" * 80)
    print("SECOND AUDIT: Exit Logic Verification")
    print("=" * 80)
    print()
    print("Testing EXACT exit logic from live code:")
    print("  1. Scale out 50% at +30 pips")
    print("  2. Trail remaining 50% with 10-pip trailing stop")
    print("  3. SL at 10 pips")
    print()
    print("Signal generation: RSI + DXY + H1 pattern (same as Phase 2)")
    print()

    pairs_config = {
        'USDJPY': {'signal_type': 'long_only'},
        'EURJPY': {'signal_type': 'long_only'},
        'AUDUSD': {'signal_type': 'short_only'},
        'USDCAD': {'signal_type': 'short_only'},
    }

    all_h4, all_h1, all_rsi, all_atr = {}, {}, {}, {}
    start_date = '2010-01-01'
    end_date = '2026-04-04'

    for pair in pairs_config:
        h4 = load_h4(pair)
        h1 = load_h1(pair)
        if h4 is None or h1 is None:
            print(f"  WARNING: Missing data for {pair}")
            continue
        all_h4[pair] = h4
        all_h1[pair] = h1
        all_rsi[pair] = compute_rsi(h4['close'], 14)
        all_atr[pair] = compute_atr(h4, 14)

    dxy_daily = fetch_dxy_data(start_date, end_date)
    if dxy_daily is None:
        print("ERROR: Could not fetch DXY")
        return

    all_dxy = {p: dxy_daily.reindex(all_h4[p].index, method='ffill') for p in all_h4}
    all_dxy_sma = {p: all_dxy[p].rolling(window=10).mean() for p in all_h4}

    # Full period test with correct exits
    print(f"\n{'='*80}")
    print("FULL PERIOD RESULTS (Correct Exit Logic)")
    print(f"{'='*80}")

    all_results = {}
    total_trades = 0
    total_wins = 0
    total_pnl = 0

    for pair, config in pairs_config.items():
        print(f"  Processing {pair}...", end='', flush=True)
        trades = simulate_with_correct_exits(
            all_h4[pair], all_h1[pair], all_rsi[pair],
            all_dxy[pair], all_dxy_sma[pair], all_atr[pair],
            pair, config['signal_type']
        )
        print(f" {len(trades)} trades")

        if trades:
            wins = sum(1 for t in trades if t['win'])
            pnl = sum(t['pnl'] for t in trades)
            wr = wins / len(trades) * 100
            avg_pnl = pnl / len(trades)

            all_results[pair] = {'trades': len(trades), 'wins': wins, 'win_rate': wr, 'avg_pnl': avg_pnl, 'total_pnl': pnl}
            total_trades += len(trades)
            total_wins += wins
            total_pnl += pnl

            print(f"    WR={wr:5.1f}% | Avg P/L={avg_pnl:+7.2f} | Total={pnl:+8.1f}")

    overall_wr = total_wins / total_trades * 100 if total_trades > 0 else 0
    overall_avg = total_pnl / total_trades if total_trades > 0 else 0

    print(f"\n  {'TOTAL':10s}: N={total_trades:4d} | WR={overall_wr:5.1f}% | Avg P/L={overall_avg:+7.2f} | Total={total_pnl:+8.1f}")

    # Compare with Phase 2 results
    print(f"\n{'='*80}")
    print("COMPARISON WITH PHASE 2 BACKTEST")
    print(f"{'='*80}")

    phase2_path = Path("results/phase2_ml_results.json")
    if phase2_path.exists():
        with open(phase2_path, 'r') as f:
            phase2 = json.load(f)

        print(f"\n  {'Metric':30s} | {'Phase 2':>12s} | {'Audit':>12s}")
        print(f"  {'-'*60}")

        p2_wr = phase2['overall']['model_wr']
        print(f"  {'Overall Win Rate':30s} | {p2_wr:11.1f}% | {overall_wr:11.1f}%")

        p2_trades = phase2['overall']['n_predicted_trades']
        print(f"  {'Total Trades':30s} | {p2_trades:12d} | {total_trades:12d}")

        p2_baseline = phase2['overall']['baseline_wr']
        print(f"  {'Baseline WR (no ML)':30s} | {p2_baseline:11.1f}% | {'N/A':>11s}")

    # Walk-forward test
    print(f"\n{'='*80}")
    print("WALK-FORWARD VALIDATION (Correct Exit Logic)")
    print(f"{'='*80}")

    h4_bars_per_year = len(all_h4['USDJPY']) / 16
    train_bars = int(h4_bars_per_year * 3)
    test_bars = int(h4_bars_per_year * 1)
    step = test_bars

    wf_results = []
    start = 0
    period = 0
    while start + train_bars + test_bars <= len(all_h4['USDJPY']):
        period += 1
        test_end = start + train_bars + test_bars

        period_trades = 0
        period_wins = 0
        period_pnl = 0

        for pair, config in pairs_config.items():
            h4_t = all_h4[pair].iloc[start + train_bars:test_end]
            rsi_t = all_rsi[pair].iloc[start + train_bars:test_end]
            dxy_t = all_dxy[pair].iloc[start + train_bars:test_end]
            dxy_ma_t = all_dxy_sma[pair].iloc[start + train_bars:test_end]
            atr_t = all_atr[pair].iloc[start + train_bars:test_end]
            h1_t = all_h1[pair][all_h1[pair].index >= h4_t.index[0]]

            trades = simulate_with_correct_exits(
                h4_t, h1_t, rsi_t, dxy_t, dxy_ma_t, atr_t,
                pair, config['signal_type']
            )

            if trades:
                period_trades += len(trades)
                period_wins += sum(1 for t in trades if t['win'])
                period_pnl += sum(t['pnl'] for t in trades)

        if period_trades > 0:
            wf_wr = period_wins / period_trades * 100
            wf_avg = period_pnl / period_trades
            wf_results.append({'period': period, 'trades': period_trades, 'win_rate': wf_wr, 'avg_pnl': wf_avg})
            print(f"  Period {period:2d}: WR={wf_wr:5.1f}% | Avg P/L={wf_avg:+6.2f} | N={period_trades:3d}")

        start += step

    if wf_results:
        wf_avg_wr = np.mean([r['win_rate'] for r in wf_results])
        wf_avg_pnl = np.mean([r['avg_pnl'] for r in wf_results])
        wf_profitable = sum(1 for r in wf_results if r['avg_pnl'] > 0)
        print(f"\n  Average: WR={wf_avg_wr:.1f}% | Avg P/L={wf_avg_pnl:+.2f} | {wf_profitable}/{len(wf_results)} profitable")

    # Save audit results
    out_path = Path("results/second_audit.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    audit_data = {
        'full_period': {
            'total_trades': total_trades,
            'total_wins': total_wins,
            'win_rate': overall_wr,
            'avg_pnl': overall_avg,
            'total_pnl': total_pnl,
            'per_pair': all_results,
        },
        'walk_forward': wf_results,
    }

    with open(out_path, 'w') as f:
        json.dump(audit_data, f, indent=2)

    print(f"\nResults saved to: {out_path}")


if __name__ == '__main__':
    main()
