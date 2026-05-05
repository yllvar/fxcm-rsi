#!/usr/bin/env python3
"""Check current position status"""

from forexconnect import ForexConnect, fxcorepy
import config

def main():
    fxcm_config = config.get_demo_config()
    
    with ForexConnect() as fx:
        fx.login(fxcm_config.username, fxcm_config.password, fxcm_config.url, fxcm_config.connection)
        
        # Get open positions
        trades = fx.get_table(ForexConnect.TRADES)
        
        print("="*60)
        print("CURRENT POSITIONS")
        print("="*60)
        
        if trades.size == 0:
            print("No open positions")
        else:
            for i in range(trades.size):
                trade = trades.get_row(i)
                instrument = trade.instrument
                
                if instrument in ['EUR/JPY', 'GBP/JPY', 'AUD/JPY']:
                    buy_sell = str(trade.buy_sell).upper() if hasattr(trade, 'buy_sell') else 'B'
                    direction = 'LONG' if 'B' in buy_sell else 'SHORT'
                    entry_rate = trade.open_rate
                    amount = abs(trade.amount)
                    
                    # Get current price
                    offers = fx.get_table(ForexConnect.OFFERS)
                    for j in range(offers.size):
                        offer = offers.get_row(j)
                        if offer.instrument == instrument:
                            current_price = offer.bid if 'B' in buy_sell else offer.ask
                            
                            # Calculate P/L
                            pip_mult = 0.01 if 'JPY' in instrument else 0.0001
                            pnl_pips = (current_price - entry_rate) / pip_mult if 'B' in buy_sell else (entry_rate - current_price) / pip_mult
                            
                            # TP/SL
                            tp = entry_rate + (20 * pip_mult) if 'B' in buy_sell else entry_rate - (20 * pip_mult)
                            sl = entry_rate - (20 * pip_mult) if 'B' in buy_sell else entry_rate + (20 * pip_mult)
                            
                            print(f"\n{instrument} {direction}")
                            print(f"  Entry: {entry_rate:.5f}")
                            print(f"  Current: {current_price:.5f}")
                            print(f"  P/L: {pnl_pips:+.1f} pips")
                            print(f"  TP: {tp:.5f} ({20 - pnl_pips:.1f} pips away)")
                            print(f"  SL: {sl:.5f} ({pnl_pips + 20:.1f} pips away)")
                            print(f"  Amount: {amount:,} units")
                            break
        
        # Get account info
        accounts = fx.get_table(ForexConnect.ACCOUNTS)
        if accounts.size > 0:
            account = accounts.get_row(0)
            print(f"\n{'='*60}")
            print(f"Account Balance: ${account.balance:,.2f}")
            print(f"Account Equity: ${account.equity:,.2f}")
            print(f"{'='*60}")

if __name__ == '__main__':
    main()
