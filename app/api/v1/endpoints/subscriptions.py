"""
Subscription Endpoints

Subscription management and billing.
"""

import os
import uuid
import logging
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.schemas.schemas import (
    SubscriptionCreate,
    SubscriptionResponse,
    SubscriptionPlanResponse,
    SubscriptionPlan
)
from app.services.user_service import UserService
from app.core.security import get_current_active_user
from app.models.user import User, SubscriptionPlan as PlanEnum, SubscriptionStatus
from app.core.config import settings

router = APIRouter()
logger = logging.getLogger(__name__)


# Subscription plans configuration
SUBSCRIPTION_PLANS = {
    SubscriptionPlan.FREE: SubscriptionPlanResponse(
        plan=SubscriptionPlan.FREE,
        name="Free",
        description="Perfect for testing and learning",
        price_monthly=0.0,
        price_yearly=0.0,
        features=[
            "100 API requests per day",
            "Historical data (limited)",
            "1 instrument monitoring",
            "Basic support"
        ],
        limits={
            "daily_requests": 100,
            "instruments": 1,
            "historical_bars": 100,
            "real_time": False
        }
    ),
    SubscriptionPlan.BASIC: SubscriptionPlanResponse(
        plan=SubscriptionPlan.BASIC,
        name="Basic",
        description="For individual traders",
        price_monthly=29.0,
        price_yearly=290.0,
        features=[
            "10,000 API requests per day",
            "Full historical data",
            "10 instrument monitoring",
            "Real-time quotes",
            "Email support"
        ],
        limits={
            "daily_requests": 10000,
            "instruments": 10,
            "historical_bars": 10000,
            "real_time": True
        }
    ),
    SubscriptionPlan.PRO: SubscriptionPlanResponse(
        plan=SubscriptionPlan.PRO,
        name="Pro",
        description="For professional traders",
        price_monthly=99.0,
        price_yearly=990.0,
        features=[
            "100,000 API requests per day",
            "Unlimited historical data",
            "Unlimited instruments",
            "Real-time quotes",
            "Order execution",
            "Priority support"
        ],
        limits={
            "daily_requests": 100000,
            "instruments": -1,
            "historical_bars": -1,
            "real_time": True
        }
    ),
    SubscriptionPlan.ENTERPRISE: SubscriptionPlanResponse(
        plan=SubscriptionPlan.ENTERPRISE,
        name="Enterprise",
        description="For trading firms",
        price_monthly=299.0,
        price_yearly=2990.0,
        features=[
            "Unlimited API requests",
            "Dedicated connection",
            "Custom integrations",
            "SLA guarantee",
            "24/7 phone support"
        ],
        limits={
            "daily_requests": -1,
            "instruments": -1,
            "historical_bars": -1,
            "real_time": True
        }
    )
}


@router.get("/plans", response_model=dict)
async def get_subscription_plans():
    """Get available subscription plans"""
    return SUBSCRIPTION_PLANS


@router.get("/current", response_model=SubscriptionResponse)
async def get_current_subscription(
    current_user: User = Depends(get_current_active_user)
):
    """Get current subscription status"""
    
    return SubscriptionResponse(
        id=current_user.id,
        plan=current_user.subscription_plan,
        status=current_user.subscription_status,
        subscription_start_date=current_user.subscription_start_date,
        subscription_end_date=current_user.subscription_end_date
    )


@router.post("/", response_model=SubscriptionResponse)
async def create_subscription(
    subscription_data: SubscriptionCreate,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db)
):
    """Subscribe to a plan (requires payment confirmation)"""

    # Only allow free plan in development without payment
    from app.core.config import settings

    if subscription_data.plan != SubscriptionPlan.FREE:
        # Check for payment confirmation
        if not subscription_data.payment_confirmation_code:
            raise HTTPException(
                status_code=status.HTTP_402_PAYMENT_REQUIRED,
                detail="Payment confirmation required for paid plans. "
                       "Contact support to obtain payment code."
            )

        # Validate payment confirmation code
        # In production, this would verify against Stripe webhook
        VALID_PAYMENT_CODES = os.environ.get('VALID_PAYMENT_CODES', '').split(',')

        # Development mode: allow test codes
        if settings.ENVIRONMENT != 'production':
            # Allow specific test codes for development
            TEST_CODES = ['TEST_PAYMENT_123', 'DEV_PAYMENT_456']
            valid_codes = TEST_CODES + [c.strip() for c in VALID_PAYMENT_CODES if c.strip()]
        else:
            valid_codes = [c.strip() for c in VALID_PAYMENT_CODES if c.strip()]

        if subscription_data.payment_confirmation_code not in valid_codes:
            # Log potential fraud attempt
            logger.warning(
                f"Invalid payment code attempt by user {current_user.id} "
                f"for plan {subscription_data.plan}"
            )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid payment confirmation code"
            )

    user_service = UserService(db)

    # Update user subscription with payment validation
    user = await user_service.update_subscription(
        str(current_user.id),
        subscription_data.plan,
        subscription_id=f"sub_{uuid.uuid4().hex[:12]}"
    )

    if not user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Failed to create subscription"
        )

    return SubscriptionResponse(
        id=user.id,
        plan=user.subscription_plan,
        status=user.subscription_status,
        subscription_start_date=user.subscription_start_date,
        subscription_end_date=user.subscription_end_date
    )


@router.post("/cancel")
async def cancel_subscription(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db)
):
    """Cancel current subscription"""
    
    if current_user.subscription_plan == SubscriptionPlan.FREE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot cancel free plan"
        )
    
    # In production, would cancel Stripe subscription
    user_service = UserService(db)
    
    # Downgrade to free
    await user_service.update_subscription(
        str(current_user.id),
        SubscriptionPlan.FREE,
        subscription_id=None
    )
    
    return {"message": "Subscription cancelled successfully"}


# Import uuid for the subscription ID
import uuid
