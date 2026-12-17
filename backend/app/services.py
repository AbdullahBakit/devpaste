import secrets
import string
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models import AuditLog, Document, User, utc_now

MAX_SINGLE_DOC_BYTES = 1 * 1024 * 1024  # 1 MB per document/paste (NFR-02)
SLUG_ALPHABET = string.ascii_letters + string.digits


def utf8_size(text: str) -> int:
    return len(text.encode("utf-8"))


def ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def is_expired(doc: Document) -> bool:
    exp = ensure_utc(doc.expires_at)
    return exp is not None and exp <= utc_now()


def generate_unique_slug(db: Session, length: int = 7) -> str:
    for _ in range(15):
        candidate = "".join(secrets.choice(SLUG_ALPHABET) for _ in range(length))
        exists = db.query(Document.id).filter(Document.slug == candidate).first()
        if not exists:
            return candidate
    raise HTTPException(status_code=500, detail="Could not generate unique slug.")


def validate_and_apply_quota(user: User, delta_bytes: int) -> None:
    """Adjust user.storage_used_bytes inside the active DB transaction."""
    if delta_bytes > 0 and user.storage_quota_bytes != -1:
        projected = user.storage_used_bytes + delta_bytes
        if projected > user.storage_quota_bytes:
            remaining = max(0, user.storage_quota_bytes - user.storage_used_bytes)
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail={
                    "message": "Storage quota exceeded.",
                    "bytes_needed": delta_bytes,
                    "bytes_remaining": remaining,
                    "storage_used_bytes": user.storage_used_bytes,
                    "storage_quota_bytes": user.storage_quota_bytes,
                },
            )
    user.storage_used_bytes = max(0, user.storage_used_bytes + delta_bytes)


def delete_document_and_refund(db: Session, doc: Document) -> None:
    """Remove a document and refund its exact byte size to its owner (caller commits)."""
    if doc.owner_id is not None:
        owner = db.query(User).filter(User.id == doc.owner_id).first()
        if owner:
            owner.storage_used_bytes = max(0, owner.storage_used_bytes - doc.size_bytes)
    db.delete(doc)


def purge_expired_documents(db: Session) -> int:
    now = utc_now()
    expired_docs = (
        db.query(Document)
        .filter(Document.expires_at.is_not(None), Document.expires_at <= now)
        .all()
    )
    count = len(expired_docs)
    for doc in expired_docs:
        delete_document_and_refund(db, doc)
    if count:
        db.commit()
    return count


def recalculate_all_user_storage(db: Session) -> int:
    """Recompute storage_used_bytes for every user from actual document totals."""
    totals = dict(
        db.query(Document.owner_id, func.coalesce(func.sum(Document.size_bytes), 0))
        .filter(Document.owner_id.is_not(None))
        .group_by(Document.owner_id)
        .all()
    )
    users = db.query(User).all()
    for user in users:
        user.storage_used_bytes = int(totals.get(user.id, 0))
    db.commit()
    return len(users)


def write_audit_log(
    db: Session,
    actor_id: int,
    action: str,
    target_type: str,
    target_id: int,
    reason: str | None = None,
) -> None:
    db.add(
        AuditLog(
            actor_id=actor_id,
            action=action,
            target_type=target_type,
            target_id=target_id,
            reason=reason,
        )
    )