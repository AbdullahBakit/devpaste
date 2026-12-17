import { useEffect, useState } from "react";
import { apiRequest, formatBytes } from "../api";

export default function UsagePanel({ onOpenDoc, onQuotaChanged }) {
  const [usage, setUsage] = useState(null);
  const [keys, setKeys] = useState([]);
  const [label, setLabel] = useState("Avita CLI");
  const [newKey, setNewKey] = useState("");
  const [error, setError] = useState("");

  async function loadAll() {
    setError("");
    try {
      const [u, k] = await Promise.all([
        apiRequest("/api/me/usage"),
        apiRequest("/api/me/api-keys"),
      ]);
      setUsage(u);
      setKeys(k);
    } catch (err) {
      setError(err.message);
    }
  }

  useEffect(() => {
    loadAll();
  }, []);

  async function createKey(e) {
    e.preventDefault();
    setError("");
    try {
      const created = await apiRequest("/api/me/api-keys", {
        method: "POST",
        body: { label },
      });
      setNewKey(created.raw_key);
      setLabel("");
      loadAll();
    } catch (err) {
      setError(err.message);
    }
  }

  async function revokeKey(id) {
    try {
      await apiRequest(`/api/me/api-keys/${id}`, { method: "DELETE" });
      loadAll();
    } catch (err) {
      setError(err.message);
    }
  }

  async function deleteDoc(slug) {
    if (!window.confirm(`Delete document ${slug} to reclaim space?`)) return;
    try {
      await apiRequest(`/api/docs/${slug}`, { method: "DELETE" });
      await loadAll();
      onQuotaChanged?.();
    } catch (err) {
      setError(err.message);
    }
  }

  if (!usage) return <div className="card">{error ? <div className="error-box">{error}</div> : "Loading usage..."}</div>;

  const pct = Math.min(100, usage.percent_used || 0);
  const barClass = pct >= 90 ? "progress-fill danger" : pct >= 70 ? "progress-fill warn" : "progress-fill";

  return (
    <div>
      {error && <div className="error-box">{error}</div>}

      <div className="card">
        <div className="row" style={{ justifyContent: "space-between" }}>
          <h2 style={{ margin: 0 }}>Personal Storage Usage</h2>
          <span className="badge">
            {formatBytes(usage.storage_used_bytes)} / {formatBytes(usage.storage_quota_bytes)}
          </span>
        </div>

        <div className="progress-track">
          <div className={barClass} style={{ width: `${usage.is_unlimited ? 8 : pct}%` }} />
        </div>

        <div className="grid-cards" style={{ marginTop: 12 }}>
          <div className="card" style={{ margin: 0 }}>
            <div className="muted">Used</div>
            <strong>{formatBytes(usage.storage_used_bytes)}</strong> ({usage.is_unlimited ? "Unlimited" : `${usage.percent_used}%`})
          </div>
          <div className="card" style={{ margin: 0 }}>
            <div className="muted">Remaining</div>
            <strong>{usage.is_unlimited ? "Unlimited" : formatBytes(usage.bytes_remaining)}</strong>
          </div>
          <div className="card" style={{ margin: 0 }}>
            <div className="muted">Total Documents</div>
            <strong>{usage.total_docs}</strong>
          </div>
        </div>
      </div>

      <div className="grid-cards" style={{ marginBottom: 16 }}>
        <div className="card" style={{ margin: 0 }}>
          <h3 style={{ marginTop: 0 }}>By Document Type</h3>
          {usage.by_doc_type.length === 0 ? (
            <p className="muted">No documents yet.</p>
          ) : (
            usage.by_doc_type.map((g) => (
              <div key={g.key} className="row" style={{ justifyContent: "space-between", marginBottom: 6 }}>
                <span>{g.key}</span>
                <span className="muted">{g.doc_count} docs · {formatBytes(g.bytes_used)}</span>
              </div>
            ))
          )}
        </div>

        <div className="card" style={{ margin: 0 }}>
          <h3 style={{ marginTop: 0 }}>By Visibility</h3>
          {usage.by_visibility.length === 0 ? (
            <p className="muted">No documents yet.</p>
          ) : (
            usage.by_visibility.map((g) => (
              <div key={g.key} className="row" style={{ justifyContent: "space-between", marginBottom: 6 }}>
                <span>{g.key}</span>
                <span className="muted">{g.doc_count} docs · {formatBytes(g.bytes_used)}</span>
              </div>
            ))
          )}
        </div>
      </div>

      <div className="card">
        <h3 style={{ marginTop: 0 }}>Largest Documents</h3>
        {usage.largest_docs.length === 0 ? (
          <p className="muted">Create a personal doc to see it ranked here.</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Title</th>
                  <th>Type</th>
                  <th>Visibility</th>
                  <th>Size</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {usage.largest_docs.map((d) => (
                  <tr key={d.slug}>
                    <td>{d.title}</td>
                    <td>{d.doc_type}</td>
                    <td>{d.visibility}</td>
                    <td>{formatBytes(d.size_bytes)}</td>
                    <td className="row">
                      <button type="button" onClick={() => onOpenDoc(d.slug)}>Edit</button>
                      <button type="button" className="danger" onClick={() => deleteDoc(d.slug)}>Delete</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="card">
        <h3 style={{ marginTop: 0 }}>CLI Pipe API Keys</h3>
        <form onSubmit={createKey} className="row" style={{ marginBottom: 12 }}>
          <input
            className="grow"
            placeholder="Key label (e.g. Avita antiX terminal)"
            value={label}
            onChange={(e) => setLabel(e.target.value)}
            required
          />
          <button className="primary" type="submit">Generate Key</button>
        </form>

        {newKey && (
          <div className="ok-box">
            <div><strong>Copy this key now (shown once):</strong></div>
            <code style={{ wordBreak: "break-all" }}>{newKey}</code>
            <div className="muted" style={{ marginTop: 8 }}>
              Terminal pipe command:
              <pre style={{ margin: "4px 0 0", overflowX: "auto" }}>
{`cat file.log | curl -s -H "X-API-Key: ${newKey}" -F "content=<-" ${window.location.origin}/api/cli`}
              </pre>
            </div>
          </div>
        )}

        {keys.length === 0 ? (
          <p className="muted">No API keys created yet.</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Label</th>
                  <th>Last Used</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {keys.map((k) => (
                  <tr key={k.id}>
                    <td>{k.label}</td>
                    <td className="muted">{k.last_used_at ? new Date(k.last_used_at).toLocaleString() : "Never"}</td>
                    <td>
                      <button type="button" className="danger" onClick={() => revokeKey(k.id)}>Revoke</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}