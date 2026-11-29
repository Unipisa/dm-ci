import { AlertCircle, Boxes, ListOrdered, LoaderCircle } from "lucide-react";
import type { ProjectsResponse } from "../types";

export function Overview({
  overview,
}: {
  overview: ProjectsResponse["overview"];
}) {
  const cards = [
    {
      title: "Configured projects",
      value: overview.projects,
      caption: "Connected to continuous deployment",
      icon: Boxes,
      color: "blue",
    },
    {
      title: "Queued updates",
      value: overview.queued,
      caption: "Waiting for the worker",
      icon: ListOrdered,
      color: "purple",
    },
    {
      title: "Running now",
      value: overview.running,
      caption: overview.running
        ? "An update is in progress"
        : "Worker ready for the next update",
      icon: LoaderCircle,
      color: "green",
    },
    {
      title: "Failed updates",
      value: overview.failures_24h,
      caption: "In the last 24 hours",
      icon: AlertCircle,
      color: "orange",
    },
  ];
  return (
    <div className="stats-grid">
      {cards.map(({ title, value, caption, icon: Icon, color }) => (
        <section className="stat-card" key={title}>
          <div className="stat-top">
            <span>{title}</span>
            <span className={`stat-icon ${color}`}>
              <Icon size={18} />
            </span>
          </div>
          <strong className="stat-value">
            {value.toString().padStart(2, "0")}
          </strong>
          <span className="stat-caption">{caption}</span>
        </section>
      ))}
    </div>
  );
}
