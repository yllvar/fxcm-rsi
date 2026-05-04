"""
User Service

Business logic for user management.
"""

from typing import Optional, List
from uuid import UUID
import uuid
import secrets
from datetime import datetime, timedelta

from sqlalchemy import select, and_, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User, APIKey, SubscriptionPlan, SubscriptionStatus
from app.core.security import (
    verify_password,
    get_password_hash,
    create_access_token,
    create_refresh_token,
    decode_token
)


class UserService:
    """Service for user operations"""
    
    def __init__(self, db: AsyncSession):
        self.db = db
    
    async def get_user_by_id(self, user_id: str) -> Optional[User]:
        """Get user by ID"""
        result = await self.db.execute(
            select(User).where(User.id == uuid.UUID(user_id))
        )
        return result.scalar_one_or_none()
    
    async def get_user_by_email(self, email: str) -> Optional[User]:
        """Get user by email"""
        result = await self.db.execute(
            select(User).where(User.email == email)
        )
        return result.scalar_one_or_none()
    
    async def get_user_by_username(self, username: str) -> Optional[User]:
        """Get user by username"""
        result = await self.db.execute(
            select(User).where(User.username == username)
        )
        return result.scalar_one_or_none()
    
    async def create_user(
        self,
        email: str,
        username: str,
        password: str,
        full_name: Optional[str] = None
    ) -> User:
        """Create new user"""
        hashed_password = get_password_hash(password)
        
        user = User(
            email=email,
            username=username,
            hashed_password=hashed_password,
            full_name=full_name,
            subscription_plan=SubscriptionPlan.FREE,
            subscription_status=SubscriptionStatus.ACTIVE,
            daily_request_limit=100,
            api_key=self._generate_api_key()
        )
        
        self.db.add(user)
        await self.db.commit()
        await self.db.refresh(user)
        
        return user
    
    async def authenticate_user(self, email: str, password: str) -> Optional[User]:
        """Authenticate user by email and password"""
        user = await self.get_user_by_email(email)
        
        if not user:
            return None
        
        if not verify_password(password, user.hashed_password):
            return None
        
        # Update last login
        user.last_login = datetime.utcnow()
        await self.db.commit()
        
        return user
    
    async def update_user(
        self,
        user_id: str,
        **kwargs
    ) -> Optional[User]:
        """Update user"""
        user = await self.get_user_by_id(user_id)
        
        if not user:
            return None
        
        for key, value in kwargs.items():
            if hasattr(user, key) and value is not None:
                setattr(user, key, value)
        
        user.updated_at = datetime.utcnow()
        await self.db.commit()
        await self.db.refresh(user)
        
        return user
    
    async def change_password(
        self,
        user_id: str,
        current_password: str,
        new_password: str
    ) -> bool:
        """Change user password"""
        user = await self.get_user_by_id(user_id)
        
        if not user:
            return False
        
        if not verify_password(current_password, user.hashed_password):
            return False
        
        user.hashed_password = get_password_hash(new_password)
        user.updated_at = datetime.utcnow()
        await self.db.commit()
        
        return True
    
    async def regenerate_api_key(self, user_id: str) -> Optional[str]:
        """Regenerate user API key"""
        user = await self.get_user_by_id(user_id)
        
        if not user:
            return None
        
        user.api_key = self._generate_api_key()
        user.api_key_created_at = datetime.utcnow()
        user.updated_at = datetime.utcnow()
        await self.db.commit()
        
        return user.api_key
    
    def _generate_api_key(self) -> str:
        """Generate random API key"""
        return f"fxcm_{secrets.token_urlsafe(32)}"
    
    async def update_subscription(
        self,
        user_id: str,
        plan: SubscriptionPlan,
        subscription_id: Optional[str] = None
    ) -> Optional[User]:
        """Update user subscription"""
        user = await self.get_user_by_id(user_id)
        
        if not user:
            return None
        
        user.subscription_plan = plan
        user.subscription_id = subscription_id
        user.subscription_status = SubscriptionStatus.ACTIVE
        user.subscription_start_date = datetime.utcnow()
        
        # Set limits based on plan
        limits = {
            SubscriptionPlan.FREE: 100,
            SubscriptionPlan.BASIC: 10000,
            SubscriptionPlan.PRO: 100000,
            SubscriptionPlan.ENTERPRISE: -1  # Unlimited
        }
        user.daily_request_limit = limits.get(plan, 100)
        
        await self.db.commit()
        await self.db.refresh(user)
        
        return user
    
    async def increment_request_count(self, user_id: str) -> int:
        """Increment daily request count"""
        user = await self.get_user_by_id(user_id)
        
        if not user:
            return 0
        
        today = datetime.utcnow().date()
        
        if user.last_request_date and user.last_request_date.date() == today:
            user.daily_request_count += 1
        else:
            user.daily_request_count = 1
        
        user.last_request_date = datetime.utcnow()
        await self.db.commit()
        
        return user.daily_request_count
    
    async def check_rate_limit(self, user_id: str) -> bool:
        """Check if user has exceeded rate limit"""
        user = await self.get_user_by_id(user_id)
        
        if not user:
            return False
        
        today = datetime.utcnow().date()
        
        # Reset count if new day
        if user.last_request_date and user.last_request_date.date() != today:
            user.daily_request_count = 0
        
        # Check limit
        if user.daily_request_limit == -1:  # Unlimited
            return True
        
        return user.daily_request_count < user.daily_request_limit


class AuthService:
    """Service for authentication operations"""
    
    def __init__(self, db: AsyncSession = None):
        self.db = db
    
    async def validate_api_key(self, api_key: str) -> Optional[User]:
        """Validate API key and return user"""
        if not self.db:
            return None
        
        result = await self.db.execute(
            select(User).where(User.api_key == api_key)
        )
        user = result.scalar_one_or_none()
        
        if user and user.is_active:
            return user
        
        return None
    
    async def create_token_pair(self, user_id: str) -> dict:
        """Create access and refresh token pair"""
        access_token = create_access_token(data={"sub": user_id})
        refresh_token = create_refresh_token(data={"sub": user_id})
        
        return {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "token_type": "bearer",
            "expires_in": 7 * 24 * 60 * 60  # 7 days
        }
    
    async def refresh_access_token(self, refresh_token: str) -> Optional[dict]:
        """Refresh access token using refresh token"""
        payload = decode_token(refresh_token)
        
        if not payload or payload.get("type") != "refresh":
            return None
        
        user_id = payload.get("sub")
        if not user_id:
            return None
        
        # Create new token pair
        return await self.create_token_pair(user_id)
