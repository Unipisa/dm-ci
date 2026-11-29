import { ArrowUpRight, CircleHelp, RefreshCw } from "lucide-react";
import { useState } from "react";
import { api, errorMessage } from "./api";
import type {
  Accepted,
  Job,
  JobsResponse,
  Project,
  ProjectsResponse,
  Session,
} from "./types";
import { usePolling } from "./usePolling";
import { ActivityList } from "./components/ActivityList";
import { ErrorNotice } from "./components/Common";
import { JobDetails } from "./components/JobDetails";
import { Layout } from "./components/Layout";
import { Overview } from "./components/Overview";
import { ProjectDrawer } from "./components/ProjectDrawer";
import { ProjectList } from "./components/ProjectList";
import { UpdateConfirm } from "./components/UpdateConfirm";

export function Dashboard({
  session,
  onLogout,
}: {
  session: Session;
  onLogout: () => void;
}) {
  const [view, setView] = useState<"containers" | "activity">("containers");
  const [selected, setSelected] = useState<Project | null>(null);
  const [pending, setPending] = useState<Project | null>(null);
  const [job, setJob] = useState<Job | null>(null);
  const [projectFilter, setProjectFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [offset, setOffset] = useState(0);
  const [notice, setNotice] = useState("");
  const [actionError, setActionError] = useState("");
  const projects = usePolling<ProjectsResponse>("/api/projects");
  const historyPath =
    view === "containers"
      ? "/api/jobs?limit=5"
      : `/api/jobs?limit=25&offset=${offset}${projectFilter ? `&project_id=${projectFilter}` : ""}${statusFilter ? `&status=${statusFilter}` : ""}`;
  const history = usePolling<JobsResponse>(historyPath);
  function refresh() {
    projects.refresh();
    history.refresh();
  }
  function queued(value: Accepted) {
    setNotice(
      `Update queued. Job ${value.job_id.slice(0, 8)} will run when the worker is available.`,
    );
    setPending(null);
    refresh();
  }
  async function logout() {
    try {
      await api("/api/logout", { method: "POST" }, session.csrf_token);
      onLogout();
    } catch (reason) {
      setActionError(errorMessage(reason));
    }
  }
  const items = projects.data?.items || [];
  return (
    <Layout
      session={session}
      view={view}
      setView={setView}
      onLogout={() => void logout()}
    >
      <div className="page-heading">
        <div>
          <p className="eyebrow">PRODUCTION OVERVIEW</p>
          <h1>
            {view === "containers"
              ? "Container deployments"
              : "Deployment activity"}
          </h1>
          <p className="page-description">
            {view === "containers"
              ? "Your projects, their updates, and what’s happening next."
              : "Follow every update from request to completion."}
          </p>
        </div>
        <div className="page-tools">
          <span className="live-label">
            <span className="status-dot dot-green" />
            Refreshes every 5s
          </span>
          <button className="button" onClick={refresh}>
            <RefreshCw size={15} />
            Refresh
          </button>
        </div>
      </div>
      {notice && (
        <div className="notice notice-success" role="status">
          <span>{notice}</span>
          <button className="text-button" onClick={() => setNotice("")}>
            Dismiss
          </button>
        </div>
      )}
      {actionError && <ErrorNotice>{actionError}</ErrorNotice>}
      {projects.error && (
        <ErrorNotice>
          {projects.error} Displayed data may be out of date.
        </ErrorNotice>
      )}
      {history.error && (
        <ErrorNotice>{history.error} Activity may be out of date.</ErrorNotice>
      )}
      {projects.data ? (
        <>
          <Overview overview={projects.data.overview} />
          {!projects.data.accepting_updates && (
            <ErrorNotice>
              The updater is shutting down and cannot accept new requests.
            </ErrorNotice>
          )}
          {view === "containers" ? (
            <>
              <ProjectList
                projects={items}
                onSelect={setSelected}
                onUpdate={setPending}
                accepting={projects.data.accepting_updates}
              />
              <div className="activity-and-help">
                <ActivityList
                  jobs={history.data?.items || []}
                  projects={items}
                  onSelect={setJob}
                  compact
                  onViewAll={() => setView("activity")}
                />
                <aside className="help-panel">
                  <span className="help-icon">
                    <CircleHelp size={22} />
                  </span>
                  <h2>From image to deployment.</h2>
                  <p>
                    Each request pulls the configured images, then brings the
                    Compose project up to date.
                  </p>
                  <div className="help-step">
                    <span>01</span>Request an update
                  </div>
                  <div className="help-step">
                    <span>02</span>Wait in the shared queue
                  </div>
                  <div className="help-step">
                    <span>03</span>Pull images & run Compose
                  </div>
                  <button
                    className="help-link"
                    onClick={() => setView("activity")}
                  >
                    Follow your updates
                    <ArrowUpRight size={16} />
                  </button>
                </aside>
              </div>
            </>
          ) : (
            <>
              <div className="history-filters">
                <label>
                  Project
                  <select
                    value={projectFilter}
                    onChange={(event) => {
                      setProjectFilter(event.target.value);
                      setOffset(0);
                    }}
                  >
                    <option value="">All projects</option>
                    {items.map((value) => (
                      <option key={value.id} value={value.id}>
                        {value.name}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  Outcome
                  <select
                    value={statusFilter}
                    onChange={(event) => {
                      setStatusFilter(event.target.value);
                      setOffset(0);
                    }}
                  >
                    <option value="">All outcomes</option>
                    {[
                      "queued",
                      "running",
                      "succeeded",
                      "failed",
                      "discarded",
                      "interrupted",
                    ].map((value) => (
                      <option key={value} value={value}>
                        {value[0].toUpperCase() + value.slice(1)}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
              <ActivityList
                jobs={history.data?.items || []}
                projects={items}
                onSelect={setJob}
              />
              <div className="pagination">
                <button
                  className="button"
                  disabled={offset === 0}
                  onClick={() => setOffset((value) => Math.max(0, value - 25))}
                >
                  Previous
                </button>
                <span>Page {Math.floor(offset / 25) + 1}</span>
                <button
                  className="button"
                  disabled={!history.data?.has_more}
                  onClick={() => setOffset((value) => value + 25)}
                >
                  Next
                </button>
              </div>
            </>
          )}
        </>
      ) : (
        !projects.error && (
          <div className="loading" role="status">
            <RefreshCw className="spin" size={23} />
            Loading deployment console…
          </div>
        )
      )}
      {selected && (
        <ProjectDrawer
          key={selected.id}
          project={selected}
          session={session}
          onClose={() => setSelected(null)}
          onUpdate={setPending}
          onJob={setJob}
          accepting={projects.data?.accepting_updates ?? false}
        />
      )}
      {job && (
        <JobDetails key={job.job_id} job={job} onClose={() => setJob(null)} />
      )}
      {pending && (
        <UpdateConfirm
          key={pending.id}
          project={pending}
          csrf={session.csrf_token}
          onClose={() => setPending(null)}
          onQueued={queued}
        />
      )}
    </Layout>
  );
}
