import { useEffect, useState } from "react";
import { api, ApiError, errorMessage } from "./api";
import type { Session } from "./types";
import { Dashboard } from "./Dashboard";
import { ErrorNotice } from "./components/Common";
import { Login } from "./components/Login";

export default function App() {
  const [session, setSession] = useState<Session | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    api<Session>("/api/session", { signal: controller.signal })
      .then(setSession)
      .catch((reason) => {
        if (
          !controller.signal.aborted &&
          !(reason instanceof ApiError && reason.status === 401)
        )
          setError(errorMessage(reason));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    const expire = () => {
      setSession(null);
    };
    window.addEventListener("session-expired", expire);
    return () => {
      controller.abort();
      window.removeEventListener("session-expired", expire);
    };
  }, []);
  if (loading)
    return (
      <div className="loading" role="status">
        Opening deployment console…
      </div>
    );
  return session ? (
    <Dashboard session={session} onLogout={() => setSession(null)} />
  ) : (
    <>
      {error && (
        <div className="startup-error">
          <ErrorNotice>{error}</ErrorNotice>
        </div>
      )}
      <Login
        onLogin={(value) => {
          setSession(value);
          setError("");
        }}
      />
    </>
  );
}
