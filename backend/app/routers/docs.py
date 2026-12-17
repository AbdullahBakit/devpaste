from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import PlainTextResponse
from sqlalchemy import or_
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile

from app.database import get_db
from app.models import Document, User, utc_now
from app.schemas import (
    DocumentCreateRequest,
    DocumentDetail,
    DocumentSaveResponse,
    DocumentSummary,
    DocumentUpdateRequest,
    SharedDocumentResponse,
    UnlockRequest,
)
from app.security import get_current_user, get_optional_user, hash_password, verify_password
from app.services import (
    MAX_SINGLE_DOC_BYTES,
    delete_document_and_refund,
    generate_unique_slug,
    is_expired,
    utf8_size,
    validate_and_apply_quota,
)

router = APIRouter(tags=["Documents & Pastes"])


def _to_summary(doc: Document) -> DocumentSummary:
    return DocumentSummary(
        id=doc.id,
        slug=doc.slug,
        owner_id=doc.owner_id,
        doc_type=doc.doc_type,
        visibility=doc.visibility,
        title=doc.title,
        language=doc.language,
        size_bytes=doc.size_bytes,
        has_password=doc.password_hash is not None,
        is_live=doc.is_live,
        burn_after_read=doc.burn_after_read,
        expires_at=doc.expires_at,
        updated_at=doc.updated_at,
        created_at=doc.created_at,
    )


def _to_detail(doc: Document) -> DocumentDetail:
    return DocumentDetail(
        **_to_summary(doc).model_dump(),
        content=doc.content,
        owner_username=doc.owner.username if doc.owner else None,
    )


def _get_live_doc_or_404(db: Session, slug: str) -> Document:
    doc = db.query(Document).filter(Document.slug == slug).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    if is_expired(doc):
        delete_document_and_refund(db, doc)
        db.commit()
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document has expired.")
    return doc


# --- Personal Docs Workspace ---

@router.get("/api/docs", response_model=list[DocumentSummary])
def list_my_docs(
    q: str | None = Query(default=None, max_length=100),
    doc_type: str | None = Query(default=None),
    visibility: str | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(Document).filter(Document.owner_id == user.id)
    if doc_type:
        query = query.filter(Document.doc_type == doc_type)
    if visibility:
        query = query.filter(Document.visibility == visibility)
    if q:
        pattern = f"%{q.strip()}%"
        query = query.filter(or_(Document.title.ilike(pattern), Document.content.ilike(pattern)))

    docs = query.order_by(Document.updated_at.desc()).all()
    active_docs = []
    expired_found = False
    for doc in docs:
        if is_expired(doc):
            delete_document_and_refund(db, doc)
            expired_found = True
        else:
            active_docs.append(_to_summary(doc))
    if expired_found:
        db.commit()
    return active_docs


@router.post("/api/docs", response_model=DocumentSaveResponse, status_code=status.HTTP_201_CREATED)
def create_doc(
    payload: DocumentCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    size = utf8_size(payload.content)
    if size > MAX_SINGLE_DOC_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"Single document exceeds {MAX_SINGLE_DOC_BYTES} byte limit.",
        )

    validate_and_apply_quota(user, size)

    expires_at = (
        utc_now() + timedelta(minutes=payload.expires_in_minutes)
        if payload.expires_in_minutes
        else None
    )

    doc = Document(
        owner_id=user.id,
        slug=generate_unique_slug(db),
        doc_type=payload.doc_type,
        visibility=payload.visibility,
        title=payload.title.strip() or "Untitled",
        content=payload.content,
        language=payload.language.strip() or "markdown",
        size_bytes=size,
        password_hash=hash_password(payload.password) if payload.password else None,
        is_live=payload.is_live,
        burn_after_read=payload.burn_after_read,
        expires_at=expires_at,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)
    db.refresh(user)

    return DocumentSaveResponse(
        document=_to_detail(doc),
        storage_used_bytes=user.storage_used_bytes,
        storage_quota_bytes=user.storage_quota_bytes,
    )


@router.get("/api/docs/{slug}", response_model=DocumentDetail)
def get_my_doc(
    slug: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = _get_live_doc_or_404(db, slug)
    if doc.owner_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not your document.")
    return _to_detail(doc)


@router.put("/api/docs/{slug}", response_model=DocumentSaveResponse)
def update_my_doc(
    slug: str,
    payload: DocumentUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = _get_live_doc_or_404(db, slug)
    if doc.owner_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not your document.")

    if payload.content is not None:
        new_size = utf8_size(payload.content)
        if new_size > MAX_SINGLE_DOC_BYTES:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail=f"Single document exceeds {MAX_SINGLE_DOC_BYTES} byte limit.",
            )
        delta = new_size - doc.size_bytes
        validate_and_apply_quota(user, delta)
        doc.content = payload.content
        doc.size_bytes = new_size

    if payload.title is not None:
        doc.title = payload.title.strip() or "Untitled"
    if payload.doc_type is not None:
        doc.doc_type = payload.doc_type
    if payload.visibility is not None:
        doc.visibility = payload.visibility
    if payload.language is not None:
        doc.language = payload.language.strip() or "markdown"
    if payload.clear_password:
        doc.password_hash = None
    elif payload.password:
        doc.password_hash = hash_password(payload.password)
    if payload.is_live is not None:
        doc.is_live = payload.is_live
    if payload.burn_after_read is not None:
        doc.burn_after_read = payload.burn_after_read
    if payload.clear_expiry:
        doc.expires_at = None
    elif payload.expires_in_minutes is not None:
        doc.expires_at = utc_now() + timedelta(minutes=payload.expires_in_minutes)

    doc.updated_at = utc_now()
    db.commit()
    db.refresh(doc)
    db.refresh(user)

    return DocumentSaveResponse(
        document=_to_detail(doc),
        storage_used_bytes=user.storage_used_bytes,
        storage_quota_bytes=user.storage_quota_bytes,
    )


@router.delete("/api/docs/{slug}")
def delete_my_doc(
    slug: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = _get_live_doc_or_404(db, slug)
    if doc.owner_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not your document.")

    reclaimed = doc.size_bytes
    delete_document_and_refund(db, doc)
    db.commit()
    db.refresh(user)
    return {
        "message": "Document deleted.",
        "bytes_reclaimed": reclaimed,
        "storage_used_bytes": user.storage_used_bytes,
        "storage_quota_bytes": user.storage_quota_bytes,
    }


# --- CLI Pipe Endpoint ---

@router.post("/api/cli", response_class=PlainTextResponse, status_code=status.HTTP_201_CREATED)
async def cli_pipe(
    request: Request,
    title: str = Query(default="CLI Paste", max_length=200),
    language: str = Query(default="plaintext", max_length=50),
    visibility: str = Query(default="unlisted"),
    burn: bool = Query(default=False),
    expires_in_minutes: int | None = Query(default=None, ge=1, le=525600),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    if visibility not in {"private", "unlisted", "public"}:
        raise HTTPException(status_code=400, detail="Invalid visibility.")
    if visibility == "private" and not user:
        raise HTTPException(status_code=401, detail="API key required for private CLI pastes.")

    content_type = request.headers.get("content-type", "").lower()
    content = ""
    if "multipart/form-data" in content_type or "application/x-www-form-urlencoded" in content_type:
        form = await request.form()
        raw_field = form.get("content")
        if isinstance(raw_field, UploadFile):
            content = (await raw_field.read()).decode("utf-8", errors="replace")
        elif isinstance(raw_field, str):
            content = raw_field
    else:
        body = await request.body()
        content = body.decode("utf-8", errors="replace")

    if not content:
        raise HTTPException(status_code=400, detail="Empty paste content.")

    size = utf8_size(content)
    if size > MAX_SINGLE_DOC_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"Paste exceeds {MAX_SINGLE_DOC_BYTES} byte limit.",
        )

    if user:
        validate_and_apply_quota(user, size)

    expires_at = utc_now() + timedelta(minutes=expires_in_minutes) if expires_in_minutes else None
    doc = Document(
        owner_id=user.id if user else None,
        slug=generate_unique_slug(db),
        doc_type="paste",
        visibility=visibility,
        title=title,
        content=content,
        language=language,
        size_bytes=size,
        burn_after_read=burn,
        expires_at=expires_at,
    )
    db.add(doc)
    db.commit()

    base = str(request.base_url).rstrip("/")
    return f"{base}/api/p/{doc.slug}\n"


# --- Public / Shared Viewing, Unlock, Burn, Raw ---

@router.get("/api/p/{slug}", response_model=SharedDocumentResponse)
def view_shared_doc(
    slug: str,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    doc = _get_live_doc_or_404(db, slug)
    is_owner = user is not None and doc.owner_id == user.id

    if doc.visibility == "private" and not is_owner:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="This document is private.")

    requires_password = doc.password_hash is not None and not is_owner
    requires_burn_confirm = doc.burn_after_read and not is_owner
    locked = requires_password or requires_burn_confirm

    return SharedDocumentResponse(
        slug=doc.slug,
        title=doc.title,
        doc_type=doc.doc_type,
        visibility=doc.visibility,
        language=doc.language,
        size_bytes=doc.size_bytes,
        is_live=doc.is_live,
        burn_after_read=doc.burn_after_read,
        requires_password=requires_password,
        requires_burn_confirm=requires_burn_confirm,
        locked=locked,
        content=None if locked else doc.content,
        owner_username=doc.owner.username if doc.owner else None,
        expires_at=doc.expires_at,
        updated_at=doc.updated_at,
    )


@router.post("/api/p/{slug}/unlock", response_model=SharedDocumentResponse)
def unlock_shared_doc(
    slug: str,
    payload: UnlockRequest,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    doc = _get_live_doc_or_404(db, slug)
    is_owner = user is not None and doc.owner_id == user.id

    if doc.visibility == "private" and not is_owner:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="This document is private.")

    if doc.password_hash and not is_owner:
        if not payload.password or not verify_password(payload.password, doc.password_hash):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Wrong password.")

    if doc.burn_after_read and not is_owner and not payload.confirm_burn:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Set confirm_burn=true to reveal and destroy this paste.",
        )

    response = SharedDocumentResponse(
        slug=doc.slug,
        title=doc.title,
        doc_type=doc.doc_type,
        visibility=doc.visibility,
        language=doc.language,
        size_bytes=doc.size_bytes,
        is_live=doc.is_live,
        burn_after_read=doc.burn_after_read,
        requires_password=False,
        requires_burn_confirm=False,
        locked=False,
        content=doc.content,
        owner_username=doc.owner.username if doc.owner else None,
        expires_at=doc.expires_at,
        updated_at=doc.updated_at,
    )

    if doc.burn_after_read and not is_owner:
        delete_document_and_refund(db, doc)
        db.commit()

    return response


@router.get("/raw/{slug}", response_class=PlainTextResponse)
def get_raw_doc(
    slug: str,
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    doc = _get_live_doc_or_404(db, slug)
    is_owner = user is not None and doc.owner_id == user.id

    if doc.visibility == "private" and not is_owner:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Private document.")
    if doc.password_hash and not is_owner:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Password protected.")
    if doc.burn_after_read and not is_owner:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Burn-after-read pastes must be unlocked via /api/p/{slug}/unlock.",
        )

    return doc.content