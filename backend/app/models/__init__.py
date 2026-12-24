"""Expose all SQLAlchemy models for Alembic metadata discovery."""

from app.models.base_entities import Address, AuthToken, EvaluationRun, User, UserProfile
from app.models.commerce import (
    Cart,
    CartItem,
    ConversationSession,
    Dish,
    Order,
    OrderConfirmation,
    OrderItem,
    OrderStatusHistory,
    Restaurant,
)

__all__ = [
    "User",
    "UserProfile",
    "Address",
    "AuthToken",
    "EvaluationRun",
    "Restaurant",
    "Dish",
    "Cart",
    "CartItem",
    "OrderConfirmation",
    "Order",
    "OrderItem",
    "OrderStatusHistory",
    "ConversationSession",
]
