"""Explicit Genie agent conversation states."""

from enum import Enum


class AgentState(str, Enum):
    IDLE = "IDLE"
    SEARCHING = "SEARCHING"
    MENU_VIEW = "MENU_VIEW"
    CART_BUILDING = "CART_BUILDING"
    PREVIEW_READY = "PREVIEW_READY"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    ORDER_PLACED = "ORDER_PLACED"
