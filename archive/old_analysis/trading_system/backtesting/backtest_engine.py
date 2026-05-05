"""
Backtesting Engine for Logistic Regression Trading Strategy

Evaluates trading performance with realistic assumptions:
- Transaction costs (spread + commission)
- Slippage
- Position sizing
- Risk management
"""

import pandas as pd
import numpy as np
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass, field
from datetime import datetime
from collections import defaultdict
import logging

logger = logging.getLogger(__name__)


@dataclass
class Trade:
    """Individual trade record"""
    
    entry_time: datetime
    exit_time: datetime
    symbol: str
    direction: int  # 1 for long, -1 for short
    entry_price: float
    exit_price: float
    stop_loss: float
    take_profit: float
    size: float  # Position size in lots
    confidence: float  # Signal confidence
    
    # Track highest/lowest prices since entry
    highest_price: float = 0.0
    lowest_price: float = 0.0
    
    # Outcomes
    pnl_pips: float = 0.0
    pnl_dollars: float = 0.0
    exit_reason: str = ""  # "TP", "SL", "Signal", "Timeout"
    
    @property
    def is_winner(self) -> bool:
        return self.pnl_pips > 0


@dataclass
class BacktestResult:
    """Comprehensive backtest results"""
    
    # Trade statistics
    total_trades: int
    winning_trades: int
    losing_trades: int
    win_rate: float
    
    # P&L statistics
    gross_profit: float
    gross_loss: float
    net_profit: float
    profit_factor: float
    
    # Risk metrics
    max_drawdown: float
    max_drawdown_pct: float
    avg_win: float
    avg_loss: float
    largest_win: float
    largest_loss: float
    
    # Ratio metrics
    sharpe_ratio: float
    sortino_ratio: float
    calmar_ratio: float
    avg_risk_reward: float
    
    # Signal statistics
    avg_confidence_wins: float
    avg_confidence_losses: float
    high_confidence_win_rate: float
    
    # Time statistics
    avg_trade_duration_hours: float
    total_exposure_hours: float
    
    # Series
    equity_curve: List[float]
    drawdown_curve: List[float]
    trades: List[Trade]


class BacktestEngine:
    """
    Backtesting engine for logistic regression strategy
    """
    
    def __init__(
        self,
        initial_balance: float = 10000,
        risk_per_trade: float = 0.02,
        spread_pips: float = 1.5,
        commission_per_lot: float = 7.0,
        max_concurrent_trades: int = 10,
        pip_value_per_lot: float = 10.0
    ):
        """
        Initialize backtest engine
        
        Args:
            initial_balance: Starting account balance
            risk_per_trade: Risk per trade as fraction of balance
            spread_pips: Spread in pips (one-way)
            commission_per_lot: Commission per round-turn lot
            max_concurrent_trades: Maximum simultaneous positions
            pip_value_per_lot: Dollar value of 1 pip for 1 lot
        """
        self.initial_balance = initial_balance
        self.risk_per_trade = risk_per_trade
        self.spread_pips = spread_pips
        self.commission_per_lot = commission_per_lot
        self.max_concurrent_trades = max_concurrent_trades
        self.pip_value_per_lot = pip_value_per_lot
    
    def run_backtest(
        self,
        signals: List,
        prices: pd.DataFrame,
        symbol: str = "EURUSD"
    ) -> BacktestResult:
        """
        Run backtest on signals
        
        Args:
            signals: List of TradingSignal objects
            prices: DataFrame with OHLCV data
            symbol: Trading pair symbol
            
        Returns:
            BacktestResult
        """
        
        logger.info(f"Running backtest with {len(signals)} signals, max concurrent trades: {self.max_concurrent_trades}")
        
        # Initialize state
        balance = self.initial_balance
        peak_balance = self.initial_balance
        max_drawdown = 0.0
        max_drawdown_pct = 0.0
        
        trades: List[Trade] = []
        equity_curve = [balance]
        drawdown_curve = [0.0]
        
        current_positions: List[Trade] = []
        
        # Track high confidence trades
        high_conf_trades = []
        high_conf_wins = 0
        
        # Process all bars to check exit conditions
        for idx in range(len(prices) - 1):
            current_bar = prices.iloc[idx]
            next_bar = prices.iloc[idx + 1]
            timestamp = prices.index[idx]
            next_timestamp = prices.index[idx + 1]
            
            # Update highest/lowest prices for all open positions
            for pos in current_positions:
                # Track the highest high and lowest low since entry
                if current_bar['high'] > pos.highest_price:
                    pos.highest_price = current_bar['high']
                if current_bar['low'] < pos.lowest_price:
                    pos.lowest_price = current_bar['low']
            
            # Check exit conditions for all open positions
            positions_to_close = []
            for pos in current_positions:
                exit_result = self._check_exit(
                    pos, 
                    current_bar,
                    next_bar,
                    next_timestamp
                )
                
                if exit_result:
                    trade, pnl = exit_result
                    logger.debug(f"Closed position: P&L=${pnl:.2f}, Reason={trade.exit_reason}")
                    
                    # Update balance
                    balance += pnl
                    if balance > peak_balance:
                        peak_balance = balance
                    
                    # Calculate drawdown
                    dd = peak_balance - balance
                    dd_pct = dd / peak_balance if peak_balance > 0 else 0
                    if dd > max_drawdown:
                        max_drawdown = dd
                        max_drawdown_pct = dd_pct
                    
                    trades.append(trade)
                    equity_curve.append(balance)
                    drawdown_curve.append(max_drawdown_pct)
                    
                    # Track high confidence trades
                    if trade.confidence >= 0.7:
                        high_conf_trades.append(trade)
                        if trade.is_winner:
                            high_conf_wins += 1
                    
                    positions_to_close.append(pos)
            
            # Remove closed positions from current_positions
            for pos in positions_to_close:
                current_positions.remove(pos)
            
            # Check if we have a signal for this timestamp to open new position
            signal = signals[idx] if idx < len(signals) else None
            if len(current_positions) < self.max_concurrent_trades and signal is not None and signal.signal_type.value != 0:
                # Calculate position size
                position_size = self._calculate_position_size(
                    balance,
                    signal.stop_loss_pips
                )
                
                # Apply spread to entry price (use next bar open)
                entry_price = next_bar['open']
                if signal.signal_type.value > 0:  # Long
                    entry_price += (self.spread_pips / 10000)
                else:  # Short
                    entry_price -= (self.spread_pips / 10000)
                
                # Calculate SL/TP levels
                pip_mult = 100 if "JPY" in symbol else 10000
                sl_distance = signal.stop_loss_pips / pip_mult
                tp_distance = signal.take_profit_pips / pip_mult
                
                if signal.signal_type.value > 0:  # Long
                    stop_loss = entry_price - sl_distance
                    take_profit = entry_price + tp_distance
                else:  # Short
                    stop_loss = entry_price + sl_distance
                    take_profit = entry_price - tp_distance
                
                new_position = Trade(
                    entry_time=timestamp,
                    exit_time=timestamp,  # Will be updated
                    symbol=symbol,
                    direction=signal.signal_type.value,
                    entry_price=entry_price,
                    exit_price=0,
                    stop_loss=stop_loss,
                    take_profit=take_profit,
                    size=position_size,
                    confidence=signal.confidence,
                    highest_price=entry_price,  # Initialize
                    lowest_price=entry_price    # Initialize
                )
                current_positions.append(new_position)
                logger.debug(f"Opened {signal.signal_type.name} position at {entry_price:.5f}, SL={stop_loss:.5f}, TP={take_profit:.5f}")
        
        # Close any remaining positions
        for pos in current_positions:
            trade, pnl = self._close_position(
                pos,
                prices.iloc[-1]['close'],
                prices.index[-1],
                "End of backtest"
            )
            balance += pnl
            trades.append(trade)
            equity_curve.append(balance)
            drawdown_curve.append(max_drawdown_pct)
        
        # Calculate final results
        result = self._calculate_results(
            trades, equity_curve, drawdown_curve,
            max_drawdown, max_drawdown_pct,
            high_conf_trades, high_conf_wins
        )
        
        return result
    
    def _check_exit(
        self,
        position: Trade,
        current_bar: pd.Series,
        next_bar: pd.Series,
        timestamp: datetime
    ) -> Optional[Tuple[Trade, float]]:
        """Check if position should be exited"""
        
        # Use highest/lowest prices since entry for more accurate exit detection
        high = position.highest_price
        low = position.lowest_price
        direction = position.direction
        
        exit_price = None
        exit_reason = None
        
        # Check stop loss
        if direction > 0:  # Long
            if low <= position.stop_loss:
                exit_price = position.stop_loss
                exit_reason = "SL"
            elif high >= position.take_profit:
                exit_price = position.take_profit
                exit_reason = "TP"
        else:  # Short
            if high >= position.stop_loss:
                exit_price = position.stop_loss
                exit_reason = "SL"
            elif low <= position.take_profit:
                exit_price = position.take_profit
                exit_reason = "TP"
        
        if exit_price:
            return self._close_position(position, exit_price, timestamp, exit_reason)
        
        return None
    
    def _close_position(
        self,
        position: Trade,
        exit_price: float,
        exit_time: datetime,
        exit_reason: str
    ) -> Tuple[Trade, float]:
        """Close position and calculate P&L"""
        
        position.exit_price = exit_price
        position.exit_time = exit_time
        position.exit_reason = exit_reason
        
        # Calculate P&L in pips
        pip_mult = 100 if "JPY" in position.symbol else 10000
        price_diff = (exit_price - position.entry_price) * position.direction
        position.pnl_pips = price_diff * pip_mult
        
        # Apply commission (convert dollar commission to pips)
        commission_pips = self.commission_per_lot / self.pip_value_per_lot
        position.pnl_pips -= commission_pips
        
        # Convert to dollars
        position.pnl_dollars = position.pnl_pips * position.size * (self.pip_value_per_lot / 100)
        
        return position, position.pnl_dollars
    
    def _calculate_position_size(self, balance: float, stop_loss_pips: float) -> float:
        """Calculate position size based on risk"""
        
        risk_amount = balance * self.risk_per_trade
        risk_per_lot = stop_loss_pips * (self.pip_value_per_lot / 100)
        
        if risk_per_lot <= 0:
            return 0.01
        
        lot_size = risk_amount / risk_per_lot
        
        # Clamp to reasonable range
        lot_size = max(0.01, min(1.0, lot_size))
        
        return round(lot_size, 2)
    
    def _calculate_results(
        self,
        trades: List[Trade],
        equity_curve: List[float],
        drawdown_curve: List[float],
        max_drawdown: float,
        max_drawdown_pct: float,
        high_conf_trades: List[Trade],
        high_conf_wins: int
    ) -> BacktestResult:
        """Calculate comprehensive backtest results"""
        
        if not trades:
            return BacktestResult(
                total_trades=0, winning_trades=0, losing_trades=0,
                win_rate=0, gross_profit=0, gross_loss=0, net_profit=0,
                profit_factor=0, max_drawdown=0, max_drawdown_pct=0,
                avg_win=0, avg_loss=0, largest_win=0, largest_loss=0,
                sharpe_ratio=0, sortino_ratio=0, calmar_ratio=0,
                avg_risk_reward=0, avg_confidence_wins=0,
                avg_confidence_losses=0, high_confidence_win_rate=0,
                avg_trade_duration_hours=0, total_exposure_hours=0,
                equity_curve=equity_curve, drawdown_curve=drawdown_curve,
                trades=trades
            )
        
        wins = [t for t in trades if t.is_winner]
        losses = [t for t in trades if not t.is_winner]
        
        # P&L stats
        gross_profit = sum(t.pnl_dollars for t in wins)
        gross_loss = abs(sum(t.pnl_dollars for t in losses))
        net_profit = gross_profit - gross_loss
        profit_factor = gross_profit / gross_loss if gross_loss > 0 else float('inf')
        
        # Win/loss stats
        avg_win = gross_profit / len(wins) if wins else 0
        avg_loss = gross_loss / len(losses) if losses else 0
        largest_win = max((t.pnl_dollars for t in wins), default=0)
        largest_loss = min((t.pnl_dollars for t in losses), default=0)
        
        # Duration stats
        durations = [(t.exit_time - t.entry_time).total_seconds() / 3600 for t in trades]
        avg_duration = np.mean(durations) if durations else 0
        total_exposure = sum(durations)
        
        # Risk ratios
        avg_rr = avg_win / avg_loss if avg_loss > 0 else 0
        
        # Sharpe ratio (based on returns)
        returns = [t.pnl_dollars / self.initial_balance for t in trades]
        sharpe = self._calculate_sharpe(returns)
        
        # Sortino ratio (downside deviation)
        sortino = self._calculate_sortino(returns)
        
        # Calmar ratio
        calmar = (net_profit / self.initial_balance) / max_drawdown_pct if max_drawdown_pct > 0 else 0
        
        # Confidence analysis
        win_confidences = [t.confidence for t in wins]
        loss_confidences = [t.confidence for t in losses]
        avg_conf_wins = np.mean(win_confidences) if win_confidences else 0
        avg_conf_losses = np.mean(loss_confidences) if loss_confidences else 0
        high_conf_wr = high_conf_wins / len(high_conf_trades) if high_conf_trades else 0
        
        return BacktestResult(
            total_trades=len(trades),
            winning_trades=len(wins),
            losing_trades=len(losses),
            win_rate=len(wins) / len(trades) if trades else 0,
            gross_profit=gross_profit,
            gross_loss=gross_loss,
            net_profit=net_profit,
            profit_factor=profit_factor,
            max_drawdown=max_drawdown,
            max_drawdown_pct=max_drawdown_pct,
            avg_win=avg_win,
            avg_loss=avg_loss,
            largest_win=largest_win,
            largest_loss=largest_loss,
            sharpe_ratio=sharpe,
            sortino_ratio=sortino,
            calmar_ratio=calmar,
            avg_risk_reward=avg_rr,
            avg_confidence_wins=avg_conf_wins,
            avg_confidence_losses=avg_conf_losses,
            high_confidence_win_rate=high_conf_wr,
            avg_trade_duration_hours=avg_duration,
            total_exposure_hours=total_exposure,
            equity_curve=equity_curve,
            drawdown_curve=drawdown_curve,
            trades=trades
        )
    
    def _calculate_sharpe(self, returns: List[float], risk_free_rate: float = 0.0) -> float:
        """Calculate Sharpe ratio"""
        if not returns or np.std(returns) == 0:
            return 0
        return (np.mean(returns) - risk_free_rate) / np.std(returns) * np.sqrt(252)
    
    def _calculate_sortino(self, returns: List[float], risk_free_rate: float = 0.0) -> float:
        """Calculate Sortino ratio"""
        if not returns:
            return 0
        downside = [r for r in returns if r < 0]
        downside_std = np.std(downside) if downside else 0
        if downside_std == 0:
            return 0
        return (np.mean(returns) - risk_free_rate) / downside_std * np.sqrt(252)


def print_backtest_report(result: BacktestResult):
    """Print formatted backtest report"""
    
    print("\n" + "=" * 70)
    print("BACKTEST RESULTS")
    print("=" * 70)
    
    print("\n📊 Trade Statistics")
    print("-" * 50)
    print(f"  Total Trades:        {result.total_trades}")
    print(f"  Winning Trades:      {result.winning_trades}")
    print(f"  Losing Trades:       {result.losing_trades}")
    print(f"  Win Rate:            {result.win_rate*100:.1f}%")
    
    print("\n💰 P&L Statistics")
    print("-" * 50)
    print(f"  Gross Profit:        ${result.gross_profit:.2f}")
    print(f"  Gross Loss:          ${result.gross_loss:.2f}")
    print(f"  Net Profit:          ${result.net_profit:.2f}")
    print(f"  Profit Factor:       {result.profit_factor:.2f}")
    
    print("\n📈 Performance Metrics")
    print("-" * 50)
    print(f"  Avg Win:             ${result.avg_win:.2f}")
    print(f"  Avg Loss:            ${result.avg_loss:.2f}")
    print(f"  Largest Win:         ${result.largest_win:.2f}")
    print(f"  Largest Loss:        ${result.largest_loss:.2f}")
    print(f"  Avg Risk/Reward:     1:{result.avg_risk_reward:.2f}")
    
    print("\n📉 Risk Metrics")
    print("-" * 50)
    print(f"  Max Drawdown:        ${result.max_drawdown:.2f}")
    print(f"  Max Drawdown %:      {result.max_drawdown_pct*100:.2f}%")
    print(f"  Sharpe Ratio:        {result.sharpe_ratio:.2f}")
    print(f"  Sortino Ratio:       {result.sortino_ratio:.2f}")
    print(f"  Calmar Ratio:        {result.calmar_ratio:.2f}")
    
    print("\n🎯 Confidence Analysis")
    print("-" * 50)
    print(f"  Avg Confidence (Wins):   {result.avg_confidence_wins:.3f}")
    print(f"  Avg Confidence (Losses): {result.avg_confidence_losses:.3f}")
    print(f"  High Confidence Win Rate: {result.high_confidence_win_rate*100:.1f}%")
    
    print("\n⏱️  Time Statistics")
    print("-" * 50)
    print(f"  Avg Trade Duration:  {result.avg_trade_duration_hours:.1f} hours")
    print(f"  Total Exposure:      {result.total_exposure_hours:.0f} hours")
    
    # Summary verdict
    print("\n" + "=" * 70)
    print("VERDICT")
    print("=" * 70)
    
    if result.net_profit > 0 and result.win_rate > 0.5 and result.sharpe_ratio > 1:
        print("  ✅ STRATEGY IS PROFITABLE - Consider live implementation")
    elif result.net_profit > 0:
        print("  ⚠️  MARGINALLY PROFITABLE - Needs optimization")
    else:
        print("  ❌ STRATEGY IS NOT PROFITABLE - Requires improvement")
    
    print("=" * 70 + "\n")
