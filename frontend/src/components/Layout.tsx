import {
  Activity,
  Box,
  Boxes,
  ChevronRight,
  LogOut,
  Radio,
  ShieldCheck,
} from "lucide-react";
import type { ReactNode } from "react";
import type { Session } from "../types";

type View = "containers" | "activity";
export function Layout({
  session,
  view,
  setView,
  onLogout,
  children,
}: {
  session: Session;
  view: View;
  setView: (value: View) => void;
  onLogout: () => void;
  children: ReactNode;
}) {
  return (
    <div className="app-shell">
      <aside className="sidebar">
        <a
          className="brand"
          href="#containers"
          onClick={() => setView("containers")}
        >
          <span className="brand-mark">
            <Box size={23} />
          </span>
          <span>
            dm-ci<span className="brand-subtitle">Deployment console</span>
          </span>
        </a>
        <div className="workspace-label">WORKSPACE</div>
        <div className="workspace">
          <span className="workspace-icon">DM</span>
          <span>
            Production
            <span className="workspace-subtitle">Docker Compose</span>
          </span>
          <ChevronRight size={15} />
        </div>
        <div className="nav-label">OPERATIONS</div>
        <nav aria-label="Main navigation">
          <button
            className={`nav-item ${view === "containers" ? "active" : ""}`}
            onClick={() => setView("containers")}
            aria-current={view === "containers" ? "page" : undefined}
          >
            <Boxes size={18} />
            Containers
          </button>
          <button
            className={`nav-item ${view === "activity" ? "active" : ""}`}
            onClick={() => setView("activity")}
            aria-current={view === "activity" ? "page" : undefined}
          >
            <Activity size={18} />
            Activity
          </button>
        </nav>
        <div className="sidebar-bottom">
          <ShieldCheck size={18} />
          <div>
            Production environment<span>Updates run one at a time</span>
          </div>
        </div>
      </aside>
      <div className="main-shell">
        <header className="topbar">
          <div className="breadcrumb">
            Workspace
            <ChevronRight size={14} />
            <strong>{view === "containers" ? "Containers" : "Activity"}</strong>
          </div>
          <div className="topbar-right">
            <span className="environment">
              <Radio size={13} />
              Production
            </span>
            <span className="user-avatar">
              {session.username.slice(0, 1).toUpperCase()}
            </span>
            <span className="username">{session.username}</span>
            <button
              className="icon-button"
              aria-label="Sign out"
              title="Sign out"
              onClick={onLogout}
            >
              <LogOut size={17} />
            </button>
          </div>
        </header>
        <main className="main-content">{children}</main>
        <footer className="footer">
          <span>
            dm-ci<span className="footer-divider">/</span>Production deployments
          </span>
          <span>Times shown in your local timezone</span>
        </footer>
      </div>
    </div>
  );
}
