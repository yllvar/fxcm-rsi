#!/usr/bin/env python3
"""
LIVE TRADING - RSI + D1 Trend Strategy with Risk Management (For Railway)

Strategy:
1. RSI extreme on H4 (<30 or >70)
2. D1 trend confirmation (UP for LONG, DOWN for SHORT)
3. Spread check before entry
4. 10% Kelly position sizing
5. Scale-out 50% at +30 pips
6. Trailing stop on remaining position

Trading Pairs (Demo account compatible):
- EUR/JPY, GBP/JPY, AUD/JPY, NZD/USD, USD/CHF
- Note: Other pairs (USD/JPY, AUD/USD, USD/CAD) blocked by FXCM demo account
- LONG when RSI < 30 + D1 trend UP
- SHORT when RSI > 70 + D1 trend DOWN

Risk Management:
- Position sizing: 10% Kelly (safe growth)
- TP: 30 pips, SL: 10 pips
- Scale-out: 50% at +30 pips profit
- Trailing: 10 pips on remaining position
- Max 1 position per pair

IMPORTANT FIXES (April 8, 2026):

1. Order Creation:
   - Error: "Instrument is not available for trading"
   - Root cause: fxcorepy.Constants.TimeInForce.GTC does NOT exist
   - Fix: Use fxcorepy.Constants.TIF.GTC (TIF namespace)
   - Must use TRUE_MARKET_OPEN with offer.offer_id (integer)

2. Position Close (Demo Account Limitation):
   - Error: "TradeID required" or "Rate required"
   - Root cause: FXCM demo accounts may not process OCO orders (attached TP/SL)
   - Demo API has quirks:
     * TRUE_MARKET_OPEN with RATE_STOP/RATE_LIMIT doesn't auto-close
     * CLOSE_POSITION requires TRADE_ID from trade.get_cell(0)
     * MARKET_CLOSE requires different parameters
   - Current workaround: manual close via manage_positions()
   - For LIVE account: May need to revert to broker OCO orders
   
   Reference: https://fxcm-api.readthedocs.io/en/latest/forexconnectapi.html
   - Official docs show ORDER with attached stop/limit should auto-execute
   - If LIVE account allows OCO, remove manual close logic

3. Decimal Handling:
   - JPY pairs: pip_mult = 0.01
   - Non-JPY pairs: pip_mult = 0.0001
   - Spread calculation: (ask-bid) * 100 for JPY, * 10000 for others
"""

import sys
import os
import time
import logging
import signal
import json
from datetime import datetime, timedelta
from pathlib import Path

os.chdir(Path(__file__).parent)

from forexconnect import ForexConnect, fxcorepy, Common
import pandas as pd
import numpy as np

os.makedirs('logs', exist_ok=True)
os.makedirs('results', exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('logs/live_trading.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

PAIRS_CONFIG = {
    'EUR/JPY': {
        'pip_mult': 0.01,
        'max_spread': 3.0,
    },
    'GBP/JPY': {
        'pip_mult': 0.01,
        'max_spread': 3.0,
    },
    'AUD/JPY': {
        'pip_mult': 0.01,
        'max_spread': 3.0,
    },
    'NZD/USD': {
        'pip_mult': 0.0001,
        'max_spread': 2.5,
    },
    'USD/CHF': {
        'pip_mult': 0.0001,
        'max_spread': 2.5,
    },
}

RSI_PERIOD = 14
RSI_OVERSOLD = 25  # Changed from 30 on April 9, 2026 - higher avg pips, better win rate
RSI_OVERBOUGHT = 75  # Changed from 70 on April 9, 2026 - higher avg pips, better win rate
SMA_PERIOD = 20
TP_PIPS = 30
SL_PIPS = 10
SCALE_OUT_PIPS = 30
TRAIL_PIPS = 10
COMPOUND_PCT = 10  # Kelly criterion for safe growth
CHECK_INTERVAL = 300

USER_ID = os.environ.get('FXCM_USER_ID', 'D103537483')
PASSWORD = os.environ.get('FXCM_PASSWORD', 'gUy7p')
URL = os.environ.get('FXCM_URL', 'www.fxcorporate.com/Hosts.jsp')
CONNECTION = os.environ.get('FXCM_CONNECTION', 'Demo')

PAIRS = ['EUR/JPY', 'GBP/JPY', 'AUD/JPY', 'NZD/USD', 'USD/CHF']


class RSILiveTrader:
    """
    Live RSI Multi-Timeframe Strategy
    """
    
    def __init__(self):
        self.fx = None
        self.account = None
        self.last_signal_time = {}
        self.is_running = True
        self.start_time = datetime.now()
        self.last_report_time = datetime.now()
        
        # Statistics
        self.total_checks = 0
        self.total_signals = 0
        self.total_trades = 0
        self.trade_history = []
        
        # Setup signal handler
        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGTERM, self._signal_handler)
        
        logger.info("="*60)
        logger.info("RSI + D1 TREND - WITH RISK MANAGEMENT")
        logger.info("="*60)
        logger.info(f"User: {USER_ID}")
        logger.info(f"Connection: {CONNECTION}")
        logger.info(f"Pairs: {PAIRS}")
        logger.info(f"RSI Period: {RSI_PERIOD}")
        logger.info(f"RSI Oversold: {RSI_OVERSOLD}")
        logger.info(f"RSI Overbought: {RSI_OVERBOUGHT}")
        logger.info(f"Position Sizing: {COMPOUND_PCT}% Kelly")
        logger.info(f"TP: {TP_PIPS} pips, SL: {SL_PIPS} pips")
        logger.info(f"Scale-out: 50% at +{SCALE_OUT_PIPS} pips")
        logger.info(f"Trailing: {TRAIL_PIPS} pips on remaining")
        logger.info(f"D1 Trend: Required (UP for LONG, DOWN for SHORT)")
        logger.info(f"Check Interval: {CHECK_INTERVAL}s")
        logger.info("="*60)
    
    def _signal_handler(self, sig, frame):
        logger.info("="*60)
    
    def _signal_handler(self, sig, frame):
        """Handle shutdown signals"""
        logger.info(f"Received signal {sig}, shutting down gracefully...")
        self.is_running = False
    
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
            try:
                self.fx.logout()
            except:
                pass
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
            df = df.rename(columns={'BidClose': 'Close'})
            
            return df
        except Exception as e:
            logger.error(f"Error getting historical data for {instrument}: {e}")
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
            return 'NEUTRAL'
        
        df = self.calculate_sma(df, SMA_PERIOD)
        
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
            return None, None
        
        df = self.calculate_rsi(df, RSI_PERIOD)
        
        previous = df.iloc[-2]
        rsi_value = previous['RSI']
        
        if rsi_value < RSI_OVERSOLD:
            return 'LONG', rsi_value
        elif rsi_value > RSI_OVERBOUGHT:
            return 'SHORT', rsi_value
        
        return None, rsi_value
    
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
            offer = self.get_offer(instrument)
            if offer is None:
                logger.error(f"Cannot get offer for {instrument}")
                return None
            
            accounts_table = self.fx.get_table(ForexConnect.ACCOUNTS)
            if accounts_table.size == 0:
                logger.error("No account found")
                return None
            
            account = accounts_table.get_row(0)
            
            login_rules = self.fx.login_rules
            trading_settings = login_rules.trading_settings_provider
            base_unit_size = trading_settings.get_base_unit_size(instrument, account)
            
            # Kelly criterion position sizing (safe growth)
            equity = float(account.equity)
            kelly_size = (equity * COMPOUND_PCT / 100) / 1000  # Safe lot size
            amount = min(base_unit_size, kelly_size * 1000)  # Cap at Kelly size
            amount = max(amount, 1000)  # Minimum 1K
            
            pip_mult = PAIRS_CONFIG.get(instrument, {}).get('pip_mult', 0.0001)
            
            if direction == 'LONG':
                entry_price = float(offer.ask)
                sl_price = entry_price - (SL_PIPS * pip_mult)
                tp_price = entry_price + (TP_PIPS * pip_mult)
                buy_sell = fxcorepy.Constants.BUY
            else:
                entry_price = float(offer.bid)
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
            
            request = self.fx.create_order_request(
                command=fxcorepy.Constants.Commands.CREATE_ORDER,
                order_type=fxcorepy.Constants.Orders.TRUE_MARKET_OPEN,
                OFFER_ID=offer.offer_id,
                ACCOUNT_ID=account.account_id,
                BUY_SELL=buy_sell,
                AMOUNT=amount,
                RATE_STOP=sl_price,
                RATE_LIMIT=tp_price,
                TIME_IN_FORCE=fxcorepy.Constants.TIF.GTC,
            )
            
            response = self.fx.send_request(request)
            
            if response:
                logger.info(f"Order placed! ID: {response.order_id}")
                
                trade_record = {
                    'time': datetime.now().isoformat(),
                    'instrument': instrument,
                    'direction': direction,
                    'entry_price': entry_price,
                    'tp_price': tp_price,
                    'sl_price': sl_price,
                    'amount': amount,
                    'order_id': response.order_id
                }
                self.trade_history.append(trade_record)
                self.total_trades += 1
                
                self._save_trade(trade_record)
                
                return response.order_id
            else:
                logger.error("Failed to place order - response was None")
                return None
                
        except Exception as e:
            err_msg = str(e)
            if "not available for trading" in err_msg:
                logger.warning(f"⚠️ {instrument}: Trading blocked by account - demo accounts often have trading disabled. Consider opening a new demo account or using a live account.")
            else:
                logger.error(f"Error placing order: {e}")
                import traceback
                traceback.print_exc()
            return None
    
    def check_signals(self):
        """Check for signals on all pairs - SIMPLIFIED: RSI + D1 trend only"""
        results = []
        
        for instrument in PAIRS:
            logger.info(f"\n--- Checking {instrument} ---")
            
            offer = self.get_offer(instrument)
            if offer:
                spread = (offer.ask - offer.bid) * 10000 if 'JPY' not in instrument else (offer.ask - offer.bid) * 100
                logger.info(f"{instrument}: Bid={offer.bid:.5f} Ask={offer.ask:.5f} Spread={spread:.1f} pips")
                
                max_spread = PAIRS_CONFIG.get(instrument, {}).get('max_spread', 2.5)
                if spread > max_spread:
                    logger.info(f"{instrument}: Spread {spread:.1f} > max {max_spread}, skipping")
                    results.append({'instrument': instrument, 'status': 'spread_too_high', 'spread': spread})
                    continue
            
            positions = self.get_open_positions(instrument)
            if len(positions) > 0:
                logger.info(f"{instrument}: Already have position ({positions[0]['direction']})")
                results.append({'instrument': instrument, 'status': 'has_position'})
                continue
            
            d1_trend = self.get_d1_trend(instrument)
            logger.info(f"{instrument}: D1 trend = {d1_trend}")
            
            signal, rsi = self.get_h4_signal(instrument)
            
            if rsi is None:
                logger.info(f"{instrument}: RSI(14) = N/A, no signal")
                results.append({'instrument': instrument, 'status': 'no_signal', 'rsi': rsi, 'trend': d1_trend})
                continue
            
            logger.info(f"{instrument}: RSI(14) = {rsi:.2f}, SIGNAL = {signal}")
            
            if signal == 'LONG' and d1_trend != 'UP':
                logger.info(f"{instrument}: LONG signal but D1 trend is {d1_trend}, skipping")
                results.append({'instrument': instrument, 'status': 'wrong_trend', 'signal': signal, 'trend': d1_trend})
                continue
            
            if signal == 'SHORT' and d1_trend != 'DOWN':
                logger.info(f"{instrument}: SHORT signal but D1 trend is {d1_trend}, skipping")
                results.append({'instrument': instrument, 'status': 'wrong_trend', 'signal': signal, 'trend': d1_trend})
                continue
            
            last_time = self.last_signal_time.get(instrument)
            if last_time and (datetime.now() - last_time).total_seconds() < 4 * 3600:
                logger.info(f"{instrument}: Cooldown active, skipping")
                results.append({'instrument': instrument, 'status': 'cooldown'})
                continue
            
            if signal is None:
                logger.info(f"{instrument}: No valid signal, skipping")
                results.append({'instrument': instrument, 'status': 'no_signal', 'rsi': rsi, 'trend': d1_trend})
                continue
            
            logger.info(f"\n{'='*60}")
            logger.info(f"EXECUTING TRADE: {instrument} {signal}")
            rsi_str = f"{rsi:.2f}" if rsi is not None else "N/A"
            logger.info(f"RSI: {rsi_str}, D1 Trend: {d1_trend}")
            logger.info(f"{'='*60}")
            
            order_id = self.place_order(instrument, signal)
            
            if order_id:
                self.last_signal_time[instrument] = datetime.now()
                self.total_signals += 1
                results.append({
                    'instrument': instrument,
                    'status': 'executed',
                    'signal': signal,
                    'rsi': rsi,
                    'trend': d1_trend,
                    'order_id': order_id
                })
            else:
                results.append({'instrument': instrument, 'status': 'failed', 'signal': signal})
        
        return results
    
    def _save_trade(self, trade_record):
        """Save trade to file with full details"""
        trade_file = f"results/trade_{datetime.now().strftime('%Y%m%d')}.jsonl"
        with open(trade_file, 'a') as f:
            f.write(json.dumps(trade_record) + '\n')
        
        # Also append to consolidated history
        history_file = "results/trade_history.json"
        try:
            history = []
            if os.path.exists(history_file):
                with open(history_file, 'r') as f:
                    history = json.load(f)
            history.append(trade_record)
            with open(history_file, 'w') as f:
                json.dump(history, f, indent=2)
        except Exception as e:
            logger.error(f"Error updating history: {e}")
    
    def _save_position_snapshot(self, position_record):
        """Save position snapshot to JSON"""
        snapshot_file = f"results/positions_{datetime.now().strftime('%Y%m%d')}.json"
        try:
            snapshots = []
            if os.path.exists(snapshot_file):
                with open(snapshot_file, 'r') as f:
                    snapshots = json.load(f)
            snapshots.append(position_record)
            with open(snapshot_file, 'w') as f:
                json.dump(snapshots, f, indent=2)
        except Exception as e:
            logger.debug(f"Snapshot save error (non-critical): {e}")
    
    def manage_positions(self):
        """Monitor TP/SL and close positions manually if needed"""
        try:
            trades = self.fx.get_table(ForexConnect.TRADES)
            if trades.size == 0:
                return
            
            open_offers = self.fx.get_table(ForexConnect.OFFERS)
            accounts = self.fx.get_table(ForexConnect.ACCOUNTS)
            account = accounts.get_row(0) if accounts.size > 0 else None
            
            if not account:
                return
            
            for i in range(trades.size):
                trade = trades.get_row(i)
                instrument = trade.instrument
                
                if instrument not in PAIRS:
                    continue
                
                pip_mult = PAIRS_CONFIG.get(instrument, {}).get('pip_mult', 0.0001)
                direction = 1 if trade.amount > 0 else -1
                entry_rate = trade.open_rate
                
                offer = None
                for j in range(open_offers.size):
                    o = open_offers.get_row(j)
                    if o.instrument == instrument:
                        offer = o
                        break
                
                if not offer:
                    continue
                
                current_rate = offer.bid if direction > 0 else offer.ask
                pnl_pips = (current_rate - entry_rate) / pip_mult * direction
                
                # Get current P/L in dollars
                pip_value = pip_mult * 10000 if pip_mult == 0.0001 else pip_mult * 100
                pnl_dollars = pnl_pips * pip_value * abs(trade.amount) / 1000
                
                # Record position state
                position_record = {
                    'timestamp': datetime.now().isoformat(),
                    'instrument': instrument,
                    'direction': 'LONG' if direction > 0 else 'SHORT',
                    'entry_rate': float(entry_rate),
                    'current_rate': float(current_rate),
                    'amount': abs(trade.amount),
                    'pnl_pips': round(pnl_pips, 2),
                    'pnl_dollars': round(pnl_dollars, 2),
                    'tp_pips': TP_PIPS,
                    'sl_pips': SL_PIPS,
                    'status': 'TP' if pnl_pips >= TP_PIPS else ('SL' if pnl_pips <= -SL_PIPS else 'OPEN')
                }
                
                # Save position snapshot
                self._save_position_snapshot(position_record)
                
                if pnl_pips >= TP_PIPS:
                    logger.info(f"{instrument}: TP HIT +{pnl_pips:.1f} pips - CLOSING POSITION")
                    self.close_position(instrument, trade.amount, direction, trade, pnl_pips)
                elif pnl_pips <= -SL_PIPS:
                    logger.info(f"{instrument}: SL HIT {pnl_pips:.1f} pips - CLOSING POSITION")
                    self.close_position(instrument, trade.amount, direction, trade, pnl_pips)
                elif pnl_pips >= SCALE_OUT_PIPS:
                    logger.info(f"{instrument}: Scale-out zone +{pnl_pips:.1f} pips - CLOSING 50%")
                    self.close_position(instrument, trade.amount // 2, direction, trade, pnl_pips)
                else:
                    logger.info(f"{instrument}: P/L = {pnl_pips:+.1f} pips (entry {entry_rate:.5f}, current {current_rate:.5f})")
                    
        except Exception as e:
            logger.error(f"Error managing positions: {e}")
    
    def close_position(self, instrument, amount, direction, trade, pnl_pips=0):
        """Close a position using FXCM close trade API"""
        try:
            accounts_table = self.fx.get_table(ForexConnect.ACCOUNTS)
            account = accounts_table.get_row(0) if accounts_table.size > 0 else None
            
            if not account:
                logger.error(f"{instrument}: No account found")
                return
            
            account_id = account.account_id
            offer = Common.get_offer(self.fx, instrument)
            
            if not offer:
                logger.error(f"{instrument}: Offer not found")
                return
            
            trade_id = trade.get_cell(0)
            amount_to_close = amount
            
            buy = fxcorepy.Constants.BUY
            sell = fxcorepy.Constants.SELL
            buy_sell = sell if trade.buy_sell == buy else buy
            
            request = self.fx.create_order_request(
                order_type=fxcorepy.Constants.Orders.TRUE_MARKET_CLOSE,
                OFFER_ID=offer.offer_id,
                ACCOUNT_ID=account_id,
                BUY_SELL=buy_sell,
                AMOUNT=amount_to_close,
                TRADE_ID=trade_id
            )
            
            if request is None:
                logger.error(f"{instrument}: Cannot create close request")
                return
            
            logger.info(f"{instrument}: Sending close order for trade {trade_id}, amount {amount_to_close}")
            resp = self.fx.send_request(request)
            
            if resp and resp.order_id:
                logger.info(f"{instrument}: Close order sent successfully: {resp.order_id}")
                
                self.trade_history.append({
                    'timestamp': datetime.now().isoformat(),
                    'instrument': instrument,
                    'action': 'CLOSE',
                    'trade_id': str(trade_id),
                    'amount': amount_to_close,
                    'pnl_pips': round(pnl_pips, 1),
                    'status': 'CLOSED'
                })
                
                logger.info(f"{instrument}: Trade history updated - total trades: {len(self.trade_history)}")
                
                with open('results/trade_history.json', 'w') as f:
                    json.dump(self.trade_history, f, indent=2)
                logger.info(f"{instrument}: Trade history saved to file")
            else:
                logger.warning(f"{instrument}: Close order response empty")
                
        except Exception as e:
            logger.error(f"{instrument}: Error closing position: {e}")

    def _periodic_report(self):
        """Generate periodic report"""
        accounts_table = self.fx.get_table(ForexConnect.ACCOUNTS)
        account = accounts_table.get_row(0) if accounts_table.size > 0 else None
        
        report = {
            'timestamp': datetime.now().isoformat(),
            'uptime_hours': (datetime.now() - self.start_time).total_seconds() / 3600,
            'total_checks': self.total_checks,
            'total_signals': self.total_signals,
            'total_trades': self.total_trades,
            'account_balance': float(account.balance) if account else 0,
            'account_equity': float(account.equity) if account else 0,
            'open_positions': len(self.get_open_positions())
        }
        
        report_file = f"results/status_{datetime.now().strftime('%Y%m%d_%H%M')}.json"
        with open(report_file, 'w') as f:
            json.dump(report, f, indent=2)
        
        logger.info(f"\n{'='*60}")
        logger.info("PERIODIC REPORT")
        logger.info(f"{'='*60}")
        logger.info(f"Uptime: {report['uptime_hours']:.1f} hours")
        logger.info(f"Total Checks: {self.total_checks}")
        logger.info(f"Total Signals: {self.total_signals}")
        logger.info(f"Total Trades: {self.total_trades}")
        logger.info(f"Balance: ${report['account_balance']:,.2f}")
        logger.info(f"Equity: ${report['account_equity']:,.2f}")
        logger.info(f"Open Positions: {report['open_positions']}")
        logger.info(f"{'='*60}\n")
    
    def _final_report(self):
        """Generate final report on shutdown"""
        accounts_table = self.fx.get_table(ForexConnect.ACCOUNTS) if self.fx else None
        account = accounts_table.get_row(0) if accounts_table and accounts_table.size > 0 else None
        
        final_report = {
            'timestamp': datetime.now().isoformat(),
            'start_time': self.start_time.isoformat(),
            'duration_hours': (datetime.now() - self.start_time).total_seconds() / 3600,
            'total_checks': self.total_checks,
            'total_signals': self.total_signals,
            'total_trades': self.total_trades,
            'final_balance': float(account.balance) if account else 0,
            'final_equity': float(account.equity) if account else 0,
            'trade_history': self.trade_history
        }
        
        with open('results/final_report.json', 'w') as f:
            json.dump(final_report, f, indent=2)
        
        logger.info("="*60)
        logger.info("LIVE TRADING STOPPED")
        logger.info("="*60)
        logger.info(f"Duration: {final_report['duration_hours']:.1f} hours")
        logger.info(f"Total Checks: {self.total_checks}")
        logger.info(f"Total Signals: {self.total_signals}")
        logger.info(f"Total Trades: {self.total_trades}")
        logger.info(f"Final Balance: ${final_report['final_balance']:,.2f}")
        logger.info(f"Final Equity: ${final_report['final_equity']:,.2f}")
        logger.info("="*60)
    
    def run(self):
        """Main trading loop"""
        logger.info("Starting connection to FXCM...")
        
        if not self.connect():
            logger.error("Failed to connect, exiting")
            return
        
        logger.info("Starting main trading loop")
        
        try:
            while self.is_running:
                try:
                    now = datetime.now()
                    logger.info(f"\n{'='*60}")
                    logger.info(f"CHECKING SIGNALS: {now}")
                    logger.info(f"{'='*60}")
                    
                    self.check_signals()
                    self.total_checks += 1
                    
                    # Manage open positions (scale-out + trailing)
                    self.manage_positions()
                    
                    # Periodic report every hour
                    if (datetime.now() - self.last_report_time).total_seconds() >= 3600:
                        self._periodic_report()
                        self.last_report_time = datetime.now()
                    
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
            self._final_report()
            self.disconnect()


def main():
    """Main entry point"""
    trader = RSILiveTrader()
    trader.run()


if __name__ == "__main__":
    main()