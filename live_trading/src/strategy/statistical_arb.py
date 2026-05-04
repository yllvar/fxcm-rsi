"""
Statistical Arbitrage Strategy Module

Implements the optimized pairs trading strategy for EUR/USD vs GBP/USD
"""

import pandas as pd
import numpy as np
from typing import Dict, Optional, Tuple
import logging

logger = logging.getLogger(__name__)


class StatisticalArbitrageStrategy:
    """
    Statistical Arbitrage Strategy for EUR/USD vs GBP/USD
    
    This strategy exploits temporary price deviations between highly correlated pairs.
    When the spread between EUR/USD and GBP/USD deviates significantly from its mean,
    we go long one pair and short the other, expecting mean reversion.
    """
    
    def __init__(self,
                 lookback_period: int = 15,
                 entry_threshold: float = 2.2,
                 exit_threshold: float = 0.4,
                 stop_loss_threshold: float = 3.0,
                 min_correlation: float = 0.65):
        """
        Initialize strategy parameters
        
        Args:
            lookback_period: Period for calculating spread statistics
            entry_threshold: Z-score threshold to enter trade
            exit_threshold: Z-score threshold to exit trade
            stop_loss_threshold: Z-score threshold to stop out
            min_correlation: Minimum correlation to trade
        """
        self.lookback_period = lookback_period
        self.entry_threshold = entry_threshold
        self.exit_threshold = exit_threshold
        self.stop_loss_threshold = stop_loss_threshold
        self.min_correlation = min_correlation
        
        # Current state
        self.position = 0  # 0 = no position, 1 = long spread, -1 = short spread
        self.entry_zscore = 0.0
        
        logger.info(f"Strategy initialized with params: lookback={lookback_period}, "
                   f"entry={entry_threshold}, exit={exit_threshold}, "
                   f"stop_loss={stop_loss_threshold}, min_corr={min_correlation}")
    
    def calculate_signals(self, market_data: Dict) -> Dict:
        """
        Calculate trading signals from market data
        
        Args:
            market_data: Dictionary with pair data
            
        Returns:
            Dictionary with signal information
        """
        
        # Get data for both pairs
        if 'EUR/USD' not in market_data or 'GBP/USD' not in market_data:
            logger.warning("Missing required pairs in market data")
            return {'action': 'HOLD', 'reason': 'Missing data'}
        
        eurusd_data = market_data['EUR/USD']
        gbpusd_data = market_data['GBP/USD']
        
        # Calculate returns
        eurusd_returns = eurusd_data['close'].pct_change()
        gbpusd_returns = gbpusd_data['close'].pct_change()
        
        # Align data
        aligned_data = pd.DataFrame({
            'eurusd_return': eurusd_returns,
            'gbpusd_return': gbpusd_returns
        }).dropna()
        
        if len(aligned_data) < self.lookback_period:
            return {'action': 'HOLD', 'reason': 'Insufficient data'}
        
        # Calculate spread
        spread = aligned_data['eurusd_return'] - aligned_data['gbpusd_return']
        
        # Calculate rolling correlation
        correlation = aligned_data['eurusd_return'].rolling(
            self.lookback_period
        ).corr(aligned_data['gbpusd_return']).iloc[-1]
        
        # Calculate z-score of spread
        spread_mean = spread.rolling(self.lookback_period).mean().iloc[-1]
        spread_std = spread.rolling(self.lookback_period).std().iloc[-1]
        
        if spread_std == 0 or np.isnan(spread_std):
            return {'action': 'HOLD', 'reason': 'Zero spread volatility'}
        
        current_spread = spread.iloc[-1]
        zscore = (current_spread - spread_mean) / spread_std
        
        # Check correlation threshold
        if np.isnan(correlation) or correlation < self.min_correlation:
            logger.info(f"Correlation {correlation:.4f} below threshold {self.min_correlation}")
            return {'action': 'HOLD', 'reason': 'Low correlation'}
        
        # Generate signal based on current position
        signal = self._generate_signal(zscore, correlation)
        
        return signal
    
    def _generate_signal(self, zscore: float, correlation: float) -> Dict:
        """
        Generate trading signal based on z-score
        
        Args:
            zscore: Current z-score of spread
            correlation: Current correlation between pairs
            
        Returns:
            Signal dictionary
        """
        
        if self.position == 0:
            # No current position - check for entry
            if zscore < -self.entry_threshold:
                # Spread is low - buy eurusd, sell gbpusd (long spread)
                self.position = 1
                self.entry_zscore = zscore
                return {
                    'action': 'BUY_SPREAD',
                    'zscore': zscore,
                    'correlation': correlation,
                    'reason': f'Z-score {zscore:.2f} below entry threshold {-self.entry_threshold}'
                }
            elif zscore > self.entry_threshold:
                # Spread is high - sell eurusd, buy gbpusd (short spread)
                self.position = -1
                self.entry_zscore = zscore
                return {
                    'action': 'SELL_SPREAD',
                    'zscore': zscore,
                    'correlation': correlation,
                    'reason': f'Z-score {zscore:.2f} above entry threshold {self.entry_threshold}'
                }
            else:
                return {
                    'action': 'HOLD',
                    'zscore': zscore,
                    'correlation': correlation,
                    'reason': f'Z-score {zscore:.2f} within thresholds'
                }
        
        elif self.position == 1:
            # Long spread - check for exit
            if zscore > -self.exit_threshold:
                # Exit long spread
                self.position = 0
                return {
                    'action': 'CLOSE_SPREAD',
                    'zscore': zscore,
                    'entry_zscore': self.entry_zscore,
                    'reason': f'Z-score {zscore:.2f} above exit threshold {-self.exit_threshold}'
                }
            elif zscore < -self.stop_loss_threshold:
                # Stop loss hit
                self.position = 0
                return {
                    'action': 'STOP_LOSS',
                    'zscore': zscore,
                    'entry_zscore': self.entry_zscore,
                    'reason': f'Stop loss: Z-score {zscore:.2f} below threshold {-self.stop_loss_threshold}'
                }
            else:
                return {
                    'action': 'HOLD',
                    'position': 'LONG_SPREAD',
                    'zscore': zscore,
                    'reason': 'Holding long spread'
                }
        
        elif self.position == -1:
            # Short spread - check for exit
            if zscore < self.exit_threshold:
                # Exit short spread
                self.position = 0
                return {
                    'action': 'CLOSE_SPREAD',
                    'zscore': zscore,
                    'entry_zscore': self.entry_zscore,
                    'reason': f'Z-score {zscore:.2f} below exit threshold {self.exit_threshold}'
                }
            elif zscore > self.stop_loss_threshold:
                # Stop loss hit
                self.position = 0
                return {
                    'action': 'STOP_LOSS',
                    'zscore': zscore,
                    'entry_zscore': self.entry_zscore,
                    'reason': f'Stop loss: Z-score {zscore:.2f} above threshold {self.stop_loss_threshold}'
                }
            else:
                return {
                    'action': 'HOLD',
                    'position': 'SHORT_SPREAD',
                    'zscore': zscore,
                    'reason': 'Holding short spread'
                }
        
        return {'action': 'HOLD', 'reason': 'Unknown state'}
    
    def get_position(self) -> int:
        """Get current position"""
        return self.position
    
    def reset_position(self):
        """Reset position (for testing)"""
        self.position = 0
        self.entry_zscore = 0.0