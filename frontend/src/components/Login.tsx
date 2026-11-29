import { ArrowRight, Box, LockKeyhole, ShieldCheck } from "lucide-react";
import { useState, type FormEvent } from "react";
import { api, errorMessage } from "../api";
import type { Session } from "../types";
import { ErrorNotice } from "./Common";

export function Login({ onLogin }: { onLogin: (value: Session) => void }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      onLogin(
        await api<Session>("/api/login", {
          method: "POST",
          body: JSON.stringify({ username, password }),
        }),
      );
    } catch (reason) {
      setError(errorMessage(reason));
      setPassword("");
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="login-page">
      <div className="login-brand">
        <Box size={28} />
        <span>dm-ci</span>
      </div>
      <section className="login-card">
        <div className="login-lock">
          <LockKeyhole size={24} />
        </div>
        <p className="eyebrow">PRODUCTION CONSOLE</p>
        <h1>Welcome back.</h1>
        <p className="muted">Sign in to manage your container updates.</p>
        <form onSubmit={submit}>
          <label htmlFor="username">Username</label>
          <input
            id="username"
            autoComplete="username"
            value={username}
            onChange={(event) => setUsername(event.target.value)}
            maxLength={256}
            required
            autoFocus
          />
          <label htmlFor="password">Password</label>
          <input
            id="password"
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            maxLength={4096}
            required
          />
          {error && <ErrorNotice>{error}</ErrorNotice>}
          <button
            className="button button-primary login-submit"
            disabled={busy}
          >
            {busy ? "Signing in…" : "Sign in"}
            <ArrowRight size={17} />
          </button>
        </form>
        <div className="login-foot">
          <ShieldCheck size={15} />
          Authorized operators only
        </div>
      </section>
      <p className="login-caption">dm-ci · Continuous deployment</p>
    </main>
  );
}
