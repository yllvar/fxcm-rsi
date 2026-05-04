"""
Report Generator Module

Generates performance reports
"""

import logging
from datetime import datetime
from typing import Dict, List

logger = logging.getLogger(__name__)


class ReportGenerator:
    """
    Report Generator for trading system
    
    Generates daily, weekly, and monthly performance reports
    """
    
    def __init__(self):
        """Initialize report generator"""
        logger.info("Report generator initialized")
    
    def generate_daily_report(self,
                             positions: List[Dict],
                             trades: List[Dict],
                             metrics: Dict) -> str:
        """
        Generate daily performance report
        
        Args:
            positions: Current open positions
            trades: All closed trades
            metrics: Risk and performance metrics
            
        Returns:
            Formatted report string
        """
        
        # Calculate daily statistics
        today = datetime.now().date()
        daily_trades = [t for t in trades 
                       if t.get('closed_at', datetime.now()).date() == today]
        
        daily_pnl = sum(t.get('pnl', 0) for t in daily_trades)
        daily_wins = sum(1 for t in daily_trades if t.get('pnl', 0) > 0)
        daily_losses = len(daily_trades) - daily_wins
        
        report = f"""
{'='*60}
DAILY TRADING REPORT
{datetime.now().strftime('%Y-%m-%d %H:%M')}
{'='*60}

📊 PERFORMANCE SUMMARY
{'-'*60}
  Daily P&L:          ${daily_pnl:>10.2f}
  Daily Trades:       {len(daily_trades):>10}
  Daily Win Rate:     {daily_wins/max(len(daily_trades),1)*100:>9.1f}%

📈 POSITION STATUS
{'-'*60}
  Open Positions:     {len(positions):>10}
  Closed Today:       {len(daily_trades):>10}

💰 ACCOUNT STATUS
{'-'*60}
  Current Capital:    ${metrics.get('current_capital', 0):>10.2f}
  Peak Capital:       ${metrics.get('peak_capital', 0):>10.2f}
  Daily P&L:          ${metrics.get('daily_pnl', 0):>10.2f}
  Weekly P&L:         ${metrics.get('weekly_pnl', 0):>10.2f}

⚠️ RISK METRICS
{'-'*60}
  Current Drawdown:   {metrics.get('drawdown', 0)*100:>9.2f}%
  Max Drawdown:       {metrics.get('max_drawdown_pct', 0)*100:>9.2f}%
  Daily Loss Limit:   {metrics.get('max_daily_loss_pct', 0)*100:>9.2f}%

{'='*60}
"""
        
        return report
    
    def generate_weekly_report(self, trades: List[Dict], metrics: Dict) -> str:
        """
        Generate weekly performance report
        
        Args:
            trades: Weekly trades
            metrics: Performance metrics
            
        Returns:
            Formatted report string
        """
        
        # Calculate weekly statistics
        weekly_pnl = sum(t.get('pnl', 0) for t in trades)
        total_trades = len(trades)
        winning_trades = sum(1 for t in trades if t.get('pnl', 0) > 0)
        win_rate = winning_trades / total_trades if total_trades > 0 else 0
        
        gross_profit = sum(t.get('pnl', 0) for t in trades if t.get('pnl', 0) > 0)
        gross_loss = abs(sum(t.get('pnl', 0) for t in trades if t.get('pnl', 0) < 0))
        profit_factor = gross_profit / gross_loss if gross_loss > 0 else float('inf')
        
        report = f"""
{'='*60}
WEEKLY TRADING REPORT
Week ending: {datetime.now().strftime('%Y-%m-%d')}
{'='*60}

📊 WEEKLY PERFORMANCE
{'-'*60}
  Weekly P&L:         ${weekly_pnl:>10.2f}
  Total Trades:       {total_trades:>10}
  Winning Trades:     {winning_trades:>10}
  Losing Trades:      {total_trades - winning_trades:>10}
  Win Rate:           {win_rate*100:>9.1f}%
  Profit Factor:      {profit_factor:>10.2f}

📈 ACCOUNT STATUS
{'-'*60}
  Current Capital:    ${metrics.get('current_capital', 0):>10.2f}
  Weekly Return:      {(metrics.get('weekly_pnl', 0) / metrics.get('current_capital', 1)) * 100:>9.2f}%

{'='*60}
"""
        
        return report