"""Pydantic schemas for auth, user profile, and the required /api/eval/token contract."""

from typing import List, Literal, Optional

from pydantic import BaseModel, Field, field_validator

from app.services.guardrails import normalize_allergen_list

DietType = Literal["veg", "jain", "eggetarian", "nonveg"]


class AddressInput(BaseModel):
    label: str = Field(default="Home", max_length=60)
    line1: str = Field(default="", max_length=255)
    city: str = Field(default="", max_length=80)
    latitude: Optional[float] = Field(default=None, ge=-90, le=90)
    longitude: Optional[float] = Field(default=None, ge=-180, le=180)


class CreateAddressRequest(AddressInput):
    line1: str = Field(min_length=3, max_length=255)
    city: str = Field(min_length=2, max_length=80)
    set_default: bool = True


class AddressResponse(BaseModel):
    id: str
    label: str
    line1: str
    city: str
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    is_default: bool = False


class SignupRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=8, max_length=128)
    diet: DietType = "veg"
    allergens: List[str] = Field(default_factory=list)
    city: str = Field(default="", max_length=80)
    budget: float = Field(default=500.0, gt=0, le=50000)
    address: Optional[AddressInput] = None

    @field_validator("allergens", mode="before")
    @classmethod
    def _clean_allergens(cls, v):
        return normalize_allergen_list(v)

    @field_validator("email")
    @classmethod
    def _clean_email(cls, v: str) -> str:
        email = v.strip().lower()
        if "@" not in email or "." not in email.split("@")[-1]:
            raise ValueError("Please provide a valid email address.")
        return email


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=128)


class EvalTokenRequest(BaseModel):
    """Exact contract required by the challenge automated grader."""

    diet: DietType = "veg"
    allergens: List[str] = Field(default_factory=list)
    city: str = Field(default="", max_length=80)
    budget: float = Field(default=500.0, gt=0, le=50000)

    @field_validator("allergens", mode="before")
    @classmethod
    def _clean_allergens(cls, v):
        return normalize_allergen_list(v)


class EvalTokenResponse(BaseModel):
    token: str


class ProfileUpdateRequest(BaseModel):
    diet: Optional[DietType] = None
    allergens: Optional[List[str]] = None
    city: Optional[str] = Field(default=None, max_length=80)
    default_budget: Optional[float] = Field(default=None, gt=0, le=50000)
    address: Optional[AddressInput] = None
    spice_preference: Optional[str] = Field(default=None, max_length=30)
    preferred_cuisines: Optional[List[str]] = None

    @field_validator("allergens", mode="before")
    @classmethod
    def _clean_allergens(cls, v):
        if v is None:
            return None
        return normalize_allergen_list(v)


class UserProfileResponse(BaseModel):
    user_id: str
    name: str
    email: Optional[str]
    is_eval_user: bool
    diet: DietType
    allergens: List[str]
    city: str
    default_budget: float
    address: Optional[AddressInput] = None
    addresses: List[AddressResponse] = Field(default_factory=list)
    preferred_cuisines: List[str] = Field(default_factory=list)
    spice_preference: Optional[str] = None
    preferred_restaurants: List[str] = Field(default_factory=list)


class AuthResponse(BaseModel):
    token: str
    user: UserProfileResponse
