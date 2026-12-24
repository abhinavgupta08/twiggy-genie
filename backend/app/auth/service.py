"""Authentication & user profile service shared by REST and MCP auth middleware."""

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.auth.security import (
    generate_bearer_token,
    hash_bearer_token,
    hash_password,
    token_expiry,
    verify_password,
)
from app.core.config import Settings
from app.core.errors import AuthenticationError, ConflictError, NotFoundError
from app.models.base_entities import Address, AuthToken, User, UserProfile
from app.schemas.auth import (
    AddressInput,
    AddressResponse,
    CreateAddressRequest,
    EvalTokenRequest,
    LoginRequest,
    ProfileUpdateRequest,
    SignupRequest,
    UserProfileResponse,
)
from app.services.guardrails import normalize_allergen_list, normalize_diet


def _issue_token(db: Session, user_id: str, settings: Settings, *, is_eval_token: bool) -> str:
    raw = generate_bearer_token()
    digest = hash_bearer_token(raw, settings.token_pepper)
    hours = settings.eval_token_expire_hours if is_eval_token else settings.access_token_expire_hours
    token = AuthToken(
        user_id=user_id,
        token_hash=digest,
        is_eval_token=is_eval_token,
        expires_at=token_expiry(hours),
    )
    db.add(token)
    db.commit()
    return raw


def _serialize_address(a: Address) -> AddressResponse:
    return AddressResponse(
        id=a.id,
        label=a.label,
        line1=a.line1,
        city=a.city,
        latitude=a.latitude,
        longitude=a.longitude,
        is_default=a.is_default,
    )


def build_profile_response(user: User) -> UserProfileResponse:
    profile = user.profile
    sorted_addrs = sorted(user.addresses, key=lambda a: (not a.is_default, a.created_at))
    default_addr = sorted_addrs[0] if sorted_addrs else None
    addr_payload = (
        AddressInput(
            label=default_addr.label,
            line1=default_addr.line1,
            city=default_addr.city,
            latitude=default_addr.latitude,
            longitude=default_addr.longitude,
        )
        if default_addr
        else None
    )
    return UserProfileResponse(
        user_id=user.id,
        name=user.name,
        email=user.email,
        is_eval_user=user.is_eval_user,
        diet=profile.diet,
        allergens=list(profile.allergens or []),
        city=profile.city,
        default_budget=float(profile.default_budget),
        address=addr_payload,
        addresses=[_serialize_address(a) for a in sorted_addrs],
        preferred_cuisines=list(profile.preferred_cuisines or []),
        spice_preference=profile.spice_preference,
        preferred_restaurants=list(profile.preferred_restaurants or []),
    )


def list_addresses(db: Session, user_id: str) -> list[AddressResponse]:
    addrs = list(
        db.scalars(select(Address).where(Address.user_id == user_id)).all()
    )
    addrs.sort(key=lambda a: (not a.is_default, a.created_at))
    return [_serialize_address(a) for a in addrs]


def add_address(db: Session, user_id: str, req: CreateAddressRequest) -> AddressResponse:
    user = db.scalar(
        select(User)
        .options(joinedload(User.profile), joinedload(User.addresses))
        .where(User.id == user_id)
    )
    if not user:
        raise NotFoundError("User not found.")

    make_default = req.set_default or len(user.addresses) == 0
    if make_default:
        for existing in user.addresses:
            existing.is_default = False
        if user.profile and req.city.strip():
            user.profile.city = req.city.strip()

    addr = Address(
        user_id=user_id,
        label=req.label.strip() or "Home",
        line1=req.line1.strip(),
        city=req.city.strip(),
        latitude=req.latitude,
        longitude=req.longitude,
        is_default=make_default,
    )
    db.add(addr)
    db.commit()
    db.refresh(addr)
    return _serialize_address(addr)


def set_default_address(db: Session, user_id: str, address_id: str) -> list[AddressResponse]:
    user = db.scalar(
        select(User)
        .options(joinedload(User.profile), joinedload(User.addresses))
        .where(User.id == user_id)
    )
    if not user:
        raise NotFoundError("User not found.")
    target = next((a for a in user.addresses if a.id == address_id), None)
    if not target:
        raise NotFoundError("Address not found.", code="ADDRESS_NOT_FOUND")
    for a in user.addresses:
        a.is_default = a.id == address_id
    if user.profile and target.city.strip():
        user.profile.city = target.city.strip()
    db.commit()
    return list_addresses(db, user_id)


def delete_address(db: Session, user_id: str, address_id: str) -> list[AddressResponse]:
    user = db.scalar(
        select(User)
        .options(joinedload(User.profile), joinedload(User.addresses))
        .where(User.id == user_id)
    )
    if not user:
        raise NotFoundError("User not found.")
    target = next((a for a in user.addresses if a.id == address_id), None)
    if not target:
        raise NotFoundError("Address not found.", code="ADDRESS_NOT_FOUND")
    was_default = target.is_default
    db.delete(target)
    db.flush()
    remaining = [a for a in user.addresses if a.id != address_id]
    if was_default and remaining:
        remaining[0].is_default = True
        if user.profile and remaining[0].city.strip():
            user.profile.city = remaining[0].city.strip()
    db.commit()
    return list_addresses(db, user_id)


def signup_user(db: Session, req: SignupRequest, settings: Settings) -> tuple[str, UserProfileResponse]:
    existing = db.scalar(select(User).where(User.email == req.email))
    if existing:
        raise ConflictError("An account with this email already exists.", code="EMAIL_EXISTS")

    user = User(
        email=req.email,
        name=req.name.strip(),
        password_hash=hash_password(req.password),
        is_eval_user=False,
    )
    profile = UserProfile(
        diet=normalize_diet(req.diet),
        allergens=normalize_allergen_list(req.allergens),
        city=req.city.strip(),
        default_budget=float(req.budget),
    )
    user.profile = profile
    if req.address:
        user.addresses.append(
            Address(
                label=req.address.label,
                line1=req.address.line1,
                city=req.address.city or req.city.strip(),
                latitude=req.address.latitude,
                longitude=req.address.longitude,
                is_default=True,
            )
        )
    elif req.city.strip():
        user.addresses.append(Address(label="Home", line1="", city=req.city.strip(), is_default=True))

    db.add(user)
    db.flush()
    token = _issue_token(db, user.id, settings, is_eval_token=False)
    return token, build_profile_response(user)


def login_user(db: Session, req: LoginRequest, settings: Settings) -> tuple[str, UserProfileResponse]:
    email = req.email.strip().lower()
    user = db.scalar(
        select(User)
        .options(joinedload(User.profile), joinedload(User.addresses))
        .where(User.email == email)
    )
    if not user or not user.password_hash or not verify_password(req.password, user.password_hash):
        raise AuthenticationError("Invalid email or password.", code="INVALID_CREDENTIALS")
    token = _issue_token(db, user.id, settings, is_eval_token=False)
    return token, build_profile_response(user)


def create_eval_user_and_token(db: Session, req: EvalTokenRequest, settings: Settings) -> str:
    """Create a fresh isolated real user matching the eval contract and return a Bearer token."""
    user = User(
        email=None,
        name=f"Eval User ({req.diet}, {req.city or 'any'})",
        password_hash=None,
        is_eval_user=True,
    )
    user.profile = UserProfile(
        diet=normalize_diet(req.diet),
        allergens=normalize_allergen_list(req.allergens),
        city=req.city.strip(),
        default_budget=float(req.budget),
    )
    if req.city.strip():
        user.addresses.append(Address(label="Eval Default", line1="", city=req.city.strip(), is_default=True))
    db.add(user)
    db.flush()
    return _issue_token(db, user.id, settings, is_eval_token=True)


def authenticate_bearer_token(db: Session, raw_token: Optional[str], settings: Settings) -> User:
    if not raw_token:
        raise AuthenticationError("Missing Bearer token.", code="MISSING_TOKEN")

    digest = hash_bearer_token(raw_token, settings.token_pepper)
    tok = db.scalar(
        select(AuthToken)
        .options(
            joinedload(AuthToken.user).joinedload(User.profile),
            joinedload(AuthToken.user).joinedload(User.addresses),
        )
        .where(AuthToken.token_hash == digest)
    )
    if not tok or tok.revoked_at is not None:
        raise AuthenticationError("Invalid or revoked Bearer token.", code="INVALID_TOKEN")

    expires_at = tok.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if datetime.now(timezone.utc) >= expires_at:
        raise AuthenticationError("Bearer token has expired.", code="EXPIRED_TOKEN")

    return tok.user


def revoke_bearer_token(db: Session, raw_token: str, settings: Settings) -> None:
    digest = hash_bearer_token(raw_token, settings.token_pepper)
    tok = db.scalar(select(AuthToken).where(AuthToken.token_hash == digest))
    if tok and tok.revoked_at is None:
        tok.revoked_at = datetime.now(timezone.utc)
        db.commit()


def update_user_profile(db: Session, user_id: str, req: ProfileUpdateRequest) -> UserProfileResponse:
    user = db.scalar(
        select(User)
        .options(joinedload(User.profile), joinedload(User.addresses))
        .where(User.id == user_id)
    )
    if not user or not user.profile:
        raise NotFoundError("User profile not found.")

    if req.diet is not None:
        user.profile.diet = normalize_diet(req.diet)
    if req.allergens is not None:
        user.profile.allergens = normalize_allergen_list(req.allergens)
    if req.city is not None:
        user.profile.city = req.city.strip()
    if req.default_budget is not None:
        user.profile.default_budget = float(req.default_budget)
    if req.spice_preference is not None:
        user.profile.spice_preference = req.spice_preference.strip() or None
    if req.preferred_cuisines is not None:
        user.profile.preferred_cuisines = [c.strip() for c in req.preferred_cuisines if c.strip()]

    if req.address is not None:
        for addr in user.addresses:
            addr.is_default = False
        user.addresses.append(
            Address(
                label=req.address.label,
                line1=req.address.line1,
                city=req.address.city or user.profile.city,
                latitude=req.address.latitude,
                longitude=req.address.longitude,
                is_default=True,
            )
        )

    db.commit()
    db.refresh(user)
    return build_profile_response(user)
