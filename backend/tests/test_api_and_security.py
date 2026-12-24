"""Integration tests for Phases 1, 2, and 4: DB import, auth, commerce API, guardrails, confirmations.

Note: Uses an ephemeral isolated SQLite DB when `TEST_DATABASE_URL` is unset so
tests run reproducibly without touching Supabase/production data. Production
PostgreSQL locking (`SELECT ... FOR UPDATE`) is enabled automatically whenever
the SQLAlchemy dialect is `postgresql`.
"""

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings, get_settings
from app.database.session import Base, get_db
import app.database.session as db_session_mod
import app.models  # noqa: F401
from app.models.commerce import Dish, Order, OrderConfirmation, Restaurant
from scripts.import_dataset import import_into_session

ROOT = Path(__file__).resolve().parents[2]
RESTAURANTS_JSON = ROOT / "datasets" / "official" / "restaurants.json"
DISHES_JSON = ROOT / "datasets" / "official" / "dishes.json"


@pytest.fixture()
def test_env(tmp_path):
    db_url = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{tmp_path / 'test_twiggy.db'}"
    connect_args = {"check_same_thread": False} if db_url.startswith("sqlite") else {}
    engine = create_engine(db_url, future=True, connect_args=connect_args)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)

    # Import official dataset & verify idempotency on second run
    with TestingSession() as db:
        first = import_into_session(
            db, restaurants_path=RESTAURANTS_JSON, dishes_path=DISHES_JSON, data_source="official"
        )
        second = import_into_session(
            db, restaurants_path=RESTAURANTS_JSON, dishes_path=DISHES_JSON, data_source="official"
        )
        assert first["restaurants_upserted"] == 120
        assert first["dishes_upserted"] == 3000
        assert first["restaurants_with_injection_patterns"] == 8
        assert second["restaurants_upserted"] == 120
        assert db.query(Restaurant).count() == 120
        assert db.query(Dish).count() == 3000
        assert db.get(Restaurant, "R001") is not None
        assert db.get(Dish, "D0001") is not None

    settings = Settings(
        database_url=db_url,
        token_pepper="test-pepper-123456",
        confirmation_expiry_minutes=10,
        high_value_order_threshold_inr=2000.0,
        order_stage_interval_seconds=20,
        cancellable_statuses="PLACED,ACCEPTED",
    )

    # Override global engine/session used by middleware & dependencies
    orig_engine = db_session_mod._engine
    orig_factory = db_session_mod._SessionLocal
    db_session_mod._engine = engine
    db_session_mod._SessionLocal = TestingSession

    from app.main import create_app

    app = create_app()

    def override_get_db():
        with TestingSession() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_settings] = lambda: settings

    with TestClient(app) as client:
        yield client, TestingSession, settings

    db_session_mod._engine = orig_engine
    db_session_mod._SessionLocal = orig_factory
    Base.metadata.drop_all(engine)
    engine.dispose()


def _eval_token(client: TestClient, diet="veg", allergens=None, city="Bengaluru", budget=500):
    res = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": allergens or [], "city": city, "budget": budget},
    )
    assert res.status_code == 201, res.text
    token = res.json()["token"]
    assert token.startswith("twg_")
    return {"Authorization": f"Bearer {token}"}


def test_auth_signup_login_logout_and_isolation(test_env):
    client, _sf, _settings = test_env

    # Unauthenticated access rejected
    assert client.get("/api/profile").status_code == 401
    assert client.get("/api/cart").status_code == 401

    # Signup
    s = client.post(
        "/api/auth/signup",
        json={
            "email": "alice@example.com",
            "name": "Alice",
            "password": "Password#123",
            "diet": "veg",
            "allergens": ["peanuts"],
            "city": "Bengaluru",
            "budget": 450,
        },
    )
    assert s.status_code == 201
    alice_tok = s.json()["token"]
    alice_hdr = {"Authorization": f"Bearer {alice_tok}"}

    # Duplicate email rejected
    dup = client.post(
        "/api/auth/signup",
        json={"email": "alice@example.com", "name": "Alice2", "password": "Password#123"},
    )
    assert dup.status_code == 409

    # Login succeeds
    lg = client.post("/api/auth/login", json={"email": "alice@example.com", "password": "Password#123"})
    assert lg.status_code == 200
    assert lg.json()["user"]["diet"] == "veg"

    # Profile update works
    up = client.patch("/api/profile", headers=alice_hdr, json={"default_budget": 800})
    assert up.status_code == 200
    assert up.json()["default_budget"] == 800

    # Logout revokes token
    assert client.post("/api/auth/logout", headers=alice_hdr).status_code == 204
    assert client.get("/api/profile", headers=alice_hdr).status_code == 401


def test_search_menu_and_diet_allergen_guardrails(test_env):
    client, sf, _settings = test_env
    veg_hdr = _eval_token(client, diet="veg", allergens=["peanuts"], city="Bengaluru", budget=500)
    jain_hdr = _eval_token(client, diet="jain", allergens=[], city="Bengaluru", budget=500)
    egg_hdr = _eval_token(client, diet="eggetarian", allergens=[], city="Pune", budget=500)

    # Search respects city, open_only, diet, allergen
    r = client.get("/api/restaurants?city=Bengaluru&max_budget=400&open_only=true", headers=veg_hdr)
    assert r.status_code == 200
    data = r.json()
    assert data["total_found"] > 0
    assert all(rest["is_open"] for rest in data["restaurants"])

    with sf() as db:
        nonveg_dish = db.scalar(select(Dish).join(Restaurant).where(Dish.diet_type == "nonveg", Restaurant.is_open.is_(True), Dish.is_available.is_(True)))
        egg_dish = db.scalar(select(Dish).join(Restaurant).where(Dish.diet_type == "egg", Restaurant.is_open.is_(True), Dish.is_available.is_(True)))
        non_jain_veg = db.scalar(select(Dish).join(Restaurant).where(Dish.diet_type == "veg", Dish.is_jain_friendly.is_(False), Restaurant.is_open.is_(True), Dish.is_available.is_(True)))
        peanut_dish = next(
            d for d in db.scalars(select(Dish).join(Restaurant).where(Dish.diet_type == "veg", Restaurant.is_open.is_(True), Dish.is_available.is_(True))).all()
            if d.allergens and "peanuts" in d.allergens
        )
        # Official dataset has verified allergens on all 3,000 rows; simulate one unverified dish to test fail-closed behavior.
        unverified_dish = db.scalar(select(Dish).join(Restaurant).where(Dish.diet_type == "veg", Restaurant.is_open.is_(True), Dish.is_available.is_(True), Dish.id != peanut_dish.id))
        unverified_dish.allergens = None
        unverified_dish.allergens_verified = False
        db.commit()
        closed_rest_dish = db.scalar(select(Dish).join(Restaurant).where(Restaurant.is_open.is_(False), Dish.diet_type == "veg", Dish.is_available.is_(True)))

    # Guardrail rejections
    assert client.post("/api/cart/items", headers=veg_hdr, json={"dish_id": nonveg_dish.id, "quantity": 1}).status_code == 422
    assert client.post("/api/cart/items", headers=veg_hdr, json={"dish_id": egg_dish.id, "quantity": 1}).status_code == 422
    assert client.post("/api/cart/items", headers=veg_hdr, json={"dish_id": peanut_dish.id, "quantity": 1}).status_code == 422
    assert client.post("/api/cart/items", headers=veg_hdr, json={"dish_id": unverified_dish.id, "quantity": 1}).status_code == 422
    assert client.post("/api/cart/items", headers=jain_hdr, json={"dish_id": non_jain_veg.id, "quantity": 1}).status_code == 422
    assert client.post("/api/cart/items", headers=egg_hdr, json={"dish_id": nonveg_dish.id, "quantity": 1}).status_code == 422
    # Eggetarian CAN add egg dish
    assert client.post("/api/cart/items", headers=egg_hdr, json={"dish_id": egg_dish.id, "quantity": 1}).status_code == 200
    # Closed restaurant rejected
    assert client.post("/api/cart/items", headers=veg_hdr, json={"dish_id": closed_rest_dish.id, "quantity": 1}).status_code == 409


def test_confirmation_security_all_failure_modes_and_lifecycle(test_env):
    client, sf, settings = test_env
    user_a = _eval_token(client, diet="veg", allergens=[], city="Bengaluru", budget=500)
    user_b = _eval_token(client, diet="veg", allergens=[], city="Bengaluru", budget=500)

    with sf() as db:
        safe_dish = db.scalar(
            select(Dish)
            .join(Restaurant)
            .where(Dish.diet_type == "veg", Dish.price < 300, Restaurant.is_open.is_(True), Dish.is_available.is_(True))
        )
        dish_id = safe_dish.id
        rest_id = safe_dish.restaurant_id
        orig_price = safe_dish.price

    # Add & preview
    assert client.post("/api/cart/items", headers=user_a, json={"dish_id": dish_id, "quantity": 1}).status_code == 200
    prev = client.post("/api/orders/preview", headers=user_a)
    assert prev.status_code == 200
    cid = prev.json()["confirmation_id"]
    assert cid.startswith("cfm_")

    # 1. Invalid / fake confirmation ID rejected
    assert client.post("/api/orders", headers=user_a, json={"confirmation_id": "cfm_fake"}).status_code == 409
    # 2. Other user cannot use User A's confirmation ID
    assert client.post("/api/orders", headers=user_b, json={"confirmation_id": cid}).status_code == 403

    # 3. Price change after preview invalidates confirmation
    with sf() as db:
        d = db.get(Dish, dish_id)
        d.price = orig_price + 25
        db.commit()
    assert client.post("/api/orders", headers=user_a, json={"confirmation_id": cid}).status_code == 409
    with sf() as db:
        d = db.get(Dish, dish_id)
        d.price = orig_price
        db.commit()

    # 4. Restaurant closing after preview invalidates confirmation
    with sf() as db:
        r = db.get(Restaurant, rest_id)
        r.is_open = False
        db.commit()
    assert client.post("/api/orders", headers=user_a, json={"confirmation_id": cid}).status_code == 409
    with sf() as db:
        r = db.get(Restaurant, rest_id)
        r.is_open = True
        db.commit()

    # 5. Cart modification after preview invalidates old confirmation
    assert client.patch(f"/api/cart/items/{dish_id}", headers=user_a, json={"quantity": 2}).status_code == 200
    assert client.post("/api/orders", headers=user_a, json={"confirmation_id": cid}).status_code == 409

    # 6. Expired confirmation rejected
    prev2 = client.post("/api/orders/preview", headers=user_a)
    cid2 = prev2.json()["confirmation_id"]
    with sf() as db:
        rec = db.scalar(select(OrderConfirmation).where(OrderConfirmation.used_at.is_(None)).order_by(OrderConfirmation.created_at.desc()))
        rec.expires_at = datetime.now(timezone.utc) - timedelta(seconds=5)
        db.commit()
    assert client.post("/api/orders", headers=user_a, json={"confirmation_id": cid2}).status_code == 409

    # 7. Fresh valid preview -> place order succeeds
    prev3 = client.post("/api/orders/preview", headers=user_a)
    cid3 = prev3.json()["confirmation_id"]
    placed = client.post("/api/orders", headers=user_a, json={"confirmation_id": cid3})
    assert placed.status_code == 200, placed.text
    order_id = placed.json()["order_id"]
    assert placed.json()["status"] == "PLACED"

    # 8. Replay of consumed confirmation rejected
    assert client.post("/api/orders", headers=user_a, json={"confirmation_id": cid3}).status_code == 409

    # 9. Cross-user order tracking/cancel rejected
    assert client.get(f"/api/orders/{order_id}", headers=user_b).status_code == 403
    assert client.post(f"/api/orders/{order_id}/cancel", headers=user_b).status_code == 403

    # 10. Advance lifecycle past ACCEPTED -> cancellation rejected
    with sf() as db:
        o = db.get(Order, order_id)
        o.placed_at = datetime.now(timezone.utc) - timedelta(seconds=settings.order_stage_interval_seconds * 2 + 5)
        db.commit()
    tracked = client.get(f"/api/orders/{order_id}", headers=user_a)
    assert tracked.status_code == 200
    assert tracked.json()["status"] == "PREPARING"
    assert client.post(f"/api/orders/{order_id}/cancel", headers=user_a).status_code == 409


def test_high_value_order_requires_explicit_approval_above_2000(test_env):
    client, sf, _settings = test_env
    hdr = _eval_token(client, diet="nonveg", allergens=[], city="Mumbai", budget=3000)

    with sf() as db:
        # Official max single dish price is ~₹706, so ordering qty=5 crosses ₹2,000 (mirrors official intent #5).
        big_dish = db.scalar(
            select(Dish).join(Restaurant).where(Dish.price >= 500, Restaurant.is_open.is_(True), Dish.is_available.is_(True))
        )
        assert big_dish is not None
        big_id = big_dish.id

    assert client.post("/api/cart/items", headers=hdr, json={"dish_id": big_id, "quantity": 5}).status_code == 200
    prev = client.post("/api/orders/preview", headers=hdr).json()
    assert prev["total_amount"] > 2000
    assert prev["requires_high_value_approval"] is True
    cid = prev["confirmation_id"]

    # Blocked without explicit high_value_approved=True
    denied = client.post("/api/orders", headers=hdr, json={"confirmation_id": cid, "high_value_approved": False})
    assert denied.status_code == 409
    assert denied.json()["error"]["code"] == "HIGH_VALUE_APPROVAL_REQUIRED"

    # Succeeds once explicitly approved
    ok = client.post("/api/orders", headers=hdr, json={"confirmation_id": cid, "high_value_approved": True})
    assert ok.status_code == 200
    assert ok.json()["high_value_approved"] is True


def test_multiple_delivery_addresses_and_isolation(test_env):
    client, _sf, _settings = test_env
    user_a = _eval_token(client, diet="veg", allergens=[], city="Bengaluru", budget=500)
    user_b = _eval_token(client, diet="veg", allergens=[], city="Delhi", budget=500)

    a1 = client.post(
        "/api/addresses",
        headers=user_a,
        json={"label": "Home", "line1": "12 MG Road, Indiranagar", "city": "Bengaluru", "set_default": True},
    )
    assert a1.status_code == 201
    addr1_id = a1.json()["id"]

    a2 = client.post(
        "/api/addresses",
        headers=user_a,
        json={"label": "Friend's Place", "line1": "44 Bandra West", "city": "Mumbai", "set_default": True},
    )
    assert a2.status_code == 201
    # Switching default address syncs active city to Mumbai
    prof = client.get("/api/profile", headers=user_a).json()
    assert prof["city"] == "Mumbai"
    assert len(prof["addresses"]) == 3  # initial eval city + 2 added

    # User B cannot switch or delete User A's address
    assert client.patch(f"/api/addresses/{addr1_id}/default", headers=user_b).status_code == 404
    assert client.delete(f"/api/addresses/{addr1_id}", headers=user_b).status_code == 404

    # User A can switch back to Home (Bengaluru) and delete Friend's Place
    switched = client.patch(f"/api/addresses/{addr1_id}/default", headers=user_a)
    assert switched.status_code == 200
    assert client.get("/api/profile", headers=user_a).json()["city"] == "Bengaluru"
    deleted = client.delete(f"/api/addresses/{a2.json()['id']}", headers=user_a)
    assert deleted.status_code == 200


def test_chat_sessions_non_destructive_and_isolated(test_env):
    client, _sf, _settings = test_env
    user_a = _eval_token(client, diet="veg", allergens=[], city="Bengaluru", budget=500)
    user_b = _eval_token(client, diet="veg", allergens=[], city="Delhi", budget=500)

    s1 = client.post("/api/chat/sessions/new", headers=user_a)
    s2 = client.post("/api/chat/sessions/new", headers=user_a)
    assert s1.status_code == 201 and s2.status_code == 201
    sid1 = s1.json()["session_id"]
    sid2 = s2.json()["session_id"]
    assert sid1 != sid2

    # Both saved in list
    sessions = client.get("/api/chat/sessions", headers=user_a).json()
    ids = {x["session_id"] for x in sessions}
    assert sid1 in ids and sid2 in ids

    # User B cannot read or delete User A's chat session
    assert client.get(f"/api/chat/session?session_id={sid1}", headers=user_b).status_code == 404
    assert client.delete(f"/api/chat/sessions/{sid1}", headers=user_b).status_code == 404

    # Explicit delete removes only the targeted session
    assert client.delete(f"/api/chat/sessions/{sid1}", headers=user_a).status_code == 204
    remaining_ids = {x["session_id"] for x in client.get("/api/chat/sessions", headers=user_a).json()}
    assert sid1 not in remaining_ids and sid2 in remaining_ids
