from forexconnect import ForexConnect`
import os`

with ForexConnect() as fx:`
    fx.login(os.environ.get('FXCM_USER_ID','D103537483'),`
             os.environ.get('FXCM_PASSWORD','gUy7p'),`
             os.environ.get('FXCM_URL','www.fxcorporate.com/Hosts.jsp'),`
             os.environ.get('FXCM_CONNECTION','Demo'))`
    
    trades = fx.get_table(ForexConnect.TRADES)`
    print('Open Positions:', trades.size)`
    print('='*50)`
    for i in range(trades.size):`
        t = trades.get_row(i)`
        if 'JPY' in t.instrument:`
            direction = 'LONG' if t.buy_sell == 'B' else 'SHORT'`
            print(f'{t.instrument} {direction} Entry={t.open_rate:.5f} Amount={t.amount}')`
    
    print()`
    print('Current Prices:')`
    print('='*50)`
    offers = fx.get_table(ForexConnect.OFFERS)`
    for i in range(offers.size):`
        o = offers.get_row(i)`
        if 'JPY' in o.instrument:`
            print(f'{o.instrument}: Bid={o.bid:.5f} Ask={o.ask:.5f}')`
