from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import ROLE_DEFAULT_QUOTAS, ApiKey, Document, User
from app.schemas import (
    ApiKeyCreatedResponse,
    ApiKeyCreateRequest,
    ApiKeyInfo,
    AuthResponse,
    LargestDocItem,
    LoginRequest,
    RegisterRequest,
    UsageGroupItem,
    UsageResponse,
    UserPublic,
)
from app.security import (
    clear_session_cookie,
    create_access_token,
    generate_api_key,
    get_current_user,
    hash_password,
    set_session_cookie,
    verify_password,
)

router = APIRouter(prefix="/api", tags=["Auth & Profile"])


@router.post("/auth/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, response: Response, db: Session = Depends(get_db)):
    existing = (
        db.query(User)
        .filter(or_(User.username == payload.username, User.email == payload.email.lower()))
        .first()
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Username or email is already taken.",
        )

    is_first_user = db.query(User.id).first() is None
    role = "dev" if is_first_user else "user"

    user = User(
        username=payload.username,
        email=payload.email.lower(),
        password_hash=hash_password(payload.password),
        role=role,
        storage_used_bytes=0,
        storage_quota_bytes=ROLE_DEFAULT_QUOTAS[role],
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    token = create_access_token(user)
    set_session_cookie(response, token)
    return AuthResponse(user=UserPublic.model_validate(user), access_token=token)


@router.post("/auth/login", response_model=AuthResponse)
def login(payload: LoginRequest, response: Response, db: Session = Depends(get_db)):
    ident = payload.identifier.strip()
    user = (
        db.query(User)
        .filter(or_(User.username == ident, User.email == ident.lower()))
        .first()
    )
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials.",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is suspended.",
        )

    token = create_access_token(user)
    set_session_cookie(response, token)
    return AuthResponse(user=UserPublic.model_validate(user), access_token=token)


@router.post("/auth/logout")
def logout(response: Response):
    clear_session_cookie(response)
    return {"message": "Logged out."}


@router.get("/me", response_model=UserPublic)
def get_me(user: User = Depends(get_current_user)):
    return user


@router.get("/me/usage", response_model=UsageResponse)
def get_my_usage(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    type_rows = (
        db.query(
            Document.doc_type,
            func.count(Document.id),
            func.coalesce(func.sum(Document.size_bytes), 0),
        )
        .filter(Document.owner_id == user.id)
        .group_by(Document.doc_type)
        .all()
    )
    vis_rows = (
        db.query(
            Document.visibility,
            func.count(Document.id),
            func.coalesce(func.sum(Document.size_bytes), 0),
        )
        .filter(Document.owner_id == user.id)
        .group_by(Document.visibility)
        .all()
    )
    largest = (
        db.query(Document)
        .filter(Document.owner_id == user.id)
        .order_by(Document.size_bytes.desc())
        .limit(5)
        .all()
    )

    total_docs = sum(int(r[1]) for r in type_rows)
    is_unlimited = user.storage_quota_bytes == -1
    if is_unlimited:
        bytes_remaining = None
        percent_used = 0.0
    elif user.storage_quota_bytes == 0:
        bytes_remaining = 0
        percent_used = 100.0 if user.storage_used_bytes > 0 else 0.0
    else:
        bytes_remaining = max(0, user.storage_quota_bytes - user.storage_used_bytes)
        percent_used = round((user.storage_used_bytes / user.storage_quota_bytes) * 100, 2)

    return UsageResponse(
        storage_used_bytes=user.storage_used_bytes,
        storage_quota_bytes=user.storage_quota_bytes,
        is_unlimited=is_unlimited,
        bytes_remaining=bytes_remaining,
        percent_used=percent_used,
        total_docs=total_docs,
        by_doc_type=[
            UsageGroupItem(key=row[0], doc_count=int(row[1]), bytes_used=int(row[2]))
            for row in type_rows
        ],
        by_visibility=[
            UsageGroupItem(key=row[0], doc_count=int(row[1]), bytes_used=int(row[2]))
            for row in vis_rows
        ],
        largest_docs=[
            LargestDocItem(
                slug=d.slug,
                title=d.title,
                doc_type=d.doc_type,
                visibility=d.visibility,
                size_bytes=d.size_bytes,
                updated_at=d.updated_at,
            )
            for d in largest
        ],
    )


@router.get("/me/api-keys", response_model=list[ApiKeyInfo])
def list_api_keys(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return (
        db.query(ApiKey)
        .filter(ApiKey.user_id == user.id)
        .order_by(ApiKey.created_at.desc())
        .all()
    )


@router.post("/me/api-keys", response_model=ApiKeyCreatedResponse, status_code=status.HTTP_201_CREATED)
def create_api_key(
    payload: ApiKeyCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    raw_key, key_hash = generate_api_key()
    record = ApiKey(user_id=user.id, key_hash=key_hash, label=payload.label.strip())
    db.add(record)
    db.commit()
    db.refresh(record)
    return ApiKeyCreatedResponse(
        id=record.id,
        label=record.label,
        last_used_at=record.last_used_at,
        created_at=record.created_at,
        raw_key=raw_key,
    )


@router.delete("/me/api-keys/{key_id}")
def revoke_api_key(
    key_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    record = db.query(ApiKey).filter(ApiKey.id == key_id, ApiKey.user_id == user.id).first()
    if not record:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="API key not found.")
    db.delete(record)
    db.commit()
    return {"message": "API key revoked."}