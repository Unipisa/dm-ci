import { usePolling } from "../usePolling";
import type { Job } from "../types";
import { Badge, DateTime, Dialog, ErrorNotice } from "./Common";

export function JobDetails({
  job,
  onClose,
}: {
  job: Job;
  onClose: () => void;
}) {
  const { data, error } = usePolling<Job>(`/api/jobs/${job.job_id}`);
  const value = data || job;
  return (
    <Dialog title="Update details" onClose={onClose}>
      <div className="dialog-body">
        <Badge status={value.status} />
        <h3 className="job-project">
          {value.project_dir.split("/").filter(Boolean).pop()}
        </h3>
        <code className="break-word">{value.job_id}</code>
        {error && <ErrorNotice>{error}</ErrorNotice>}
        <dl className="detail-grid">
          <dt>Requested from</dt>
          <dd>{value.source === "dashboard" ? "Dashboard" : "API"}</dd>
          <dt>Queued</dt>
          <dd>
            <DateTime value={value.queued_at} />
          </dd>
          <dt>Started</dt>
          <dd>
            <DateTime value={value.started_at} />
          </dd>
          <dt>Finished</dt>
          <dd>
            <DateTime value={value.finished_at} />
          </dd>
          <dt>Duration</dt>
          <dd>
            {value.duration_seconds === null
              ? "—"
              : `${value.duration_seconds}s`}
          </dd>
        </dl>
        {value.error && <ErrorNotice>{value.error}</ErrorNotice>}
        <h3>Completed image pulls</h3>
        {value.pulled_images.length ? (
          <ul className="image-list">
            {value.pulled_images.map((image) => (
              <li key={image}>
                <code>{image}</code>
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted">No completed pull events recorded.</p>
        )}
        <p className="help-text">
          A completed pull can confirm an existing image. A succeeded update
          means Compose finished successfully; application health is not
          checked.
        </p>
      </div>
    </Dialog>
  );
}
