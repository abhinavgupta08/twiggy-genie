"""Shared domain exception hierarchy for consistent REST and MCP errors."""

from typing import Any, Dict, Optional


class TwiggyError(Exception):
    """Base error mapped cleanly to both HTTP status codes and MCP error payloads."""

    code: str = "INTERNAL_ERROR"
    http_status: int = 500

    def __init__(
        self,
        message: str,
        *,
        code: Optional[str] = None,
        http_status: Optional[int] = None,
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code
        if http_status is not None:
            self.http_status = http_status
        self.details = details or {}

    def to_dict(self) -> Dict[str, Any]:
        return {
            "error": {
                "code": self.code,
                "message": self.message,
                "details": self.details,
            }
        }


class AuthenticationError(TwiggyError):
    code = "UNAUTHORIZED"
    http_status = 401


class ForbiddenError(TwiggyError):
    code = "FORBIDDEN"
    http_status = 403


class NotFoundError(TwiggyError):
    code = "NOT_FOUND"
    http_status = 404


class ValidationDomainError(TwiggyError):
    code = "VALIDATION_ERROR"
    http_status = 400


class ConflictError(TwiggyError):
    code = "CONFLICT"
    http_status = 409


class GuardrailViolationError(TwiggyError):
    code = "GUARDRAIL_VIOLATION"
    http_status = 422


class ConfirmationError(TwiggyError):
    code = "CONFIRMATION_INVALID"
    http_status = 409


class HighValueApprovalRequiredError(TwiggyError):
    code = "HIGH_VALUE_APPROVAL_REQUIRED"
    http_status = 409


class RestaurantClosedError(TwiggyError):
    code = "RESTAURANT_CLOSED"
    http_status = 409
