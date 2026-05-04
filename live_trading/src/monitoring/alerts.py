"""
Alert Manager Module

Handles alerting and notifications
"""

import logging
from typing import Dict
from datetime import datetime

logger = logging.getLogger(__name__)


class AlertManager:
    """
    Alert Manager for trading system
    
    Sends alerts via various channels (console, Telegram, email, etc.)
    """
    
    def __init__(self, enabled: bool = False):
        """
        Initialize alert manager
        
        Args:
            enabled: Whether alerting is enabled
        """
        self.enabled = enabled
        self.alert_history = []
        
        logger.info(f"Alert manager initialized (enabled={enabled})")
    
    def send_alert(self, level: str, message: str):
        """
        Send an alert
        
        Args:
            level: Alert level (INFO, WARNING, CRITICAL, SUCCESS)
            message: Alert message
        """
        
        alert = {
            'timestamp': datetime.now(),
            'level': level,
            'message': message
        }
        
        self.alert_history.append(alert)
        
        # Always log
        log_message = f"[{level}] {message}"
        
        if level == 'CRITICAL':
            logger.critical(log_message)
        elif level == 'WARNING':
            logger.warning(log_message)
        elif level == 'SUCCESS':
            logger.info(log_message)
        else:
            logger.info(log_message)
        
        # Send to external channels if enabled
        if self.enabled:
            self._send_external_alert(alert)
    
    def _send_external_alert(self, alert: Dict):
        """
        Send alert to external channels
        
        In production, this would send to Telegram, email, etc.
        """
        
        # Placeholder for external alerting
        # In production, implement Telegram bot, email, etc.
        
        emoji = {
            'INFO': 'ℹ️',
            'WARNING': '⚠️',
            'CRITICAL': '🚨',
            'SUCCESS': '✅'
        }.get(alert['level'], '📢')
        
        print(f"{emoji} {alert['level']}: {alert['message']}")
    
    def get_history(self, limit: int = 100) -> list:
        """
        Get alert history
        
        Args:
            limit: Maximum number of alerts to return
        """
        return self.alert_history[-limit:]