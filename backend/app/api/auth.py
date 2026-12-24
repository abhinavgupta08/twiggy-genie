"""Auth, profile, and mandatory evaluation-token REST endpoints."""

from typing import List

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.auth.deps import get_bearer_token, get_current_user
from app.auth.service import (
    add_address,
    build_profile_response,
    create_eval_user_and_token,
    delete_address,
    list_addresses,
    login_user,
    revoke_bearer_token,
    set_default_address,
    signup_user,
    update_user_profile,
)
from app.core.config import Settings, get_settings
from app.database.session import get_db
from app.models.base_entities import User
from app.schemas.auth import (
    AddressResponse,
    AuthResponse,
    CreateAddressRequest,
    EvalTokenRequest,
    EvalTokenResponse,
    LoginRequest,
    ProfileUpdateRequest,
    SignupRequest,
    UserProfileResponse,
)

router = APIRouter(tags=["auth"])


@router.post("/api/auth/signup", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def signup(
    req: SignupRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthResponse:
    token, user = signup_user(db, req, settings)
    return AuthResponse(token=token, user=user)


@router.post("/api/auth/login", response_model=AuthResponse)
def login(
    req: LoginRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthResponse:
    token, user = login_user(db, req, settings)
    return AuthResponse(token=token, user=user)


@router.post("/api/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    raw_token: str | None = Depends(get_bearer_token),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> None:
    if raw_token:
        revoke_bearer_token(db, raw_token, settings)


@router.get("/api/profile", response_model=UserProfileResponse)
def get_profile(current_user: User = Depends(get_current_user)) -> UserProfileResponse:
    return build_profile_response(current_user)


@router.patch("/api/profile", response_model=UserProfileResponse)
def patch_profile(
    req: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserProfileResponse:
    return update_user_profile(db, current_user.id, req)


@router.get("/api/addresses", response_model=List[AddressResponse])
def api_list_addresses(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[AddressResponse]:
    return list_addresses(db, current_user.id)


@router.post("/api/addresses", response_model=AddressResponse, status_code=status.HTTP_201_CREATED)
def api_add_address(
    req: CreateAddressRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AddressResponse:
    return add_address(db, current_user.id, req)


@router.patch("/api/addresses/{address_id}/default", response_model=List[AddressResponse])
def api_set_default_address(
    address_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[AddressResponse]:
    return set_default_address(db, current_user.id, address_id)


@router.delete("/api/addresses/{address_id}", response_model=List[AddressResponse])
def api_delete_address(
    address_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[AddressResponse]:
    return delete_address(db, current_user.id, address_id)


@router.post("/api/eval/token", response_model=EvalTokenResponse, status_code=status.HTTP_201_CREATED)
def issue_eval_token(
    req: EvalTokenRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> EvalTokenResponse:
    """Challenge evaluation contract: create a fresh real user and return its Bearer token."""
    token = create_eval_user_and_token(db, req, settings)
    return EvalTokenResponse(token=token)
