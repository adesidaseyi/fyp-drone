import { useTelemetrySocket } from "../context/TelemetrySocketProvider";

/**
 * Proves Phase 1's "done when" criterion (guide §6): you can connect a
 * WebSocket client and watch fake telemetry/detection/alert data stream,
 * with no drone anywhere. Phase 2 replaces this screen with the real
 * Command/Observer views built on the same useTelemetrySocket hook.
 */
export function MockFeedDebugView() {
  const { status, telemetry, detection, alerts } = useTelemetrySocket();

  return (
    <div>
      <h1>GCS Dashboard — Phase 1 mock feed</h1>
      <p>
        WebSocket status: <strong>{status}</strong>
      </p>

      <section>
        <h2>Telemetry</h2>
        {telemetry ? (
          <ul>
            <li>
              Mode: {telemetry.mode} {telemetry.armed ? "(armed)" : "(disarmed)"}
            </li>
            <li>
              Attitude: roll {telemetry.attitude.roll}°, pitch{" "}
              {telemetry.attitude.pitch}°, yaw {telemetry.attitude.yaw}°
            </li>
            <li>
              Position:{" "}
              {telemetry.position
                ? `${telemetry.position.lat.toFixed(5)}, ${telemetry.position.lon.toFixed(5)} @ ${telemetry.position.rel_alt_m} m`
                : "none (no GPS fix)"}
            </li>
            <li>
              Battery: {telemetry.battery.voltage} V, {telemetry.battery.remaining_pct}%
            </li>
            <li>
              GPS: fix {telemetry.gps.fix_type}, {telemetry.gps.satellites} sats,
              hdop {telemetry.gps.hdop}
            </li>
            <li>
              Speed: {telemetry.vfr.groundspeed_ms} m/s, heading{" "}
              {telemetry.vfr.heading}°
            </li>
          </ul>
        ) : (
          <p>Waiting for telemetry…</p>
        )}
      </section>

      <section>
        <h2>Latest detection frame</h2>
        <pre>
          {detection ? JSON.stringify(detection, null, 2) : "Waiting for detections…"}
        </pre>
      </section>

      <section>
        <h2>Alert log</h2>
        {alerts.length === 0 ? (
          <p>No alerts yet (fires every ~20-30s).</p>
        ) : (
          <ul>
            {alerts.map((alert) => (
              <li key={alert.id}>
                [{new Date(alert.ts * 1000).toLocaleTimeString()}] {alert.identity} (
                {Math.round(alert.confidence * 100)}%)
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
