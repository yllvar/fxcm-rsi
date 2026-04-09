"""
ForexConnectAPI Configuration File

This file contains configuration settings for ForexConnectAPI connections.
IMPORTANT: Never commit this file to version control with real credentials!
"""

import os
from dataclasses import dataclass
from typing import Optional


@dataclass
class FXCMConfig:
    """FXCM connection configuration"""
    username: str
    password: str
    url: str
    connection: str  # "Demo" or "Real"
    account_id: Optional[str] = None
    session_id: Optional[str] = None
    pin: Optional[str] = None


def get_demo_config() -> FXCMConfig:
    """Get demo account configuration"""
    return FXCMConfig(
        username=os.getenv("FXCM_USERNAME", "D103537483"),
        password=os.getenv("FXCM_PASSWORD", "gUy7p"),
        url=os.getenv("FXCM_URL", "www.fxcorporate.com/Hosts.jsp"),
        connection="Demo"
    )


def get_real_config() -> FXCMConfig:
    """Get real account configuration"""
    return FXCMConfig(
        username=os.getenv("FXCM_USERNAMEReal", ""),  # Set via environment variable
        password=os.getenv("FXCM_PASSWORDReal", ""),  # Set via environment variable
        url=os.getenv("FXCM_URL", "www.fxcorporate.com/Hosts.jsp"),
        connection="Real"
    )


def get_config(use_demo: bool = True) -> FXCMConfig:
    """
    Get FXCM configuration
    
    Args:
        use_demo: If True, use demo account; if False, use real account
    
    Returns:
        FXCMConfig object with connection settings
    """
    if use_demo:
        return get_demo_config()
    else:
        return get_real_config()


# Default configuration (demo account)
DEFAULT_CONFIG = get_demo_config()


if __name__ == "__main__":
    # Test configuration
    config = get_demo_config()
    print(f"Username: {config.username}")
    print(f"URL: {config.url}")
    print(f"Connection: {config.connection}")
