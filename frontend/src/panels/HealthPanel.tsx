import { useEffect, useState } from "react";
import { getHealth } from "../reactlib/api";
import type { HealthStatus } from "../types/contracts";

const POLL_INTERVAL_MS = 5000;

export function HealthPanel() {
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [unreachable, setUnreachable] = useState(false);

  useEffect(() => {
    let cancelled = false;

    const poll = () => {
      getHealth()
        .then((data) => {
          if (cancelled) return;
          setHealth(data);
          setUnreachable(false);
        })
        .catch(() => {
          if (!cancelled) setUnreachable(true);
        });
    };

    poll();
    const interval = setInterval(poll, POLL_INTERVAL_MS);
    return () => {
      cancelled = true;
      clearInterval(interval);
    };
  }, []);

  return (
    <div className="panel">
      <h3>System Health</h3>
      {unreachable && <p className="panel__error">Could not reach backend.</p>}
      {health && (
        <dl className="panel__stats">
          <div>
            <dt>Status</dt>
            <dd>{health.status}</dd>
          </div>
          <div>
            <dt>Mode</dt>
            <dd>{health.mode}</dd>
          </div>
          <div>
            <dt>WS clients</dt>
            <dd>{health.websocket_clients}</dd>
          </div>
          <div>
            <dt>Uptime</dt>
            <dd>{health.uptime_s.toFixed(0)}s</dd>
          </div>
        </dl>
      )}
    </div>
  );
}
