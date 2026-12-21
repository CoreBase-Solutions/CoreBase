"""Strict Pydantic v2 schemas for CoreBase API boundaries."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from corebase.core.money import normalize_currency


class StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class StrictOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class PaginatedResponse[T](StrictOutput):
    items: list[T]
    total: int
    limit: int
    offset: int


class HealthResponse(StrictOutput):
    status: Literal["ok"] = "ok"
    env: str


class LoginRequest(StrictInput):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)
    tenant_slug: str | None = Field(default=None, min_length=2, max_length=64)
    totp_code: str | None = Field(default=None, min_length=6, max_length=12)


class MeResponse(StrictOutput):
    tenant_id: UUID
    user_id: UUID
    email: str
    display_name: str
    permissions: list[str]
    csrf_token: str | None = None
    totp_enabled: bool = False


class MfaSetupOut(StrictOutput):
    secret: str
    otpauth_uri: str


class MfaCodeRequest(StrictInput):
    code: str = Field(min_length=6, max_length=12)


class SessionOut(StrictOutput):
    id: UUID
    ip_address: str | None
    user_agent: str | None
    expires_at: datetime
    created_at: datetime
    is_current: bool = False


class PasswordResetInitRequest(StrictInput):
    email: str = Field(min_length=3, max_length=254)
    tenant_slug: str | None = Field(default=None, min_length=2, max_length=64)


class PasswordResetConfirmRequest(StrictInput):
    token: str = Field(min_length=16, max_length=256)
    new_password: str = Field(min_length=8, max_length=256)


TaxRegime = Literal["simplified", "vat", "profit"]
VoenType = Literal["legal", "individual"]
AccountingMethod = Literal["cash", "accrual"]


class CompanyCreate(StrictInput):
    code: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=200)
    currency: str = Field(default="AZN", min_length=3, max_length=3)
    country_code: str = Field(default="AZ", min_length=2, max_length=2)
    tax_id: str | None = Field(default=None, max_length=64)
    tax_regime: TaxRegime = "simplified"
    is_vat_payer: bool = False
    voen_type: VoenType | None = None
    accounting_method: AccountingMethod = "accrual"
    legal_address: str | None = Field(default=None, max_length=300)
    bank_name: str | None = Field(default=None, max_length=150)
    iban: str | None = Field(default=None, max_length=64)
    swift: str | None = Field(default=None, max_length=32)
    require_four_eyes: bool = True

    @field_validator("currency")
    @classmethod
    def _validate_currency(cls, value: str) -> str:
        return normalize_currency(value)

    @field_validator("country_code")
    @classmethod
    def _validate_country(cls, value: str) -> str:
        code = value.strip().upper()
        if len(code) != 2 or not code.isascii() or not code.isalpha():
            raise ValueError("Country code must be a 2-letter ISO-3166 alpha-2 code.")
        return code


class CompanyUpdate(StrictInput):
    version: int = Field(ge=1)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    tax_id: str | None = Field(default=None, max_length=64)
    tax_regime: TaxRegime | None = None
    is_vat_payer: bool | None = None
    voen_type: VoenType | None = None
    accounting_method: AccountingMethod | None = None
    legal_address: str | None = Field(default=None, max_length=300)
    bank_name: str | None = Field(default=None, max_length=150)
    iban: str | None = Field(default=None, max_length=64)
    swift: str | None = Field(default=None, max_length=32)
    require_four_eyes: bool | None = None
    is_active: bool | None = None


class CompanyOut(StrictOutput):
    id: UUID
    code: str
    name: str
    currency: str
    country_code: str
    tax_id: str | None
    tax_regime: str
    is_vat_payer: bool = False
    voen_type: str | None = None
    accounting_method: str = "accrual"
    legal_address: str | None
    bank_name: str | None
    iban: str | None
    swift: str | None
    require_four_eyes: bool = True
    is_active: bool
    version: int
    created_at: datetime


class BranchCreate(StrictInput):
    company_id: UUID
    code: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=200)


class BranchOut(StrictOutput):
    id: UUID
    company_id: UUID
    code: str
    name: str
    is_active: bool
    created_at: datetime


class PartyCreate(StrictInput):
    party_type: Literal["organization", "person"] = "organization"
    code: str | None = Field(default=None, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    email: str | None = Field(default=None, max_length=254)
    phone: str | None = Field(default=None, max_length=64)
    tax_id: str | None = Field(default=None, max_length=64)
    legal_address: str | None = Field(default=None, max_length=300)
    bank_name: str | None = Field(default=None, max_length=150)
    iban: str | None = Field(default=None, max_length=64)
    swift: str | None = Field(default=None, max_length=32)
    private_note: str | None = Field(default=None, max_length=2000)
    is_customer: bool = False
    is_vendor: bool = False


class PartyUpdate(StrictInput):
    version: int = Field(ge=1)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    code: str | None = Field(default=None, max_length=64)
    email: str | None = Field(default=None, max_length=254)
    phone: str | None = Field(default=None, max_length=64)
    tax_id: str | None = Field(default=None, max_length=64)
    legal_address: str | None = Field(default=None, max_length=300)
    bank_name: str | None = Field(default=None, max_length=150)
    iban: str | None = Field(default=None, max_length=64)
    swift: str | None = Field(default=None, max_length=32)
    private_note: str | None = Field(default=None, max_length=2000)
    is_customer: bool | None = None
    is_vendor: bool | None = None
    is_active: bool | None = None


class PartyOut(StrictOutput):
    id: UUID
    party_type: str
    code: str | None
    name: str
    email: str | None
    phone: str | None
    tax_id: str | None
    legal_address: str | None
    bank_name: str | None
    iban: str | None
    swift: str | None
    private_note: str | None
    is_customer: bool
    is_vendor: bool
    is_active: bool
    version: int
    created_at: datetime


class PasswordChangeRequest(StrictInput):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=8, max_length=256)


class PasswordResetRequest(StrictInput):
    new_password: str = Field(min_length=8, max_length=256)


class AuditLogOut(StrictOutput):
    id: UUID
    actor_id: UUID | None
    action: str
    resource_type: str
    resource_id: str
    payload: dict[str, Any]
    created_at: datetime


class UserCreate(StrictInput):
    email: str = Field(min_length=3, max_length=254)
    display_name: str = Field(min_length=1, max_length=150)
    password: str = Field(min_length=8, max_length=256)


class UserStatusUpdate(StrictInput):
    is_active: bool


class UserOut(StrictOutput):
    id: UUID
    email: str
    display_name: str
    is_active: bool
    created_at: datetime


class PermissionOut(StrictOutput):
    key: str
    module: str
    description: str


class RoleCreate(StrictInput):
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=300)
    permissions: list[str] = Field(default_factory=list)


class RoleOut(StrictOutput):
    id: UUID
    name: str
    description: str
    is_system: bool
    permissions: list[str]
    created_at: datetime


class RoleAssignmentCreate(StrictInput):
    user_id: UUID
    role_id: UUID
    scope_type: Literal["tenant", "company", "branch"] = "tenant"
    scope_id: UUID | None = None


class RoleAssignmentOut(StrictOutput):
    id: UUID
    user_id: UUID
    role_id: UUID
    scope_type: str
    scope_id: UUID | None
    created_at: datetime


class NumberSeriesUpsert(StrictInput):
    company_id: UUID
    doc_type: str = Field(min_length=1, max_length=32)
    prefix: str = Field(min_length=1, max_length=16)
    padding: int = Field(default=5, ge=1, le=12)
    is_active: bool = True
    reset_yearly: bool = False


class NumberSeriesOut(StrictOutput):
    id: UUID
    company_id: UUID
    doc_type: str
    prefix: str
    next_number: int
    padding: int
    is_active: bool
    reset_yearly: bool = False
    last_reset_year: int | None = None


class ApprovalCreate(StrictInput):
    company_id: UUID
    resource_type: str = Field(min_length=1, max_length=64)
    resource_id: str = Field(min_length=1, max_length=128)
    resource_version: int = Field(default=1, ge=1)
    action: str = Field(min_length=1, max_length=64)


class ApprovalDecision(StrictInput):
    decision: Literal["approved", "rejected"]
    note: str | None = Field(default=None, max_length=500)


class ApprovalOut(StrictOutput):
    id: UUID
    company_id: UUID
    resource_type: str
    resource_id: str
    resource_version: int
    action: str
    status: str
    requested_by: UUID
    decided_by: UUID | None
    decision_note: str | None
    created_at: datetime
    decided_at: datetime | None


class TenantModuleUpdate(StrictInput):
    is_enabled: bool
    consented_permissions: list[str] = Field(default_factory=list)


class TenantModuleOut(StrictOutput):
    module_key: str
    is_enabled: bool
    consented_permissions: list[str]
    updated_at: datetime


class LicenseStatusOut(StrictOutput):
    customer_name: str
    mode: str
    is_valid: bool
    licensed_modules: list[str]
    max_users: int
    active_users: int
    expires_at: str | None
    reason: str | None = None


class AttachmentOut(StrictOutput):
    id: UUID
    resource_type: str
    resource_id: str
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    uploaded_by: UUID | None
    created_at: datetime
