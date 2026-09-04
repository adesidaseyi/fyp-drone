import type { DetectionMessage, TelemetryMessage } from "../types/contracts";
import { OsdHorizon } from "./OsdHorizon";
import { VideoStage } from "./VideoStage";
import "./FlightDeck.css";

interface FlightDeckProps {
  telemetry: TelemetryMessage | null;
  detection: DetectionMessage | null;
  pilot: boolean;
}

/**
 * The piloting HUD shared by CommandView and ObserverView: video + box
 * overlay + artificial horizon + key telemetry readout. `pilot` only
 * changes the role label — CommandView/ObserverView decide separately
 * whether control input is actually wired up.
 */
export function FlightDeck({ telemetry, detection, pilot }: FlightDeckProps) {
  return (
    <div className="flight-deck">
      <VideoStage detection={detection} />

      <div className="flight-deck__osd">
        <OsdHorizon roll={telemetry?.attitude.roll ?? 0} pitch={telemetry?.attitude.pitch ?? 0} />
        <dl className="flight-deck__readout">
          <div>
            <dt>Mode</dt>
            <dd>
              {telemetry?.mode ?? "—"} {telemetry?.armed ? "(armed)" : ""}
            </dd>
          </div>
          <div>
            <dt>Altitude</dt>
            <dd>{telemetry?.position ? `${telemetry.position.rel_alt_m.toFixed(1)} m` : "—"}</dd>
          </div>
          <div>
            <dt>Speed</dt>
            <dd>{telemetry ? `${telemetry.vfr.groundspeed_ms.toFixed(1)} m/s` : "—"}</dd>
          </div>
          <div>
            <dt>Battery</dt>
            <dd>{telemetry ? `${telemetry.battery.remaining_pct.toFixed(0)}%` : "—"}</dd>
          </div>
          <div>
            <dt>GPS</dt>
            <dd>
              {/* MAVLink GPS_FIX_TYPE: 0/1 mean no usable fix, 2+ are 2D/3D/RTK. */}
              {!telemetry
                ? "—"
                : telemetry.gps.fix_type < 2
                  ? "No fix"
                  : `${telemetry.gps.satellites} sats (fix ${telemetry.gps.fix_type})`}
            </dd>
          </div>
        </dl>
      </div>

      <p className="flight-deck__role">
        {pilot ? "Pilot — gamepad/keyboard control active" : "Observer — read-only"}
      </p>
    </div>
  );
}
