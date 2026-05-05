"""
Application Configuration

Central configuration management for the FXCM Trading Platform.
"""

import os
import secrets
import warnings
from typing import List, Optional
from pydantic_settings import BaseSettings
from pydantic import Field, validator
from functools import lru_cache


def get_secret_key() -> str:
    """Get JWT secret key with production enforcement"""
    key = os.environ.get('SECRET_KEY')
    environment = os.environ.get('ENVIRONMENT', 'development')

    if environment == 'production':
        if not key:
            raise ValueError(
                "SECRET_KEY environment variable is required in production. "
                "Minimum 32 characters.\n"
                "Generate with: python -c \"import secrets; print(secrets.token_hex(32))\""
            )
        if len(key) < 32:
            raise ValueError(
                f"SECRET_KEY must be at least 32 characters. Currently {len(key)} characters."
            )
        return key

    # Development fallback with warning
    if not key:
        warnings.warn(
            "SECRET_KEY not set - using insecure default for DEVELOPMENT only. "
            "NOT SAFE FOR PRODUCTION",
            UserWarning
        )
        return "dev-only-insecure-key-12345678901234567890"

    return key


def get_cors_origins() -> List[str]:
    """Get CORS origins with production validation"""
    origins_str = os.environ.get('BACKEND_CORS_ORIGINS', '')
    environment = os.environ.get('ENVIRONMENT', 'development')

    if not origins_str:
        return [] if environment == 'production' else ["http://localhost:3000", "http://localhost:8000"]

    origins = [o.strip() for o in origins_str.split(',')]

    if environment == 'production':
        for origin in origins:
            if origin == '*':
                raise ValueError("CORS wildcard '*' is not allowed in production")
            if 'yourdomain' in origin.lower() or 'example' in origin.lower():
                raise ValueError(f"Invalid placeholder domain in production: {origin}")

    return origins


class Settings(BaseSettings):
    """Application settings"""

    # Application
    APP_NAME: str = "FXCM Trading Platform"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = Field(default=False)
    ENVIRONMENT: str = Field(default="development")

    # API
    API_V1_STR: str = "/api/v1"
    BACKEND_CORS_ORIGINS: List[str] = Field(default_factory=get_cors_origins)
    CORS_ALLOW_CREDENTIALS: bool = True

    # Security
    SECRET_KEY: str = Field(default_factory=get_secret_key)
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15  # Reduced from 10080 (7 days) to 15 minutes
    REFRESH_TOKEN_EXPIRE_DAYS: int = 1  # Reduced from 30 to 1 day
    ALGORITHM: str = "HS256"
    
# Database
    DATABASE_URL: str = Field(
        default="postgresql+asyncpg://user:password@localhost:5432/fxcm_trading"
    )
    DATABASE_POOL_SIZE: int = 20
    DATABASE_MAX_OVERFLOW: int = 10

    # Redis
    REDIS_URL: str = Field(default="redis://localhost:6379/0")
    REDIS_CACHE_TTL: int = 300  # 5 minutes

    # FXCM Configuration
    FXCM_URL: str = "www.fxcorporate.com/Hosts.jsp"
    FXCM_CONNECTION_DEMO: str = "Demo"
    FXCM_CONNECTION_REAL: str = "Real"
    FXCM_MAX_CONNECTIONS: int = 50
    FXCM_CONNECTION_TIMEOUT: int = 30
    FXCM_REQUEST_TIMEOUT: int = 60

    # Rate Limiting
    RATE_LIMIT_FREE_DAILY: int = 100
    RATE_LIMIT_BASIC_DAILY: int = 10000
    RATE_LIMIT_PRO_DAILY: int = 100000
    RATE_LIMIT_ENTERPRISE_DAILY: int = -1  # Unlimited

    # Subscription Plans
    PLAN_FREE: str = "free"
    PLAN_BASIC: str = "basic"
    PLAN_PRO: str = "pro"
    PLAN_ENTERPRISE: str = "enterprise"

    # Stripe (Payment Processing)
    STRIPE_SECRET_KEY: Optional[str] = None
    STRIPE_PUBLISHABLE_KEY: Optional[str] = None
    STRIPE_WEBHOOK_SECRET: Optional[str] = None
    STRIPE_PRICE_ID_BASIC: Optional[str] = None
    STRIPE_PRICE_ID_PRO: Optional[str] = None
    STRIPE_PRICE_ID_ENTERPRISE: Optional[str] = None

    # Email (SMTP)
    SMTP_HOST: Optional[str] = None
    SMTP_PORT: int = 587
    SMTP_USER: Optional[str] = None
    SMTP_PASSWORD: Optional[str] = None
    EMAILS_FROM_EMAIL: str = "noreply@yourdomain.com"
    EMAILS_FROM_NAME: str = "FXCM Trading Platform"

    # Logging
    LOG_LEVEL: str = "INFO"

    class Config:
        env_file = ".env"
        case_sensitive = True


@lru_cache()
def get_settings() -> Settings:
    """Get cached settings"""
    return Settings()


settings = get_settings()
