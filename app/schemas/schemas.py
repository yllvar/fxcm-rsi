"""
Pydantic Schemas

Request and response models for the API.
"""

from typing import Optional, List, Any
from datetime import datetime
from pydantic import BaseModel, EmailStr, Field, validator
from uuid import UUID
from enum import Enum


# Enums
class SubscriptionPlan(str, Enum):
    FREE = "free"
    BASIC = "basic"
    PRO = "pro"
    ENTERPRISE = "enterprise"


class SubscriptionStatus(str, Enum):
    ACTIVE = "active"
    CANCELLED = "cancelled"
    PAST_DUE = "past_due"
    TRIALING = "trialing"


class OrderType(str, Enum):
    MARKET = "MARKET"
    LIMIT = "LIMIT"
    STOP = "STOP"
    STOP_LIMIT = "STOP_LIMIT"


class OrderSide(str, Enum):
    BUY = "BUY"
    SELL = "SELL"


class OrderStatus(str, Enum):
    PENDING = "PENDING"
    FILLED = "FILLED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"


# User Schemas
class UserBase(BaseModel):
    email: EmailStr
    username: str = Field(..., min_length=3, max_length=100)


class UserCreate(UserBase):
    password: str = Field(..., min_length=8)
    full_name: Optional[str] = None


class UserUpdate(BaseModel):
    email: Optional[EmailStr] = None
    username: Optional[str] = Field(None, min_length=3, max_length=100)
    full_name: Optional[str] = None
    password: Optional[str] = Field(None, min_length=8)


class UserResponse(UserBase):
    id: UUID
    subscription_plan: SubscriptionPlan
    subscription_status: SubscriptionStatus
    is_active: bool
    is_verified: bool
    created_at: datetime
    last_login: Optional[datetime]

    class Config:
        from_attributes = True


class UserWithStats(UserResponse):
    daily_request_count: int
    daily_request_limit: int
    orders_count: int


# Auth Schemas
class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserResponse


class RefreshTokenRequest(BaseModel):
    refresh_token: str


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str = Field(..., min_length=8)


# API Key Schemas
class APIKeyCreate(BaseModel):
    name: str = Field(..., max_length=100)
    description: Optional[str] = None
    rate_limit_daily: int = Field(default=1000, ge=100, le=100000)
    expires_at: Optional[datetime] = None


class APIKeyResponse(BaseModel):
    id: UUID
    key: str  # Only shown on creation
    name: str
    description: Optional[str]
    rate_limit_daily: int
    is_active: bool
    expires_at: Optional[datetime]
    created_at: datetime
    last_used_at: Optional[datetime]

    class Config:
        from_attributes = True


# Subscription Schemas
class SubscriptionPlanResponse(BaseModel):
    plan: SubscriptionPlan
    name: str
    description: str
    price_monthly: float
    price_yearly: float
    features: List[str]
    limits: dict


class SubscriptionCreate(BaseModel):
    plan: SubscriptionPlan
    stripe_payment_method_id: Optional[str] = None
    payment_confirmation_code: Optional[str] = None


class SubscriptionResponse(BaseModel):
    id: UUID
    plan: SubscriptionPlan
    status: SubscriptionStatus
    subscription_start_date: Optional[datetime]
    subscription_end_date: Optional[datetime]

    class Config:
        from_attributes = True


# Market Data Schemas
class HistoricalDataRequest(BaseModel):
    instrument: str = Field(..., pattern=r"^[A-Z]{3}/[A-Z]{3}$")
    period: str = Field(..., pattern=r"^(m1|m5|m15|m30|H1|H4|D1|W1)$")
    number: int = Field(default=100, ge=1, le=10000)
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None


class OHLCBar(BaseModel):
    Date: datetime
    BidOpen: float
    BidHigh: float
    BidLow: float
    BidClose: float
    Volume: int


class HistoricalDataResponse(BaseModel):
    instrument: str
    period: str
    bars: List[OHLCBar]
    bar_count: int
    oldest_date: datetime
    newest_date: datetime
    cached: bool = False


class InstrumentInfo(BaseModel):
    instrument: str
    description: str
    category: str
    pip_size: float
    min_trade_amount: float
    max_trade_amount: float


class InstrumentListResponse(BaseModel):
    instruments: List[InstrumentInfo]
    total: int


class CurrentQuote(BaseModel):
    instrument: str
    bid: float
    ask: float
    spread: float
    timestamp: datetime


# Order Schemas
class OrderCreate(BaseModel):
    instrument: str = Field(..., pattern=r"^[A-Z]{3}/[A-Z]{3}$")
    order_type: OrderType
    side: OrderSide
    amount: float = Field(..., gt=0)
    price: Optional[float] = None
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None
    expires_at: Optional[datetime] = None

    @validator('price')
    def validate_price(cls, v, values):
        if values.get('order_type') in [OrderType.LIMIT, OrderType.STOP_LIMIT] and v is None:
            raise ValueError('Price required for LIMIT and STOP_LIMIT orders')
        return v


class OrderResponse(BaseModel):
    id: UUID
    order_id: Optional[str]
    order_type: OrderType
    side: OrderSide
    status: OrderStatus
    instrument: str
    amount: float
    filled_amount: float
    requested_price: Optional[float]
    fill_price: Optional[float]
    stop_loss: Optional[float]
    take_profit: Optional[float]
    created_at: datetime
    updated_at: datetime
    filled_at: Optional[datetime]

    class Config:
        from_attributes = True


class OrderListResponse(BaseModel):
    orders: List[OrderResponse]
    total: int
    page: int
    page_size: int


# WebSocket Schemas
class WebSocketSubscribe(BaseModel):
    instruments: List[str] = Field(..., min_items=1, max_items=10)
    subscriptions: List[str] = Field(default=["quotes"])


class WebSocketMessage(BaseModel):
    type: str
    data: Any
    timestamp: datetime


# Analytics Schemas
class UsageStats(BaseModel):
    user_id: UUID
    daily_requests: int
    daily_limit: int
    monthly_requests: int
    monthly_limit: int
    orders_today: int
    subscription_plan: SubscriptionPlan


class DashboardStats(BaseModel):
    user: UserWithStats
    usage: UsageStats
    recent_orders: List[OrderResponse]
    subscription: Optional[SubscriptionResponse]


# Error Schemas
class ErrorDetail(BaseModel):
    detail: str
    code: Optional[str] = None
    field: Optional[str] = None


class ValidationError(ErrorDetail):
    pass


# Health Check
class HealthResponse(BaseModel):
    status: str
    database: str
    fxcm_pool: str
    timestamp: float
