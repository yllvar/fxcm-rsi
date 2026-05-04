#!/usr/bin/env python3
"""
SYNC H4/H1 DATA FROM FXCM

Downloads fresh H4 and H1 data directly from FXCM to ensure
H4 and H1 timestamps and prices are perfectly aligned.
"""

from forexconnect import ForexConnect
import pandas as pd
from pathlib import Path
import os
from datetime import datetime, timedelta

PAIRS = ['USD/JPY', 'EUR/JPY', 'AUD/USD', 'USD/CAD']
TIMEFRAMES = {'H1': 'H1', 'H4': 'H4'}

USER_ID = os.environ.get('FXCM_USER_ID', 'D103537483')
PASSWORD = os.environ.get('FXCM_PASSWORD', 'gUy7p')
URL = os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp')
CONNECTION = os.environ.get('FXCM_CONNECTION', 'Demo')

def main():
    print("=" * 80)
    print("SYNCING DATA FROM FXCM")
    print("=" * 80)

    fx = ForexConnect()
    fx.login(user_id=USER_ID, password=PASSWORD, url=URL, connection=CONNECTION)
    print(f"Connected to FXCM")

    # Get available instruments
    offers = fx.get_table(ForexConnect.OFFERS)
    available = set()
    for i in range(offers.size):
        offer = offers.get_row(i)
        available.add(offer.instrument)

    print(f"Available instruments: {sorted(available)}")

    for pair in PAIRS:
        if pair not in available:
            print(f"\n  {pair}: NOT AVAILABLE on this account")
            continue

        for tf_name, tf_code in TIMEFRAMES.items():
            print(f"\n  {pair} {tf_name}...")

            # Get 16 years of data (max FXCM allows)
            date_to = datetime.now()
            date_from = date_to - timedelta(days=16 * 365)

            try:
                history = fx.get_history(
                    instrument=pair, timeframe=tf_code,
                    date_from=date_from, date_to=date_to
                )

                if history is None or len(history) == 0:
                    print(f"    No data returned")
                    continue

                df = pd.DataFrame(history)
                print(f"    Got {len(df)} bars")
                print(f"    Range: {df['Date'].min()} to {df['Date'].max()}")

                # Save to CSV
                pair_dir = pair.replace('/', '')
                path = Path(f"data/{pair_dir}/{pair_dir}{tf_code.replace('H', '')}.csv")
                path.parent.mkdir(parents=True, exist_ok=True)

                # Format: datetime\topen\thigh\tlow\tclose\tvolume
                output = []
                for _, row in df.iterrows():
                    dt = pd.to_datetime(row['Date']).strftime('%Y-%m-%d %H:%M')
                    o = row.get('BidOpen', row.get('AskOpen', 0))
                    h = row.get('BidHigh', row.get('AskHigh', 0))
                    l = row.get('BidLow', row.get('AskLow', 0))
                    c = row.get('BidClose', row.get('AskClose', 0))
                    v = row.get('Volume', 0)
                    output.append(f"{dt}\t{o}\t{h}\t{l}\t{c}\t{v}")

                with open(path, 'w') as f:
                    f.write('\n'.join(output))

                print(f"    Saved to: {path}")

            except Exception as e:
                print(f"    Error: {e}")

    fx.logout()
    print(f"\nSync complete.")


if __name__ == '__main__':
    main()
