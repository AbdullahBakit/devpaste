import { useEffect, useState } from "react";
import { apiRequest, formatBytes, utf8Bytes } from "../api";

const EMPTY_DOC = {
  slug: null,
  title: "",
  content: "",
  doc_type: "personal_doc",
  visibility: "private",
  language: "markdown",
  password: "",
  clear_password: false,
  has_password: false,
  is_live: false,
  burn_after_read: false,
  expires_in_minutes: "",
};

export default function DocsWorkspace({ user, initialSlug, onOpenShared, onQuotaChanged }) {
  const [docs, setDocs] = useState([]);
  const [search, setSearch] = useState("");
  const [filterType, setFilterType] = useState("");
  const [form, setForm] = useState(EMPTY_DOC);
  const [statusMsg, setStatusMsg] = useState("");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);

  async function loadDocs() {
    const params = new URLSearchParams();
    if (search.trim()) params.set("q", search.trim());
    if (filterType) params.set("doc_type", filterType);
    const list = await apiRequest(`/api/docs?${params.toString()}`);
    setDocs(list);
  }

  useEffect(() => {
    loadDocs().catch((e) => setError(e.message));
  }, [search, filterType]);

  useEffect(() => {
    if (initialSlug) openDoc(initialSlug);
  }, [initialSlug]);

  async function openDoc(slug) {
    setError("");
    setStatusMsg("");
    try {
      const detail = await apiRequest(`/api/docs/${slug}`);
      setForm({
        slug: detail.slug,
        title: detail.title,
        content: detail.content,
        doc_type: detail.doc_type,
        visibility: detail.visibility,
        language: detail.language,
        password: "",
        clear_password: false,
        has_password: detail.has_password,
        is_live: detail.is_live,
        burn_after_read: detail.burn_after_read,
        expires_in_minutes: "",
      });
    } catch (err) {
      setError(err.message);
    }
  }

  async function saveDoc(e) {
    e.preventDefault();
    setError("");
    setStatusMsg("");
    setSaving(true);
    try {
      const payload = {
        title: form.title || "Untitled",
        content: form.content,
        doc_type: form.doc_type,
        visibility: form.visibility,
        language: form.language,
        is_live: form.is_live,
        burn_after_read: form.burn_after_read,
        expires_in_minutes: form.expires_in_minutes ? Number(form.expires_in_minutes) : null,
      };
      if (form.password) payload.password = form.password;
      if (form.slug && form.clear_password) payload.clear_password = true;

      const res = form.slug
        ? await apiRequest(`/api/docs/${form.slug}`, { method: "PUT", body: payload })
        : await apiRequest("/api/docs", { method: "POST", body: payload });

      setForm((prev) => ({
        ...prev,
        slug: res.document.slug,
        has_password: res.document.has_password,
        password: "",
        clear_password: false,
      }));
      setStatusMsg(`Saved (${formatBytes(res.document.size_bytes)}) · Total used: ${formatBytes(res.storage_used_bytes)}`);
      await loadDocs();
      onQuotaChanged?.();
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  }

  async function deleteCurrent() {
    if (!form.slug || !window.confirm("Delete this document permanently?")) return;
    setError("");
    try {
      await apiRequest(`/api/docs/${form.slug}`, { method: "DELETE" });
      setForm(EMPTY_DOC);
      setStatusMsg("Document deleted and quota refunded.");
      await loadDocs();
      onQuotaChanged?.();
    } catch (err) {
      setError(err.message);
    }
  }

  const shareUrl = form.slug ? `${window.location.origin}/p/${form.slug}` : "";
  const liveSize = utf8Bytes(form.content);
  const pct =
    user.storage_quota_bytes > 0
      ? Math.min(100, (user.storage_used_bytes / user.storage_quota_bytes) * 100)
      : 0;

  return (
    <div className="grid-2">
      {/* Sidebar */}
      <div className="card" style={{ marginBottom: 0 }}>
        <div className="row" style={{ justifyContent: "space-between", marginBottom: 10 }}>
          <strong>My Docs</strong>
          <button type="button" className="primary" onClick={() => { setForm(EMPTY_DOC); setStatusMsg(""); setError(""); }}>
            + New
          </button>
        </div>

        <div className="muted" style={{ marginBottom: 6 }}>
          Quota: {formatBytes(user.storage_used_bytes)} / {formatBytes(user.storage_quota_bytes)}
        </div>
        <div className="progress-track" style={{ marginBottom: 12 }}>
          <div className={pct >= 90 ? "progress-fill danger" : pct >= 70 ? "progress-fill warn" : "progress-fill"} style={{ width: `${user.storage_quota_bytes === -1 ? 8 : pct}%` }} />
        </div>

        <div style={{ display: "grid", gap: 8, marginBottom: 12 }}>
          <input
            placeholder="Search title or content..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          <select value={filterType} onChange={(e) => setFilterType(e.target.value)}>
            <option value="">All types</option>
            <option value="personal_doc">Personal Docs</option>
            <option value="paste">Pastes</option>
          </select>
        </div>

        {docs.length === 0 ? (
          <p className="muted">No documents yet. Create your first one on the right.</p>
        ) : (
          docs.map((d) => (
            <div
              key={d.slug}
              className={`doc-item ${form.slug === d.slug ? "selected" : ""}`}
              onClick={() => openDoc(d.slug)}
            >
              <div style={{ fontWeight: 600 }}>{d.title}</div>
              <div className="muted" style={{ marginTop: 4 }}>
                {d.doc_type} · {d.visibility} · {formatBytes(d.size_bytes)}
                {d.is_live ? " · LIVE" : ""}
              </div>
            </div>
          ))
        )}
      </div>

      {/* Editor */}
      <div className="card" style={{ marginBottom: 0 }}>
        {error && <div className="error-box">{error}</div>}
        {statusMsg && <div className="ok-box">{statusMsg}</div>}

        <form onSubmit={saveDoc} style={{ display: "grid", gap: 10 }}>
          <div className="row">
            <input
              className="grow"
              placeholder="Document title"
              value={form.title}
              onChange={(e) => setForm({ ...form, title: e.target.value })}
            />
            <span className="badge">{formatBytes(liveSize)}</span>
          </div>

          <div className="row">
            <select
              className="grow"
              value={form.doc_type}
              onChange={(e) => setForm({ ...form, doc_type: e.target.value })}
            >
              <option value="personal_doc">Personal Doc</option>
              <option value="paste">Quick Paste</option>
            </select>

            <select
              className="grow"
              value={form.visibility}
              onChange={(e) => setForm({ ...form, visibility: e.target.value })}
            >
              <option value="private">Private (only me)</option>
              <option value="unlisted">Unlisted (anyone with link)</option>
              <option value="public">Public (moderatable)</option>
            </select>

            <select
              className="grow"
              value={form.language}
              onChange={(e) => setForm({ ...form, language: e.target.value })}
            >
              <option value="markdown">Markdown</option>
              <option value="plaintext">Plain Text</option>
              <option value="python">Python</option>
              <option value="javascript">JavaScript</option>
              <option value="cpp">C++</option>
              <option value="bash">Bash / Shell</option>
              <option value="json">JSON</option>
              <option value="sql">SQL</option>
            </select>
          </div>

          <textarea
            className="code"
            placeholder="Write your notes, documentation, code snippet, or terminal log here..."
            value={form.content}
            onChange={(e) => setForm({ ...form, content: e.target.value })}
          />

          <div className="row">
            <input
              className="grow"
              type="password"
              placeholder={form.has_password ? "Set new share password (currently locked)" : "Optional share password"}
              value={form.password}
              onChange={(e) => setForm({ ...form, password: e.target.value })}
            />
            <input
              style={{ width: 170 }}
              type="number"
              min="1"
              placeholder="Expire (mins)"
              value={form.expires_in_minutes}
              onChange={(e) => setForm({ ...form, expires_in_minutes: e.target.value })}
            />
          </div>

          <div className="row">
            <label className="check">
              <input
                type="checkbox"
                checked={form.is_live}
                onChange={(e) => setForm({ ...form, is_live: e.target.checked })}
              />
              Live WebSocket room
            </label>
            <label className="check">
              <input
                type="checkbox"
                checked={form.burn_after_read}
                onChange={(e) => setForm({ ...form, burn_after_read: e.target.checked })}
              />
              Burn after reading
            </label>
            {form.has_password && (
              <label className="check">
                <input
                  type="checkbox"
                  checked={form.clear_password}
                  onChange={(e) => setForm({ ...form, clear_password: e.target.checked })}
                />
                Remove password
              </label>
            )}
          </div>

          <div className="row" style={{ justifyContent: "space-between", marginTop: 6 }}>
            <div className="row">
              <button className="primary" type="submit" disabled={saving}>
                {saving ? "Saving..." : form.slug ? "Save Changes" : "Create Document"}
              </button>
              {form.slug && (
                <button type="button" className="danger" onClick={deleteCurrent}>
                  Delete
                </button>
              )}
            </div>

            {form.slug && (
              <div className="row">
                <button type="button" onClick={() => onOpenShared(form.slug)}>
                  {form.is_live ? "Open Live Room" : "Open Share View"}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    navigator.clipboard?.writeText(shareUrl);
                    setStatusMsg(`Copied link: ${shareUrl}`);
                  }}
                >
                  Copy Link
                </button>
                <a className="btn" href={`/raw/${form.slug}`} target="_blank" rel="noreferrer">
                  Raw
                </a>
              </div>
            )}
          </div>
        </form>
      </div>
    </div>
  );
}