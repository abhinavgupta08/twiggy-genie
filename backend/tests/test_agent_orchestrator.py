"""Unit tests for explicit approval parsing and exact MCP tool contract."""

from app.agent.orchestrator import EXACT_MCP_TOOLS, is_explicit_user_approval


def test_exact_eight_mcp_tools():
    assert EXACT_MCP_TOOLS == {
        "search_restaurants",
        "get_menu",
        "add_to_cart",
        "view_cart",
        "preview_order",
        "place_order",
        "track_order",
        "cancel_order",
    }


def test_explicit_approval_detection():
    assert is_explicit_user_approval("yes") is True
    assert is_explicit_user_approval("Yes, place the order") is True
    assert is_explicit_user_approval("confirm") is True
    assert is_explicit_user_approval("go ahead") is True
    assert is_explicit_user_approval("haan kar do") is True

    # Negated / conditional / ambiguous replies MUST NOT approve
    assert is_explicit_user_approval("yes, but change paneer to dal") is False
    assert is_explicit_user_approval("wait, swap the drink") is False
    assert is_explicit_user_approval("don't confirm yet") is False
    assert is_explicit_user_approval("no thanks") is False
    assert is_explicit_user_approval("maybe later") is False
    assert is_explicit_user_approval("") is False
