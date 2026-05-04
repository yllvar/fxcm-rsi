"""
User Endpoints

User profile and API key management.
"""

from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from uuid import UUID
from typing import List

from app.db.session import get_db
from app.schemas.schemas import (
    UserResponse,
    UserUpdate,
    APIKeyCreate,
    APIKeyResponse,
    UsageStats,
    DashboardStats
)
from app.services.user_service import UserService
from app.core.security import get_current_active_user
from app.models.user import User, APIKey

router = APIRouter()


@router.get("/me", response_model=UserResponse)
async def get_profile(
    current_user: User = Depends(get_current_active_user)
):
    """Get current user profile"""
    return current_user


@router.patch("/me", response_model=UserResponse)
async def update_profile(
    user_data: UserUpdate,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db)
):
    """Update user profile"""
    user_service = UserService(db)
    
    # Check email uniqueness if changing
    if user_data.email and user_data.email != current_user.email:
        existing = await user_service.get_user_by_email(user_data.email)
        if existing:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Email already in use"
            )
    
    # Check username uniqueness if changing
    if user_data.username and user_data.username != current_user.username:
        existing = await user_service.get_user_by_username(user_data.username)
        if existing:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Username already in use"
            )
    
    # Update user
    update_data = user_data.model_dump(exclude_unset=True)
    user = await user_service.update_user(
        str(current_user.id),
        **update_data
    )
    
    if not user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Failed to update profile"
        )
    
    return user


@router.get("/me/api-keys", response_model=List[APIKeyResponse])
async def get_api_keys(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db)
):
    """Get user's API keys"""
    
    result = await db.execute(
        select(APIKey)
        .where(APIKey.user_id == current_user.id)
        .order_by(APIKey.created_at.desc())
    )
    keys = result.scalars().all()
    
    return keys


@router.post("/me/api-keys", response_model=APIKeyResponse)
async def create_api_key(
    key_data: APIKeyCreate,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db)
):
    """Create new API key"""
    
    # Generate key
    import secrets
    key = f"fxcm_{secrets.token_urlsafe(32)}"
    
    api_key = APIKey(
        user_id=current_user.id,
        key=key,
        name=key_data.name,
        description=key_data.description,
        rate_limit_daily=key_data.rate_limit_daily,
        expires_at=key_data.expires_at
    )
    
    db.add(api_key)
    await db.commit()
    await db.refresh(api_key)
    
    # Set the key as user's current key
    current_user.api_key = key
    current_user.api_key_created_at = api_key.created_at
    await db.commit()
    
    # Return with full key (only shown once)
    return APIKeyResponse(
        id=api_key.id,
        key=key,  # Only shown on creation!
        name=api_key.name,
        description=api_key.description,
        rate_limit_daily=api_key.rate_limit_daily,
        is_active=api_key.is_active,
        expires_at=api_key.expires_at,
        created_at=api_key.created_at,
        last_used_at=api_key.last_used_at
    )


@router.delete("/me/api-keys/{key_id}")
async def revoke_api_key(
    key_id: UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db)
):
    """Revoke an API key"""
    
    result = await db.execute(
        select(APIKey).where(
            APIKey.id == key_id,
            APIKey.user_id == current_user.id
        )
    )
    api_key = result.scalar_one_or_none()
    
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="API key not found"
        )
    
    # Revoke key
    api_key.is_active = False
    await db.commit()
    
    return {"message": "API key revoked"}


@router.post("/me/api-keys/regenerate")
async def regenerate_api_key(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db)
):
    """Regenerate user's API key"""
    
    user_service = UserService(db)
    new_key = await user_service.regenerate_api_key(str(current_user.id))
    
    if not new_key:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Failed to regenerate API key"
        )
    
    return {
        "api_key": new_key,
        "message": "API key regenerated. This is the only time you'll see this key!"
    }


@router.get("/me/usage", response_model=UsageStats)
async def get_usage_stats(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db)
):
    """Get user's API usage statistics"""
    
    # Get today's request count
    from datetime import datetime, timedelta
    today = datetime.utcnow().date()
    
    daily_requests = current_user.daily_request_count or 0
    
    # Reset if new day
    if current_user.last_request_date:
        if current_user.last_request_date.date() != today:
            daily_requests = 0
    
    # Count orders today
    orders_result = await db.execute(
        select(APIKey)
        .where(APIKey.user_id == current_user.id)
    )
    
    return UsageStats(
        user_id=current_user.id,
        daily_requests=daily_requests,
        daily_limit=current_user.daily_request_limit or 100,
        monthly_requests=daily_requests * 30,  # Estimate
        monthly_limit=current_user.daily_request_limit * 30 or 3000,
        orders_today=0,  # Would query orders table
        subscription_plan=current_user.subscription_plan
    )


@router.get("/me/dashboard", response_model=DashboardStats)
async def get_dashboard(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db)
):
    """Get dashboard with overview"""
    
    from app.schemas.schemas import UserWithStats
    from sqlalchemy import select, desc
    
    # Get recent orders
    orders_result = await db.execute(
        select(current_user.__class__)
        .where(current_user.__class__.user_id == current_user.id)
        .order_by(desc("created_at"))
        .limit(5)
    )
    
    from app.models.user import Order
    recent_orders_result = await db.execute(
        select(Order)
        .where(Order.user_id == current_user.id)
        .order_by(desc(Order.created_at))
        .limit(5)
    )
    recent_orders = recent_orders_result.scalars().all()
    
    return DashboardStats(
        user=UserWithStats(
            id=current_user.id,
            email=current_user.email,
            username=current_user.username,
            subscription_plan=current_user.subscription_plan,
            subscription_status=current_user.subscription_status,
            is_active=current_user.is_active,
            is_verified=current_user.is_verified,
            created_at=current_user.created_at,
            last_login=current_user.last_login,
            daily_request_count=current_user.daily_request_count or 0,
            daily_request_limit=current_user.daily_request_limit or 100,
            orders_count=0
        ),
        usage=UsageStats(
            user_id=current_user.id,
            daily_requests=current_user.daily_request_count or 0,
            daily_limit=current_user.daily_request_limit or 100,
            monthly_requests=0,
            monthly_limit=0,
            orders_today=0,
            subscription_plan=current_user.subscription_plan
        ),
        recent_orders=recent_orders,
        subscription=None
    )
