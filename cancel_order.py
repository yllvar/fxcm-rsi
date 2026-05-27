import sys
import os
sys.dont_write_bytecode = True
os.environ['PYTHONDONTWRITEBYTECODE'] = '1'

import logging
logging.basicConfig(level=logging.INFO)

import socket
import time

TICKET = int(sys.argv[1]) if len(sys.argv) > 1 else 543069906

import fxcorepy

gateway = os.environ.get('FXCM_GATEWAY', 'demo')
user_id = os.environ['FXCM_USER_ID']
password = os.environ['FXCM_PASSWORD']
account_id = os.environ['FXCM_ACCOUNT_ID']
url = os.environ.get('FXCM_URL', 'https://api-demo.fxcm.com')

login = fxcorepy.LoginCreator()
login.login(url, user_id, password, gateway, account_id, False, '')

time.sleep(3)

table = login.get_table('orders')
for o in table:
    if o.id == TICKET:
        print(f"Found order {TICKET}: {o.type} {o.buy_sell} {o.amount} {o.currency} @ {o.rate}")
        request = fxcorepy.create_order_request(
            fxcorepy.OrderCommand.Delete,
            o.id,
            o.type,
            o.buy_sell,
            o.amount,
            o.currency,
            False,
            o.rate,
            o.at_market,
            o.stop,
            o.limit
        )
        response = login.send_request(request)
        print(f"Cancel response: {response}")
        break
else:
    print(f"Order {TICKET} not found (may have already been filled/cancelled)")

login.logout()
