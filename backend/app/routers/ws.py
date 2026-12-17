import json

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.database import SessionLocal
from app.models import Document, User, utc_now
from app.security import SESSION_COOKIE_NAME, resolve_user_from_token
from app.services import MAX_SINGLE_DOC_BYTES, is_expired, utf8_size, validate_and_apply_quota

router = APIRouter(tags=["Live Collaboration"])


class RoomManager:
    def __init__(self) -> None:
        self.rooms: dict[str, set[WebSocket]] = {}

    async def connect(self, slug: str, ws: WebSocket) -> int:
        await ws.accept()
        self.rooms.setdefault(slug, set()).add(ws)
        return len(self.rooms[slug])

    def disconnect(self, slug: str, ws: WebSocket) -> int:
        peers = self.rooms.get(slug)
        if not peers:
            return 0
        peers.discard(ws)
        if not peers:
            self.rooms.pop(slug, None)
            return 0
        return len(peers)

    async def broadcast(self, slug: str, payload: dict, exclude: WebSocket | None = None) -> None:
        peers = list(self.rooms.get(slug, set()))
        message = json.dumps(payload)
        for peer in peers:
            if peer is exclude:
                continue
            try:
                await peer.send_text(message)
            except Exception:
                self.disconnect(slug, peer)

    def active_room_count(self) -> int:
        return len(self.rooms)


room_manager = RoomManager()


@router.websocket("/ws/{slug}")
async def live_doc_socket(websocket: WebSocket, slug: str):
    token = websocket.query_params.get("token") or websocket.cookies.get(SESSION_COOKIE_NAME)

    db = SessionLocal()
    try:
        user = resolve_user_from_token(db, token)
        doc = db.query(Document).filter(Document.slug == slug).first()
        if not doc or is_expired(doc) or not doc.is_live:
            await websocket.close(code=4004, reason="Live session not available.")
            return

        is_owner = user is not None and doc.owner_id == user.id
        if doc.visibility == "private" and not is_owner:
            await websocket.close(code=4003, reason="Private document.")
            return
        if doc.password_hash and not is_owner:
            await websocket.close(code=4001, reason="Password-locked docs cannot be edited via WS.")
            return

        initial_state = {
            "type": "init",
            "slug": doc.slug,
            "title": doc.title,
            "language": doc.language,
            "content": doc.content,
        }
    finally:
        db.close()

    peer_count = await room_manager.connect(slug, websocket)
    initial_state["peers"] = peer_count
    await websocket.send_text(json.dumps(initial_state))
    await room_manager.broadcast(slug, {"type": "peers", "peers": peer_count}, exclude=websocket)

    try:
        while True:
            raw_msg = await websocket.receive_text()
            try:
                data = json.loads(raw_msg)
            except json.JSONDecodeError:
                continue

            if data.get("type") != "update" or not isinstance(data.get("content"), str):
                continue

            new_content = data["content"]
            new_size = utf8_size(new_content)
            if new_size > MAX_SINGLE_DOC_BYTES:
                await websocket.send_text(
                    json.dumps({"type": "error", "message": "Document exceeds 1 MB limit."})
                )
                continue

            db = SessionLocal()
            try:
                doc = db.query(Document).filter(Document.slug == slug).first()
                if not doc or not doc.is_live:
                    await websocket.close(code=4004, reason="Session closed.")
                    return

                delta = new_size - doc.size_bytes
                if doc.owner_id is not None:
                    owner = db.query(User).filter(User.id == doc.owner_id).first()
                    if owner:
                        try:
                            validate_and_apply_quota(owner, delta)
                        except Exception:
                            await websocket.send_text(
                                json.dumps({"type": "error", "message": "Owner storage quota exceeded."})
                            )
                            continue

                doc.content = new_content
                doc.size_bytes = new_size
                doc.updated_at = utc_now()
                db.commit()
            finally:
                db.close()

            await room_manager.broadcast(
                slug,
                {"type": "update", "content": new_content, "size_bytes": new_size},
                exclude=websocket,
            )
    except WebSocketDisconnect:
        remaining = room_manager.disconnect(slug, websocket)
        if remaining > 0:
            await room_manager.broadcast(slug, {"type": "peers", "peers": remaining})