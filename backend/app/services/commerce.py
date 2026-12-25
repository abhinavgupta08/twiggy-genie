"""Shared commerce, guardrail, confirmation, and order services.

Used identically by both REST endpoints (`/api/*`) and the 8 MCP tools (`/mcp`).
All security invariants (ownership, diet, allergens, closed restaurants, price
checks, single-use confirmation IDs, > ₹2,000 approval) are enforced here.
"""

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import List, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.core.config import Settings
from app.core.errors import (
    ConfirmationError,
    ConflictError,
    ForbiddenError,
    GuardrailViolationError,
    HighValueApprovalRequiredError,
    NotFoundError,
    RestaurantClosedError,
    ValidationDomainError,
)
from app.models.base_entities import User
from app.models.commerce import (
    Cart,
    CartItem,
    Dish,
    Order,
    OrderConfirmation,
    OrderItem,
    OrderStatusHistory,
    Restaurant,
)
from app.schemas.commerce import (
    CancelOrderOutput,
    CartItemOutput,
    CartOutput,
    DishOutput,
    GetMenuOutput,
    OrderItemOutput,
    OrderOutput,
    OrderStatusEventOutput,
    PreviewOrderOutput,
    RestaurantSummary,
    SearchRestaurantsOutput,
)
from app.services.confirmation import (
    canonical_cart_snapshot,
    confirmation_expiry,
    generate_confirmation_id,
    hash_cart_snapshot,
    hash_confirmation_id,
    is_expired,
)
from app.services.eta import calculate_eta
from app.services.guardrails import (
    DishSafetyInput,
    check_allergen_safety,
    check_diet_compatibility,
    enforce_dish_guardrails,
    neutralize_untrusted_text,
    requires_high_value_approval,
)
from app.services.order_lifecycle import can_cancel, compute_due_transitions

TAX_RATE = Decimal("0.05")  # 5% restaurant GST


def _round_money(value: float | Decimal) -> float:
    return float(Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _dish_safety(dish: Dish) -> DishSafetyInput:
    return DishSafetyInput(
        dish_id=dish.id,
        dish_name=dish.name,
        diet_type=dish.diet_type,
        is_jain_friendly=dish.is_jain_friendly,
        allergens=dish.allergens,
        allergens_verified=dish.allergens_verified,
    )


def _user_coords(user: User) -> Tuple[Optional[float], Optional[float]]:
    if not user.addresses:
        return None, None
    addr = next((a for a in user.addresses if a.is_default), user.addresses[0])
    return addr.latitude, addr.longitude


def _supports_for_update(db: Session) -> bool:
    return db.bind is not None and db.bind.dialect.name == "postgresql"


def _compute_totals(items: List[CartItemOutput], delivery_fee: float) -> Tuple[float, float, float, float]:
    subtotal = _round_money(sum(Decimal(str(i.line_total)) for i in items))
    fee = _round_money(delivery_fee) if items else 0.0
    taxes = _round_money(Decimal(str(subtotal)) * TAX_RATE) if items else 0.0
    total = _round_money(Decimal(str(subtotal)) + Decimal(str(fee)) + Decimal(str(taxes)))
    return subtotal, fee, taxes, total


# ---------------------------------------------------------------------------
# 1. Search Restaurants
# ---------------------------------------------------------------------------
def search_restaurants(
    db: Session,
    user: User,
    *,
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    diet: Optional[str] = None,
    max_budget: Optional[float] = None,
    min_rating: Optional[float] = None,
    max_eta_minutes: Optional[int] = None,
    open_only: bool = True,
    query: Optional[str] = None,
    spice_level: Optional[str] = None,
    limit: int = 10,
) -> SearchRestaurantsOutput:
    profile = user.profile
    effective_diet = (diet or profile.diet).strip().lower()
    # Never allow a weaker diet filter than the user's strict profile
    strictness = {"jain": 4, "veg": 3, "eggetarian": 2, "nonveg": 1}
    if strictness.get(effective_diet, 0) < strictness.get(profile.diet, 0):
        effective_diet = profile.diet

    effective_city = (city if city is not None else profile.city).strip()
    user_lat, user_lon = _user_coords(user)

    stmt = select(Restaurant)
    if effective_city:
        stmt = stmt.where(func.lower(Restaurant.city) == effective_city.lower())
    if cuisine:
        stmt = stmt.where(func.lower(Restaurant.cuisine).contains(cuisine.strip().lower()))
    if min_rating is not None:
        stmt = stmt.where(Restaurant.rating >= float(min_rating))
    if open_only:
        stmt = stmt.where(Restaurant.is_open.is_(True))

    restaurants = list(db.scalars(stmt).all())
    if not restaurants:
        return SearchRestaurantsOutput(
            restaurants=[],
            total_found=0,
            applied_diet_filter=effective_diet,
            applied_allergen_exclusions=list(profile.allergens or []),
            city_filter=effective_city or None,
            data_source="none",
        )

    rest_ids = [r.id for r in restaurants]
    dish_stmt = select(Dish).where(Dish.restaurant_id.in_(rest_ids), Dish.is_available.is_(True))
    dishes_by_rest: dict[str, List[Dish]] = {rid: [] for rid in rest_ids}
    for dish in db.scalars(dish_stmt).all():
        dishes_by_rest[dish.restaurant_id].append(dish)

    q_lower = query.strip().lower() if query else None
    spice_raw = spice_level.strip().lower() if spice_level else None
    spice_aliases = {
        "hot": "spicy",
        "very spicy": "spicy",
        "extra spicy": "spicy",
        "fiery": "spicy",
        "low": "mild",
        "not spicy": "mild",
        "light": "mild",
        "moderate": "medium",
    }
    spice_lower = spice_aliases.get(spice_raw, spice_raw) if spice_raw else None
    budget_cap = float(max_budget) if max_budget is not None else None

    results: List[RestaurantSummary] = []
    sources: set[str] = set()
    for rest in restaurants:
        safe_dishes: List[Dish] = []
        for dish in dishes_by_rest.get(rest.id, []):
            diet_ok, _ = check_diet_compatibility(effective_diet, _dish_safety(dish))
            allergen_ok, _ = check_allergen_safety(profile.allergens or [], _dish_safety(dish))
            if not (diet_ok and allergen_ok):
                continue
            if spice_lower and dish.spice_level.lower() != spice_lower:
                continue
            if budget_cap is not None and dish.price > budget_cap:
                continue
            if q_lower:
                in_rest = q_lower in rest.name.lower() or q_lower in rest.cuisine.lower() or q_lower in rest.area.lower()
                in_dish = q_lower in dish.name.lower() or q_lower in dish.category.lower()
                if not (in_rest or in_dish):
                    continue
            safe_dishes.append(dish)

        if not safe_dishes:
            continue

        min_prep = min(d.prep_time_min for d in safe_dishes)
        eta = calculate_eta(
            prep_time_minutes=min_prep,
            restaurant_lat=rest.latitude,
            restaurant_lon=rest.longitude,
            user_lat=user_lat,
            user_lon=user_lon,
            fallback_seed=rest.id,
        )
        if max_eta_minutes is not None and eta.total_eta_minutes > int(max_eta_minutes):
            continue

        sources.add(rest.data_source)
        results.append(
            RestaurantSummary(
                restaurant_id=rest.id,
                name=neutralize_untrusted_text(rest.name, 160),
                city=rest.city,
                area=rest.area,
                cuisine=rest.cuisine,
                rating=round(float(rest.rating), 1),
                is_pure_veg=rest.is_pure_veg,
                is_open=rest.is_open,
                avg_prep_time_min=rest.avg_prep_time_min,
                delivery_fee=_round_money(rest.delivery_fee),
                eta_minutes=eta.total_eta_minutes,
                eta_method=eta.eta_method,
                distance_km=eta.distance_km,
                min_matching_dish_price=_round_money(min(d.price for d in safe_dishes)),
                description=neutralize_untrusted_text(rest.description, 400),
                data_source=rest.data_source,
            )
        )

    results.sort(key=lambda r: (-r.rating, r.eta_minutes, r.min_matching_dish_price or 0.0))
    total_found = len(results)
    capped = results[: max(1, min(limit, 30))]
    source_label = next(iter(sources)) if len(sources) == 1 else ("mixed" if sources else "none")
    return SearchRestaurantsOutput(
        restaurants=capped,
        total_found=total_found,
        applied_diet_filter=effective_diet,
        applied_allergen_exclusions=list(profile.allergens or []),
        city_filter=effective_city or None,
        data_source=source_label,
    )


# ---------------------------------------------------------------------------
# 2. Get Menu
# ---------------------------------------------------------------------------
def get_menu(
    db: Session,
    user: User,
    *,
    restaurant_id: str,
    spice_level: Optional[str] = None,
    max_price: Optional[float] = None,
    only_safe: bool = False,
    available_only: bool = True,
) -> GetMenuOutput:
    rest = db.get(Restaurant, restaurant_id)
    if not rest:
        raise NotFoundError(f"Restaurant '{restaurant_id}' not found.", code="RESTAURANT_NOT_FOUND")

    stmt = select(Dish).where(Dish.restaurant_id == restaurant_id).order_by(Dish.price.asc(), Dish.name.asc())
    if available_only:
        stmt = stmt.where(Dish.is_available.is_(True))
    if spice_level:
        stmt = stmt.where(func.lower(Dish.spice_level) == spice_level.strip().lower())
    if max_price is not None:
        stmt = stmt.where(Dish.price <= float(max_price))

    profile = user.profile
    items: List[DishOutput] = []
    for dish in db.scalars(stmt).all():
        safety_in = _dish_safety(dish)
        diet_ok, diet_reason = check_diet_compatibility(profile.diet, safety_in)
        allergen_ok, allergen_reason = check_allergen_safety(profile.allergens or [], safety_in)
        safe = diet_ok and allergen_ok
        if only_safe and not safe:
            continue
        note = None if safe else (diet_reason or allergen_reason)
        items.append(
            DishOutput(
                dish_id=dish.id,
                restaurant_id=dish.restaurant_id,
                name=neutralize_untrusted_text(dish.name, 160),
                description=neutralize_untrusted_text(dish.description, 320),
                category=dish.category,
                price=_round_money(dish.price),
                diet_type=dish.diet_type,
                is_jain_friendly=dish.is_jain_friendly,
                spice_level=dish.spice_level,
                allergens=list(dish.allergens) if dish.allergens is not None else None,
                allergens_verified=dish.allergens_verified,
                prep_time_min=dish.prep_time_min,
                is_available=dish.is_available,
                safe_for_user=safe,
                safety_note=note,
            )
        )

    return GetMenuOutput(
        restaurant_id=rest.id,
        restaurant_name=neutralize_untrusted_text(rest.name, 160),
        is_open=rest.is_open,
        cuisine=rest.cuisine,
        rating=round(float(rest.rating), 1),
        delivery_fee=_round_money(rest.delivery_fee),
        description=neutralize_untrusted_text(rest.description, 400),
        dishes=items,
        total_dishes=len(items),
    )


# ---------------------------------------------------------------------------
# 3 & 4. Cart Operations
# ---------------------------------------------------------------------------
def _get_or_create_cart(db: Session, user_id: str, *, for_update: bool = False) -> Cart:
    if for_update and _supports_for_update(db):
        # Lock ONLY the `carts` row — PostgreSQL forbids FOR UPDATE on the nullable side of a LEFT OUTER JOIN.
        cart = db.scalars(select(Cart).where(Cart.user_id == user_id).with_for_update()).first()
    else:
        stmt = (
            select(Cart)
            .options(joinedload(Cart.items).joinedload(CartItem.dish))
            .where(Cart.user_id == user_id)
        )
        cart = db.scalars(stmt).unique().first()
    if cart is None:
        cart = Cart(user_id=user_id, restaurant_id=None, version=1)
        db.add(cart)
        db.commit()
        db.refresh(cart)
    return cart


def _serialize_cart(db: Session, user: User, cart: Cart, settings: Settings) -> CartOutput:
    rest = db.get(Restaurant, cart.restaurant_id) if cart.restaurant_id else None
    warnings: List[str] = []
    if rest and not rest.is_open:
        warnings.append(f"Restaurant '{rest.name}' is currently closed and cannot accept orders.")

    out_items: List[CartItemOutput] = []
    for ci in cart.items:
        dish = ci.dish or db.get(Dish, ci.dish_id)
        if not dish:
            continue
        if not dish.is_available:
            warnings.append(f"Dish '{dish.name}' is currently unavailable.")
        if abs(dish.price - ci.unit_price_snapshot) > 0.001:
            warnings.append(
                f"Price for '{dish.name}' changed from ₹{ci.unit_price_snapshot:.2f} to ₹{dish.price:.2f}."
            )
        diet_ok, d_reason = check_diet_compatibility(user.profile.diet, _dish_safety(dish))
        if not diet_ok and d_reason:
            warnings.append(d_reason)
        all_ok, a_reason = check_allergen_safety(user.profile.allergens or [], _dish_safety(dish))
        if not all_ok and a_reason:
            warnings.append(a_reason)

        live_price = _round_money(dish.price)
        out_items.append(
            CartItemOutput(
                dish_id=dish.id,
                dish_name=neutralize_untrusted_text(dish.name, 160),
                quantity=ci.quantity,
                unit_price=live_price,
                line_total=_round_money(Decimal(str(live_price)) * ci.quantity),
                diet_type=dish.diet_type,
                is_jain_friendly=dish.is_jain_friendly,
                allergens=list(dish.allergens) if dish.allergens is not None else None,
                spice_level=dish.spice_level,
                is_available=dish.is_available,
            )
        )

    delivery_fee = rest.delivery_fee if rest and out_items else 0.0
    subtotal, fee, taxes, total = _compute_totals(out_items, delivery_fee)
    high_val = requires_high_value_approval(total, settings.high_value_order_threshold_inr)
    if high_val:
        warnings.append(
            f"Total ₹{total:.2f} exceeds ₹{settings.high_value_order_threshold_inr:.0f}. Additional explicit approval is required."
        )

    return CartOutput(
        cart_id=cart.id,
        cart_version=cart.version,
        restaurant_id=rest.id if rest else None,
        restaurant_name=neutralize_untrusted_text(rest.name, 160) if rest else None,
        restaurant_is_open=rest.is_open if rest else None,
        items=out_items,
        subtotal=subtotal,
        delivery_fee=fee,
        taxes=taxes,
        total_amount=total,
        requires_high_value_approval=high_val,
        warnings=warnings,
    )


def view_cart(db: Session, user: User, settings: Settings) -> CartOutput:
    cart = _get_or_create_cart(db, user.id)
    return _serialize_cart(db, user, cart, settings)


def add_to_cart(
    db: Session,
    user: User,
    settings: Settings,
    *,
    dish_id: str,
    quantity: int = 1,
    replace_cart_if_different_restaurant: bool = False,
) -> CartOutput:
    if quantity < 1 or quantity > 20:
        raise ValidationDomainError("Quantity must be between 1 and 20.", code="INVALID_QUANTITY")

    dish = db.get(Dish, dish_id)
    if not dish:
        raise NotFoundError(f"Dish '{dish_id}' not found.", code="DISH_NOT_FOUND")
    if not dish.is_available:
        raise ConflictError(f"Dish '{dish.name}' is currently unavailable.", code="DISH_UNAVAILABLE")

    rest = db.get(Restaurant, dish.restaurant_id)
    if not rest:
        raise NotFoundError(f"Restaurant '{dish.restaurant_id}' not found.", code="RESTAURANT_NOT_FOUND")
    if not rest.is_open:
        raise RestaurantClosedError(
            f"Restaurant '{rest.name}' is closed and cannot accept orders right now."
        )

    # Mandatory server-side dietary & allergen guardrails
    enforce_dish_guardrails(user.profile.diet, user.profile.allergens or [], _dish_safety(dish))

    cart = _get_or_create_cart(db, user.id, for_update=True)
    if cart.restaurant_id and cart.restaurant_id != rest.id:
        if not replace_cart_if_different_restaurant:
            raise ConflictError(
                "Cart already contains items from another restaurant. Clear cart or confirm switching restaurants.",
                code="RESTAURANT_MISMATCH",
                details={"current_restaurant_id": cart.restaurant_id, "requested_restaurant_id": rest.id},
            )
        cart.items.clear()
        db.flush()

    cart.restaurant_id = rest.id
    existing_item = next((i for i in cart.items if i.dish_id == dish.id), None)
    if existing_item:
        new_qty = existing_item.quantity + quantity
        if new_qty > 20:
            raise ValidationDomainError("Maximum quantity per dish is 20.", code="INVALID_QUANTITY")
        existing_item.quantity = new_qty
        existing_item.unit_price_snapshot = dish.price
    else:
        cart.items.append(
            CartItem(
                dish_id=dish.id,
                quantity=quantity,
                unit_price_snapshot=dish.price,
            )
        )
    cart.version += 1
    cart.updated_at = datetime.now(timezone.utc)
    db.commit()
    cart = _get_or_create_cart(db, user.id)
    return _serialize_cart(db, user, cart, settings)


def update_cart_item(
    db: Session,
    user: User,
    settings: Settings,
    *,
    dish_id: str,
    quantity: int,
) -> CartOutput:
    if quantity < 0 or quantity > 20:
        raise ValidationDomainError("Quantity must be between 0 and 20.", code="INVALID_QUANTITY")

    cart = _get_or_create_cart(db, user.id, for_update=True)
    item = next((i for i in cart.items if i.dish_id == dish_id), None)
    if not item:
        raise NotFoundError(f"Dish '{dish_id}' is not in your cart.", code="CART_ITEM_NOT_FOUND")

    if quantity == 0:
        cart.items.remove(item)
        if not cart.items:
            cart.restaurant_id = None
    else:
        dish = db.get(Dish, dish_id)
        if not dish or not dish.is_available:
            raise ConflictError("Dish is no longer available.", code="DISH_UNAVAILABLE")
        enforce_dish_guardrails(user.profile.diet, user.profile.allergens or [], _dish_safety(dish))
        item.quantity = quantity
        item.unit_price_snapshot = dish.price

    cart.version += 1
    cart.updated_at = datetime.now(timezone.utc)
    db.commit()
    cart = _get_or_create_cart(db, user.id)
    return _serialize_cart(db, user, cart, settings)


def clear_cart(db: Session, user: User, settings: Settings) -> CartOutput:
    cart = _get_or_create_cart(db, user.id, for_update=True)
    cart.items.clear()
    cart.restaurant_id = None
    cart.version += 1
    cart.updated_at = datetime.now(timezone.utc)
    db.commit()
    return _serialize_cart(db, user, cart, settings)


# ---------------------------------------------------------------------------
# 5. Preview Order (generates cryptographically secure confirmation ID)
# ---------------------------------------------------------------------------
def _validate_cart_for_checkout(db: Session, user: User, cart: Cart) -> Tuple[Restaurant, List[CartItemOutput], float, float, float, float, int, str]:
    if not cart.items or not cart.restaurant_id:
        raise ValidationDomainError("Your cart is empty.", code="EMPTY_CART")

    rest = db.get(Restaurant, cart.restaurant_id)
    if not rest:
        raise NotFoundError("Restaurant for this cart no longer exists.", code="RESTAURANT_NOT_FOUND")
    if not rest.is_open:
        raise RestaurantClosedError(
            f"Restaurant '{rest.name}' is currently closed and cannot accept orders."
        )

    out_items: List[CartItemOutput] = []
    max_prep = 0
    for ci in cart.items:
        dish = db.get(Dish, ci.dish_id)
        if not dish:
            raise NotFoundError(f"Dish '{ci.dish_id}' no longer exists.", code="DISH_NOT_FOUND")
        if not dish.is_available:
            raise ConflictError(f"Dish '{dish.name}' is out of stock.", code="DISH_UNAVAILABLE")
        # Revalidate diet & allergen safety at preview AND placement
        enforce_dish_guardrails(user.profile.diet, user.profile.allergens or [], _dish_safety(dish))

        live_price = _round_money(dish.price)
        max_prep = max(max_prep, dish.prep_time_min)
        out_items.append(
            CartItemOutput(
                dish_id=dish.id,
                dish_name=neutralize_untrusted_text(dish.name, 160),
                quantity=ci.quantity,
                unit_price=live_price,
                line_total=_round_money(Decimal(str(live_price)) * ci.quantity),
                diet_type=dish.diet_type,
                is_jain_friendly=dish.is_jain_friendly,
                allergens=list(dish.allergens) if dish.allergens is not None else None,
                spice_level=dish.spice_level,
                is_available=dish.is_available,
            )
        )

    subtotal, fee, taxes, total = _compute_totals(out_items, rest.delivery_fee)
    user_lat, user_lon = _user_coords(user)
    eta = calculate_eta(
        prep_time_minutes=max_prep,
        restaurant_lat=rest.latitude,
        restaurant_lon=rest.longitude,
        user_lat=user_lat,
        user_lon=user_lon,
        fallback_seed=rest.id,
    )
    return rest, out_items, subtotal, fee, taxes, total, eta.total_eta_minutes, eta.eta_method


def preview_order(db: Session, user: User, settings: Settings) -> PreviewOrderOutput:
    cart = _get_or_create_cart(db, user.id, for_update=True)
    rest, out_items, subtotal, fee, taxes, total, eta_min, eta_method = _validate_cart_for_checkout(db, user, cart)

    # Sync item price snapshots so later silent price changes are still detected via live check
    snapshot = canonical_cart_snapshot(
        restaurant_id=rest.id,
        items=[{"dish_id": i.dish_id, "quantity": i.quantity, "unit_price": i.unit_price} for i in out_items],
        subtotal=subtotal,
        delivery_fee=fee,
        taxes=taxes,
        total_amount=total,
    )
    snapshot_hash = hash_cart_snapshot(snapshot)
    raw_cid = generate_confirmation_id()
    cid_hash = hash_confirmation_id(raw_cid, settings.token_pepper)
    expires_at = confirmation_expiry(settings.confirmation_expiry_minutes)
    hv_required = requires_high_value_approval(total, settings.high_value_order_threshold_inr)

    record = OrderConfirmation(
        confirmation_hash=cid_hash,
        user_id=user.id,
        cart_id=cart.id,
        restaurant_id=rest.id,
        cart_version=cart.version,
        snapshot_json=snapshot,
        snapshot_hash=snapshot_hash,
        total_amount=total,
        requires_high_value_approval=hv_required,
        expires_at=expires_at,
    )
    db.add(record)
    db.commit()

    warnings: List[str] = []
    if hv_required:
        warnings.append(
            f"HIGH VALUE ORDER: ₹{total:.2f} exceeds ₹{settings.high_value_order_threshold_inr:.0f}. "
            f"Explicit user approval of ₹{total:.2f} (high_value_approved=true) is required to place this order."
        )
    if total > user.profile.default_budget:
        warnings.append(
            f"Order total ₹{total:.2f} is above your default budget of ₹{user.profile.default_budget:.0f}."
        )

    return PreviewOrderOutput(
        confirmation_id=raw_cid,
        expires_at=expires_at,
        cart_version=cart.version,
        restaurant_id=rest.id,
        restaurant_name=neutralize_untrusted_text(rest.name, 160),
        items=out_items,
        subtotal=subtotal,
        delivery_fee=fee,
        taxes=taxes,
        total_amount=total,
        estimated_delivery_minutes=eta_min,
        eta_method=eta_method,
        requires_high_value_approval=hv_required,
        high_value_threshold_inr=settings.high_value_order_threshold_inr,
        warnings=warnings,
        message=(
            "Review the summary above carefully. Reply 'yes' to approve and place the order "
            f"(confirmation expires in {settings.confirmation_expiry_minutes} minutes)."
        ),
    )


# ---------------------------------------------------------------------------
# 6. Place Order (atomic single-use confirmation enforcement)
# ---------------------------------------------------------------------------
ALLOWED_PAYMENT_METHODS = {"COD", "UPI_DEMO", "CARD_DEMO"}


def place_order(
    db: Session,
    user: User,
    settings: Settings,
    *,
    confirmation_id: str,
    high_value_approved: bool = False,
    payment_method: str = "COD",
) -> OrderOutput:
    if not confirmation_id or not confirmation_id.strip():
        raise ConfirmationError("Missing confirmation_id. Call preview_order first.", code="CONFIRMATION_MISSING")

    clean_payment = (payment_method or "COD").strip().upper()
    if clean_payment not in ALLOWED_PAYMENT_METHODS:
        raise ValidationDomainError(
            f"Unsupported payment_method '{payment_method}'. Expected one of {sorted(ALLOWED_PAYMENT_METHODS)}.",
            code="INVALID_PAYMENT_METHOD",
        )

    cid_hash = hash_confirmation_id(confirmation_id.strip(), settings.token_pepper)

    # Atomic row-level lock on PostgreSQL prevents replay / concurrent double orders
    stmt = select(OrderConfirmation).where(OrderConfirmation.confirmation_hash == cid_hash)
    if _supports_for_update(db):
        stmt = stmt.with_for_update()
    record = db.scalar(stmt)

    if not record:
        raise ConfirmationError("Invalid confirmation_id.", code="CONFIRMATION_NOT_FOUND")
    if record.user_id != user.id:
        raise ForbiddenError(
            "This confirmation_id does not belong to the authenticated user.",
            code="CONFIRMATION_WRONG_USER",
        )
    if record.used_at is not None:
        raise ConfirmationError(
            "This confirmation_id has already been used.",
            code="CONFIRMATION_REUSED",
            details={"order_id": record.order_id},
        )
    if is_expired(record.expires_at):
        raise ConfirmationError(
            "This confirmation_id has expired. Please call preview_order again.",
            code="CONFIRMATION_EXPIRED",
        )

    if _supports_for_update(db):
        # Lock ONLY the `carts` row — avoid FOR UPDATE with LEFT OUTER JOIN on PostgreSQL.
        cart = db.scalars(
            select(Cart).where(Cart.id == record.cart_id, Cart.user_id == user.id).with_for_update()
        ).first()
    else:
        cart_stmt = (
            select(Cart)
            .options(joinedload(Cart.items).joinedload(CartItem.dish))
            .where(Cart.id == record.cart_id, Cart.user_id == user.id)
        )
        cart = db.scalars(cart_stmt).unique().first()
    if not cart or cart.version != record.cart_version:
        raise ConfirmationError(
            "Your cart was modified after preview_order. Please preview again for a fresh confirmation_id.",
            code="CART_MODIFIED",
        )

    # Revalidate restaurant availability, dish stock, diet, allergens, AND live prices
    rest, out_items, subtotal, fee, taxes, total, eta_min, eta_method = _validate_cart_for_checkout(db, user, cart)
    live_snapshot = canonical_cart_snapshot(
        restaurant_id=rest.id,
        items=[{"dish_id": i.dish_id, "quantity": i.quantity, "unit_price": i.unit_price} for i in out_items],
        subtotal=subtotal,
        delivery_fee=fee,
        taxes=taxes,
        total_amount=total,
    )
    if hash_cart_snapshot(live_snapshot) != record.snapshot_hash:
        raise ConfirmationError(
            "Prices or cart contents changed since preview_order. Please preview again.",
            code="PRICE_OR_CART_CHANGED",
        )

    hv_required = requires_high_value_approval(total, settings.high_value_order_threshold_inr)
    if hv_required and not high_value_approved:
        raise HighValueApprovalRequiredError(
            f"Order total ₹{total:.2f} exceeds ₹{settings.high_value_order_threshold_inr:.0f}. "
            f"Set high_value_approved=true only after explicit user confirmation of ₹{total:.2f}.",
            details={"total_amount": total, "threshold": settings.high_value_order_threshold_inr},
        )

    now = datetime.now(timezone.utc)
    order = Order(
        user_id=user.id,
        restaurant_id=rest.id,
        restaurant_name=rest.name,
        confirmation_id_hash=cid_hash,
        status="PLACED",
        subtotal=subtotal,
        delivery_fee=fee,
        taxes=taxes,
        total_amount=total,
        high_value_approved=hv_required and high_value_approved,
        payment_method=clean_payment,
        estimated_delivery_minutes=eta_min,
        eta_method=eta_method,
        placed_at=now,
        updated_at=now,
    )
    for item in out_items:
        order.items.append(
            OrderItem(
                dish_id=item.dish_id,
                dish_name=item.dish_name,
                quantity=item.quantity,
                unit_price=item.unit_price,
                line_total=item.line_total,
            )
        )
    order.history.append(
        OrderStatusHistory(status="PLACED", note="Order placed after confirmed preview.", changed_at=now)
    )
    db.add(order)
    db.flush()

    # Atomically consume confirmation & clear cart
    record.used_at = now
    record.order_id = order.id
    cart.items.clear()
    cart.restaurant_id = None
    cart.version += 1
    cart.updated_at = now

    # G2: Lightweight user-specific preference memory update (non-blocking)
    if rest.cuisine:
        cuisines = list(user.profile.preferred_cuisines or [])
        if rest.cuisine not in cuisines:
            cuisines.append(rest.cuisine)
            user.profile.preferred_cuisines = cuisines[-5:]
    pref_rests = list(user.profile.preferred_restaurants or [])
    if rest.id not in pref_rests:
        pref_rests.append(rest.id)
        user.profile.preferred_restaurants = pref_rests[-5:]

    db.commit()
    return _serialize_order(order)


# ---------------------------------------------------------------------------
# 7 & 8. Track Order & Cancel Order (+ persisted-timestamp simulator)
# ---------------------------------------------------------------------------
def reconcile_order_status(db: Session, order: Order, settings: Settings) -> bool:
    due = compute_due_transitions(
        current_status=order.status,
        placed_at=order.placed_at,
        stage_interval_seconds=settings.order_stage_interval_seconds,
    )
    if not due:
        return False
    for new_status, ts in due:
        order.status = new_status
        order.updated_at = ts
        order.history.append(
            OrderStatusHistory(
                status=new_status,
                note=f"Automated simulator transitioned order to {new_status}.",
                changed_at=ts,
            )
        )
    db.commit()
    return True


def _serialize_order(order: Order) -> OrderOutput:
    return OrderOutput(
        order_id=order.id,
        restaurant_id=order.restaurant_id,
        restaurant_name=neutralize_untrusted_text(order.restaurant_name, 160),
        status=order.status,
        items=[
            OrderItemOutput(
                dish_id=i.dish_id,
                dish_name=neutralize_untrusted_text(i.dish_name, 160),
                quantity=i.quantity,
                unit_price=_round_money(i.unit_price),
                line_total=_round_money(i.line_total),
            )
            for i in order.items
        ],
        subtotal=_round_money(order.subtotal),
        delivery_fee=_round_money(order.delivery_fee),
        taxes=_round_money(order.taxes),
        total_amount=_round_money(order.total_amount),
        high_value_approved=order.high_value_approved,
        payment_method=getattr(order, "payment_method", "COD") or "COD",
        estimated_delivery_minutes=order.estimated_delivery_minutes,
        eta_method=order.eta_method,
        placed_at=order.placed_at,
        updated_at=order.updated_at,
        cancelled_at=order.cancelled_at,
        history=[
            OrderStatusEventOutput(status=h.status, note=h.note, changed_at=h.changed_at)
            for h in order.history
        ],
    )


def _get_user_order(db: Session, user_id: str, order_id: Optional[str] = None) -> Order:
    stmt = (
        select(Order)
        .options(joinedload(Order.items), joinedload(Order.history))
        .where(Order.user_id == user_id)
    )
    if order_id:
        stmt = stmt.where(Order.id == order_id)
    else:
        stmt = stmt.order_by(Order.placed_at.desc())
    order = db.scalars(stmt).unique().first()
    if not order:
        if order_id:
            # Verify whether the order exists under another user for explicit 403 vs 404
            other = db.get(Order, order_id)
            if other and other.user_id != user_id:
                raise ForbiddenError("You do not have permission to access this order.", code="ORDER_FORBIDDEN")
        raise NotFoundError("Order not found.", code="ORDER_NOT_FOUND")
    return order


def track_order(
    db: Session,
    user: User,
    settings: Settings,
    *,
    order_id: Optional[str] = None,
) -> OrderOutput:
    order = _get_user_order(db, user.id, order_id)
    reconcile_order_status(db, order, settings)
    order = _get_user_order(db, user.id, order.id)
    return _serialize_order(order)


def list_user_orders(db: Session, user: User, settings: Settings) -> List[OrderOutput]:
    stmt = (
        select(Order)
        .options(joinedload(Order.items), joinedload(Order.history))
        .where(Order.user_id == user.id)
        .order_by(Order.placed_at.desc())
        .limit(20)
    )
    orders = list(db.scalars(stmt).unique().all())
    for order in orders:
        reconcile_order_status(db, order, settings)
    return [_serialize_order(o) for o in orders]


def cancel_order(
    db: Session,
    user: User,
    settings: Settings,
    *,
    order_id: str,
) -> CancelOrderOutput:
    order = _get_user_order(db, user.id, order_id)
    reconcile_order_status(db, order, settings)
    if order.status == "CANCELLED":
        raise ConflictError("Order is already cancelled.", code="ALREADY_CANCELLED")
    if not can_cancel(order.status, settings.cancellable_status_set):
        raise ConflictError(
            f"Order cannot be cancelled while in status '{order.status}'. "
            f"Cancellation is only permitted in: {sorted(settings.cancellable_status_set)}.",
            code="CANCEL_NOT_ALLOWED",
            details={"status": order.status},
        )
    now = datetime.now(timezone.utc)
    order.status = "CANCELLED"
    order.cancelled_at = now
    order.updated_at = now
    order.history.append(
        OrderStatusHistory(status="CANCELLED", note="Order cancelled by user.", changed_at=now)
    )
    db.commit()
    return CancelOrderOutput(
        order_id=order.id,
        status=order.status,
        cancelled_at=now,
        message="Order cancelled successfully.",
    )
