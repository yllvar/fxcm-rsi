"""
Live Trading System - Main Entry Point
Optimized Statistical Arbitrage Strategy (EUR/USD vs GBP/USD)

Quick Start:
1. Configure settings in config/settings.yaml
2. Add API credentials to config/secrets.yaml
3. Run: python main.py --mode paper
"""

import sys
import os
import argparse
import logging
from datetime import datetime
import yaml

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Import components
from src.data.feed import MarketDataFeed
from src.strategy.statistical_arb import StatisticalArbitrageStrategy
from src.risk.risk_manager import RiskManager
from src.execution.order_manager import OrderManager
from src.monitoring.alerts import AlertManager
from src.monitoring.reports import ReportGenerator


class LiveTradingSystem:
    """Main trading system orchestrator"""
    
    def __init__(self, config_path: str = 'config/settings.yaml'):
        """Initialize trading system"""
        
        # Load configuration
        self.config = self._load_config(config_path)
        
        # Setup logging
        self._setup_logging()
        
        # Initialize components
        self.logger = logging.getLogger(__name__)
        self.logger.info("Initializing Live Trading System...")
        
        # Components (initialized in start())
        self.data_feed = None
        self.strategy = None
        self.risk_manager = None
        self.order_manager = None
        self.alert_manager = None
        self.report_generator = None
        
        # State
        self.is_running = False
        self.mode = 'paper'  # 'paper' or 'live'
        
        self.logger.info("Trading System initialized")
    
    def _load_config(self, config_path: str) -> dict:
        """Load configuration from YAML file"""
        
        # Default configuration
        default_config = {
            'trading': {
                'pairs': ['EUR/USD', 'GBP/USD'],
                'timeframe': 'H1',
                'position_size_pct': 0.10,
                'max_positions': 2
            },
            'strategy': {
                'lookback_period': 15,
                'entry_threshold': 2.2,
                'exit_threshold': 0.4,
                'stop_loss_threshold': 3.0,
                'min_correlation': 0.65
            },
            'risk': {
                'max_daily_loss_pct': 0.03,
                'max_weekly_loss_pct': 0.05,
                'max_drawdown_pct': 0.10,
                'max_position_size_pct': 0.10,
                'transaction_cost_pips': 1.5
            },
            'monitoring': {
                'telegram_enabled': False,
                'dashboard_enabled': False,
                'log_level': 'INFO'
            },
            'storage': {
                'database_path': './data/trading.db',
                'backup_enabled': True
            }
        }
        
        # Try to load from file
        if os.path.exists(config_path):
            with open(config_path, 'r') as f:
                file_config = yaml.safe_load(f)
                if file_config:
                    # Merge with defaults
                    for key in default_config:
                        if key in file_config:
                            default_config[key].update(file_config[key])
        
        return default_config
    
    def _setup_logging(self):
        """Setup logging configuration"""
        
        log_level = self.config.get('monitoring', {}).get('log_level', 'INFO')
        
        # Create logs directory
        os.makedirs('logs', exist_ok=True)
        
        # Configure logging
        logging.basicConfig(
            level=getattr(logging, log_level),
            format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
            handlers=[
                logging.FileHandler(f'logs/trading_{datetime.now().strftime("%Y%m%d")}.log'),
                logging.StreamHandler(sys.stdout)
            ]
        )
    
    def initialize_components(self, mode: str = 'paper'):
        """Initialize all system components"""
        
        self.mode = mode
        self.logger.info(f"Initializing components in {mode} mode...")
        
        # Initialize data feed
        self.data_feed = MarketDataFeed(
            pairs=self.config['trading']['pairs'],
            timeframe=self.config['trading']['timeframe']
        )
        
        # Initialize strategy
        self.strategy = StatisticalArbitrageStrategy(
            lookback_period=self.config['strategy']['lookback_period'],
            entry_threshold=self.config['strategy']['entry_threshold'],
            exit_threshold=self.config['strategy']['exit_threshold'],
            stop_loss_threshold=self.config['strategy']['stop_loss_threshold'],
            min_correlation=self.config['strategy']['min_correlation']
        )
        
        # Initialize risk manager
        self.risk_manager = RiskManager(
            max_daily_loss_pct=self.config['risk']['max_daily_loss_pct'],
            max_drawdown_pct=self.config['risk']['max_drawdown_pct'],
            max_position_size_pct=self.config['risk']['max_position_size_pct']
        )
        
        # Initialize order manager
        self.order_manager = OrderManager(
            mode=mode,
            transaction_cost_pips=self.config['risk']['transaction_cost_pips']
        )
        
        # Initialize alert manager
        self.alert_manager = AlertManager(
            enabled=self.config['monitoring']['telegram_enabled']
        )
        
        # Initialize report generator
        self.report_generator = ReportGenerator()
        
        self.logger.info("All components initialized successfully")
    
    def start(self, mode: str = 'paper'):
        """Start the trading system"""
        
        self.initialize_components(mode)
        self.is_running = True
        
        self.logger.info(f"Starting trading system in {mode} mode")
        self.alert_manager.send_alert('INFO', f'Trading system started in {mode} mode')
        
        try:
            while self.is_running:
                # Main trading loop
                self._trading_cycle()
                
                # Sleep until next bar (adjust based on timeframe)
                import time
                time.sleep(60)  # Check every minute
                
        except KeyboardInterrupt:
            self.logger.info("Received shutdown signal")
        except Exception as e:
            self.logger.error(f"Unexpected error: {e}")
            self.alert_manager.send_alert('CRITICAL', f'System error: {e}')
        finally:
            self.stop()
    
    def _trading_cycle(self):
        """Execute one trading cycle"""
        
        # Get current market data
        market_data = self.data_feed.get_current_data()
        
        if market_data is None:
            return
        
        # Calculate signals
        signals = self.strategy.calculate_signals(market_data)
        
        # Check risk limits
        risk_check = self.risk_manager.check_pre_trade(
            capital=self.order_manager.get_capital(),
            position_size=signals.get('position_size', 0)
        )
        
        if not risk_check['allowed']:
            self.logger.warning(f"Trade blocked: {risk_check['reason']}")
            return
        
        # Execute trades if signal exists
        if signals.get('action') != 'HOLD':
            order_result = self.order_manager.execute_order(signals)
            
            if order_result['success']:
                self.logger.info(f"Order executed: {order_result}")
                self.alert_manager.send_alert('INFO', f'Order: {order_result}')
            else:
                self.logger.error(f"Order failed: {order_result}")
                self.alert_manager.send_alert('WARNING', f'Order failed: {order_result}')
        
        # Update risk metrics
        self.risk_manager.update_metrics(self.order_manager.get_positions())
        
        # Check for alerts
        self._check_alerts()
    
    def _check_alerts(self):
        """Check for alert conditions"""
        
        # Check drawdown
        drawdown = self.risk_manager.get_drawdown()
        if drawdown > 0.08:  # 8% drawdown
            self.alert_manager.send_alert('CRITICAL', f'Drawdown alert: {drawdown:.2%}')
        
        # Check daily loss
        daily_loss = self.risk_manager.get_daily_loss()
        if daily_loss < -0.02:  # 2% daily loss
            self.alert_manager.send_alert('WARNING', f'Daily loss alert: {daily_loss:.2%}')
    
    def stop(self):
        """Stop the trading system"""
        
        self.is_running = False
        self.logger.info("Trading system stopped")
        self.alert_manager.send_alert('INFO', 'Trading system stopped')
        
        # Generate final report
        report = self.report_generator.generate_daily_report(
            positions=self.order_manager.get_positions(),
            trades=self.order_manager.get_trades(),
            metrics=self.risk_manager.get_metrics()
        )
        self.logger.info(f"Final report:\n{report}")


def main():
    """Main entry point"""
    
    parser = argparse.ArgumentParser(description='Live Trading System')
    parser.add_argument('--mode', choices=['paper', 'live'], default='paper',
                       help='Trading mode: paper or live')
    parser.add_argument('--config', default='config/settings.yaml',
                       help='Path to configuration file')
    
    args = parser.parse_args()
    
    # Create and start trading system
    trading_system = LiveTradingSystem(config_path=args.config)
    trading_system.start(mode=args.mode)


if __name__ == "__main__":
    main()