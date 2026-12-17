import os

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import DATABASE_URL, get_db
from app.models import ROLE_DEFAULT_QUOTAS, AuditLog, Document, User
from app.routers.ws import room_manager
from app.schemas import (
    AuditLogEntry,
    DevSetQuotaRequest,
    DevSetRoleRequest,
    DocumentSummary,
    ModDeleteDocRequest,
    ModUserStatusRequest,
    UserPublic,
)
from app.security import ROLE_RANK, require_role
from app.services import (
    delete_document_and_refund,
    purge_expired_documents,
    recalculate_all_user_storage,
    write_audit_log,
)

router = APIRouter(prefix="/api", tags=["Moderation & Dev Admin"])


# --- Moderator Endpoints (Moderator + Dev) ---

@router.get("/mod/public-docs", response_model=list[DocumentSummary])
def list_public_docs(
    q: str | None = Query(default=None, max_length=100),
    _actor: User = Depends(require_role("moderator")),
    db: Session = Depends(get_db),
):
    query = db.query(Document).filter(Document.visibility == "public")
    if q:
        query = query.filter(Document.title.ilike(f"%{q.strip()}%"))
    docs = query.order_by(Document.created_at.desc()).limit(100).all()
    return [
        DocumentSummary(
            id=d.id,
            slug=d.slug,
            owner_id=d.owner_id,
            doc_type=d.doc_type,
            visibility=d.visibility,
            title=d.title,
            language=d.language,
            size_bytes=d.size_bytes,
            has_password=d.password_hash is not None,
            is_live=d.is_live,
            burn_after_read=d.burn_after_read,
            expires_at=d.expires_at,
            updated_at=d.updated_at,
            created_at=d.created_at,
        )
        for d in docs
    ]


@router.delete("/mod/docs/{slug}")
def mod_delete_doc(
    slug: str,
    payload: ModDeleteDocRequest,
    actor: User = Depends(require_role("moderator")),
    db: Session = Depends(get_db),
):
    doc = db.query(Document).filter(Document.slug == slug).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    if doc.visibility == "private" and actor.role != "dev":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Moderators can only remove public or unlisted documents.",
        )

    target_id = doc.id
    refunded = doc.size_bytes
    delete_document_and_refund(db, doc)
    write_audit_log(db, actor.id, "DELETE_DOC", "document", target_id, payload.reason)
    db.commit()
    return {"message": "Document removed by moderation.", "bytes_refunded": refunded}


@router.patch("/mod/users/{user_id}/status", response_model=UserPublic)
def mod_set_user_status(
    user_id: int,
    payload: ModUserStatusRequest,
    actor: User = Depends(require_role("moderator")),
    db: Session = Depends(get_db),
):
    target = db.query(User).filter(User.id == user_id).first()
    if not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    if target.id == actor.id:
        raise HTTPException(status_code=400, detail="You cannot suspend your own account.")
    if ROLE_RANK.get(target.role, 0) >= ROLE_RANK.get(actor.role, 0):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot change status of an equal or higher role.",
        )

    target.is_active = payload.is_active
    action = "UNSUSPEND_USER" if payload.is_active else "SUSPEND_USER"
    write_audit_log(db, actor.id, action, "user", target.id, payload.reason)
    db.commit()
    db.refresh(target)
    return target


# --- Dev-Only Endpoints ---

@router.get("/dev/users", response_model=list[UserPublic])
def dev_list_users(
    _actor: User = Depends(require_role("dev")),
    db: Session = Depends(get_db),
):
    return db.query(User).order_by(User.created_at.asc()).all()


@router.patch("/dev/users/{user_id}/role", response_model=UserPublic)
def dev_set_role(
    user_id: int,
    payload: DevSetRoleRequest,
    actor: User = Depends(require_role("dev")),
    db: Session = Depends(get_db),
):
    target = db.query(User).filter(User.id == user_id).first()
    if not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    if target.id == actor.id and payload.role != "dev":
        dev_count = db.query(User).filter(User.role == "dev", User.is_active.is_(True)).count()
        if dev_count <= 1:
            raise HTTPException(status_code=400, detail="Cannot demote the last active Dev.")

    old_role = target.role
    target.role = payload.role
    if payload.adjust_default_quota and target.storage_quota_bytes == ROLE_DEFAULT_QUOTAS.get(old_role):
        target.storage_quota_bytes = ROLE_DEFAULT_QUOTAS[payload.role]

    write_audit_log(
        db,
        actor.id,
        "SET_ROLE",
        "user",
        target.id,
        f"{old_role} -> {payload.role} | {payload.reason}",
    )
    db.commit()
    db.refresh(target)
    return target


@router.patch("/dev/users/{user_id}/quota", response_model=UserPublic)
def dev_set_quota(
    user_id: int,
    payload: DevSetQuotaRequest,
    actor: User = Depends(require_role("dev")),
    db: Session = Depends(get_db),
):
    target = db.query(User).filter(User.id == user_id).first()
    if not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    old_quota = target.storage_quota_bytes
    target.storage_quota_bytes = payload.storage_quota_bytes
    write_audit_log(
        db,
        actor.id,
        "SET_QUOTA",
        "user",
        target.id,
        f"{old_quota} -> {payload.storage_quota_bytes} | {payload.reason}",
    )
    db.commit()
    db.refresh(target)
    return target


@router.post("/dev/recalculate-usage")
def dev_recalculate_usage(
    actor: User = Depends(require_role("dev")),
    db: Session = Depends(get_db),
):
    purged = purge_expired_documents(db)
    recalculated = recalculate_all_user_storage(db)
    write_audit_log(
        db,
        actor.id,
        "RECALCULATE_USAGE",
        "system",
        0,
        f"Purged {purged} expired docs, synced {recalculated} users",
    )
    db.commit()
    return {"purged_expired_docs": purged, "users_recalculated": recalculated}


@router.get("/dev/metrics")
def dev_metrics(
    _actor: User = Depends(require_role("dev")),
    db: Session = Depends(get_db),
):
    total_users = db.query(func.count(User.id)).scalar() or 0
    total_docs = db.query(func.count(Document.id)).scalar() or 0
    total_stored_bytes = int(db.query(func.coalesce(func.sum(Document.size_bytes), 0)).scalar() or 0)

    db_file_bytes = None
    if DATABASE_URL.startswith("sqlite:///"):
        db_path = DATABASE_URL.replace("sqlite:///", "", 1)
        if os.path.exists(db_path):
            db_file_bytes = os.path.getsize(db_path)

    top_users = (
        db.query(User)
        .order_by(User.storage_used_bytes.desc())
        .limit(10)
        .all()
    )

    return {
        "total_users": total_users,
        "total_docs": total_docs,
        "total_stored_bytes": total_stored_bytes,
        "sqlite_file_bytes": db_file_bytes,
        "active_ws_rooms": room_manager.active_room_count(),
        "top_storage_users": [
            {
                "id": u.id,
                "username": u.username,
                "role": u.role,
                "storage_used_bytes": u.storage_used_bytes,
                "storage_quota_bytes": u.storage_quota_bytes,
            }
            for u in top_users
        ],
    }


@router.get("/dev/audit-logs", response_model=list[AuditLogEntry])
def dev_audit_logs(
    limit: int = Query(default=50, ge=1, le=200),
    _actor: User = Depends(require_role("dev")),
    db: Session = Depends(get_db),
):
    logs = db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit).all()
    return [
        AuditLogEntry(
            id=log.id,
            actor_id=log.actor_id,
            actor_username=log.actor.username if log.actor else "unknown",
            action=log.action,
            target_type=log.target_type,
            target_id=log.target_id,
            reason=log.reason,
            created_at=log.created_at,
        )
        for log in logs
    ]