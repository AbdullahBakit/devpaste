# DevPaste

![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)
![Vite](https://img.shields.io/badge/Vite-Bundler-646CFF?logo=vite&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-Embedded-003B57?logo=sqlite&logoColor=white)

**DevPaste** is a lightweight, self-hosted personal documentation hub, code pastebin, and real-time collaborative editor built with **FastAPI**, **SQLite**, and **React + Vite**. Designed to run smoothly on low-resource Linux hardware, FastAPI serves both the REST/WebSocket API and the compiled React frontend from a single process.

---

## Features

- **Role-Based Access Control (RBAC):** Three-tier permission model (`user` < `moderator` < `dev`). The very first registered account on a fresh instance is automatically promoted to `dev`.
- **Personal Docs & Atomic Storage Quotas:** Exact UTF-8 byte tracking per document (up to 1 MB per doc) with atomic quota checks (`413 Content Too Large` when exceeded), per-user usage analytics, and automatic byte refunds on deletion or expiration.
- **Privacy & Sharing Controls:**
  - `private` (owner only), `unlisted` (accessible via slug), and `public` (moderatable) visibility modes.
  - Optional Argon2 password protection (`pwdlib`) for shared links.
  - **Burn-after-reading** pastes that permanently delete and refund owner storage immediately after being unlocked.
  - Configurable auto-expiration with a background 60-second cleanup worker.
  - Clean plain-text access via `/raw/{slug}`.
- **Live Collaborative Rooms:** WebSocket-powered rooms (`/ws/{slug}`) with live peer counts and synchronized editing persisted directly to SQLite.
- **CLI Piping:** Pipe terminal logs or files directly from Linux/macOS/Termux to `/api/cli` using revocable `dp_` API keys.
- **Moderation & Dev Admin Panel:** Public document moderation queue, account suspension/unsuspension, user role and custom/unlimited quota management, quota recalculation, global system metrics, and audit logging.

---

## Roles & Default Quotas

| Role | Default Storage Quota | Capabilities |
| :--- | :--- | :--- |
| **User** | 50 MB | Create/edit/delete personal docs & pastes, manage CLI API keys, join/host live WS rooms, view personal storage analytics. |
| **Moderator** | 150 MB | All User permissions + view public doc moderation queue, remove abusive public/unlisted docs (with quota refund), suspend/unsuspend `user` accounts. |
| **Dev** | 1 GB *(unlimited override supported)* | All Moderator permissions + promote/demote roles, set custom or unlimited (`-1`) quotas, force usage recalculation, inspect global server metrics and audit logs. |

---

## Project Structure

```text
devpaste/
├── backend/
│   ├── app/
│   │   ├── routers/
│   │   │   ├── admin.py      # Moderator & Dev admin endpoints
│   │   │   ├── auth.py       # Registration, login, JWT cookies, usage & API keys
│   │   │   ├── docs.py       # Personal docs CRUD, /api/cli, /api/p/{slug}, /raw/{slug}
│   │   │   └── ws.py         # Real-time WebSocket room manager (/ws/{slug})
│   │   ├── database.py       # SQLAlchemy engine & SQLite session setup
│   │   ├── main.py           # FastAPI app, CORS, expiry worker, static SPA hosting
│   │   ├── models.py         # Users, Documents, ApiKeys, AuditLogs tables
│   │   ├── schemas.py        # Pydantic v2 request/response schemas
│   │   ├── security.py       # Argon2 hashing, JWT cookies, API key & RBAC guards
│   │   └── services.py       # Byte sizing, atomic quota logic, expiry & audit helpers
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   │   ├── AdminPanel.jsx
│   │   │   ├── AuthPanel.jsx
│   │   │   ├── DocsWorkspace.jsx
│   │   │   ├── SharedViewer.jsx
│   │   │   └── UsagePanel.jsx
│   │   ├── api.js
│   │   ├── App.jsx
│   │   ├── main.jsx
│   │   └── styles.css
│   ├── index.html
│   ├── package.json
│   └── vite.config.js
└── docs/
    └── use_case.puml         # PlantUML Use-Case diagram
```

---

## Local Setup

### Prerequisites
- Python 3.11+
- Node.js 18+ and `npm`

### 1. Clone the Repository
```bash
git clone [https://github.com/AbdullahBakit/devpaste.git](https://github.com/AbdullahBakit/devpaste.git)
cd devpaste
```

### 2. Build the Frontend
FastAPI automatically serves the production bundle from `frontend/dist/`.
```bash
cd frontend
npm install
npm run build
cd ..
```

### 3. Configure & Run the Backend
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Generate local .env file
printf "DATABASE_URL=sqlite:///./devpaste.db\nSECRET_KEY=%s\nCOOKIE_SECURE=false\n" \
  "$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')" > .env

# Start the server (accessible on localhost and your local LAN)
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

- **Web App:** `http://127.0.0.1:8000`
- **Interactive API Docs (Swagger UI):** `http://127.0.0.1:8000/docs`
- **Health Check:** `http://127.0.0.1:8000/api/health`

---

## Environment Variables (`backend/.env`)

| Variable | Default | Description |
| :--- | :--- | :--- |
| `DATABASE_URL` | `sqlite:///./devpaste.db` | SQLAlchemy database connection URL. |
| `SECRET_KEY` | *(required)* | Secret signing key for HS256 JWT session tokens. |
| `COOKIE_SECURE` | `false` | Set to `true` when serving DevPaste over HTTPS (e.g., behind Cloudflare Tunnel or Nginx/Caddy). |

---

## CLI Piping Usage

Generate a personal `dp_...` API key from the **Usage** tab in the web UI, then pipe any command output straight into DevPaste:

```bash
# Pipe a log file as an unlisted paste linked to your account
cat error.log | curl -s -H "X-API-Key: dp_your_key_here" \
  -F "content=<-" "[http://127.0.0.1:8000/api/cli?title=Error+Log&language=plaintext](http://127.0.0.1:8000/api/cli?title=Error+Log&language=plaintext)"

# Pipe a private snippet that expires in 60 minutes
echo "temporary note" | curl -s -H "X-API-Key: dp_your_key_here" \
  -F "content=<-" "[http://127.0.0.1:8000/api/cli?visibility=private&expires_in_minutes=60](http://127.0.0.1:8000/api/cli?visibility=private&expires_in_minutes=60)"

# Create a one-time burn-after-reading paste
echo "one-time secret" | curl -s -H "X-API-Key: dp_your_key_here" \
  -F "content=<-" "[http://127.0.0.1:8000/api/cli?burn=true](http://127.0.0.1:8000/api/cli?burn=true)"
```

---

## Key API Endpoints

| Group | Endpoints |
| :--- | :--- |
| **Auth & Profile** | `POST /api/auth/register`, `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/me`, `GET /api/me/usage`, `GET/POST/DELETE /api/me/api-keys` |
| **Docs & Pastes** | `GET/POST /api/docs`, `GET/PUT/DELETE /api/docs/{slug}`, `POST /api/cli`, `GET /api/p/{slug}`, `POST /api/p/{slug}/unlock`, `GET /raw/{slug}` |
| **Live Collab** | `WS /ws/{slug}` |
| **Mod & Dev Admin** | `GET /api/mod/public-docs`, `DELETE /api/mod/docs/{slug}`, `PATCH /api/mod/users/{id}/status`, `GET /api/dev/users`, `PATCH /api/dev/users/{id}/role`, `PATCH /api/dev/users/{id}/quota`, `POST /api/dev/recalculate-usage`, `GET /api/dev/metrics`, `GET /api/dev/audit-logs` |

---

## Remote Access (Cloudflare Tunnel)

To expose your self-hosted instance securely without port forwarding:

```bash
cloudflared tunnel --protocol http2 --url [http://127.0.0.1:8000](http://127.0.0.1:8000)
```

When hosting permanently behind HTTPS, set `COOKIE_SECURE=true` in `backend/.env` and restart `uvicorn`.

---

## Roadmap (v2 Ideas)

- Syntax highlighting (`highlight.js`) and sanitized Markdown preview for personal docs.
- Automated `pytest` test suite covering RBAC boundaries, quota enforcement, and burn-after-read logic.
- Rate limiting on authentication and `/api/cli` endpoints.
- Multi-stage `Dockerfile` and `docker-compose.yml` for single-command deployment.
