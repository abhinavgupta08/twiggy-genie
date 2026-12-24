"""FastAPI authentication dependency resolving opaque Bearer tokens."""

from fastapi import Depends, Header
from sqlalchemy.orm import Session

from app.auth.security import parse_authorization_bearer
from app.auth.service import authenticate_bearer_token
from app.core.config import Settings, get_settings
from app.database.session import get_db
from app.models.base_entities import User


def get_bearer_token(authorization: str | None = Header(default=None)) -> str | None:
    return parse_authorization_bearer(authorization)


def get_current_user(
    raw_token: str | None = Depends(get_bearer_token),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> User:
    return authenticate_bearer_token(db, raw_token, settings)
