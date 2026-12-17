import { useEffect, useRef, useState } from "react";
import { apiRequest, formatBytes } from "../api";

export default function SharedViewer({ slug, onBack }) {
  const [doc, setDoc] = useState(null);
  const [content, setContent] = useState("");
  const [password, setPassword] = useState("");
  const [peers, setPeers] = useState(0);
  const [wsState, setWsState] = useState("idle");
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);
  const wsRef = useRef(null);

  async function fetchDoc() {
    setError("");
    try {
      const data = await apiRequest(`/api/p/${slug}`);
      setDoc(data);
      if (!data.locked && data.content !== null) {
        setContent(data.content);
      }
    } catch (err) {
      setError(err.message);
    }
  }

  useEffect(() => {
    fetchDoc();
  }, [slug]);

  useEffect(() => {
    if (!doc || doc.locked || !doc.is_live) return undefined;

    const proto = window.location.protocol === "https:" ? "wss" : "ws";
    const socket = new WebSocket(`${proto}://${window.location.host}/ws/${slug}`);
    wsRef.current = socket;

    socket.onopen = () => setWsState("connected");
    socket.onclose = () => setWsState("disconnected");
    socket.onmessage = (event) => {
      try {
        const msg = JSON.parse(event.data);
        if (msg.type === "init") {
          setContent(msg.content);
          setPeers(msg.peers || 1);
        } else if (msg.type === "peers") {
          setPeers(msg.peers || 1);
        } else if (msg.type === "update") {
          setContent(msg.content);
        } else if (msg.type === "error") {
          setError(msg.message);
        }
      } catch {
        // ignore malformed frames
      }
    };

    return () => {
      socket.close();
      wsRef.current = null;
    };
  }, [doc?.slug, doc?.locked, doc?.is_live]);

  async function handleUnlock(e) {
    e.preventDefault();
    setError("");
    try {
      const data = await apiRequest(`/api/p/${slug}/unlock`, {
        method: "POST",
        body: {
          password: password || null,
          confirm_burn: doc.requires_burn_confirm,
        },
      });
      setDoc(data);
      setContent(data.content || "");
    } catch (err) {
      setError(err.message);
    }
  }

  function handleLiveEdit(nextVal) {
    setContent(nextVal);
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: "update", content: nextVal }));
    }
  }

  return (
    <div className="card">
      <div className="row" style={{ justifyContent: "space-between", marginBottom: 12 }}>
        <button type="button" onClick={onBack}>← Back</button>
        {doc && (
          <div className="row">
            <span className="badge">{doc.language}</span>
            <span className="badge">{formatBytes(doc.size_bytes)}</span>
            {doc.is_live && <span className="badge live">Live · {wsState} ({peers} online)</span>}
          </div>
        )}
      </div>

      {error && <div className="error-box">{error}</div>}

      {doc && doc.locked ? (
        <form onSubmit={handleUnlock} style={{ maxWidth: 420, display: "grid", gap: 10 }}>
          <h2 style={{ margin: 0 }}>{doc.title}</h2>
          {doc.requires_burn_confirm && (
            <div className="error-box">
              Warning: This is a burn-after-reading paste. Revealing it will permanently delete it.
            </div>
          )}
          {doc.requires_password && (
            <input
              type="password"
              placeholder="Enter paste password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
          )}
          <button className="primary" type="submit">
            {doc.requires_burn_confirm ? "Reveal & Destroy Paste" : "Unlock Document"}
          </button>
        </form>
      ) : doc ? (
        <div>
          <div className="row" style={{ justifyContent: "space-between", marginBottom: 10 }}>
            <div>
              <h2 style={{ margin: 0 }}>{doc.title}</h2>
              <div className="muted">
                By {doc.owner_username || "Anonymous"} · slug: {doc.slug}
              </div>
            </div>
            <div className="row">
              <button
                type="button"
                onClick={() => {
                  navigator.clipboard?.writeText(content);
                  setCopied(true);
                  setTimeout(() => setCopied(false), 1500);
                }}
              >
                {copied ? "Copied!" : "Copy Content"}
              </button>
              {!doc.burn_after_read && (
                <a className="btn" href={`/raw/${doc.slug}`} target="_blank" rel="noreferrer">
                  Raw
                </a>
              )}
            </div>
          </div>

          <textarea
            className="code"
            value={content}
            readOnly={!doc.is_live}
            onChange={(e) => doc.is_live && handleLiveEdit(e.target.value)}
          />
        </div>
      ) : (
        !error && <p className="muted">Loading document...</p>
      )}
    </div>
  );
}