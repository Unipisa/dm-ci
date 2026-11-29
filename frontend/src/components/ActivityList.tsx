import { ArrowRight, CheckCircle2, Clock3 } from "lucide-react";
import type { Job, Project } from "../types";
import { Badge, DateTime, Empty } from "./Common";

export function ActivityList({
  jobs,
  projects,
  onSelect,
  compact = false,
  onViewAll,
}: {
  jobs: Job[];
  projects: Project[];
  onSelect: (job: Job) => void;
  compact?: boolean;
  onViewAll?: () => void;
}) {
  return (
    <section className="panel">
      <div className="panel-heading">
        <div>
          <h2>{compact ? "Recent activity" : "Update history"}</h2>
          <p>
            {compact
              ? "The latest updates across your projects."
              : "Queued requests and completed update attempts."}
          </p>
        </div>
        {onViewAll && (
          <button className="button button-quiet" onClick={onViewAll}>
            View all activity
            <ArrowRight size={15} />
          </button>
        )}
      </div>
      <div className="activity-list">
        {jobs.map((job) => {
          const project = projects.find((value) => value.id === job.project_id);
          return (
            <button
              className="activity-row"
              key={job.job_id}
              onClick={() => onSelect(job)}
            >
              <span className={`activity-icon result-${job.status}`}>
                {job.status === "succeeded" ? (
                  <CheckCircle2 size={18} />
                ) : (
                  <Clock3 size={18} />
                )}
              </span>
              <span className="activity-description">
                <strong>
                  {project?.name ||
                    job.project_dir.split("/").filter(Boolean).pop() ||
                    "Unknown project"}
                </strong>
                <span>
                  {job.source === "dashboard"
                    ? "Operator request"
                    : "API request"}
                  <span className="inline-dot">·</span>
                  <code>{job.job_id.slice(0, 8)}</code>
                </span>
              </span>
              <Badge status={job.status} />
              <span className="activity-time">
                <DateTime value={job.queued_at} />
              </span>
              <ArrowRight className="activity-arrow" size={16} />
            </button>
          );
        })}
      </div>
      {!jobs.length && (
        <Empty title="No updates to show">
          Update requests will appear here as they enter the queue.
        </Empty>
      )}
    </section>
  );
}
