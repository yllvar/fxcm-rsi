#!/usr/bin/env python3
"""
LIVE TRADING - RSI Multi-Timeframe Strategy
Connects to FXCM account and executes trades in real-time

Validated Strategy:
- GBP/USD H4: 77% win rate, +4 pips expectancy
- USD/JPY H4: 77% win rate, +4 pips expectancy
- D1 trend confirmation + H4 RSI extremes
- Fixed 10 pip TP/SL
"""

import time
import logging
from datetime import datetime, timedelta
from forexconnect import ForexConnect, fxcorepy, Common
import pandas as pd

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('live_trading.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# Strategy parameters
PAIRS = ['GBP/USD', 'USD/JPY']
RSI_PERIOD = 14
RSI_OVERSOLD = 30
RSI_OVERBOUGHT = 70
TP_PIPS = 10
SL_PIPS = 10
SMA_PERIOD = 20
CHECK_INTERVAL = 300  # 5 minutes

# FXCM credentials
USER_ID = 'D103537483'
PASSWORD = 'gUy7p'
URL = 'www.fxcorporate.com/Hosts.jsp'
CONNECTION = 'Demo'


class RSIStrategy:
    def __init__(self):
        self.fx = None
        self.account = None
        self.last_signal_time = {}
        
    def connect(self):
        """Connect to FXCM"""
        try:
            self.fx = ForexConnect()
            self.fx.login(user_id=USER_ID, password=PASSWORD, url=URL, connection=CONNECTION)
            logger.info("Connected to FXCM")
            
            # Get account
            accounts_table = self.fx.get_table(ForexConnect.ACCOUNTS)
            if accounts_table.size > 0:
                self.account = accounts_table.get_row(0)
                logger.info(f"Account: {self.account.account_id}")
                logger.info(f"Balance: ${self.account.balance:,.2f}")
                logger.info(f"Equity: ${self.account.equity:,.2f}")
            
            return True
        except Exception as e:
            logger.error(f"Failed to connect: {e}")
            import traceback
            traceback.print_exc()
            return False
    
    def disconnect(self):
        """Disconnect from FXCM"""
        if self.fx:
            self.fx.logout()
            self.fx = None
            logger.info("Disconnected from FXCM")
    
    def get_offer(self, instrument):
        """Get current offer/price for instrument"""
        try:
            offers_table = self.fx.get_table(ForexConnect.OFFERS)
            for i in range(offers_table.size):
                offer = offers_table.get_row(i)
                if offer.instrument == instrument:
                    return offer
            return None
        except Exception as e:
            logger.error(f"Error getting offer for {instrument}: {e}")
            return None
    
    def get_historical_data(self, instrument, timeframe, days=30):
        """Get historical OHLCV data"""
        try:
            date_to = datetime.now()
            date_from = date_to - timedelta(days=days)
            
            history = self.fx.get_history(
                instrument=instrument,
                timeframe=timeframe,
                date_from=date_from,
                date_to=date_to
            )
            
            if history is None or len(history) == 0:
                return None
            
            df = pd.DataFrame(history)
            df['datetime'] = pd.to_datetime(df['Date'])
            df.set_index('datetime', inplace=True)
            df = df.sort_index()
            
            # Use BidClose for calculations
            df = df.rename(columns={'BidClose': 'Close'})
            
            return df
        except Exception as e:
            logger.error(f"Error getting historical data for {instrument}: {e}")
            import traceback
            traceback.print_exc()
            return None
    
    def calculate_rsi(self, df, period=14):
        """Calculate RSI"""
        delta = df['Close'].diff()
        gain = delta.where(delta > 0, 0).rolling(window=period).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
        df['RSI'] = 100 - (100 / (1 + gain/loss))
        return df
    
    def calculate_sma(self, df, period=20):
        """Calculate SMA"""
        df['SMA'] = df['Close'].rolling(window=period).mean()
        return df
    
    def get_d1_trend(self, instrument):
        """Get D1 trend"""
        df = self.get_historical_data(instrument, 'D1', days=60)
        if df is None or len(df) < 30:
            return None
        
        df = self.calculate_sma(df, SMA_PERIOD)
        
        # Check last 3 D1 bars for trend
        recent = df.tail(3)
        if all(recent['Close'] > recent['SMA']):
            return 'UP'
        elif all(recent['Close'] < recent['SMA']):
            return 'DOWN'
        else:
            return 'NEUTRAL'
    
    def get_h4_signal(self, instrument):
        """Get H4 signal"""
        df = self.get_historical_data(instrument, 'H4', days=5)
        if df is None or len(df) < 20:
            return None, None, None
        
        df = self.calculate_rsi(df, RSI_PERIOD)
        
        # Get latest bar (current) and previous (completed)
        latest = df.iloc[-1]
        previous = df.iloc[-2]
        
        # Use previous bar's RSI (completed bar)
        rsi_value = previous['RSI']
        current_rsi = latest['RSI']
        
        # Long signal: RSI < 30 on completed bar
        if rsi_value < RSI_OVERSOLD:
            return 'LONG', rsi_value, latest
        
        # Short signal: RSI > 70 on completed bar
        if rsi_value > RSI_OVERBOUGHT:
            return 'SHORT', rsi_value, latest
        
        return None, rsi_value, latest
    
    def get_open_positions(self, instrument=None):
        """Get open positions"""
        try:
            trades_table = self.fx.get_table(ForexConnect.TRADES)
            positions = []
            for i in range(trades_table.size):
                trade = trades_table.get_row(i)
                if instrument is None or trade.instrument == instrument:
                    positions.append({
                        'trade_id': trade.trade_id,
                        'instrument': trade.instrument,
                        'amount': trade.amount,
                        'open_rate': trade.open_rate,
                        'direction': 'LONG' if trade.amount > 0 else 'SHORT'
                    })
            return positions
        except Exception as e:
            logger.error(f"Error getting positions: {e}")
            return []
    
    def place_order(self, instrument, direction):
        """Place market order with TP/SL"""
        try:
            # Get offer
            offer = self.get_offer(instrument)
            if offer is None:
                logger.error(f"Cannot get offer for {instrument}")
                return False
            
            # Get account
            accounts_table = self.fx.get_table(ForexConnect.ACCOUNTS)
            if accounts_table.size == 0:
                logger.error("No account found")
                return False
            
            account = accounts_table.get_row(0)
            
            # Get trading settings
            login_rules = self.fx.login_rules
            trading_settings = login_rules.trading_settings_provider
            base_unit_size = trading_settings.get_base_unit_size(instrument, account)
            
            # Position size: 1 mini lot (10,000 units for most pairs)
            amount = base_unit_size  # minimum size
            
            # Determine pip multiplier
            pip_mult = 0.01 if 'JPY' in instrument else 0.0001
            
            # Get current price
            if direction == 'LONG':
                bid = float(offer.bid)
                ask = float(offer.ask)
                entry_price = ask
                sl_price = entry_price - (SL_PIPS * pip_mult)
                tp_price = entry_price + (TP_PIPS * pip_mult)
                buy_sell = fxcorepy.Constants.BUY
            else:
                bid = float(offer.bid)
                ask = float(offer.ask)
                entry_price = bid
                sl_price = entry_price + (SL_PIPS * pip_mult)
                tp_price = entry_price - (TP_PIPS * pip_mult)
                buy_sell = fxcorepy.Constants.SELL
            
            logger.info(f"\n{'='*60}")
            logger.info(f"PLACING ORDER: {instrument} {direction}")
            logger.info(f"{'='*60}")
            logger.info(f"  Entry: {entry_price:.5f}")
            logger.info(f"  TP: {tp_price:.5f} ({TP_PIPS} pips)")
            logger.info(f"  SL: {sl_price:.5f} ({SL_PIPS} pips)")
            logger.info(f"  Amount: {amount} units")
            logger.info(f"  Account: {account.account_id}")
            
            # Create order request
            request = self.fx.create_order_request(
                command=fxcorepy.Constants.Commands.CREATE_ORDER,
                order_type=fxcorepy.Constants.Order.TRUE_MARKET_OPEN,
                OFFER_ID=offer.offer_id,
                ACCOUNT_ID=account.account_id,
                BUY_SELL=buy_sell,
                AMOUNT=amount,
                RATE_STOP=sl_price,
                RATE_LIMIT=tp_price,
                TIME_IN_FORCE=fxcorepy.Constants.TimeInForce.GTC,
            )
            
            # Send order
            response = self.fx.send_request(request)
            
            if response:
                logger.info(f"Order placed successfully!")
                logger.info(f"Order ID: {response.order_id}")
                return True
            else:
                logger.error("Failed to place order")
                return False
                
        except Exception as e:
            logger.error(f"Error placing order: {e}")
            import traceback
            traceback.print_exc()
            return False
    
    def check_signals(self):
        """Check for signals on all pairs"""
        for instrument in PAIRS:
            logger.info(f"\n--- Checking {instrument} ---")
            
            # Check if already have position
            positions = self.get_open_positions(instrument)
            if len(positions) > 0:
                logger.info(f"{instrument}: Already have position ({positions[0]['direction']})")
                continue
            
            # Get current price
            offer = self.get_offer(instrument)
            if offer:
                logger.info(f"{instrument}: Bid={offer.bid:.5f} Ask={offer.ask:.5f}")
            
            # Get D1 trend
            d1_trend = self.get_d1_trend(instrument)
            if d1_trend is None:
                logger.warning(f"{instrument}: Cannot determine D1 trend")
                continue
            
            logger.info(f"{instrument}: D1 trend = {d1_trend}")
            
            # Get H4 signal
            signal, rsi, bar = self.get_h4_signal(instrument)
            if signal is None:
                logger.info(f"{instrument}: RSI(14) = {rsi:.2f}, no signal")
                continue
            
            logger.info(f"{instrument}: RSI(14) = {rsi:.2f}")
            logger.info(f"{instrument}: SIGNAL = {signal}")
            
            # Check trend alignment
            if signal == 'LONG' and d1_trend != 'UP':
                logger.info(f"{instrument}: LONG signal but D1 trend is {d1_trend}, skipping")
                continue
            
            if signal == 'SHORT' and d1_trend != 'DOWN':
                logger.info(f"{instrument}: SHORT signal but D1 trend is {d1_trend}, skipping")
                continue
            
            # Check cooldown (don't trade same pair within 4 hours)
            last_time = self.last_signal_time.get(instrument)
            if last_time and (datetime.now() - last_time).total_seconds() < 4 * 3600:
                logger.info(f"{instrument}: Cooldown active, skipping")
                continue
            
            # Execute trade
            logger.info(f"\n{'='*60}")
            logger.info(f"EXECUTING TRADE: {instrument} {signal}")
            logger.info(f"RSI: {rsi:.2f}")
            logger.info(f"D1 Trend: {d1_trend}")
            logger.info(f"{'='*60}")
            
            success = self.place_order(instrument, signal)
            
            if success:
                self.last_signal_time[instrument] = datetime.now()
            
            # Alert
            self.send_alert(instrument, signal, rsi, d1_trend)
    
    def send_alert(self, instrument, signal, rsi, trend):
        """Send alert (extend with email/SMS/Telegram)"""
        alert_msg = f"""
TRADING SIGNAL
Instrument: {instrument}
Signal: {signal}
RSI: {rsi:.2f}
D1 Trend: {trend}
Time: {datetime.now()}
TP: {TP_PIPS} pips
SL: {SL_PIPS} pips
"""
        logger.info(alert_msg)
    
    def run(self):
        """Main trading loop"""
        logger.info("="*60)
        logger.info("RSI Multi-Timeframe Strategy - LIVE TRADING")
        logger.info("="*60)
        logger.info(f"Pairs: {PAIRS}")
        logger.info(f"RSI Period: {RSI_PERIOD}")
        logger.info(f"RSI Oversold: {RSI_OVERSOLD}")
        logger.info(f"RSI Overbought: {RSI_OVERBOUGHT}")
        logger.info(f"TP: {TP_PIPS} pips")
        logger.info(f"SL: {SL_PIPS} pips")
        logger.info(f"Check Interval: {CHECK_INTERVAL} seconds")
        
        # Connect to FXCM
        if not self.connect():
            logger.error("Failed to connect, exiting")
            return
        
        try:
            while True:
                try:
                    now = datetime.now()
                    logger.info(f"\n{'='*60}")
                    logger.info(f"CHECKING SIGNALS: {now}")
                    logger.info(f"{'='*60}")
                    
                    self.check_signals()
                    
                    # Wait for next check
                    logger.info(f"\nSleeping for {CHECK_INTERVAL} seconds...")
                    time.sleep(CHECK_INTERVAL)
                    
                except KeyboardInterrupt:
                    logger.info("Keyboard interrupt, shutting down")
                    break
                except Exception as e:
                    logger.error(f"Error in main loop: {e}")
                    import traceback
                    traceback.print_exc()
                    time.sleep(60)
        
        finally:
            self.disconnect()


def main():
    logger.info("="*60)
    logger.info("RSI Multi-Timeframe Strategy - LIVE TRADING")
    logger.info("="*60)
    logger.info("\nVALIDATED STRATEGY:")
    logger.info("  GBP/USD H4: 77% win rate")
    logger.info("  USD/JPY H4: 77% win rate")
    logger.info("  D1 trend + H4 RSI extremes")
    logger.info("  Fixed 10 pip TP/SL")
    logger.info("\nWARNING: This is LIVE TRADING on DEMO account!")
    logger.info("Press Ctrl+C to stop")
    logger.info("\nRisk Parameters:")
    logger.info(f"  Stop Loss: {SL_PIPS} pips")
    logger.info(f"  Take Profit: {TP_PIPS} pips")
    logger.info(f"  Expected win rate: ~77%")
    logger.info(f"  Expected expectancy: ~4 pips per trade")
    
    strategy = RSIStrategy()
    strategy.run()


if __name__ == '__main__':
    main()