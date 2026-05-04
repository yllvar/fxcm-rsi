"""
Migration Template: IC Markets REST API to ForexConnectAPI

This script provides a template for migrating existing IC Markets REST API
code to ForexConnectAPI for FXCM brokerage services.

Usage:
    1. Copy this template to your project
    2. Replace placeholder functions with your actual logic
    3. Update instrument names if needed (e.g., "EURUSD" -> "EUR/USD")
    4. Test with demo account before using with real money
"""

import datetime
import time
import os
from typing import Optional, Dict, List, Any
from forexconnect import ForexConnect, fxcorepy, Common
from config import get_config, FXCMConfig


class ForexConnectAPIClient:
    """
    ForexConnectAPI client that mimics IC Markets REST API interface
    
    This wrapper provides a similar interface to IC Markets REST API
    but uses ForexConnectAPI internally.
    """
    
    def __init__(self, config: Optional[FXCMConfig] = None):
        """
        Initialize ForexConnectAPI client
        
        Args:
            config: FXCMConfig object with connection settings
                    If None, uses demo configuration from config.py
        """
        self.config = config or get_config(use_demo=True)
        self.fx: Optional[ForexConnect] = None
        self.connected = False
    
    def connect(self) -> bool:
        """
        Establish connection to FXCM servers
        
        Returns:
            True if connection successful, False otherwise
        """
        try:
            self.fx = ForexConnect()
            self.fx.login(
                username=self.config.username,
                password=self.config.password,
                url=self.config.url,
                connection=self.config.connection,
                session_id=self.config.session_id,
                pin=self.config.pin
            )
            self.connected = True
            print(f"✓ Connected to FXCM ({self.config.connection} account)")
            return True
        except Exception as e:
            print(f"✗ Connection failed: {e}")
            return False
    
    def disconnect(self):
        """Disconnect from FXCM servers"""
        if self.fx and self.connected:
            try:
                self.fx.logout()
                print("✓ Disconnected from FXCM")
            except Exception as e:
                print(f"✗ Disconnect error: {e}")
            finally:
                self.connected = False
    
    def __enter__(self):
        """Context manager entry"""
        self.connect()
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit"""
        self.disconnect()
    
    # ============================================================================
    # Historical Data Methods
    # ============================================================================
    
    def get_historical_data(
        self,
        symbol: str,
        timeframe: str,
        count: int = 100,
        start_date: Optional[datetime.datetime] = None,
        end_date: Optional[datetime.datetime] = None
    ) -> List[Dict[str, Any]]:
        """
        Get historical OHLCV data
        
        Args:
            symbol: Trading instrument (e.g., "EUR/USD")
            timeframe: Time interval (e.g., "H1", "D1")
            count: Number of bars to retrieve
            start_date: Start date for history (optional)
            end_date: End date for history (optional)
        
        Returns:
            List of historical data dictionaries
        """
        if not self.connected:
            raise Exception("Not connected to FXCM")
        
        # Map IC Markets timeframe format to ForexConnectAPI
        timeframe_map = {
            '1min': 'M1',
            '5min': 'M5',
            '15min': 'M15',
            '30min': 'M30',
            '1hour': 'H1',
            '4hour': 'H4',
            '1day': 'D1',
            '1week': 'W1',
            '1month': 'MN1',
            'tick': 'TICK'
        }
        
        tf = timeframe_map.get(timeframe.lower(), timeframe)
        
        # Calculate date range
        if end_date is None:
            end_date = datetime.datetime.now()
        
        if start_date is None:
            # Calculate days back based on timeframe
            if tf in ['M1', 'M5', 'M15', 'M30']:
                days_back = count * 1 / (24 * 60) * int(tf[1])
            elif tf.startswith('H'):
                hours_back = count * int(tf[1])
                days_back = hours_back / 24
            elif tf == 'D1':
                days_back = count
            elif tf == 'W1':
                days_back = count * 7
            elif tf == 'MN1':
                days_back = count * 30
            else:
                days_back = count
            
            start_date = end_date - datetime.timedelta(days=days_back)
        
        try:
            # Fetch historical data
            history = self.fx.get_history(
                instrument=symbol,
                timeframe=tf,
                date_from=start_date,
                date_to=end_date,
                quotes_count=count
            )
            
            # Convert to list of dictionaries
            data = []
            for row in history:
                data.append({
                    'symbol': symbol,
                    'timestamp': str(row['Date']),
                    'open': float(row['BidOpen']),
                    'high': float(row['BidHigh']),
                    'low': float(row['BidLow']),
                    'close': float(row['BidClose']),
                    'volume': int(row['Volume'])
                })
            
            return data
            
        except Exception as e:
            print(f"Error fetching historical data: {e}")
            return []
    
    def get_current_quote(self, symbol: str) -> Optional[Dict[str, Any]]:
        """
        Get current quote for a symbol
        
        Args:
            symbol: Trading instrument
        
        Returns:
            Dictionary with bid, ask, and timestamp
        """
        if not self.connected:
            raise Exception("Not connected to FXCM")
        
        try:
            offer = Common.get_offer(self.fx, symbol)
            if offer:
                return {
                    'symbol': symbol,
                    'bid': float(offer.bid),
                    'ask': float(offer.ask),
                    'timestamp': getattr(offer, 'time', ''),
                    'spread': float(offer.ask - offer.bid)
                }
            return None
        except Exception as e:
            print(f"Error getting quote: {e}")
            return None
    
    # ============================================================================
    # Order Management Methods
    # ============================================================================
    
    def place_market_order(
        self,
        symbol: str,
        side: str,  # "BUY" or "SELL"
        volume: float,
        account_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Place a market order
        
        Args:
            symbol: Trading instrument
            side: "BUY" or "SELL"
            volume: Trade size
            account_id: Account ID (optional, will use first account if not provided)
        
        Returns:
            Dictionary with order details
        """
        if not self.connected:
            raise Exception("Not connected to FXCM")
        
        try:
            # Get account
            if account_id is None:
                account = Common.get_account(self.fx, None)  # Get first account
                if not account:
                    raise Exception("No account found")
                account_id = account.account_id
            
            # Get offer (instrument info)
            offer = Common.get_offer(self.fx, symbol)
            if not offer:
                raise Exception(f"Instrument '{symbol}' not found")
            
            # Determine buy/sell constant
            buy_sell = fxcorepy.Constants.BUY if side.upper() == 'BUY' else fxcorepy.Constants.SELL
            
            # Create order request
            request = self.fx.create_order_request(
                command=fxcorepy.Constants.Commands.CREATE_ORDER,
                order_type=fxcorepy.Constants.Orders.MARKET,
                BUY_SELL=buy_sell,
                ACCOUNT_ID=account_id,
                OFFER_ID=offer.offer_id,
                RATE=offer.bid if side.upper() == 'BUY' else offer.ask,
                AMOUNT=volume
            )
            
            # Send order
            response = self.fx.send_request(request)
            
            return {
                'order_id': response.order_id,
                'symbol': symbol,
                'side': side,
                'volume': volume,
                'status': 'submitted',
                'price': float(offer.bid if side.upper() == 'BUY' else offer.ask)
            }
            
        except Exception as e:
            print(f"Error placing order: {e}")
            raise
    
    def place_limit_order(
        self,
        symbol: str,
        side: str,
        volume: float,
        price: float,
        account_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Place a limit order
        
        Args:
            symbol: Trading instrument
            side: "BUY" or "SELL"
            volume: Trade size
            price: Limit price
            account_id: Account ID (optional)
        
        Returns:
            Dictionary with order details
        """
        if not self.connected:
            raise Exception("Not connected to FXCM")
        
        try:
            # Get account
            if account_id is None:
                account = Common.get_account(self.fx, None)
                if not account:
                    raise Exception("No account found")
                account_id = account.account_id
            
            # Get offer
            offer = Common.get_offer(self.fx, symbol)
            if not offer:
                raise Exception(f"Instrument '{symbol}' not found")
            
            # Determine buy/sell constant
            buy_sell = fxcorepy.Constants.BUY if side.upper() == 'BUY' else fxcorepy.Constants.SELL
            
            # Create order request
            request = self.fx.create_order_request(
                command=fxcorepy.Constants.Commands.CREATE_ORDER,
                order_type=fxcorepy.Constants.Orders.LIMIT,
                BUY_SELL=buy_sell,
                ACCOUNT_ID=account_id,
                OFFER_ID=offer.offer_id,
                RATE=price,
                AMOUNT=volume
            )
            
            # Send order
            response = self.fx.send_request(request)
            
            return {
                'order_id': response.order_id,
                'symbol': symbol,
                'side': side,
                'volume': volume,
                'price': price,
                'status': 'submitted',
                'type': 'LIMIT'
            }
            
        except Exception as e:
            print(f"Error placing limit order: {e}")
            raise
    
    # ============================================================================
    # Real-time Data Methods
    # ============================================================================
    
    def subscribe_to_quotes(
        self,
        symbols: List[str],
        callback: callable,
        duration: int = 0
    ) -> Any:
        """
        Subscribe to real-time quote updates
        
        Args:
            symbols: List of instrument symbols to monitor
            callback: Function to call when quotes update
            duration: Duration in seconds (0 for unlimited)
        
        Returns:
            Subscription handle for unsubscribing
        """
        if not self.connected:
            raise Exception("Not connected to FXCM")
        
        class QuoteListener:
            def __init__(self, symbols, callback):
                self.symbols = symbols
                self.callback = callback
            
            def on_quote_update(self, table_listener, row_id, row):
                if row.table_type == fxcorepy.O2GTableType.OFFERS:
                    symbol = row.instrument
                    if symbol in self.symbols:
                        bid = getattr(row, 'bid', None)
                        ask = getattr(row, 'ask', None)
                        if bid is not None and ask is not None:
                            quote = {
                                'symbol': symbol,
                                'bid': float(bid),
                                'ask': float(ask),
                                'timestamp': getattr(row, 'time', '')
                            }
                            self.callback(quote)
        
        listener = QuoteListener(symbols, callback)
        offers_table = self.fx.get_table(ForexConnect.OFFERS)
        
        subscription = Common.subscribe_table_updates(
            offers_table,
            on_change_callback=listener.on_quote_update
        )
        
        return subscription
    
    # ============================================================================
    # Account Methods
    # ============================================================================
    
    def get_account_info(self) -> Dict[str, Any]:
        """
        Get account information
        
        Returns:
            Dictionary with account details
        """
        if not self.connected:
            raise Exception("Not connected to FXCM")
        
        try:
            account = Common.get_account(self.fx, None)
            if not account:
                return {}
            
            return {
                'account_id': account.account_id,
                'balance': float(account.balance),
                'equity': float(account.equity),
                'margin': float(account.margin),
                'free_margin': float(account.free_margin),
                ' leverage': float(getattr(account, 'leverage', 0))
            }
        except Exception as e:
            print(f"Error getting account info: {e}")
            return {}


# ============================================================================
# Example Usage
# ============================================================================

def example_historical_data():
    """Example: Fetch historical data"""
    print("\n" + "="*60)
    print("EXAMPLE: Historical Data")
    print("="*60)
    
    with ForexConnectAPIClient() as client:
        # Get EUR/USD H1 data for last 24 hours
        history = client.get_historical_data(
            symbol="EUR/USD",
            timeframe="H1",
            count=24
        )
        
        print(f"Retrieved {len(history)} bars")
        for i, bar in enumerate(history[:5]):  # Show first 5
            print(f"{bar['timestamp']} | O:{bar['open']:.5f} H:{bar['high']:.5f} "
                  f"L:{bar['low']:.5f} C:{bar['close']:.5f}")


def example_current_quote():
    """Example: Get current quote"""
    print("\n" + "="*60)
    print("EXAMPLE: Current Quote")
    print("="*60)
    
    with ForexConnectAPIClient() as client:
        quote = client.get_current_quote("EUR/USD")
        if quote:
            print(f"EUR/USD | Bid: {quote['bid']:.5f} | Ask: {quote['ask']:.5f} "
                  f"| Spread: {quote['spread']:.5f}")


def example_place_order():
    """Example: Place market order (commented out for safety)"""
    print("\n" + "="*60)
    print("EXAMPLE: Place Order (DISABLED)")
    print("="*60)
    print("To enable, uncomment the code in example_place_order()")
    print("WARNING: This will place a real trade with demo money!")
    
    # with ForexConnectAPIClient() as client:
    #     # Get account info first
    #     account = client.get_account_info()
    #     print(f"Account ID: {account['account_id']}")
    #     print(f"Balance: {account['balance']:.2f}")
    #     
    #     # Place order (UNCOMMENT TO USE)
    #     # order = client.place_market_order(
    #     #     symbol="EUR/USD",
    #     #     side="BUY",
    #     #     volume=1000
    #     # )
    #     # print(f"Order placed: {order['order_id']}")


def example_realtime_quotes():
    """Example: Subscribe to real-time quotes"""
    print("\n" + "="*60)
    print("EXAMPLE: Real-time Quotes (5 seconds)")
    print("="*60)
    
    with ForexConnectAPIClient() as client:
        def on_quote(quote):
            print(f"{quote['symbol']}: Bid={quote['bid']:.5f}, Ask={quote['ask']:.5f}")
        
        subscription = client.subscribe_to_quotes(
            symbols=["EUR/USD", "GBP/USD"],
            callback=on_quote,
            duration=5
        )
        
        print("Subscribing to EUR/USD and GBP/USD for 5 seconds...")
        time.sleep(5)
        
        # Unsubscribe
        if subscription:
            subscription.unsubscribe()
        print("Unsubscribed")


if __name__ == "__main__":
    print("ForexConnectAPI Migration Template")
    print("Demonstrating IC Markets REST API to ForexConnectAPI migration")
    
    # Run examples
    example_historical_data()
    example_current_quote()
    example_place_order()
    example_realtime_quotes()
    
    print("\n" + "="*60)
    print("Migration template complete!")
    print("="*60)
