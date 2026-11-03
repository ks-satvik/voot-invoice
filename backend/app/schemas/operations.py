from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field


class VendorWrite(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    email: EmailStr | None = None
    address: str | None = Field(default=None, max_length=2000)
    tax_identifier: str | None = Field(default=None, max_length=120)
    is_active: bool = True


class GLAccountWrite(BaseModel):
    code: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    keywords: list[str] = Field(default_factory=list, max_length=50)
    is_active: bool = True


class ResolutionRequest(BaseModel):
    status: Literal["RESOLVED", "ACCEPTED", "DISMISSED"]
    note: str | None = Field(default=None, max_length=2000)


class DuplicateDispositionRequest(BaseModel):
    disposition: Literal["DUPLICATE", "NOT_DUPLICATE"]


class RoleUpdate(BaseModel):
    role: Literal["ADMIN", "REVIEWER"]


class SettingsUpdate(BaseModel):
    organization_name: str | None = Field(default=None, min_length=1, max_length=200)
    preferences: dict | None = None
    full_name: str | None = Field(default=None, min_length=1, max_length=200)


class LinkVendorRequest(BaseModel):
    vendor_id: UUID | None


class AnalyticsFilter(BaseModel):
    date_from: date | None = None
    date_to: date | None = None
