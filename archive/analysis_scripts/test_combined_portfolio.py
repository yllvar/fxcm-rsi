#!/usr/bin/env python3
"""
COMBINED PORTFOLIO BACKTEST: All 4 pairs together

Tests:
1. Do losing periods in one pair get offset by winning periods in another?
2. Does combined portfolio have lower drawdown than individual pairs?
3. Is the edge diversified or just multiplied?
4. What's the correlation between pair returns?
"""

import pandas as pd
import numpy as np
from pathlib import Path
import json
import urllib.request
import ssl
from datetime import datetime
import warnings
warnings.filterwarnings('ignore')

PIP_MULTIPLIERS = {
    'USDJPY': 100,
    'EURJPY': 100,
    'AUDUSD': 10000,
    'USDCAD': 10000,
}

SPREADS = {
    'USDJPY': 1.3,
    'EURJPY': 1.5,
    'AUDUSD': 1.2,
    'USDCAD': 1.5,
}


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


def compute_atr(h4, period=14):
    high = h4['high']
    low = h4['low']
    close = h4['close']
    tr = pd.concat([high - low, abs(high - close.shift(1)), abs(low - close.shift(1))], axis=1).max(axis=1)
    return tr.rolling(window=period).mean()


def fetch_dxy_data(start_date, end_date):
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
        dxy_series = pd.Series([c for _, c in dxy_data], index=[t for t, _ in dxy_data])
        dxy_series.sort_index(inplace=True)
        return dxy_series
    except Exception as e:
        return None


def get_trades_for_pair(h4_df, h1_df, rsi_h4, dxy_aligned, dxy_sma10, atr_h4, pair,
                         signal_type, atr_m2=0.8, atr_m3=1.6,
                         tp_pips=30, sl_pips=10, max_bars=20):
    """Get all individual trades for a pair with full details"""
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

        reversal_found = False
        for j in range(min(3, len(h1_window))):
            bar = h1_window.iloc[j]
            body = bar['close'] - bar['open']
            if is_long:
                lower_wick = min(bar['open'], bar['close']) - bar['low']
                if body > 0 and lower_wick > body * 1.5:
                    reversal_found = True
                    break
            else:
                upper_wick = bar['high'] - max(bar['open'], bar['close'])
                if body < 0 and upper_wick > abs(body) * 1.5:
                    reversal_found = True
                    break

        if not reversal_found:
            continue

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

        init_sl = avg_entry - 10 / pip_mult if is_long else avg_entry + 10 / pip_mult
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

        trades.append({
            'pair': pair,
            'sig_idx': sig_idx,
            'entry_time': h4_time,
            'pnl': pnl,
            'win': pnl > 0,
            'direction': 'LONG' if is_long else 'SHORT',
            'n_filled': n_filled,
        })

    return trades


def main():
    print("=" * 80)
    print("COMBINED PORTFOLIO BACKTEST: All 4 Pairs")
    print("=" * 80)

    # Load all data
    pairs_config = {
        'USDJPY': {'signal_type': 'long_only', 'atr_m2': 0.8, 'atr_m3': 1.6},
        'EURJPY': {'signal_type': 'long_only', 'atr_m2': 0.8, 'atr_m3': 1.6},
        'AUDUSD': {'signal_type': 'short_only', 'atr_m2': 0.8, 'atr_m3': 1.6},
        'USDCAD': {'signal_type': 'short_only', 'atr_m2': 0.8, 'atr_m3': 1.6},
    }

    all_h4 = {}
    all_h1 = {}
    all_rsi = {}
    all_atr = {}

    start_date = '2010-01-01'
    end_date = '2026-04-04'

    for pair in pairs_config:
        h4 = load_h4(pair)
        h1 = load_h1(pair)
        if h4 is None or h1 is None:
            print(f"ERROR: Could not load {pair}")
            continue
        all_h4[pair] = h4
        all_h1[pair] = h1
        all_rsi[pair] = compute_rsi(h4['close'], 14)
        all_atr[pair] = compute_atr(h4, 14)

    dxy_daily = fetch_dxy_data(start_date, end_date)
    if dxy_daily is None:
        print("ERROR: Could not fetch DXY")
        return

    # Align all data to common time range
    common_start = max(h4.index[0] for h4 in all_h4.values())
    common_end = min(h4.index[-1] for h4 in all_h4.values())
    print(f"\nCommon time range: {common_start.date()} to {common_end.date()}")

    all_dxy = {}
    all_dxy_sma = {}
    for pair in all_h4:
        all_dxy[pair] = dxy_daily.reindex(all_h4[pair].index, method='ffill')
        all_dxy_sma[pair] = all_dxy[pair].rolling(window=10).mean()

    # Get all trades for all pairs (full period)
    print(f"\n{'='*60}")
    print("Collecting all trades...")
    print(f"{'='*60}")

    all_trades = {}
    for pair, config in pairs_config.items():
        if pair not in all_h4:
            continue
        trades = get_trades_for_pair(
            all_h4[pair], all_h1[pair], all_rsi[pair],
            all_dxy[pair], all_dxy_sma[pair], all_atr[pair],
            pair, config['signal_type'],
            config['atr_m2'], config['atr_m3']
        )
        all_trades[pair] = trades
        print(f"  {pair}: {len(trades)} trades")

    # ===== TEST 1: Correlation between pair returns =====
    print(f"\n{'='*60}")
    print("TEST 1: Return Correlation Between Pairs")
    print(f"{'='*60}")

    # Group trades by month for each pair
    monthly_returns = {}
    for pair, trades in all_trades.items():
        df = pd.DataFrame(trades)
        df['month'] = pd.to_datetime(df['entry_time']).dt.to_period('M')
        monthly = df.groupby('month')['pnl'].sum()
        monthly_returns[pair] = monthly

    # Create correlation matrix
    mr_df = pd.DataFrame(monthly_returns).fillna(0)
    corr_matrix = mr_df.corr()

    print(f"\n  Monthly Return Correlation Matrix:")
    print(f"  {corr_matrix.to_string()}")

    # ===== TEST 2: Walk-forward combined portfolio =====
    print(f"\n{'='*60}")
    print("TEST 2: Walk-Forward Combined Portfolio")
    print(f"{'='*60}")

    # Use USDJPY as the reference for walk-forward periods
    ref_h4 = all_h4['USDJPY']
    h4_bars_per_year = len(ref_h4) / 16
    train_bars = int(h4_bars_per_year * 3)
    test_bars = int(h4_bars_per_year * 1)
    step = test_bars

    wf_individual = {pair: [] for pair in all_trades}
    wf_combined = []

    start = 0
    period = 0
    while start + train_bars + test_bars <= len(ref_h4):
        period += 1
        test_start_idx = start + train_bars
        test_end_idx = start + train_bars + test_bars
        test_start_time = ref_h4.index[test_start_idx]
        test_end_time = ref_h4.index[test_end_idx - 1]

        period_pnl = {}
        period_trades = {}

        for pair, trades in all_trades.items():
            pair_trades = [t for t in trades if test_start_time <= t['entry_time'] <= test_end_time]
            pair_pnl = sum(t['pnl'] for t in pair_trades)
            period_pnl[pair] = pair_pnl
            period_trades[pair] = len(pair_trades)

        total_pnl = sum(period_pnl.values())
        total_trades = sum(period_trades.values())

        wf_combined.append({
            'period': period,
            'start': str(test_start_time.date()),
            'end': str(test_end_time.date()),
            'total_pnl': total_pnl,
            'total_trades': total_trades,
            'pair_pnl': period_pnl,
            'pair_trades': period_trades,
        })

        for pair in all_trades:
            pair_trades_in_period = [t for t in all_trades[pair] if test_start_time <= t['entry_time'] <= test_end_time]
            if pair_trades_in_period:
                pnl_values = [t['pnl'] for t in pair_trades_in_period]
                wins = sum(1 for p in pnl_values if p > 0)
                wf_individual[pair].append({
                    'period': period,
                    'pnl': sum(pnl_values),
                    'trades': len(pair_trades_in_period),
                    'win_rate': wins / len(pair_trades_in_period) * 100,
                    'avg_pnl': np.mean(pnl_values),
                })
            else:
                wf_individual[pair].append({
                    'period': period,
                    'pnl': 0,
                    'trades': 0,
                    'win_rate': 0,
                    'avg_pnl': 0,
                })

        start += step

    # Print combined results
    print(f"\n  {'Period':8s} | {'Dates':20s} | {'Total P/L':10s} | {'Trades':7s} | ", end='')
    for pair in all_trades:
        print(f"{pair[:6]:>8s} | ", end='')
    print()
    print(f"  {'-'*100}")

    for r in wf_combined:
        print(f"  {r['period']:8d} | {r['start'][:10]}-{r['end'][:10]} | {r['total_pnl']:+10.1f} | {r['total_trades']:7d} | ", end='')
        for pair in all_trades:
            pnl = r['pair_pnl'].get(pair, 0)
            print(f"{pnl:+8.1f} | ", end='')
        print()

    # Summary
    print(f"\n{'='*60}")
    print("WALK-FORWARD SUMMARY")
    print(f"{'='*60}")

    combined_profitable = sum(1 for r in wf_combined if r['total_pnl'] > 0)
    total_combined_pnl = sum(r['total_pnl'] for r in wf_combined)
    print(f"\n  Combined Portfolio: {combined_profitable}/{len(wf_combined)} profitable periods")
    print(f"  Total P/L: {total_combined_pnl:+.1f} pips")
    print(f"  Avg P/L per period: {total_combined_pnl/len(wf_combined):+.1f} pips")

    for pair in all_trades:
        pair_profitable = sum(1 for r in wf_individual[pair] if r['pnl'] > 0)
        total_pair_pnl = sum(r['pnl'] for r in wf_individual[pair])
        total_pair_trades = sum(r['trades'] for r in wf_individual[pair])
        avg_wr = np.mean([r['win_rate'] for r in wf_individual[pair] if r['trades'] > 0])
        avg_exp = np.mean([r['avg_pnl'] for r in wf_individual[pair] if r['trades'] > 0])

        print(f"  {pair:10s}: {pair_profitable}/{len(wf_individual[pair])} profitable | "
              f"Total P/L={total_pair_pnl:+.1f} | Trades={total_pair_trades} | "
              f"Avg WR={avg_wr:.1f}% | Avg Exp={avg_exp:+.2f}")

    # ===== TEST 3: Does diversification help? =====
    print(f"\n{'='*60}")
    print("TEST 3: Does Diversification Actually Help?")
    print(f"{'='*60}")

    # Check: when one pair loses, do others win?
    print(f"\n  Period-by-period diversification analysis:")
    for r in wf_combined:
        losers = [p for p, pnl in r['pair_pnl'].items() if pnl < 0]
        winners = [p for p, pnl in r['pair_pnl'].items() if pnl > 0]

        if losers and winners:
            # Diversification worked: losers offset by winners
            loser_pnl = sum(r['pair_pnl'][p] for p in losers)
            winner_pnl = sum(r['pair_pnl'][p] for p in winners)
            net = r['total_pnl']
            print(f"  Period {r['period']:2d}: {'  '.join(winners)} WIN, {'  '.join(losers)} LOSE | "
                  f"Losers={loser_pnl:+.1f}, Winners={winner_pnl:+.1f}, Net={net:+.1f} {'✓ DIVERSIFIED' if net > 0 else '✗ NOT ENOUGH'}")
        elif losers:
            print(f"  Period {r['period']:2d}: {'  '.join(losers)} ALL LOSE | Net={r['total_pnl']:+.1f} ✗ NO DIVERSIFICATION")
        else:
            print(f"  Period {r['period']:2d}: {'  '.join(winners)} ALL WIN | Net={r['total_pnl']:+.1f} ✓ ALL PROFITABLE")

    # Count how many periods had diversification benefit
    diversified_periods = 0
    for r in wf_combined:
        losers = [p for p, pnl in r['pair_pnl'].items() if pnl < 0]
        winners = [p for p, pnl in r['pair_pnl'].items() if pnl > 0]
        if losers and winners and r['total_pnl'] > 0:
            diversified_periods += 1

    print(f"\n  Periods where diversification helped: {diversified_periods}/{len(wf_combined)}")

    # ===== TEST 4: Drawdown comparison =====
    print(f"\n{'='*60}")
    print("TEST 4: Drawdown Comparison (Individual vs Combined)")
    print(f"{'='*60}")

    # Cumulative P/L for each pair and combined
    cum_combined = []
    cum_pairs = {pair: [] for pair in all_trades}

    running_combined = 0
    running_pairs = {pair: 0 for pair in all_trades}

    for r in wf_combined:
        running_combined += r['total_pnl']
        cum_combined.append(running_combined)

        for pair in all_trades:
            running_pairs[pair] += r['pair_pnl'].get(pair, 0)
            cum_pairs[pair].append(running_pairs[pair])

    # Calculate max drawdown for each
    def max_drawdown(cumulative):
        peak = cumulative[0]
        max_dd = 0
        for val in cumulative:
            if val > peak:
                peak = val
            dd = peak - val
            if dd > max_dd:
                max_dd = dd
        return max_dd

    print(f"\n  Maximum Drawdown (in pips):")
    print(f"  {'Combined':15s}: {max_drawdown(cum_combined):+.1f}")
    for pair in all_trades:
        print(f"  {pair:15s}: {max_drawdown(cum_pairs[pair]):+.1f}")

    # ===== TEST 5: What if we trade ALL pairs with equal capital? =====
    print(f"\n{'='*60}")
    print("TEST 5: Equal Capital Allocation Simulation")
    print(f"{'='*60}")

    # If we split $100 equally across 4 pairs ($25 each)
    # Each pair gets Half Kelly on $25 = $6.75 risk
    # Pip value per pair: $6.75 / 10 = $0.675/pip

    print(f"\n  Capital: $100 split equally ($25 per pair)")
    print(f"  Risk per pair: $6.75 (Half Kelly on $25)")
    print(f"  Pip value: $0.675/pip per pair")

    # Combined monthly pips
    total_pips_per_year = sum(r['total_pnl'] for r in wf_combined) / len(wf_combined) * 12
    monthly_pips = total_pips_per_year / 12
    monthly_dollars = monthly_pips * 0.675  # Average pip value across pairs

    print(f"\n  Expected monthly pips: {monthly_pips:.1f}")
    print(f"  Expected monthly return: ${monthly_dollars:.2f} ({monthly_dollars/100*100:.1f}%)")
    print(f"  Expected annual return: ${monthly_dollars*12:.2f} ({monthly_dollars*12/100*100:.1f}%)")

    # ===== SAVE =====
    out_path = Path("results/combined_portfolio.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    save_data = {
        'correlation_matrix': corr_matrix.to_dict(),
        'walk_forward_combined': wf_combined,
        'walk_forward_individual': wf_individual,
        'max_drawdown': {
            'combined': max_drawdown(cum_combined),
            **{pair: max_drawdown(cum_pairs[pair]) for pair in all_trades},
        },
        'diversified_periods': diversified_periods,
        'total_periods': len(wf_combined),
    }

    with open(out_path, 'w') as f:
        json.dump(save_data, f, indent=2)

    print(f"\nResults saved to: {out_path}")


if __name__ == '__main__':
    main()
