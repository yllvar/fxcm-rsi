"""
Database Models

SQLAlchemy models for the FXCM Trading Platform.
"""

import uuid
from datetime import datetime
from sqlalchemy import Column, String, Integer, Boolean, DateTime, ForeignKey, Text, Float, Enum as SQLEnum
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship
import enum

from app.db.session import Base


class SubscriptionPlan(str, enum.Enum):
    """Subscription plans"""
    FREE = "free"
    BASIC = "basic"
    PRO = "pro"
    ENTERPRISE = "enterprise"


class SubscriptionStatus(str, enum.Enum):
    """Subscription status"""
    ACTIVE = "active"
    CANCELLED = "cancelled"
    PAST_DUE = "past_due"
    TRIALING = "trialing"


class User(Base):
    """User model"""
    __tablename__ = "users"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email = Column(String(255), unique=True, index=True, nullable=False)
    username = Column(String(100), unique=True, index=True, nullable=False)
    hashed_password = Column(String(255), nullable=False)
    full_name = Column(String(255))
    
    # Subscription
    subscription_plan = Column(
        SQLEnum(SubscriptionPlan),
        default=SubscriptionPlan.FREE
    )
    subscription_status = Column(
        SQLEnum(SubscriptionStatus),
        default=SubscriptionStatus.ACTIVE
    )
    subscription_id = Column(String(255))  # Stripe subscription ID
    subscription_start_date = Column(DateTime)
    subscription_end_date = Column(DateTime)
    
    # FXCM Account (optional - for order execution)
    fxcm_account_id = Column(String(255))
    fxcm_account_password = Column(String(255))  # Encrypted
    
    # API Access
    api_key = Column(String(255), unique=True, index=True)
    api_key_created_at = Column(DateTime)
    
    # Limits
    daily_request_limit = Column(Integer, default=100)
    daily_request_count = Column(Integer, default=0)
    last_request_date = Column(DateTime)
    
    # Status
    is_active = Column(Boolean, default=True)
    is_verified = Column(Boolean, default=False)
    is_superuser = Column(Boolean, default=False)
    
    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    last_login = Column(DateTime)
    
    # Relationships
    api_keys = relationship("APIKey", back_populates="user", cascade="all, delete-orphan")
    subscriptions = relationship("SubscriptionHistory", back_populates="user", cascade="all, delete-orphan")
    orders = relationship("Order", back_populates="user", cascade="all, delete-orphan")
    audit_logs = relationship("AuditLog", back_populates="user", cascade="all, delete-orphan")


class APIKey(Base):
    """API Key model for programmatic access"""
    __tablename__ = "api_keys"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    key = Column(String(255), unique=True, index=True, nullable=False)
    name = Column(String(100))
    description = Column(Text)
    
    # Rate limits for this key
    rate_limit_daily = Column(Integer, default=1000)
    
    # Status
    is_active = Column(Boolean, default=True)
    expires_at = Column(DateTime)
    
    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    last_used_at = Column(DateTime)
    
    # Relationships
    user = relationship("User", back_populates="api_keys")


class SubscriptionHistory(Base):
    """Subscription history for billing"""
    __tablename__ = "subscription_history"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    
    plan = Column(SQLEnum(SubscriptionPlan), nullable=False)
    status = Column(SQLEnum(SubscriptionStatus), nullable=False)
    
    # Stripe
    stripe_subscription_id = Column(String(255))
    stripe_customer_id = Column(String(255))
    stripe_invoice_id = Column(String(255))
    
    # Amount
    amount = Column(Float, default=0.0)
    currency = Column(String(3), default="USD")
    
    # Timestamps
    period_start = Column(DateTime)
    period_end = Column(DateTime)
    created_at = Column(DateTime, default=datetime.utcnow)
    
    # Relationships
    user = relationship("User", back_populates="subscriptions")


class Order(Base):
    """Trading order model"""
    __tablename__ = "orders"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    
    # Order details
    order_id = Column(String(255), unique=True, index=True)  # FXCM order ID
    order_type = Column(String(50), nullable=False)  # MARKET, LIMIT, STOP
    side = Column(String(10), nullable=False)  # BUY, SELL
    status = Column(String(50), default="PENDING")  # PENDING, FILLED, CANCELLED, REJECTED
    
    # Instrument
    instrument = Column(String(20), nullable=False)  # EUR/USD, GBP/USD, etc.
    
    # Quantities
    amount = Column(Float, nullable=False)  # Trade size
    filled_amount = Column(Float, default=0.0)
    
    # Prices
    requested_price = Column(Float)  # Price at order creation
    fill_price = Column(Float)  # Actual fill price
    stop_loss = Column(Float)
    take_profit = Column(Float)
    
    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    filled_at = Column(DateTime)
    expires_at = Column(DateTime)
    
    # FXCM response
    fxcm_response = Column(JSONB)
    
    # Relationships
    user = relationship("User", back_populates="orders")


class AuditLog(Base):
    """Audit log for user actions"""
    __tablename__ = "audit_logs"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    
    action = Column(String(100), nullable=False)
    resource = Column(String(100))
    resource_id = Column(String(255))
    
    # Request details
    ip_address = Column(String(45))
    user_agent = Column(Text)
    endpoint = Column(String(255))
    method = Column(String(10))
    
    # Response
    status_code = Column(Integer)
    response_time_ms = Column(Integer)
    
    # Details
    details = Column(JSONB)
    
    # Timestamp
    created_at = Column(DateTime, default=datetime.utcnow)
    
    # Relationships
    user = relationship("User", back_populates="audit_logs")


class MarketDataCache(Base):
    """Cached market data"""
    __tablename__ = "market_data_cache"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    
    instrument = Column(String(20), nullable=False, index=True)
    timeframe = Column(String(10), nullable=False)
    
    # Data
    data = Column(JSONB)
    
    # Metadata
    bar_count = Column(Integer)
    start_date = Column(DateTime)
    end_date = Column(DateTime)
    
    # Cache info
    cached_at = Column(DateTime, default=datetime.utcnow)
    expires_at = Column(DateTime)
    
    # TTL in seconds
    __mapper_args__ = {
        "expires_at": DateTime
    }
