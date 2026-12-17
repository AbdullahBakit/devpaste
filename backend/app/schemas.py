from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

RoleType = Literal["user", "moderator", "dev"]
DocType = Literal["personal_doc", "paste"]
VisibilityType = Literal["private", "unlisted", "public"]


# --- Auth & Users ---

class RegisterRequest(BaseModel):
    username: str = Field(min_length=3, max_length=50, pattern=r"^[a-zA-Z0-9_.-]+$")
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):
    identifier: str = Field(min_length=1, description="Username or email")
    password: str = Field(min_length=1)


class UserPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    email: str
    role: str
    storage_used_bytes: int
    storage_quota_bytes: int
    is_active: bool
    created_at: datetime


class AuthResponse(BaseModel):
    user: UserPublic
    access_token: str
    token_type: str = "bearer"


# --- API Keys ---

class ApiKeyCreateRequest(BaseModel):
    label: str = Field(min_length=1, max_length=100)


class ApiKeyInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    label: str
    last_used_at: datetime | None
    created_at: datetime


class ApiKeyCreatedResponse(ApiKeyInfo):
    raw_key: str


# --- Usage Analytics ---

class UsageGroupItem(BaseModel):
    key: str
    doc_count: int
    bytes_used: int


class LargestDocItem(BaseModel):
    slug: str
    title: str
    doc_type: str
    visibility: str
    size_bytes: int
    updated_at: datetime


class UsageResponse(BaseModel):
    storage_used_bytes: int
    storage_quota_bytes: int
    is_unlimited: bool
    bytes_remaining: int | None
    percent_used: float
    total_docs: int
    by_doc_type: list[UsageGroupItem]
    by_visibility: list[UsageGroupItem]
    largest_docs: list[LargestDocItem]


# --- Documents ---

class DocumentCreateRequest(BaseModel):
    title: str = Field(default="Untitled", max_length=200)
    content: str = Field(default="")
    doc_type: DocType = "personal_doc"
    visibility: VisibilityType = "private"
    language: str = Field(default="markdown", max_length=50)
    password: str | None = Field(default=None, min_length=1, max_length=128)
    is_live: bool = False
    burn_after_read: bool = False
    expires_in_minutes: int | None = Field(default=None, ge=1, le=525600)


class DocumentUpdateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    content: str | None = None
    doc_type: DocType | None = None
    visibility: VisibilityType | None = None
    language: str | None = Field(default=None, max_length=50)
    password: str | None = Field(default=None, max_length=128)
    clear_password: bool = False
    is_live: bool | None = None
    burn_after_read: bool | None = None
    expires_in_minutes: int | None = Field(default=None, ge=1, le=525600)
    clear_expiry: bool = False


class DocumentSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    slug: str
    owner_id: int | None
    doc_type: str
    visibility: str
    title: str
    language: str
    size_bytes: int
    has_password: bool = False
    is_live: bool
    burn_after_read: bool
    expires_at: datetime | None
    updated_at: datetime
    created_at: datetime


class DocumentDetail(DocumentSummary):
    content: str
    owner_username: str | None = None


class DocumentSaveResponse(BaseModel):
    document: DocumentDetail
    storage_used_bytes: int
    storage_quota_bytes: int


class SharedDocumentResponse(BaseModel):
    slug: str
    title: str
    doc_type: str
    visibility: str
    language: str
    size_bytes: int
    is_live: bool
    burn_after_read: bool
    requires_password: bool
    requires_burn_confirm: bool
    locked: bool
    content: str | None = None
    owner_username: str | None = None
    expires_at: datetime | None = None
    updated_at: datetime


class UnlockRequest(BaseModel):
    password: str | None = None
    confirm_burn: bool = False


# --- Moderation & Dev Admin ---

class ModDeleteDocRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class ModUserStatusRequest(BaseModel):
    is_active: bool
    reason: str = Field(min_length=3, max_length=500)


class DevSetRoleRequest(BaseModel):
    role: RoleType
    adjust_default_quota: bool = True
    reason: str = Field(default="Role updated by Dev", max_length=500)


class DevSetQuotaRequest(BaseModel):
    storage_quota_bytes: int = Field(ge=-1, description="Bytes limit, or -1 for unlimited")
    reason: str = Field(default="Quota adjusted by Dev", max_length=500)


class AuditLogEntry(BaseModel):
    id: int
    actor_id: int
    actor_username: str
    action: str
    target_type: str
    target_id: int
    reason: str | None
    created_at: datetime