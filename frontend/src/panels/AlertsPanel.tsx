import { useTelemetrySocket } from "../context/TelemetrySocketProvider";

export function AlertsPanel() {
  const { alerts } = useTelemetrySocket();

  return (
    <div className="panel">
      <h3>Alerts</h3>
      {alerts.length === 0 ? (
        <p className="panel__empty">No alerts yet (fires every ~20-30s).</p>
      ) : (
        <ul className="panel__list">
          {alerts.map((alert) => (
            <li key={alert.id}>
              <strong>{alert.identity}</strong> — {Math.round(alert.confidence * 100)}%
              <br />
              <small>{new Date(alert.ts * 1000).toLocaleTimeString()}</small>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
