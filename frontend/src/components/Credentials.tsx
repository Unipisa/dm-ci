import { Eye, EyeOff, KeyRound, Terminal } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api, errorMessage } from "../api";
import type { Credentials as CredentialsResponse } from "../types";
import { CopyButton, ErrorNotice } from "./Common";

export function Credentials({
  projectId,
  csrf,
  count,
}: {
  projectId: string;
  csrf: string;
  count: number;
}) {
  const [credentials, setCredentials] = useState<CredentialsResponse | null>(
    null,
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const controller = useRef<AbortController | null>(null);
  useEffect(() => () => controller.current?.abort(), []);
  async function reveal() {
    if (credentials) {
      setCredentials(null);
      return;
    }
    setBusy(true);
    setError("");
    controller.current = new AbortController();
    try {
      setCredentials(
        await api<CredentialsResponse>(
          `/api/projects/${projectId}/credentials`,
          { method: "POST", signal: controller.current.signal },
          csrf,
        ),
      );
    } catch (reason) {
      if (!controller.current.signal.aborted) setError(errorMessage(reason));
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="drawer-section">
      <div className="section-title">
        <h3>
          <KeyRound size={16} />
          API access
        </h3>
        <button
          className="button button-quiet"
          disabled={busy}
          onClick={reveal}
        >
          {credentials ? <EyeOff size={15} /> : <Eye size={15} />}
          {busy ? "Loading…" : credentials ? "Hide secrets" : "Reveal secrets"}
        </button>
      </div>
      <p className="help-text">
        {count} configured API key{count === 1 ? "" : "s"}. Keys grant
        permission to update this production project.
      </p>
      {error && <ErrorNotice>{error}</ErrorNotice>}
      {credentials ? (
        credentials.items.map((item, index) => (
          <div className="credential" key={index}>
            <label>
              API key {credentials.items.length > 1 ? index + 1 : ""}
            </label>
            <div className="secret-row">
              <code>{item.api_key}</code>
              <CopyButton value={item.api_key} label="Copy key" />
            </div>
            <div className="command-heading">
              <Terminal size={15} />
              <span>Trigger an update</span>
              <CopyButton value={item.curl} label="Copy command" />
            </div>
            <pre className="command">
              <code>{item.curl}</code>
            </pre>
          </div>
        ))
      ) : (
        <div className="masked-secret">
          <KeyRound size={16} />
          <code>••••••••••••••••••••••••</code>
          <span>Hidden</span>
        </div>
      )}
      <p className="help-text">
        Running the curl command queues a production update. Copying it does not
        execute it.
      </p>
    </section>
  );
}
