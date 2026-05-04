"""
Order Manager Module

Handles order execution, position tracking, and trade management
"""

import logging
from datetime import datetime
from typing import Dict, List, Optional
import uuid

logger = logging.getLogger(__name__)


class OrderManager:
    """
    Order Manager for trading system
    
    Handles order execution and position tracking
    """
    
    def __init__(self, mode: str = 'paper', transaction_cost_pips: float = 1.5):
        """
        Initialize order manager
        
        Args:
            mode: 'paper' or 'live' trading mode
            transaction_cost_pips: Transaction cost in pips per trade
        """
        self.mode = mode
        self.transaction_cost_pips = transaction_cost_pips
        
        # Position tracking
        self.positions = []
        self.closed_trades = []
        self.pending_orders = []
        
        # Capital tracking
        self.initial_capital = 10000.0
        self.current_capital = 10000.0
        
        logger.info(f"Order manager initialized in {mode} mode")
    
    def execute_order(self, signal: Dict) -> Dict:
        """
        Execute an order based on signal
        
        Args:
            signal: Signal dictionary from strategy
            
        Returns:
            Dictionary with order execution result
        """
        
        action = signal.get('action', 'HOLD')
        
        if action == 'HOLD':
            return {
                'success': True,
                'action': 'HOLD',
                'reason': 'No action required'
            }
        
        # Generate order ID
        order_id = str(uuid.uuid4())[:8]
        
        # Execute based on action
        if action in ['BUY_SPREAD', 'SELL_SPREAD']:
            result = self._open_position(order_id, signal)
        elif action in ['CLOSE_SPREAD', 'STOP_LOSS']:
            result = self._close_position(order_id, signal)
        else:
            result = {
                'success': False,
                'action': action,
                'reason': f'Unknown action: {action}'
            }
        
        return result
    
    def _open_position(self, order_id: str, signal: Dict) -> Dict:
        """
        Open a new position
        
        Args:
            order_id: Unique order identifier
            signal: Signal dictionary
            
        Returns:
            Dictionary with execution result
        """
        
        action = signal.get('action')
        zscore = signal.get('zscore', 0)
        
        # Calculate position details
        position_size = 0.10  # 10% of capital (simplified)
        entry_price_eurusd = 1.0850  # Placeholder - would get from market data
        entry_price_gbpusd = 1.2650  # Placeholder
        
        # Calculate transaction cost
        cost_pips = self.transaction_cost_pips
        cost_dollars = self.current_capital * position_size * (cost_pips / 10000)
        
        # Create position
        position = {
            'id': order_id,
            'action': action,
            'opened_at': datetime.now(),
            'position_size': position_size,
            'entry_zscore': zscore,
            'entry_price_eurusd': entry_price_eurusd,
            'entry_price_gbpusd': entry_price_gbpusd,
            'transaction_cost': cost_dollars,
            'unrealized_pnl': 0.0
        }
        
        self.positions.append(position)
        
        logger.info(f"Position opened: {order_id} - {action} - Z-score: {zscore:.2f}")
        
        return {
            'success': True,
            'action': action,
            'order_id': order_id,
            'position_size': position_size,
            'zscore': zscore,
            'cost': cost_dollars
        }
    
    def _close_position(self, order_id: str, signal: Dict) -> Dict:
        """
        Close an existing position
        
        Args:
            order_id: Unique order identifier
            signal: Signal dictionary
            
        Returns:
            Dictionary with execution result
        """
        
        action = signal.get('action')
        exit_zscore = signal.get('zscore', 0)
        entry_zscore = signal.get('entry_zscore', 0)
        
        if not self.positions:
            return {
                'success': False,
                'action': action,
                'reason': 'No positions to close'
            }
        
        # For simplicity, close the most recent position
        # In production, would match specific position
        position = self.positions.pop()
        
        # Calculate P&L (simplified - based on z-score change)
        zscore_change = exit_zscore - position['entry_zscore']
        pnl_pct = zscore_change * 0.1  # Simplified P&L calculation
        
        pnl_dollars = self.current_capital * position['position_size'] * pnl_pct
        
        # Subtract transaction cost
        pnl_dollars -= position['transaction_cost']
        
        # Update capital
        self.current_capital += pnl_dollars
        
        # Record closed trade
        closed_trade = {
            'id': position['id'],
            'action': position['action'],
            'close_action': action,
            'opened_at': position['opened_at'],
            'closed_at': datetime.now(),
            'entry_zscore': position['entry_zscore'],
            'exit_zscore': exit_zscore,
            'position_size': position['position_size'],
            'pnl': pnl_dollars,
            'pnl_pct': pnl_pct * 100
        }
        
        self.closed_trades.append(closed_trade)
        
        # Log result
        if pnl_dollars >= 0:
            logger.info(f"Position closed with profit: {order_id} - P&L: ${pnl_dollars:.2f}")
        else:
            logger.warning(f"Position closed with loss: {order_id} - P&L: ${pnl_dollars:.2f}")
        
        return {
            'success': True,
            'action': action,
            'order_id': order_id,
            'pnl': pnl_dollars,
            'pnl_pct': pnl_pct * 100,
            'entry_zscore': position['entry_zscore'],
            'exit_zscore': exit_zscore
        }
    
    def get_positions(self) -> List[Dict]:
        """Get all open positions"""
        return self.positions
    
    def get_trades(self) -> List[Dict]:
        """Get all closed trades"""
        return self.closed_trades
    
    def get_capital(self) -> float:
        """Get current capital"""
        return self.current_capital
    
    def get_performance_metrics(self) -> Dict:
        """Calculate performance metrics from closed trades"""
        
        if not self.closed_trades:
            return {
                'total_trades': 0,
                'winning_trades': 0,
                'losing_trades': 0,
                'win_rate': 0,
                'total_pnl': 0,
                'avg_pnl': 0,
                'profit_factor': 0
            }
        
        total_trades = len(self.closed_trades)
        winning_trades = sum(1 for t in self.closed_trades if t['pnl'] > 0)
        losing_trades = total_trades - winning_trades
        
        total_pnl = sum(t['pnl'] for t in self.closed_trades)
        avg_pnl = total_pnl / total_trades
        
        gross_profit = sum(t['pnl'] for t in self.closed_trades if t['pnl'] > 0)
        gross_loss = abs(sum(t['pnl'] for t in self.closed_trades if t['pnl'] < 0))
        
        profit_factor = gross_profit / gross_loss if gross_loss > 0 else float('inf')
        
        return {
            'total_trades': total_trades,
            'winning_trades': winning_trades,
            'losing_trades': losing_trades,
            'win_rate': winning_trades / total_trades if total_trades > 0 else 0,
            'total_pnl': total_pnl,
            'avg_pnl': avg_pnl,
            'profit_factor': profit_factor,
            'gross_profit': gross_profit,
            'gross_loss': gross_loss
        }
    
    def reset(self):
        """Reset order manager (for testing)"""
        self.positions = []
        self.closed_trades = []
        self.pending_orders = []
        self.current_capital = self.initial_capital
        logger.info("Order manager reset")