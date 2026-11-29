import { ArrowUpRight, Box, Search, Zap } from "lucide-react";
import { useState } from "react";
import type { Project } from "../types";
import { Badge, DateTime, Empty } from "./Common";

export function ProjectList({
  projects,
  onSelect,
  onUpdate,
  accepting,
}: {
  projects: Project[];
  onSelect: (value: Project) => void;
  onUpdate: (value: Project) => void;
  accepting: boolean;
}) {
  const [search, setSearch] = useState("");
  const visible = projects.filter((project) =>
    `${project.name} ${project.directory}`
      .toLowerCase()
      .includes(search.toLowerCase()),
  );
  return (
    <section className="panel">
      <div className="panel-heading">
        <div>
          <h2>
            Configured projects
            <span className="count-pill">{projects.length}</span>
          </h2>
          <p>Compose projects available for continuous deployment.</p>
        </div>
        <label className="search">
          <Search size={16} />
          <input
            aria-label="Search projects"
            placeholder="Search projects…"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
        </label>
      </div>
      <div className="table-scroll">
        <table className="project-table">
          <thead>
            <tr>
              <th>PROJECT</th>
              <th>UPDATE STATE</th>
              <th>LATEST UPDATE</th>
              <th className="align-right">ACTIONS</th>
            </tr>
          </thead>
          <tbody>
            {visible.map((project) => (
              <tr key={project.id}>
                <td>
                  <button
                    className="project-name"
                    onClick={() => onSelect(project)}
                  >
                    <span className="project-icon">
                      <Box size={21} />
                    </span>
                    <span>
                      <strong>{project.name}</strong>
                      <code>
                        {project.directory || "Directory not configured"}
                      </code>
                    </span>
                  </button>
                </td>
                <td>
                  <Badge
                    status={
                      !project.configured
                        ? "invalid"
                        : project.running
                          ? "running"
                          : project.queued
                            ? "queued"
                            : "idle"
                    }
                  />
                  {project.queued > 0 && (
                    <small className="cell-note">{project.queued} queued</small>
                  )}
                </td>
                <td>
                  {project.latest_update ? (
                    <div className="latest-update">
                      <DateTime value={project.latest_update.queued_at} />
                      <span
                        className={`result-text result-${project.latest_update.status}`}
                      >
                        {project.latest_update.status}
                      </span>
                    </div>
                  ) : (
                    <span className="muted">No updates yet</span>
                  )}
                </td>
                <td>
                  <div className="row-actions">
                    <button
                      className="button button-small"
                      onClick={() => onUpdate(project)}
                      disabled={
                        !accepting ||
                        !project.configured ||
                        project.running > 0 ||
                        project.queued > 0
                      }
                      title="Queue an update for this project"
                    >
                      <Zap size={14} />
                      Update now
                    </button>
                    <button
                      className="icon-button"
                      onClick={() => onSelect(project)}
                      aria-label={`View ${project.name}`}
                    >
                      <ArrowUpRight size={18} />
                    </button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!visible.length && (
        <Empty
          title={
            projects.length ? "No matching projects" : "No projects configured"
          }
        >
          {projects.length
            ? "Try a different project name or directory."
            : "Add project directories and API keys to the [folders] section of config.ini."}
        </Empty>
      )}
      <div className="panel-foot">
        <span className="status-dot dot-green" />
        Configuration loaded from config.ini
        <span className="push-right">
          {visible.length} project{visible.length === 1 ? "" : "s"}
        </span>
      </div>
    </section>
  );
}
