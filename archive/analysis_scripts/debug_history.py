#!/usr/bin/env python3
"""Debug: Check history data format"""

from datetime import datetime, timezone, timedelta
from forexconnect import ForexConnect

args = {
    'username': 'D103537483',
    'password': 'gUy7p',
    'url': 'www.fxcorporate.com/Hosts.jsp',
    'connection': 'Demo'
}

with ForexConnect() as fx:
    fx.login(args['username'], args['password'], args['url'], args['connection'])
    
    h4_data = fx.get_history('GBP/USD', 'H4', datetime.now(timezone.utc) - timedelta(days=1), datetime.now(timezone.utc))
    
    print(f"Type: {type(h4_data)}")
    print(f"Len: {len(h4_data) if hasattr(h4_data, '__len__') else 'N/A'}")
    
    # Print first few items
    if hasattr(h4_data, '__iter__'):
        for i, item in enumerate(h4_data):
            if i < 3:
                print(f"\nItem {i}:")
                print(f"  Type: {type(item)}")
                print(f"  Value: {item}")
                if hasattr(item, '__dict__'):
                    print(f"  Attrs: {item.__dict__.keys()}")
                if hasattr(item, 'keys'):
                    print(f"  Keys: {item.keys()}")
    
    fx.logout()