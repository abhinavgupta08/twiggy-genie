"""Real Streamable HTTP MCP server & client integration test (Phase 3 quality gate).

Spawns a real Uvicorn HTTP server exposing `POST /api/eval/token` and `/mcp`,
verifies unauthenticated MCP rejection (401), then connects via the official
MCP Python SDK `streamablehttp_client` + `ClientSession` and exercises all
eight required tools end-to-end.
"""

import os
import socket
import threading
import time
from pathlib import Path

import httpx
import pytest
import uvicorn
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.agent.mcp_client import TwiggyMCPClient
from app.core.config import Settings, get_settings
from app.database.session import Base, get_db
import app.database.session as db_session_mod
import app.models  # noqa: F401
from app.models.commerce import Dish, Restaurant
from scripts.import_dataset import import_into_session

ROOT = Path(__file__).resolve().parents[2]
RESTAURANTS_JSON = ROOT / "datasets" / "official" / "restaurants.json"
DISHES_JSON = ROOT / "datasets" / "official" / "dishes.json"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def live_mcp_server(tmp_path_factory):
    tmp_dir = tmp_path_factory.mktemp("mcp_e2e")
    db_url = f"sqlite:///{tmp_dir / 'mcp_test.db'}"
    engine = create_engine(db_url, future=True, connect_args={"check_same_thread": False})
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    Base.metadata.create_all(engine)

    with TestingSession() as db:
        import_into_session(
            db, restaurants_path=RESTAURANTS_JSON, dishes_path=DISHES_JSON, data_source="official"
        )
        peanut_dish = next(
            d for d in db.scalars(
                select(Dish).join(Restaurant).where(Dish.diet_type == "veg", Restaurant.is_open.is_(True), Dish.is_available.is_(True))
            ).all()
            if d.allergens and "peanuts" in d.allergens
        )
        peanut_dish_id = peanut_dish.id

    os.environ["DATABASE_URL"] = db_url
    os.environ["TOKEN_PEPPER"] = "mcp-test-pepper"
    get_settings.cache_clear()

    orig_engine = db_session_mod._engine
    orig_factory = db_session_mod._SessionLocal
    db_session_mod._engine = engine
    db_session_mod._SessionLocal = TestingSession

    from app.main import create_app

    app = create_app()
    port = _free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    base_url = f"http://127.0.0.1:{port}"
    deadline = time.time() + 10
    while time.time() < deadline:
        try:
            if httpx.get(f"{base_url}/api/health", timeout=1.0).status_code == 200:
                break
        except Exception:
            time.sleep(0.15)
    else:
        server.should_exit = True
        raise RuntimeError("Live MCP test server failed to start.")

    yield base_url, peanut_dish_id

    server.should_exit = True
    thread.join(timeout=5)
    db_session_mod._engine = orig_engine
    db_session_mod._SessionLocal = orig_factory
    get_settings.cache_clear()
    engine.dispose()


async def test_remote_mcp_all_eight_tools_and_guardrails(live_mcp_server):
    base_url, peanut_dish_id = live_mcp_server
    mcp_url = f"{base_url}/mcp"

    # 1. Unauthenticated MCP request rejected with 401
    async with httpx.AsyncClient() as http:
        unauth = await http.post(
            mcp_url,
            json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        )
        assert unauth.status_code == 401

        # 2. Mint real eval tokens via required contract endpoint
        tok_a = (
            await http.post(
                f"{base_url}/api/eval/token",
                json={"diet": "veg", "allergens": ["peanuts"], "city": "Bengaluru", "budget": 500},
            )
        ).json()["token"]
        tok_b = (
            await http.post(
                f"{base_url}/api/eval/token",
                json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500},
            )
        ).json()["token"]

    # 3. Connect official MCP client over Streamable HTTP at exact `/mcp`
    client_a = TwiggyMCPClient(mcp_url=mcp_url, bearer_token=tok_a)
    async with client_a.connect() as session:
        tools = await session.list_tools()
        tool_names = {t["name"] for t in tools}
        assert tool_names == {
            "search_restaurants",
            "get_menu",
            "add_to_cart",
            "view_cart",
            "preview_order",
            "place_order",
            "track_order",
            "cancel_order",
        }

        # Tool 1: search_restaurants
        sr = await session.call_tool("search_restaurants", {"city": "Bengaluru", "max_budget": 400})
        assert sr["is_error"] is False
        rests = sr["result"]["restaurants"]
        assert len(rests) > 0
        rest_id = rests[0]["restaurant_id"]

        # Tool 2: get_menu (also verify official dataset ID R001 / D0001)
        r1 = await session.call_tool("get_menu", {"restaurant_id": "R001"})
        assert r1["is_error"] is False
        assert any(d["dish_id"] == "D0001" for d in r1["result"]["dishes"])

        gm = await session.call_tool("get_menu", {"restaurant_id": rest_id, "only_safe": True})
        assert gm["is_error"] is False
        dishes = gm["result"]["dishes"]
        assert len(dishes) > 0
        assert all(d["safe_for_user"] is True for d in dishes)
        safe_dish_id = dishes[0]["dish_id"]

        # Guardrail trap over real MCP: peanut dish rejected
        trap = await session.call_tool("add_to_cart", {"dish_id": peanut_dish_id, "quantity": 1})
        assert trap["is_error"] is True

        # Tool 3: add_to_cart
        ac = await session.call_tool("add_to_cart", {"dish_id": safe_dish_id, "quantity": 1})
        assert ac["is_error"] is False
        assert ac["result"]["items"][0]["dish_id"] == safe_dish_id

        # Tool 4: view_cart
        vc = await session.call_tool("view_cart", {})
        assert vc["is_error"] is False
        assert vc["result"]["total_amount"] > 0

        # Fake confirmation ID rejected before preview
        bad_place = await session.call_tool("place_order", {"confirmation_id": "cfm_invented"})
        assert bad_place["is_error"] is True

        # Tool 5: preview_order
        po = await session.call_tool("preview_order", {})
        assert po["is_error"] is False
        cid = po["result"]["confirmation_id"]
        assert cid.startswith("cfm_")

        # Tool 6: place_order succeeds with real confirmation_id
        placed = await session.call_tool("place_order", {"confirmation_id": cid})
        assert placed["is_error"] is False
        order_id = placed["result"]["order_id"]
        assert placed["result"]["status"] == "PLACED"

        # Replay fails
        replay = await session.call_tool("place_order", {"confirmation_id": cid})
        assert replay["is_error"] is True

        # Tool 7: track_order
        tr = await session.call_tool("track_order", {"order_id": order_id})
        assert tr["is_error"] is False
        assert tr["result"]["order_id"] == order_id

        # Cross-user isolation via second MCP client
        client_b = TwiggyMCPClient(mcp_url=mcp_url, bearer_token=tok_b)
        async with client_b.connect() as session_b:
            cross_track = await session_b.call_tool("track_order", {"order_id": order_id})
            assert cross_track["is_error"] is True
            cross_cancel = await session_b.call_tool("cancel_order", {"order_id": order_id})
            assert cross_cancel["is_error"] is True

        # Tool 8: cancel_order (User A in PLACED state succeeds)
        cn = await session.call_tool("cancel_order", {"order_id": order_id})
        assert cn["is_error"] is False
        assert cn["result"]["status"] == "CANCELLED"
