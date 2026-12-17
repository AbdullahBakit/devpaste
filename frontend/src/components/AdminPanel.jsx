import { useEffect, useState } from "react";
import { apiRequest, formatBytes } from "../api";

export default function AdminPanel({ user }) {
  const isDev = user.role === "dev";
  const [publicDocs, setPublicDocs] = useState([]);
  const [users, setUsers] = useState([]);
  const [metrics, setMetrics] = useState(null);
  const [logs, setLogs] = useState([]);
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");

  async function loadAll() {
    setError("");
    try {
      const pub = await apiRequest("/api/mod/public-docs");
      setPublicDocs(pub);

      if (isDev) {
        const [u, m, l] = await Promise.all([
          apiRequest("/api/dev/users"),
          apiRequest("/api/dev/metrics"),
          apiRequest("/api/dev/audit-logs"),
        ]);
        setUsers(u);
        setMetrics(m);
        setLogs(l);
      }
    } catch (err) {
      setError(err.message);
    }
  }

  useEffect(() => {
    loadAll();
  }, [isDev]);

  async function modDeleteDoc(slug) {
    const reason = window.prompt("Enter moderation reason (min 3 chars):");
    if (!reason || reason.trim().length < 3) return;
    try {
      await apiRequest(`/api/mod/docs/${slug}`, {
        method: "DELETE",
        body: { reason: reason.trim() },
      });
      setMsg(`Removed public doc ${slug}.`);
      loadAll();
    } catch (err) {
      setError(err.message);
    }
  }

  async function toggleSuspend(target) {
    const reason = window.prompt(`Reason to ${target.is_active ? "suspend" : "unsuspend"} ${target.username}:`);
    if (!reason || reason.trim().length < 3) return;
    try {
      await apiRequest(`/api/mod/users/${target.id}/status`, {
        method: "PATCH",
        body: { is_active: !target.is_active, reason: reason.trim() },
      });
      setMsg(`Updated account status for ${target.username}.`);
      loadAll();
    } catch (err) {
      setError(err.message);
    }
  }

  async function changeRole(target, role) {
    try {
      await apiRequest(`/api/dev/users/${target.id}/role`, {
        method: "PATCH",
        body: { role, adjust_default_quota: true, reason: "Updated in Dev Panel" },
      });
      setMsg(`Changed ${target.username} role to ${role}.`);
      loadAll();
    } catch (err) {
      setError(err.message);
    }
  }

  async function changeQuota(target) {
    const input = window.prompt(
      `Enter new quota in MB for ${target.username} (or -1 for Unlimited):`,
      target.storage_quota_bytes === -1 ? "-1" : String(Math.round(target.storage_quota_bytes / (1024 * 1024)))
    );
    if (input === null) return;
    const num = Number(input.trim());
    if (Number.isNaN(num) || num < -1) return;
    const bytes = num === -1 ? -1 : Math.round(num * 1024 * 1024);
    try {
      await apiRequest(`/api/dev/users/${target.id}/quota`, {
        method: "PATCH",
        body: { storage_quota_bytes: bytes, reason: "Updated in Dev Panel" },
      });
      setMsg(`Updated quota for ${target.username}.`);
      loadAll();
    } catch (err) {
      setError(err.message);
    }
  }

  async function runRecalculate() {
    try {
      const res = await apiRequest("/api/dev/recalculate-usage", { method: "POST" });
      setMsg(`Purged ${res.purged_expired_docs} expired docs; synced ${res.users_recalculated} users.`);
      loadAll();
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <div>
      {error && <div className="error-box">{error}</div>}
      {msg && <div className="ok-box">{msg}</div>}

      {isDev && metrics && (
        <div className="card">
          <div className="row" style={{ justifyContent: "space-between", marginBottom: 10 }}>
            <h2 style={{ margin: 0 }}>Dev System Metrics</h2>
            <button type="button" onClick={runRecalculate}>Recalculate Quotas & Purge Expired</button>
          </div>
          <div className="grid-cards">
            <div className="card" style={{ margin: 0 }}><div className="muted">Users</div><strong>{metrics.total_users}</strong></div>
            <div className="card" style={{ margin: 0 }}><div className="muted">Documents</div><strong>{metrics.total_docs}</strong></div>
            <div className="card" style={{ margin: 0 }}><div className="muted">Stored Data</div><strong>{formatBytes(metrics.total_stored_bytes)}</strong></div>
            <div className="card" style={{ margin: 0 }}><div className="muted">SQLite Disk Size</div><strong>{formatBytes(metrics.sqlite_file_bytes)}</strong></div>
            <div className="card" style={{ margin: 0 }}><div className="muted">Active WS Rooms</div><strong>{metrics.active_ws_rooms}</strong></div>
          </div>
        </div>
      )}

      {isDev && (
        <div className="card">
          <h3 style={{ marginTop: 0 }}>User Accounts, Roles & Quotas</h3>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>User</th>
                  <th>Role</th>
                  <th>Usage</th>
                  <th>Status</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {users.map((u) => (
                  <tr key={u.id}>
                    <td><strong>{u.username}</strong><div className="muted">{u.email}</div></td>
                    <td>
                      <select
                        style={{ width: 120 }}
                        value={u.role}
                        onChange={(e) => changeRole(u, e.target.value)}
                      >
                        <option value="user">user</option>
                        <option value="moderator">moderator</option>
                        <option value="dev">dev</option>
                      </select>
                    </td>
                    <td>{formatBytes(u.storage_used_bytes)} / {formatBytes(u.storage_quota_bytes)}</td>
                    <td>{u.is_active ? "Active" : "Suspended"}</td>
                    <td className="row">
                      <button type="button" onClick={() => changeQuota(u)}>Set Quota</button>
                      {u.id !== user.id && (
                        <button type="button" className="danger" onClick={() => toggleSuspend(u)}>
                          {u.is_active ? "Suspend" : "Unsuspend"}
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <div className="card">
        <h3 style={{ marginTop: 0 }}>Moderation Queue (Public Documents)</h3>
        {publicDocs.length === 0 ? (
          <p className="muted">No public documents right now.</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Title</th>
                  <th>Slug</th>
                  <th>Size</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {publicDocs.map((d) => (
                  <tr key={d.slug}>
                    <td>{d.title}</td>
                    <td><code>{d.slug}</code></td>
                    <td>{formatBytes(d.size_bytes)}</td>
                    <td>
                      <button type="button" className="danger" onClick={() => modDeleteDoc(d.slug)}>
                        Remove
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {isDev && (
        <div className="card">
          <h3 style={{ marginTop: 0 }}>Audit Logs</h3>
          {logs.length === 0 ? (
            <p className="muted">No admin or moderation actions logged yet.</p>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Time</th>
                    <th>Actor</th>
                    <th>Action</th>
                    <th>Target</th>
                    <th>Reason</th>
                  </tr>
                </thead>
                <tbody>
                  {logs.map((l) => (
                    <tr key={l.id}>
                      <td className="muted">{new Date(l.created_at).toLocaleString()}</td>
                      <td>{l.actor_username}</td>
                      <td><code>{l.action}</code></td>
                      <td>{l.target_type} #{l.target_id}</td>
                      <td>{l.reason}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </div>
  );
}