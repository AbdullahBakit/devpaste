import { useEffect, useState } from "react";
import { apiRequest, formatBytes } from "./api";
import AdminPanel from "./components/AdminPanel";
import AuthPanel from "./components/AuthPanel";
import DocsWorkspace from "./components/DocsWorkspace";
import SharedViewer from "./components/SharedViewer";
import UsagePanel from "./components/UsagePanel";

function getSlugFromPath() {
  const match = window.location.pathname.match(/^\/p\/([a-zA-Z0-9_-]+)/);
  return match ? match[1] : null;
}

export default function App() {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);
  const [tab, setTab] = useState("docs");
  const [sharedSlug, setSharedSlug] = useState(getSlugFromPath());
  const [editSlug, setEditSlug] = useState(null);

  async function refreshMe() {
    try {
      const me = await apiRequest("/api/me");
      setUser(me);
    } catch {
      setUser(null);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    refreshMe();
    const onPop = () => setSharedSlug(getSlugFromPath());
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  function openShared(slug) {
    window.history.pushState({}, "", `/p/${slug}`);
    setSharedSlug(slug);
  }

  function closeShared() {
    window.history.pushState({}, "", "/");
    setSharedSlug(null);
  }

  async function handleLogout() {
    await apiRequest("/api/auth/logout", { method: "POST" });
    setUser(null);
    setTab("docs");
    closeShared();
  }

  return (
    <div>
      <header className="topbar">
        <div className="brand" onClick={() => { closeShared(); setTab("docs"); }}>
          <span>DevPaste</span>
          {user && <span className={`badge ${user.role}`}>{user.role}</span>}
        </div>

        <nav className="nav">
          {user ? (
            <>
              <button type="button" className={!sharedSlug && tab === "docs" ? "active" : ""} onClick={() => { closeShared(); setTab("docs"); }}>
                My Docs
              </button>
              <button type="button" className={!sharedSlug && tab === "usage" ? "active" : ""} onClick={() => { closeShared(); setTab("usage"); }}>
                Usage ({formatBytes(user.storage_used_bytes)})
              </button>
              {(user.role === "moderator" || user.role === "dev") && (
                <button type="button" className={!sharedSlug && tab === "admin" ? "active" : ""} onClick={() => { closeShared(); setTab("admin"); }}>
                  {user.role === "dev" ? "Dev & Mod" : "Moderation"}
                </button>
              )}
              <span className="muted">{user.username}</span>
              <button type="button" onClick={handleLogout}>Logout</button>
            </>
          ) : (
            <button type="button" onClick={closeShared}>Sign In</button>
          )}
        </nav>
      </header>

      <main className="container">
        {loading ? (
          <div className="card">Loading DevPaste...</div>
        ) : sharedSlug ? (
          <SharedViewer slug={sharedSlug} onBack={closeShared} />
        ) : !user ? (
          <AuthPanel onSuccess={(u) => { setUser(u); setTab("docs"); }} />
        ) : tab === "usage" ? (
          <UsagePanel
            onOpenDoc={(slug) => { setEditSlug(slug); setTab("docs"); }}
            onQuotaChanged={refreshMe}
          />
        ) : tab === "admin" ? (
          <AdminPanel user={user} />
        ) : (
          <DocsWorkspace
            user={user}
            initialSlug={editSlug}
            onOpenShared={openShared}
            onQuotaChanged={refreshMe}
          />
        )}
      </main>
    </div>
  );
}