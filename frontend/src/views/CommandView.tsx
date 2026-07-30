import { FlightDeck } from "../components/FlightDeck";
import { useTelemetrySocket } from "../context/TelemetrySocketProvider";
import { useControlInput } from "../hooks/useControlInput";
import "./CommandView.css";

export function CommandView() {
  const { telemetry, detection, sendControl, isActivePilot } = useTelemetrySocket();
  useControlInput(sendControl, true);

  return (
    <div>
      <p className={`pilot-status pilot-status--${isActivePilot ? "active" : "superseded"}`}>
        {isActivePilot
          ? "You have control."
          : "Superseded by a newer session — you are no longer the active pilot."}
      </p>
      <FlightDeck telemetry={telemetry} detection={detection} pilot />
    </div>
  );
}
