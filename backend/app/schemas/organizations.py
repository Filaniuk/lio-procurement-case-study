import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator

MemberRole = Literal["admin", "buyer", "requester"]

# Request fields an organization may optionally mark as required. (The other
# request fields are always required by the app.)
ConfigurableRequiredField = Literal["vat_id", "department"]


class CommodityRule(BaseModel):
    """Requests for these items are booked under this group."""

    model_config = ConfigDict(extra="forbid")

    items: str = Field(min_length=1)
    synonyms: list[str] = Field(default_factory=list)
    commodity_group_id: int
    # Above the min, up to the max
    min_unit_price: float | None = Field(default=None, ge=0)
    max_unit_price: float | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def _min_below_max(self) -> "CommodityRule":
        if (
            self.min_unit_price is not None
            and self.max_unit_price is not None
            and self.min_unit_price >= self.max_unit_price
        ):
            raise ValueError("min_unit_price must be below max_unit_price")
        return self

    def overlaps(self, other: "CommodityRule") -> bool:
        """Whether the unit price ranges overlap."""
        return _below(self.min_unit_price, other.max_unit_price) and _below(
            other.min_unit_price, self.max_unit_price
        )


def _below(start: float | None, end: float | None) -> bool:
    return start is None or end is None or start < end


class OrganizationSettings(BaseModel):
    """Per-organization configuration. Stored as JSONB, validated here.

    This is the reference pattern for tenant config: keep the storage flexible,
    but validate the shape at the edge so it can't drift into a free-for-all.
    """

    model_config = ConfigDict(extra="forbid")

    required_fields: list[ConfigurableRequiredField] = Field(default_factory=list)
    commodity_rules: list[CommodityRule] = Field(default_factory=list)
    auto_approval_limit: float | None = Field(default=None, gt=0)


class OrganizationCreate(BaseModel):
    name: str
    slug: str


class OrganizationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str
    created_at: datetime
    updated_at: datetime


class MyOrganizationOut(OrganizationOut):
    role: MemberRole


class MemberProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    full_name: str | None = None
    avatar_url: str | None = None


class MemberOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    user_id: uuid.UUID
    role: MemberRole
    created_at: datetime
    # Named to match the Supabase join key the frontend already renders.
    profiles: MemberProfileOut | None = None


class InviteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    email: str
    role: str
    invited_by: uuid.UUID
    expires_at: datetime
    accepted_at: datetime | None
    created_at: datetime


class MembersResponse(BaseModel):
    members: list[MemberOut]
    invites: list[InviteOut]


class InviteCreate(BaseModel):
    email: EmailStr
    role: MemberRole = "requester"


class InviteAccept(BaseModel):
    token: str
