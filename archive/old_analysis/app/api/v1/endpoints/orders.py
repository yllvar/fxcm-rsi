"""
Order Endpoints

Trading order placement, management, and history.
"""

from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc
from uuid import UUID
from typing import List
import uuid

from app.db.session import get_db
from app.schemas.schemas import (
    OrderCreate,
    OrderResponse,
    OrderListResponse,
    OrderSide,
    OrderType,
    OrderStatus
)
from app.services.user_service import UserService
from app.core.security import get_current_active_user
from app.models.user import User, Order

router = APIRouter()


def get_fxcm_service():
    """Get FXCM service"""
    from app.main import app
    return app.state.fxcm_pool


@router.post("/", response_model=OrderResponse, status_code=status.HTTP_201_CREATED)
async def place_order(
    order_data: OrderCreate,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db)
):
    """Place a new trading order"""
    
    # Check subscription status
    if not current_user.subscription_id:
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail="Active subscription required for trading"
        )
    
    # Check if user has FXCM account linked
    if not current_user.fxcm_account_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please link your FXCM account in settings"
        )
    
    # Validate order parameters
    if order_data.amount <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Amount must be positive"
        )
    
    # For now, simulate order placement
    # In production, would use FXCM service
    
    # Create order record
    order = Order(
        user_id=current_user.id,
        order_id=f"ORDER-{uuid.uuid4().hex[:8].upper()}",
        order_type=order_data.order_type.value,
        side=order_data.side.value,
        status=OrderStatus.PENDING.value,
        instrument=order_data.instrument.upper(),
        amount=order_data.amount,
        requested_price=order_data.price,
        stop_loss=order_data.stop_loss,
        take_profit=order_data.take_profit,
        expires_at=order_data.expires_at
    )
    
    db.add(order)
    await db.commit()
    await db.refresh(order)
    
    # Simulate order fill (for demo)
    # In production, would wait for FXCM response
    order.status = OrderStatus.FILLED.value
    order.fill_price = order_data.price or 1.09000
    order.filled_amount = order_data.amount
    
    await db.commit()
    await db.refresh(order)
    
    return order


@router.get("/", response_model=OrderListResponse)
async def get_orders(
    page: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(20, ge=1, le=100, description="Page size"),
    status_filter: str = Query(None, description="Filter by status"),
    instrument: str = Query(None, description="Filter by instrument"),
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db)
):
    """Get user's order history"""
    
    # Build query
    query = select(Order).where(Order.user_id == current_user.id)
    
    # Apply filters
    if status_filter:
        query = query.where(Order.status == status_filter.upper())
    
    if instrument:
        query = query.where(Order.instrument == instrument.upper())
    
    # Order by date descending
    query = query.order_by(desc(Order.created_at))
    
    # Get total count
    from sqlalchemy import func
    count_query = select(func.count()).select_from(query.subquery())
    total = await db.scalar(count_query) or 0
    
    # Apply pagination
    offset = (page - 1) * page_size
    query = query.offset(offset).limit(page_size)
    
    # Execute
    result = await db.execute(query)
    orders = result.scalars().all()
    
    return OrderListResponse(
        orders=orders,
        total=total,
        page=page,
        page_size=page_size
    )


@router.get("/{order_id}", response_model=OrderResponse)
async def get_order(
    order_id: UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db)
):
    """Get specific order details"""
    
    result = await db.execute(
        select(Order).where(
            Order.id == order_id,
            Order.user_id == current_user.id
        )
    )
    order = result.scalar_one_or_none()
    
    if not order:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Order not found"
        )
    
    return order


@router.delete("/{order_id}", status_code=status.HTTP_204_NO_CONTENT)
async def cancel_order(
    order_id: UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db)
):
    """Cancel a pending order"""
    
    result = await db.execute(
        select(Order).where(
            Order.id == order_id,
            Order.user_id == current_user.id
        )
    )
    order = result.scalar_one_or_none()
    
    if not order:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Order not found"
        )
    
    # Only pending orders can be cancelled
    if order.status != OrderStatus.PENDING.value:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot cancel order with status: {order.status}"
        )
    
    # Update status
    order.status = OrderStatus.CANCELLED.value
    await db.commit()
    
    return None


@router.get("/active/list", response_model=OrderListResponse)
async def get_active_orders(
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db)
):
    """Get all active (pending) orders"""
    
    result = await db.execute(
        select(Order)
        .where(
            Order.user_id == current_user.id,
            Order.status == OrderStatus.PENDING.value
        )
        .order_by(desc(Order.created_at))
    )
    orders = result.scalars().all()
    
    return OrderListResponse(
        orders=orders,
        total=len(orders),
        page=1,
        page_size=len(orders)
    )
