import { Zap } from "lucide-react";
import { useState } from "react";
import { api, errorMessage } from "../api";
import type { Accepted, Project } from "../types";
import { Dialog, ErrorNotice } from "./Common";

export function UpdateConfirm({
  project,
  csrf,
  onClose,
  onQueued,
}: {
  project: Project;
  csrf: string;
  onClose: () => void;
  onQueued: (job: Accepted) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function confirm() {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      onQueued(
        await api<Accepted>(
          `/api/projects/${project.id}/updates`,
          { method: "POST" },
          csrf,
        ),
      );
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Dialog
      title="Update production project?"
      onClose={() => {
        if (!busy) onClose();
      }}
    >
      <div className="dialog-body">
        <span className="confirm-icon">
          <Zap size={24} />
        </span>
        <p>
          This will pull images and run Compose for{" "}
          <strong>{project.name}</strong> in production. Containers may be
          recreated.
        </p>
        <code className="confirm-directory">{project.directory}</code>
        <p className="help-text">
          The update joins the shared queue and runs when the worker is
          available.
        </p>
        {error && <ErrorNotice>{error}</ErrorNotice>}
        <div className="confirm-actions">
          <button className="button" disabled={busy} onClick={onClose}>
            Cancel
          </button>
          <button
            className="button button-primary"
            disabled={busy}
            onClick={confirm}
          >
            <Zap size={15} />
            {busy ? "Queuing…" : "Confirm update"}
          </button>
        </div>
      </div>
    </Dialog>
  );
}
