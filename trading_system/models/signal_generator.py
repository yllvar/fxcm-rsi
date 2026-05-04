"""
Trading Signal Generator with Confidence Filtering

Generates trading signals from logistic regression predictions
with confidence-based filtering for quality signals.
"""

import pandas as pd
import numpy as np
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass
from enum import Enum
import logging

logger = logging.getLogger(__name__)


class SignalType(Enum):
    """Trading signal types"""
    BUY = 1
    SELL = -1
    HOLD = 0


@dataclass
class TradingSignal:
    """Trading signal data class"""
    
    timestamp: pd.Timestamp
    symbol: str
    signal_type: SignalType
    probability: float              # Model probability (0-1)
    confidence: float               # Signal strength (0-1)
    predicted_direction: str        # "up" or "down"
    
    # Risk parameters
    stop_loss_pips: float = 50.0
    take_profit_pips: float = 75.0
    
    # Metadata
    model_version: str = "1.0"
    
    @property
    def risk_reward_ratio(self) -> float:
        return self.take_profit_pips / self.stop_loss_pips if self.stop_loss_pips > 0 else 0
    
    def __repr__(self):
        return (
            f"Signal({self.signal_type.name}, "
            f"prob={self.probability:.3f}, "
            f"conf={self.confidence:.3f})"
        )


class SignalGenerator:
    """
    Generate trading signals from logistic regression predictions
    with confidence filtering
    """
    
    def __init__(
        self,
        low_confidence_threshold: float = 0.55,
        medium_confidence_threshold: float = 0.60,
        high_confidence_threshold: float = 0.65,
        base_stop_loss_pips: float = 50.0,
        base_take_profit_pips: float = 75.0
    ):
        """
        Initialize signal generator
        
        Args:
            low_confidence_threshold: Minimum probability to generate any signal
            medium_confidence_threshold: Threshold for medium confidence signals
            high_confidence_threshold: Threshold for high confidence signals
            base_stop_loss_pips: Base stop loss in pips
            base_take_profit_pips: Base take profit in pips
        """
        self.low_confidence_threshold = low_confidence_threshold
        self.medium_confidence_threshold = medium_confidence_threshold
        self.high_confidence_threshold = high_confidence_threshold
        self.base_stop_loss_pips = base_stop_loss_pips
        self.base_take_profit_pips = base_take_profit_pips
        
        # Track statistics
        self.total_predictions = 0
        self.signals_generated = 0
        self.signals_by_confidence = {
            'low': 0,
            'medium': 0,
            'high': 0
        }
    
    def generate_signal(
        self,
        probability: float,
        timestamp: pd.Timestamp,
        symbol: str,
        current_price: float,
        volatility: float = None
    ) -> Optional[TradingSignal]:
        """
        Generate trading signal from model probability
        
        Args:
            probability: Model probability (0 = down, 1 = up)
            timestamp: Current timestamp
            symbol: Trading pair symbol
            current_price: Current market price
            volatility: Current volatility (for SL/TP adjustment)
            
        Returns:
            TradingSignal or None if no signal
        """
        
        self.total_predictions += 1
        
        # Calculate distance from 0.5 (certainty)
        certainty = abs(probability - 0.5) * 2  # Scale to 0-1
        
        # Determine signal type and confidence
        signal_type, confidence = self._determine_signal(probability, certainty)
        
        if signal_type == SignalType.HOLD:
            return None
        
        # Calculate stop loss and take profit
        sl_pips, tp_pips = self._calculate_risk_params(
            signal_type, confidence, volatility
        )
        
        # Create signal
        signal = TradingSignal(
            timestamp=timestamp,
            symbol=symbol,
            signal_type=signal_type,
            probability=probability,
            confidence=confidence,
            predicted_direction="up" if signal_type == SignalType.BUY else "down",
            stop_loss_pips=sl_pips,
            take_profit_pips=tp_pips
        )
        
        self.signals_generated += 1
        
        return signal
    
    def _determine_signal(
        self, 
        probability: float, 
        certainty: float
    ) -> Tuple[SignalType, float]:
        """
        Determine signal type and confidence level
        
        Returns:
            (SignalType, confidence_score)
        """
        
        # Check if we have enough confidence to trade
        min_required = (self.low_confidence_threshold - 0.5) * 2
        if certainty < min_required:
            return SignalType.HOLD, 0.0
        
        # Determine direction
        if probability > 0.5:
            signal_type = SignalType.BUY
        else:
            signal_type = SignalType.SELL
        
        # Determine confidence level
        if certainty >= (self.high_confidence_threshold - 0.5) * 2:
            confidence = 1.0  # High confidence
            self.signals_by_confidence['high'] += 1
        elif certainty >= (self.medium_confidence_threshold - 0.5) * 2:
            confidence = 0.7  # Medium confidence
            self.signals_by_confidence['medium'] += 1
        else:
            confidence = 0.4  # Low confidence
            self.signals_by_confidence['low'] += 1
        
        return signal_type, confidence
    
    def _calculate_risk_params(
        self,
        signal_type: SignalType,
        confidence: float,
        volatility: float = None
    ) -> Tuple[float, float]:
        """
        Calculate stop loss and take profit based on confidence and volatility
        """
        
        # Base values
        sl_pips = self.base_stop_loss_pips
        tp_pips = self.base_take_profit_pips
        
        # Adjust for confidence
        # Higher confidence = tighter stops, better R:R
        if confidence >= 1.0:  # High confidence
            sl_pips *= 0.8   # Tighter stop
            tp_pips *= 1.2   # Larger target
        elif confidence >= 0.7:  # Medium confidence
            sl_pips *= 1.0   # Base values
            tp_pips *= 1.0
        else:  # Low confidence
            sl_pips *= 1.5   # Wider stop
            tp_pips *= 1.0   # Same target (maintain positive R:R)
        
        # Adjust for volatility if provided and not NaN
        if volatility is not None and not np.isnan(volatility):
            # Higher volatility = wider stops
            vol_multiplier = min(max(volatility * 100, 0.5), 2.0)
            sl_pips *= vol_multiplier
            tp_pips *= vol_multiplier
        
        return round(sl_pips, 1), round(tp_pips, 1)
    
    def generate_signals_batch(
        self,
        probabilities: np.ndarray,
        timestamps: pd.DatetimeIndex,
        symbol: str,
        prices: np.ndarray,
        volatilities: np.ndarray = None
    ) -> List[Optional[TradingSignal]]:
        """
        Generate signals for a batch of predictions
        """
        
        signals = []
        
        for i, (prob, ts, price) in enumerate(zip(probabilities, timestamps, prices)):
            vol = volatilities[i] if volatilities is not None else None
            signal = self.generate_signal(prob, ts, symbol, price, vol)
            signals.append(signal)
        
        return signals
    
    def get_statistics(self) -> Dict:
        """Get signal generation statistics"""
        
        if self.total_predictions == 0:
            return {}
        
        return {
            'total_predictions': self.total_predictions,
            'signals_generated': self.signals_generated,
            'signal_rate': self.signals_generated / self.total_predictions,
            'low_confidence_signals': self.signals_by_confidence['low'],
            'medium_confidence_signals': self.signals_by_confidence['medium'],
            'high_confidence_signals': self.signals_by_confidence['high']
        }
    
    def reset_statistics(self):
        """Reset signal statistics"""
        self.total_predictions = 0
        self.signals_generated = 0
        self.signals_by_confidence = {'low': 0, 'medium': 0, 'high': 0}


class AdaptiveSignalGenerator(SignalGenerator):
    """
    Signal generator that adapts thresholds based on market conditions
    """
    
    def __init__(
        self,
        base_thresholds: Dict[str, float] = None,
        adaptation_rate: float = 0.1,
        min_signals_per_period: int = 5,
        **kwargs
    ):
        super().__init__(**kwargs)
        
        self.base_thresholds = base_thresholds or {
            'low': 0.55,
            'medium': 0.60,
            'high': 0.65
        }
        
        self.adaptation_rate = adaptation_rate
        self.min_signals_per_period = min_signals_per_period
        
        # Track performance
        self.recent_signals: List[TradingSignal] = []
        self.recent_outcomes: List[bool] = []  # Win/loss
    
    def update_thresholds(
        self, 
        win_rate: float, 
        avg_confidence: float
    ):
        """
        Adaptively update thresholds based on recent performance
        """
        
        # If win rate is low, increase thresholds (be more selective)
        if win_rate < 0.5:
            adjustment = self.adaptation_rate
        else:
            adjustment = -self.adaptation_rate * 0.5  # Relax slightly
        
        for key in self.low_confidence_threshold, self.medium_confidence_threshold, self.high_confidence_threshold:
            current = getattr(self, f"{key}_threshold")
            new_value = current + adjustment
            # Keep within bounds
            new_value = max(0.5, min(0.75, new_value))
            setattr(self, f"{key}_threshold", new_value)
        
        logger.info(f"Updated thresholds: low={self.low_confidence_threshold:.2f}, "
                    f"medium={self.medium_confidence_threshold:.2f}, "
                    f"high={self.high_confidence_threshold:.2f}")
