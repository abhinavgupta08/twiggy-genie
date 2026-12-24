"""Twiggy Commerce REST API delegating directly to the shared service layer."""

import asyncio
import json
from typing import AsyncIterator, List, Optional

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.auth.deps import get_current_user
from app.core.config import Settings, get_settings
from app.database.session import get_db
from app.models.base_entities import User
from app.schemas.commerce import (
    AddToCartRequest,
    CancelOrderOutput,
    CartOutput,
    GetMenuOutput,
    OrderOutput,
    PlaceOrderRequest,
    PreviewOrderOutput,
    SearchRestaurantsOutput,
    UpdateCartItemRequest,
)
from app.services import commerce

router = APIRouter(tags=["commerce"])


@router.get("/api/restaurants", response_model=SearchRestaurantsOutput)
def api_search_restaurants(
    city: Optional[str] = Query(default=None),
    cuisine: Optional[str] = Query(default=None),
    diet: Optional[str] = Query(default=None),
    max_budget: Optional[float] = Query(default=None, gt=0),
    min_rating: Optional[float] = Query(default=None, ge=0, le=5),
    max_eta_minutes: Optional[int] = Query(default=None, gt=0),
    open_only: bool = Query(default=True),
    query: Optional[str] = Query(default=None),
    spice_level: Optional[str] = Query(default=None),
    limit: int = Query(default=10, ge=1, le=30),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SearchRestaurantsOutput:
    return commerce.search_restaurants(
        db,
        current_user,
        city=city,
        cuisine=cuisine,
        diet=diet,
        max_budget=max_budget,
        min_rating=min_rating,
        max_eta_minutes=max_eta_minutes,
        open_only=open_only,
        query=query,
        spice_level=spice_level,
        limit=limit,
    )


@router.get("/api/restaurants/{restaurant_id}/menu", response_model=GetMenuOutput)
def api_get_menu(
    restaurant_id: str,
    spice_level: Optional[str] = Query(default=None),
    max_price: Optional[float] = Query(default=None, gt=0),
    only_safe: bool = Query(default=False),
    available_only: bool = Query(default=True),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> GetMenuOutput:
    return commerce.get_menu(
        db,
        current_user,
        restaurant_id=restaurant_id,
        spice_level=spice_level,
        max_price=max_price,
        only_safe=only_safe,
        available_only=available_only,
    )


@router.get("/api/cart", response_model=CartOutput)
def api_view_cart(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> CartOutput:
    return commerce.view_cart(db, current_user, settings)


@router.post("/api/cart/items", response_model=CartOutput)
def api_add_to_cart(
    req: AddToCartRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> CartOutput:
    return commerce.add_to_cart(
        db,
        current_user,
        settings,
        dish_id=req.dish_id,
        quantity=req.quantity,
        replace_cart_if_different_restaurant=req.replace_cart_if_different_restaurant,
    )


@router.patch("/api/cart/items/{dish_id}", response_model=CartOutput)
def api_update_cart_item(
    dish_id: str,
    req: UpdateCartItemRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> CartOutput:
    return commerce.update_cart_item(db, current_user, settings, dish_id=dish_id, quantity=req.quantity)


@router.delete("/api/cart", response_model=CartOutput)
def api_clear_cart(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> CartOutput:
    return commerce.clear_cart(db, current_user, settings)


@router.post("/api/orders/preview", response_model=PreviewOrderOutput)
def api_preview_order(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> PreviewOrderOutput:
    return commerce.preview_order(db, current_user, settings)


@router.post("/api/orders", response_model=OrderOutput)
def api_place_order(
    req: PlaceOrderRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> OrderOutput:
    return commerce.place_order(
        db,
        current_user,
        settings,
        confirmation_id=req.confirmation_id,
        high_value_approved=req.high_value_approved,
        payment_method=req.payment_method,
    )


@router.get("/api/orders", response_model=List[OrderOutput])
def api_list_orders(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> List[OrderOutput]:
    return commerce.list_user_orders(db, current_user, settings)


@router.get("/api/orders/{order_id}", response_model=OrderOutput)
def api_track_order(
    order_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> OrderOutput:
    return commerce.track_order(db, current_user, settings, order_id=order_id)


@router.post("/api/orders/{order_id}/cancel", response_model=CancelOrderOutput)
def api_cancel_order(
    order_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> CancelOrderOutput:
    return commerce.cancel_order(db, current_user, settings, order_id=order_id)


@router.get("/api/orders/{order_id}/stream")
async def api_stream_order_status(
    order_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> StreamingResponse:
    """G3: Live Server-Sent Events (SSE) stream pushing backend order transitions."""

    async def event_gen() -> AsyncIterator[str]:
        last_status = None
        for _ in range(60):
            order = commerce.track_order(db, current_user, settings, order_id=order_id)
            if order.status != last_status:
                last_status = order.status
                yield f"event: status\ndata: {json.dumps(order.model_dump(mode='json'))}\n\n"
            if order.status in {"DELIVERED", "CANCELLED"}:
                break
            await asyncio.sleep(3)

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
    )
