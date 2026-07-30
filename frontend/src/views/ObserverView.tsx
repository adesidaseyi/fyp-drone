import { FlightDeck } from "../components/FlightDeck";
import { useTelemetrySocket } from "../context/TelemetrySocketProvider";

export function ObserverView() {
  const { telemetry, detection } = useTelemetrySocket();

  return <FlightDeck telemetry={telemetry} detection={detection} pilot={false} />;
}
