import { useState } from "react";
import { apiRequest } from "../api";

export default function AuthPanel({ onSuccess }) {
  const [mode, setMode] = useState("login");
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      const data =
        mode === "register"
          ? await apiRequest("/api/auth/register", {
              method: "POST",
              body: { username, email, password },
            })
          : await apiRequest("/api/auth/login", {
              method: "POST",
              body: { identifier, password },
            });
      onSuccess(data.user);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="card" style={{ maxWidth: 440, margin: "28px auto" }}>
      <div className="row" style={{ marginBottom: 14 }}>
        <button
          type="button"
          className={mode === "login" ? "primary grow" : "grow"}
          onClick={() => { setMode("login"); setError(""); }}
        >
          Login
        </button>
        <button
          type="button"
          className={mode === "register" ? "primary grow" : "grow"}
          onClick={() => { setMode("register"); setError(""); }}
        >
          Register
        </button>
      </div>

      {mode === "register" && (
        <p className="muted" style={{ marginTop: 0 }}>
          The very first account registered on this server automatically receives the <b>Dev</b> role.
        </p>
      )}

      {error && <div className="error-box">{error}</div>}

      <form onSubmit={handleSubmit} style={{ display: "grid", gap: 10 }}>
        {mode === "register" ? (
          <>
            <input
              placeholder="Username (letters, numbers, _ . -)"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              required
            />
            <input
              type="email"
              placeholder="Email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
            />
          </>
        ) : (
          <input
            placeholder="Username or email"
            value={identifier}
            onChange={(e) => setIdentifier(e.target.value)}
            required
          />
        )}

        <input
          type="password"
          placeholder={mode === "register" ? "Password (min 8 chars)" : "Password"}
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          required
        />

        <button className="primary" type="submit" disabled={busy}>
          {busy ? "Please wait..." : mode === "register" ? "Create Account" : "Sign In"}
        </button>
      </form>
    </div>
  );
}