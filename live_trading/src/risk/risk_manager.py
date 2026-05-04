"""
Risk Manager Module

Handles position sizing, risk limits, and drawdown management
"""

import logging
from datetime import datetime
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)


class RiskManager:
    """
    Risk Manager for trading system
    
    Monitors risk metrics and enforces risk limits
    """
    
    def __init__(self,
                 max_daily_loss_pct: float = 0.03,
                 max_weekly_loss_pct: float = 0.05,
                 max_drawdown_pct: float = 0.10,
                 max_position_size_pct: float = 0.10,
                 initial_capital: float = 10000):
        """
        Initialize risk manager
        
        Args:
            max_daily_loss_pct: Maximum daily loss as percentage of capital
            max_weekly_loss_pct: Maximum weekly loss as percentage of capital
            max_drawdown_pct: Maximum drawdown as percentage of peak capital
            max_position_size_pct: Maximum position size as percentage of capital
            initial_capital: Initial capital amount
        """
        self.max_daily_loss_pct = max_daily_loss_pct
        self.max_weekly_loss_pct = max_weekly_loss_pct
        self.max_drawdown_pct = max_drawdown_pct
        self.max_position_size_pct = max_position_size_pct
        
        # Tracking variables
        self.initial_capital = initial_capital
        self.current_capital = initial_capital
        self.peak_capital = initial_capital
        self.daily_pnl = 0.0
        self.weekly_pnl = 0.0
        self.last_reset_date = datetime.now().date()
        
        logger.info(f"Risk manager initialized with capital=${initial_capital}")
    
    def check_pre_trade(self, capital: float, position_size: float) -> Dict:
        """
        Check if a trade is allowed based on risk limits
        
        Args:
            capital: Current capital
            position_size: Proposed position size as percentage
            
        Returns:
            Dictionary with allowed status and reason
        """
        
        # Update capital
        self.current_capital = capital
        
        # Check daily loss limit
        daily_loss_limit = -self.max_daily_loss_pct * capital
        if self.daily_pnl < daily_loss_limit:
            return {
                'allowed': False,
                'reason': f'Daily loss limit reached: ${self.daily_pnl:.2f} < ${daily_loss_limit:.2f}',
                'metric': 'daily_loss'
            }
        
        # Check weekly loss limit
        weekly_loss_limit = -self.max_weekly_loss_pct * capital
        if self.weekly_pnl < weekly_loss_limit:
            return {
                'allowed': False,
                'reason': f'Weekly loss limit reached: ${self.weekly_pnl:.2f} < ${weekly_loss_limit:.2f}',
                'metric': 'weekly_loss'
            }
        
        # Check drawdown
        current_drawdown = (self.peak_capital - capital) / self.peak_capital
        if current_drawdown > self.max_drawdown_pct:
            return {
                'allowed': False,
                'reason': f'Drawdown limit reached: {current_drawdown:.2%} > {self.max_drawdown_pct:.2%}',
                'metric': 'drawdown'
            }
        
        # Check position size
        if position_size > self.max_position_size_pct:
            return {
                'allowed': False,
                'reason': f'Position size {position_size:.2%} exceeds limit {self.max_position_size_pct:.2%}',
                'metric': 'position_size'
            }
        
        # All checks passed
        return {
            'allowed': True,
            'reason': 'Trade allowed',
            'metrics': {
                'daily_pnl': self.daily_pnl,
                'weekly_pnl': self.weekly_pnl,
                'drawdown': current_drawdown,
                'position_size': position_size
            }
        }
    
    def update_metrics(self, positions: List[Dict]):
        """
        Update risk metrics based on current positions
        
        Args:
            positions: List of open positions
        """
        
        # Calculate total unrealized P&L
        total_unrealized = sum(p.get('unrealized_pnl', 0) for p in positions)
        
        # Update peak capital
        potential_capital = self.current_capital + total_unrealized
        if potential_capital > self.peak_capital:
            self.peak_capital = potential_capital
    
    def record_trade(self, pnl: float):
        """
        Record a completed trade's P&L
        
        Args:
            pnl: Profit/loss from the trade
        """
        
        self.daily_pnl += pnl
        self.weekly_pnl += pnl
        self.current_capital += pnl
        
        # Update peak capital if new high
        if self.current_capital > self.peak_capital:
            self.peak_capital = self.current_capital
        
        logger.info(f"Trade recorded: P&L=${pnl:.2f}, "
                   f"Daily=${self.daily_pnl:.2f}, "
                   f"Weekly=${self.weekly_pnl:.2f}")
    
    def reset_daily(self):
        """Reset daily counters (call at market open)"""
        
        current_date = datetime.now().date()
        
        # Check if it's a new week (Monday)
        if current_date.weekday() == 0:  # Monday
            self.weekly_pnl = 0.0
            logger.info("Weekly P&L reset")
        
        self.daily_pnl = 0.0
        self.last_reset_date = current_date
        logger.info("Daily counters reset")
    
    def get_drawdown(self) -> float:
        """Get current drawdown percentage"""
        
        if self.peak_capital == 0:
            return 0.0
        
        return (self.peak_capital - self.current_capital) / self.peak_capital
    
    def get_daily_loss(self) -> float:
        """Get daily loss as percentage of capital"""
        
        if self.current_capital == 0:
            return 0.0
        
        return self.daily_pnl / self.current_capital
    
    def get_metrics(self) -> Dict:
        """Get all risk metrics"""
        
        return {
            'current_capital': self.current_capital,
            'peak_capital': self.peak_capital,
            'daily_pnl': self.daily_pnl,
            'weekly_pnl': self.weekly_pnl,
            'drawdown': self.get_drawdown(),
            'daily_loss_pct': self.get_daily_loss(),
            'max_daily_loss_pct': self.max_daily_loss_pct,
            'max_drawdown_pct': self.max_drawdown_pct
        }
    
    def calculate_position_size(self,
                               capital: float,
                               volatility: float,
                               max_risk_pct: float = 0.02) -> float:
        """
        Calculate position size based on volatility and risk
        
        Args:
            capital: Current capital
            volatility: Current volatility (spread std)
            max_risk_pct: Maximum risk per trade as percentage
            
        Returns:
            Position size as percentage of capital
        """
        
        if volatility <= 0:
            return self.max_position_size_pct
        
        # Volatility-adjusted position size
        vol_adjusted = max_risk_pct / volatility if volatility > 0 else max_risk_pct
        
        # Cap at maximum position size
        position_size = min(vol_adjusted, self.max_position_size_pct)
        
        return position_size