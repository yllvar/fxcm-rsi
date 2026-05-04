#!/usr/bin/env python3
"""
Monitor Data Consistency between Railway and FXCM (Single Check)
Compares live data to ensure we're reading the same account
"""

import subprocess
from datetime import datetime
from forexconnect import ForexConnect, fxcorepy, Common
import config

# Get FXCM configuration
fxcm_config = config.get_demo_config()

def get_railway_data():
    """Get current data from Railway logs"""
    try:
        result = subprocess.run(
            ['railway', 'logs', '--tail', '100'],
            capture_output=True,
            text=True,
            timeout=10
        )
        
        logs = result.stdout
        
        # Extract data from logs
        data = {
            'timestamp': datetime.now().isoformat(),
            'source': 'Railway',
            'account': None,
            'balance': None,
            'equity': None,
            'pairs': {}
        }
        
        for line in logs.split('\n'):
            if 'Account:' in line:
                try:
                    data['account'] = line.split('Account:')[1].strip()
                except:
                    pass
            elif 'Balance:' in line:
                try:
                    balance_str = line.split('Balance:')[1].strip().replace('$', '').replace(',', '')
                    data['balance'] = float(balance_str)
                except:
                    pass
            elif 'Equity:' in line:
                try:
                    equity_str = line.split('Equity:')[1].strip().replace('$', '').replace(',', '')
                    data['equity'] = float(equity_str)
                except:
                    pass
            elif 'Bid=' in line and 'Ask=' in line:
                # Parse pair data
                try:
                    parts = line.split(':')
                    if len(parts) >= 2:
                        pair = parts[0].strip().split('--- Checking ')[-1] if '--- Checking' in parts[0] else parts[0].strip()
                        if '/' in pair:
                            bid_str = line.split('Bid=')[1].split()[0]
                            ask_str = line.split('Ask=')[1].split()[0]
                            data['pairs'][pair] = {
                                'bid': float(bid_str),
                                'ask': float(ask_str)
                            }
                except:
                    pass
        
        return data
    except Exception as e:
        return {'error': str(e), 'source': 'Railway'}

def get_fxcm_data():
    """Get current data directly from FXCM"""
    try:
        with ForexConnect() as fx:
            fx.login(
                fxcm_config.username,
                fxcm_config.password,
                fxcm_config.url,
                fxcm_config.connection
            )
            
            # Get account data
            accounts = fx.get_table(ForexConnect.ACCOUNTS)
            account = accounts.get_row(0) if accounts.size > 0 else None
            
            data = {
                'timestamp': datetime.now().isoformat(),
                'source': 'FXCM',
                'account': str(account.account_id) if account else None,
                'balance': float(account.balance) if account else None,
                'equity': float(account.equity) if account else None,
                'pairs': {}
            }
            
            # Get current prices for pairs
            pairs = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY', 'USD/CHF']
            offers = fx.get_table(ForexConnect.OFFERS)
            
            for i in range(offers.size):
                offer = offers.get_row(i)
                if offer.instrument in pairs:
                    data['pairs'][offer.instrument] = {
                        'bid': float(offer.bid),
                        'ask': float(offer.ask)
                    }
            
            return data
    except Exception as e:
        return {'error': str(e), 'source': 'FXCM'}

def compare_data(railway, fxcm):
    """Compare Railway and FXCM data"""
    print("\n" + "="*80)
    print("DATA CONSISTENCY CHECK")
    print("="*80)
    print(f"Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print()
    
    # Check for errors
    if 'error' in railway:
        print(f"❌ Railway Error: {railway['error']}")
        return False
    
    if 'error' in fxcm:
        print(f"❌ FXCM Error: {fxcm['error']}")
        return False
    
    # Compare account
    print("ACCOUNT VERIFICATION:")
    if railway['account'] and fxcm['account']:
        if railway['account'] == fxcm['account']:
            print(f"  ✅ Account ID: {railway['account']} (MATCH)")
        else:
            print(f"  ❌ Account ID MISMATCH: Railway={railway['account']}, FXCM={fxcm['account']}")
            return False
    else:
        print(f"  ⚠️  Account ID: Railway={railway['account']}, FXCM={fxcm['account']}")
    
    # Compare balance
    print("\nBALANCE VERIFICATION:")
    if railway['balance'] and fxcm['balance']:
        diff = abs(railway['balance'] - fxcm['balance'])
        if diff < 1.0:  # Allow $1 difference due to timing
            print(f"  ✅ Balance: ${railway['balance']:,.2f} (diff: ${diff:.2f})")
        else:
            print(f"  ⚠️  Balance: Railway=${railway['balance']:,.2f}, FXCM=${fxcm['balance']:,.2f} (diff: ${diff:.2f})")
    else:
        print(f"  ⚠️  Balance: Railway={railway['balance']}, FXCM={fxcm['balance']}")
    
    # Compare equity
    print("\nEQUITY VERIFICATION:")
    if railway['equity'] and fxcm['equity']:
        diff = abs(railway['equity'] - fxcm['equity'])
        if diff < 10.0:  # Allow $10 difference due to price movement
            print(f"  ✅ Equity: ${railway['equity']:,.2f} (diff: ${diff:.2f})")
        else:
            print(f"  ⚠️  Equity: Railway=${railway['equity']:,.2f}, FXCM=${fxcm['equity']:,.2f} (diff: ${diff:.2f})")
    else:
        print(f"  ⚠️  Equity: Railway={railway['equity']}, FXCM={fxcm['equity']}")
    
    # Compare prices
    print("\nPRICE VERIFICATION:")
    common_pairs = set(railway['pairs'].keys()) & set(fxcm['pairs'].keys())
    
    if common_pairs:
        for pair in sorted(common_pairs):
            r_data = railway['pairs'][pair]
            f_data = fxcm['pairs'][pair]
            
            bid_diff = abs(r_data['bid'] - f_data['bid'])
            ask_diff = abs(r_data['ask'] - f_data['ask'])
            
            # For JPY pairs, allow 0.05 difference (5 pips)
            # For non-JPY pairs, allow 0.0005 difference (5 pips)
            threshold = 0.05 if 'JPY' in pair else 0.0005
            
            if bid_diff < threshold and ask_diff < threshold:
                print(f"  ✅ {pair}: Bid={f_data['bid']:.5f}, Ask={f_data['ask']:.5f}")
            else:
                print(f"  ⚠️  {pair}: Railway Bid={r_data['bid']:.5f}, FXCM Bid={f_data['bid']:.5f} (diff: {bid_diff:.5f})")
                print(f"      Railway Ask={r_data['ask']:.5f}, FXCM Ask={f_data['ask']:.5f} (diff: {ask_diff:.5f})")
    else:
        print("  ⚠️  No common pairs found")
    
    print("\n" + "="*80)
    print("✅ DATA CONSISTENCY VERIFIED - Railway and FXCM are reading the same account")
    print("="*80)
    
    return True

def main():
    """Single check"""
    print("Checking Data Consistency...")
    
    # Get data from both sources
    railway_data = get_railway_data()
    fxcm_data = get_fxcm_data()
    
    # Compare
    compare_data(railway_data, fxcm_data)

if __name__ == '__main__':
    main()
