"""
ForexConnectAPI Service

Core service for interacting with FXCM ForexConnect API.
"""

import asyncio
import datetime
import logging
from typing import Optional, List, Dict, Any, Tuple
from contextlib import asynccontextmanager
import threading

from forexconnect import ForexConnect, fxcorepy
from forexconnect import Common

from app.core.config import settings
from app.utils.cache import RedisCache

logger = logging.getLogger(__name__)


class FXCMConnection:
    """Wrapper for FXCM connection"""
    
    def __init__(self, user_id: str, password: str, connection_type: str = "Demo"):
        self.user_id = user_id
        self.password = password
        self.connection_type = connection_type
        self.fx: Optional[ForexConnect] = None
        self.connected = False
        self.last_used = datetime.datetime.utcnow()
    
    async def connect(self) -> bool:
        """Establish connection to FXCM"""
        try:
            loop = asyncio.get_event_loop()
            
            def _login():
                self.fx = ForexConnect()
                self.fx.login(
                    username=self.user_id,
                    password=self.password,
                    url=settings.FXCM_URL,
                    connection=self.connection_type,
                    session_id=None,
                    pin=None
                )
            
            await loop.run_in_executor(None, _login)
            self.connected = True
            self.last_used = datetime.datetime.utcnow()
            logger.info(f"FXCM connection established for {self.user_id}")
            return True
        except Exception as e:
            logger.error(f"Failed to connect to FXCM: {e}")
            self.connected = False
            return False
    
    async def disconnect(self):
        """Disconnect from FXCM"""
        try:
            if self.fx:
                def _logout():
                    self.fx.logout()
                
                loop = asyncio.get_event_loop()
                await loop.run_in_executor(None, _logout)
        except Exception as e:
            logger.error(f"Error disconnecting from FXCM: {e}")
        finally:
            self.connected = False
    
    def is_connected(self) -> bool:
        """Check if connection is active"""
        return self.connected and self.fx is not None


class FXCMConnectionPool:
    """Connection pool for FXCM connections"""
    
    def __init__(self, max_connections: int = 50):
        self.max_connections = max_connections
        self.connections: Dict[str, FXCMConnection] = {}
        self.lock = threading.Lock()
        self.cache = RedisCache()
    
    def _get_pool_key(self, user_id: str, connection_type: str) -> str:
        """Get unique key for connection pool"""
        return f"{connection_type}:{user_id}"
    
    @asynccontextmanager
    async def get_connection(
        self,
        user_id: str,
        password: str,
        connection_type: str = "Demo"
    ):
        """Get or create connection for user"""
        pool_key = self._get_pool_key(user_id, connection_type)
        
        with self.lock:
            # Check if connection exists
            if pool_key in self.connections:
                conn = self.connections[pool_key]
                
                # Check if connection is still valid
                if conn.is_connected():
                    conn.last_used = datetime.datetime.utcnow()
                    yield conn
                    return
                else:
                    # Remove stale connection
                    await conn.disconnect()
                    del self.connections[pool_key]
            
            # Check pool size
            if len(self.connections) >= self.max_connections:
                # Remove oldest connection
                oldest_key = min(
                    self.connections.keys(),
                    key=lambda k: self.connections[k].last_used
                )
                await self.connections[oldest_key].disconnect()
                del self.connections[oldest_key]
                logger.info(f"Removed old connection {oldest_key} from pool")
        
        # Create new connection
        conn = FXCMConnection(user_id, password, connection_type)
        
        # Connect
        success = await conn.connect()
        if not success:
            raise Exception("Failed to connect to FXCM")
        
        # Store in pool
        with self.lock:
            self.connections[pool_key] = conn
        
        yield conn
        
        # Connection is returned to pool
    
    async def close_all(self):
        """Close all connections in pool"""
        with self.lock:
            for conn in self.connections.values():
                await conn.disconnect()
            self.connections.clear()
        logger.info("All FXCM connections closed")


class FXCMService:
    """Service for FXCM API operations"""
    
    def __init__(self, pool: FXCMConnectionPool):
        self.pool = pool
        self.cache = RedisCache()
    
    async def get_historical_data(
        self,
        user_id: str,
        password: str,
        instrument: str,
        period: str,
        number: int = 100,
        start_date: Optional[datetime.datetime] = None,
        end_date: Optional[datetime.datetime] = None,
        use_cache: bool = True
    ) -> Dict[str, Any]:
        """Fetch historical OHLCV data"""
        
        # Check cache first
        cache_key = f"history:{instrument}:{period}:{number}:{start_date}:{end_date}"
        if use_cache:
            cached_data = await self.cache.get(cache_key)
            if cached_data:
                logger.info(f"Cache hit for {cache_key}")
                return cached_data
        
        async with self.pool.get_connection(user_id, password) as conn:
            # Calculate date range
            if end_date is None:
                end_date = datetime.datetime.now()
            
            if start_date is None:
                # Calculate based on period and number
                days_back = self._calculate_days_back(period, number)
                start_date = end_date - datetime.timedelta(days=days_back)
            
            # Fetch data
            loop = asyncio.get_event_loop()
            
            def _get_history():
                return conn.fx.get_history(
                    instrument=instrument,
                    timeframe=period,
                    date_from=start_date,
                    date_to=end_date,
                    quotes_count=number
                )
            
            history = await loop.run_in_executor(None, _get_history)
            
            # Convert to list of dicts
            bars = []
            for row in history:
                bars.append({
                    'Date': row['Date'],
                    'BidOpen': float(row['BidOpen']),
                    'BidHigh': float(row['BidHigh']),
                    'BidLow': float(row['BidLow']),
                    'BidClose': float(row['BidClose']),
                    'Volume': int(row['Volume'])
                })
            
            result = {
                'instrument': instrument,
                'period': period,
                'bars': bars,
                'bar_count': len(bars),
                'oldest_date': bars[0]['Date'] if bars else None,
                'newest_date': bars[-1]['Date'] if bars else None,
                'cached': False
            }
            
            # Cache result (5 minute TTL for historical data)
            if use_cache and bars:
                await self.cache.set(cache_key, result, ttl=300)
            
            return result
    
    async def get_current_quote(
        self,
        user_id: str,
        password: str,
        instrument: str
    ) -> Optional[Dict[str, Any]]:
        """Get current quote for instrument"""
        
        cache_key = f"quote:{instrument}"
        
        # Check cache (1 second TTL for quotes)
        cached_quote = await self.cache.get(cache_key)
        if cached_quote:
            return cached_quote
        
        async with self.pool.get_connection(user_id, password) as conn:
            loop = asyncio.get_event_loop()
            
            def _get_offer():
                return Common.get_offer(conn.fx, instrument)
            
            offer = await loop.run_in_executor(None, _get_offer)
            
            if offer:
                result = {
                    'instrument': instrument,
                    'bid': float(offer.bid),
                    'ask': float(offer.ask),
                    'spread': float(offer.ask - offer.bid),
                    'timestamp': datetime.datetime.utcnow().isoformat()
                }
                
                # Cache for 1 second
                await self.cache.set(cache_key, result, ttl=1)
                return result
        
        return None
    
    async def get_instruments(self) -> List[Dict[str, Any]]:
        """Get list of available instruments"""
        
        cache_key = "instruments:list"
        
        # Check cache
        cached = await self.cache.get(cache_key)
        if cached:
            return cached
        
        # This would require a demo connection
        # For now, return common instruments
        instruments = [
            {'instrument': 'EUR/USD', 'description': 'Euro / US Dollar', 'category': 'Forex', 'pip_size': 0.00001},
            {'instrument': 'GBP/USD', 'description': 'British Pound / US Dollar', 'category': 'Forex', 'pip_size': 0.00001},
            {'instrument': 'USD/JPY', 'description': 'US Dollar / Japanese Yen', 'category': 'Forex', 'pip_size': 0.01},
            {'instrument': 'USD/CHF', 'description': 'US Dollar / Swiss Franc', 'category': 'Forex', 'pip_size': 0.00001},
            {'instrument': 'AUD/USD', 'description': 'Australian Dollar / US Dollar', 'category': 'Forex', 'pip_size': 0.00001},
            {'instrument': 'USD/CAD', 'description': 'US Dollar / Canadian Dollar', 'category': 'Forex', 'pip_size': 0.00001},
            {'instrument': 'NZD/USD', 'description': 'New Zealand Dollar / US Dollar', 'category': 'Forex', 'pip_size': 0.00001},
            {'instrument': 'EUR/GBP', 'description': 'Euro / British Pound', 'category': 'Forex', 'pip_size': 0.00001},
            {'instrument': 'EUR/JPY', 'description': 'Euro / Japanese Yen', 'category': 'Forex', 'pip_size': 0.01},
            {'instrument': 'GBP/JPY', 'description': 'British Pound / Japanese Yen', 'category': 'Forex', 'pip_size': 0.01},
            {'instrument': 'XAU/USD', 'description': 'Gold / US Dollar', 'category': 'Metals', 'pip_size': 0.01},
            {'instrument': 'XAG/USD', 'description': 'Silver / US Dollar', 'category': 'Metals', 'pip_size': 0.001},
        ]
        
        # Cache for 1 hour
        await self.cache.set(cache_key, instruments, ttl=3600)
        
        return instruments
    
    def _calculate_days_back(self, period: str, number: int) -> float:
        """Calculate approximate days back for period"""
        period_map = {
            'm1': number / (24 * 60),
            'm5': number / (12 * 60),
            'm15': number / (4 * 60),
            'm30': number / (2 * 60),
            'H1': number / 24,
            'H4': number / 6,
            'D1': number,
            'W1': number * 7,
            'MN1': number * 30
        }
        return period_map.get(period.lower(), number)
    
    async def subscribe_to_realtime(
        self,
        user_id: str,
        password: str,
        instruments: List[str],
        callback: callable
    ):
        """Subscribe to real-time price updates"""
        # This would use WebSocket for real-time
        # Implementation depends on specific requirements
        pass
    
    async def place_order(
        self,
        user_id: str,
        password: str,
        order_params: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Place a trading order"""
        
        async with self.pool.get_connection(user_id, password) as conn:
            loop = asyncio.get_event_loop()
            
            # Get account
            def _get_account():
                return Common.get_account(conn.fx, None)
            
            account = await loop.run_in_executor(None, _get_account)
            if not account:
                raise Exception("No account found")
            
            # Get offer
            def _get_offer():
                return Common.get_offer(conn.fx, order_params['instrument'])
            
            offer = await loop.run_in_executor(
                None,
                lambda: Common.get_offer(conn.fx, order_params['instrument'])
            )
            
            if not offer:
                raise Exception(f"Instrument {order_params['instrument']} not found")
            
            # Determine buy/sell
            buy_sell = fxcorepy.Constants.BUY if order_params['side'] == 'BUY' else fxcorepy.Constants.SELL
            
            # Determine order type
            order_type_map = {
                'MARKET': fxcorepy.Constants.Orders.MARKET,
                'LIMIT': fxcorepy.Constants.Orders.LIMIT,
                'STOP': fxcorepy.Constants.Orders.STOP,
                'STOP_LIMIT': fxcorepy.Constants.Orders.STOP_LIMIT
            }
            order_type = order_type_map.get(order_params['order_type'], fxcorepy.Constants.Orders.MARKET)
            
            # Calculate rate
            rate = order_params.get('price')
            if order_params['order_type'] == 'MARKET':
                rate = offer.bid if order_params['side'] == 'BUY' else offer.ask
            
            # Create order request
            def _create_order():
                return conn.fx.create_order_request(
                    command=fxcorepy.Constants.Commands.CREATE_ORDER,
                    order_type=order_type,
                    BUY_SELL=buy_sell,
                    ACCOUNT_ID=account.account_id,
                    OFFER_ID=offer.offer_id,
                    RATE=rate,
                    AMOUNT=order_params['amount'],
                    STOP_RATE=order_params.get('stop_loss'),
                    LIMIT_RATE=order_params.get('take_profit')
                )
            
            request = await loop.run_in_executor(None, _create_order)
            
            # Send order
            def _send_request():
                return conn.fx.send_request(request)
            
            response = await loop.run_in_executor(None, _send_request)
            
            return {
                'order_id': response.order_id,
                'status': 'submitted',
                'instrument': order_params['instrument'],
                'side': order_params['side'],
                'amount': order_params['amount'],
                'requested_price': rate
            }
