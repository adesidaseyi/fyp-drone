import type { ReactNode } from "react";
import { NavLink } from "react-router";
import { AlertsPanel } from "../panels/AlertsPanel";
import { EnrolmentPanel } from "../panels/EnrolmentPanel";
import { HealthPanel } from "../panels/HealthPanel";
import { MapPanel } from "../panels/MapPanel";
import { useAuth } from "../context/AuthProvider";
import { useTelemetrySocket } from "../context/TelemetrySocketProvider";
import "./DashboardLayout.css";

export function DashboardLayout({ children }: { children: ReactNode }) {
  const { status } = useTelemetrySocket();
  const { username, role, logout } = useAuth();
  const canEnrol = role === "pilot" || role === "admin";

  return (
    <div className="dashboard">
      <header className="dashboard__header">
        <h1>GCS Dashboard</h1>
        <nav className="dashboard__nav">
          {role === "pilot" && (
            <NavLink to="/" end>
              Command
            </NavLink>
          )}
          <NavLink to="/observer">Observer</NavLink>
          <NavLink to="/debug">Debug</NavLink>
        </nav>
        <span className={`dashboard__status dashboard__status--${status}`}>{status}</span>
        <span className="dashboard__user">
          {username} ({role})
        </span>
        <button type="button" className="dashboard__logout" onClick={logout}>
          Log out
        </button>
      </header>

      <main className="dashboard__main">{children}</main>

      <aside className="dashboard__sidebar">
        <AlertsPanel />
        <MapPanel />
        <HealthPanel />
        {canEnrol && <EnrolmentPanel />}
      </aside>
    </div>
  );
}
