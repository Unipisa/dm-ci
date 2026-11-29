import { Box, FolderOpen, Zap } from "lucide-react";
import type {
  Job,
  JobsResponse,
  Project,
  ProjectDetail,
  Session,
} from "../types";
import { usePolling } from "../usePolling";
import { ActivityList } from "./ActivityList";
import { Badge, Dialog, Empty, ErrorNotice } from "./Common";
import { Credentials } from "./Credentials";

export function ProjectDrawer({
  project,
  session,
  onClose,
  onUpdate,
  onJob,
  accepting,
}: {
  project: Project;
  session: Session;
  onClose: () => void;
  onUpdate: (project: Project) => void;
  onJob: (job: Job) => void;
  accepting: boolean;
}) {
  const { data, error } = usePolling<ProjectDetail>(
    `/api/projects/${project.id}`,
    10000,
  );
  const history = usePolling<JobsResponse>(
    `/api/jobs?project_id=${project.id}&limit=5`,
  );
  const value = data || project;
  return (
    <Dialog title={project.name} onClose={onClose} drawer>
      <div className="dialog-body">
        <div className="project-detail-intro">
          <span className="project-icon large">
            <Box size={28} />
          </span>
          <div>
            <p className="eyebrow">COMPOSE PROJECT</p>
            <Badge
              status={
                !value.configured
                  ? "invalid"
                  : value.running
                    ? "running"
                    : value.queued
                      ? "queued"
                      : "idle"
              }
            />
          </div>
          <button
            className="button button-primary push-right"
            onClick={() => onUpdate(value)}
            disabled={
              !accepting ||
              !value.configured ||
              value.running > 0 ||
              value.queued > 0
            }
          >
            <Zap size={16} />
            Update now
          </button>
        </div>
        <div className="directory">
          <FolderOpen size={16} />
          <code>{value.directory || "No directory configured"}</code>
        </div>
        {error && <ErrorNotice>{error}</ErrorNotice>}
        {value.configuration_error && (
          <ErrorNotice>{value.configuration_error}</ErrorNotice>
        )}
        <section className="drawer-section">
          <h3>
            Configured services
            {data && <span className="count-pill">{data.services.length}</span>}
          </h3>
          <p className="help-text">
            Services declared in this project's Compose configuration.
          </p>
          {!data && !error && (
            <p className="muted" role="status">
              Reading Compose configuration…
            </p>
          )}
          {data?.services_error && (
            <ErrorNotice>{data.services_error}</ErrorNotice>
          )}
          <div className="services">
            {data?.services.map((service) => (
              <div className="service" key={service.name}>
                <Box size={17} />
                <div>
                  <strong>{service.name}</strong>
                  <code>{service.image}</code>
                </div>
              </div>
            ))}
          </div>
          {data && !data.services_error && !data.services.length && (
            <Empty title="No services declared">
              This Compose project has no configured services.
            </Empty>
          )}
        </section>
        <Credentials
          key={project.id}
          projectId={project.id}
          csrf={session.csrf_token}
          count={project.key_count}
        />
        <section className="drawer-section">
          {history.error && <ErrorNotice>{history.error}</ErrorNotice>}
          {history.data && (
            <ActivityList
              jobs={history.data.items}
              projects={[project]}
              onSelect={onJob}
              compact
            />
          )}
        </section>
      </div>
    </Dialog>
  );
}
