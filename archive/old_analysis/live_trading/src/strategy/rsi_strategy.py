"""
RSI Multi-Timeframe Strategy for Live Trading

Based on validated research:
- GBPUSD H4: 77% win rate, +4 pips expectancy
- USDJPY H4: 77% win rate, +4 pips expectancy
- D1 trend confirmation + H4 RSI extremes
- Fixed 10 pip TP/SL
"""

import logging
from typing import Dict, Optional, List
import pandas as pd
import numpy as np

logger = logging.getLogger(__name__)


class RSIStrategy:
    """
    RSI Multi-Timeframe Strategy
    
    Entry Rules:
    - Long: RSI < 30 AND D1 uptrend (price > SMA20)
    - Short: RSI > 70 AND D1 downtrend (price < SMA20)
    
    Exit Rules:
    - TP: 10 pips
    - SL: 10 pips
    
    Risk Management:
    - Maximum 1 position per pair
    - Full compounding (100% Kelly)
    """
    
    def __init__(self, 
                 rsi_period: int = 14,
                 rsi_oversold: float = 30.0,
                 rsi_overbought: float = 70.0,
                 sma_period: int = 20,
                 tp_pips: float = 10.0,
                 sl_pips: float = 10.0,
                 position_size_lots: float = 1.0):
        """
        Initialize RSI strategy
        
        Args:
            rsi_period: RSI calculation period
            rsi_oversold: RSI oversold threshold
            rsi_overbought: RSI overbought threshold
            sma_period: SMA period for trend
            tp_pips: Take profit in pips
            sl_pips: Stop loss in pips
            position_size_lots: Position size in mini lots
        """
        self.rsi_period = rsi_period
        self.rsi_oversold = rsi_oversold
        self.rsi_overbought = rsi_overbought
        self.sma_period = sma_period
        self.tp_pips = tp_pips
        self.sl_pips = sl_pips
        self.position_size_lots = position_size_lots
        
        self.last_signal = {}
        self.cooldown_minutes = 240  # 4 hours cooldown between same pair signals
        
        logger.info(f"RSI Strategy initialized:")
        logger.info(f"  RSI Period: {rsi_period}")
        logger.info(f"  RSI Oversold: {rsi_oversold}")
        logger.info(f"  RSI Overbought: {rsi_overbought}")
        logger.info(f"  SMA Period: {sma_period}")
        logger.info(f"  TP: {tp_pips} pips")
        logger.info(f"  SL: {sl_pips} pips")
        logger.info(f"  Position Size: {position_size_lots} mini lots")
    
    def calculate_rsi(self, df: pd.DataFrame) -> pd.DataFrame:
        """Calculate RSI indicator"""
        delta = df['Close'].diff()
        gain = delta.where(delta > 0, 0).rolling(window=self.rsi_period).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=self.rsi_period).mean()
        df['RSI'] = 100 - (100 / (1 + gain/loss))
        return df
    
    def calculate_sma(self, df: pd.DataFrame) -> pd.DataFrame:
        """Calculate SMA"""
        df['SMA'] = df['Close'].rolling(window=self.sma_period).mean()
        return df
    
    def get_trend(self, df_d1: pd.DataFrame) -> str:
        """
        Determine D1 trend from historical data
        
        Args:
            df_d1: Daily OHLCV data
        
        Returns:
            'UP', 'DOWN', or 'NEUTRAL'
        """
        if df_d1 is None or len(df_d1) < self.sma_period + 5:
            return 'NEUTRAL'
        
        # Calculate SMA
        df_d1 = self.calculate_sma(df_d1.copy())
        
        # Check last 3 D1 bars
        recent = df_d1.tail(3)
        
        if all(recent['Close'] > recent['SMA']):
            return 'UP'
        elif all(recent['Close'] < recent['SMA']):
            return 'DOWN'
        else:
            return 'NEUTRAL'
    
    def check_signal(self, 
                     h4_data: pd.DataFrame, 
                     d1_data: pd.DataFrame,
                     instrument: str,
                     current_positions: List[Dict]) -> Optional[Dict]:
        """
        Check for trading signal
        
        Args:
            h4_data: H4 OHLCV data
            d1_data: D1 OHLCV data
            instrument: Trading pair
            current_positions: List of current open positions
        
        Returns:
            Signal dict or None
        """
        # Check if already have position
        has_position = any(pos['instrument'] == instrument for pos in current_positions)
        if has_position:
            return None
        
        # Validate data
        if h4_data is None or len(h4_data) < self.rsi_period + 5:
            return None
        if d1_data is None or len(d1_data) < self.sma_period + 5:
            return None
        
        # Calculate indicators
        h4_data = self.calculate_rsi(h4_data.copy())
        
        # Get D1 trend
        d1_trend = self.get_trend(d1_data)
        
        # Get latest H4 values
        latest = h4_data.iloc[-1]
        previous = h4_data.iloc[-2]
        
        rsi_value = previous['RSI']
        close_price = latest['Close']
        
        # Determine pip multiplier
        pip_mult = 0.01 if 'JPY' in instrument else 0.0001
        
        signal = None
        
        # Long signal
        if rsi_value < self.rsi_oversold and d1_trend == 'UP':
            # Check cooldown
            if self._is_in_cooldown(instrument):
                logger.debug(f"{instrument}: Signal in cooldown, skipping")
                return None
            
            signal = {
                'action': 'BUY',
                'instrument': instrument,
                'direction': 'LONG',
                'entry_price': latest['Open'],  # Next bar open
                'tp_price': latest['Open'] + (self.tp_pips * pip_mult),
                'sl_price': latest['Open'] - (self.sl_pips * pip_mult),
                'position_size': self.position_size_lots,
                'rsi': rsi_value,
                'trend': d1_trend,
                'confidence': (self.rsi_oversold - rsi_value) / self.rsi_oversold,
                'reason': f"RSI {rsi_value:.2f} < {self.rsi_oversold}, D1 trend UP"
            }
            logger.info(f"{instrument}: LONG signal detected - RSI={rsi_value:.2f}, Trend={d1_trend}")
        
        # Short signal
        elif rsi_value > self.rsi_overbought and d1_trend == 'DOWN':
            # Check cooldown
            if self._is_in_cooldown(instrument):
                logger.debug(f"{instrument}: Signal in cooldown, skipping")
                return None
            
            signal = {
                'action': 'SELL',
                'instrument': instrument,
                'direction': 'SHORT',
                'entry_price': latest['Open'],  # Next bar open
                'tp_price': latest['Open'] - (self.tp_pips * pip_mult),
                'sl_price': latest['Open'] + (self.sl_pips * pip_mult),
                'position_size': self.position_size_lots,
                'rsi': rsi_value,
                'trend': d1_trend,
                'confidence': (rsi_value - self.rsi_overbought) / (100 - self.rsi_overbought),
                'reason': f"RSI {rsi_value:.2f} > {self.rsi_overbought}, D1 trend DOWN"
            }
            logger.info(f"{instrument}: SHORT signal detected - RSI={rsi_value:.2f}, Trend={d1_trend}")
        
        return signal
    
    def _is_in_cooldown(self, instrument: str) -> bool:
        """Check if instrument is in cooldown period"""
        from datetime import datetime, timedelta
        
        last_time = self.last_signal.get(instrument)
        if last_time is None:
            return False
        
        cooldown_end = last_time + timedelta(minutes=self.cooldown_minutes)
        return datetime.now() < cooldown_end
    
    def update_signal_time(self, instrument: str):
        """Update last signal time for cooldown tracking"""
        from datetime import datetime
        self.last_signal[instrument] = datetime.now()
    
    def validate_signal(self, signal: Dict, current_capital: float, risk_pct: float = 0.10) -> Dict:
        """
        Validate signal against risk parameters
        
        Args:
            signal: Trading signal
            current_capital: Current account capital
            risk_pct: Maximum risk per trade (percentage)
        
        Returns:
            Validated signal with position sizing
        """
        if signal is None:
            return None
        
        # Calculate risk
        risk_amount = current_capital * risk_pct
        
        # For 10 pip SL and 100:1 leverage:
        # Position size = risk_amount / (sl_pips * pip_value)
        # At 100:1 leverage, 1 mini lot = $10,000
        # Pip value = $1 per pip per mini lot
        # Risk = 10 pips * $1 = $10 per mini lot
        
        # Maximum position size
        max_lots = risk_amount / (self.sl_pips * 1.0)  # $1 per pip per mini lot
        
        # Adjust position size
        actual_lots = min(self.position_size_lots, max_lots)
        
        signal['position_size'] = actual_lots
        signal['risk_amount'] = risk_amount
        signal['validated'] = True
        
        return signal