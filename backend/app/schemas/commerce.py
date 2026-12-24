"""Typed Pydantic schemas shared by the Commerce REST API and all 8 MCP tools."""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field


# --- Restaurants & Search ---
class RestaurantSummary(BaseModel):
    restaurant_id: str
    name: str
    city: str
    area: str
    cuisine: str
    rating: float
    is_pure_veg: bool
    is_open: bool
    avg_prep_time_min: int
    delivery_fee: float
    eta_minutes: int
    eta_method: str
    distance_km: Optional[float] = None
    min_matching_dish_price: Optional[float] = None
    description: str
    data_source: str


class SearchRestaurantsOutput(BaseModel):
    restaurants: List[RestaurantSummary]
    total_found: int
    applied_diet_filter: str
    applied_allergen_exclusions: List[str]
    city_filter: Optional[str] = None
    data_source: str = "mixed"


# --- Menus & Dishes ---
class DishOutput(BaseModel):
    dish_id: str
    restaurant_id: str
    name: str
    description: str
    category: str
    price: float
    diet_type: str
    is_jain_friendly: Optional[bool] = None
    spice_level: str
    allergens: Optional[List[str]] = None
    allergens_verified: bool
    prep_time_min: int
    is_available: bool
    safe_for_user: bool
    safety_note: Optional[str] = None


class GetMenuOutput(BaseModel):
    restaurant_id: str
    restaurant_name: str
    is_open: bool
    cuisine: str
    rating: float
    delivery_fee: float
    description: str
    dishes: List[DishOutput]
    total_dishes: int


# --- Cart ---
class CartItemOutput(BaseModel):
    dish_id: str
    dish_name: str
    quantity: int
    unit_price: float
    line_total: float
    diet_type: str
    is_jain_friendly: Optional[bool] = None
    allergens: Optional[List[str]] = None
    spice_level: str
    is_available: bool


class CartOutput(BaseModel):
    cart_id: str
    cart_version: int
    restaurant_id: Optional[str] = None
    restaurant_name: Optional[str] = None
    restaurant_is_open: Optional[bool] = None
    items: List[CartItemOutput]
    subtotal: float
    delivery_fee: float
    taxes: float
    total_amount: float
    requires_high_value_approval: bool
    warnings: List[str] = Field(default_factory=list)


class AddToCartRequest(BaseModel):
    dish_id: str = Field(min_length=1, max_length=80)
    quantity: int = Field(default=1, ge=1, le=20)
    replace_cart_if_different_restaurant: bool = False


class UpdateCartItemRequest(BaseModel):
    quantity: int = Field(ge=0, le=20)


# --- Confirmation & Orders ---
class PreviewOrderOutput(BaseModel):
    confirmation_id: str
    expires_at: datetime
    cart_version: int
    restaurant_id: str
    restaurant_name: str
    items: List[CartItemOutput]
    subtotal: float
    delivery_fee: float
    taxes: float
    total_amount: float
    estimated_delivery_minutes: int
    eta_method: str
    requires_high_value_approval: bool
    high_value_threshold_inr: float
    warnings: List[str] = Field(default_factory=list)
    message: str


class PlaceOrderRequest(BaseModel):
    confirmation_id: str = Field(min_length=1, max_length=200)
    high_value_approved: bool = False
    payment_method: str = Field(default="COD", max_length=40)


class OrderStatusEventOutput(BaseModel):
    status: str
    note: str
    changed_at: datetime


class OrderItemOutput(BaseModel):
    dish_id: str
    dish_name: str
    quantity: int
    unit_price: float
    line_total: float


class OrderOutput(BaseModel):
    order_id: str
    restaurant_id: str
    restaurant_name: str
    status: str
    items: List[OrderItemOutput]
    subtotal: float
    delivery_fee: float
    taxes: float
    total_amount: float
    high_value_approved: bool
    payment_method: str = "COD"
    estimated_delivery_minutes: int
    eta_method: str
    placed_at: datetime
    updated_at: datetime
    cancelled_at: Optional[datetime] = None
    history: List[OrderStatusEventOutput] = Field(default_factory=list)


class CancelOrderOutput(BaseModel):
    order_id: str
    status: str
    cancelled_at: datetime
    message: str
