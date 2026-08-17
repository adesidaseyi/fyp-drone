import {
  createContext,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useAuth } from "./AuthProvider";
import { backoffDelay } from "../lib/backoff";
import type {
  AlertMessage,
  AuthMessage,
  ControlMessage,
  DetectionMessage,
  ServerMessage,
  TelemetryMessage,
} from "../types/contracts";

const WS_URL = "ws://localhost:8000/ws";
const MAX_ALERTS = 20;
// Server's close code for a rejected auth handshake (see backend routers/ws.py).
// A bad/expired token won't fix itself by retrying — stop and let the user re-login.
const AUTH_REJECTED_CODE = 4401;

export type ConnectionStatus = "connecting" | "open" | "closed";

interface TelemetrySocketValue {
  status: ConnectionStatus;
  telemetry: TelemetryMessage | null;
  detection: DetectionMessage | null;
  alerts: AlertMessage[];
  /** True only for the single connection currently allowed to fly (guide's "newest pilot wins" model). */
  isActivePilot: boolean;
  sendControl: (axes: ControlMessage["axes"], buttons: number) => void;
}

const TelemetrySocketContext = createContext<TelemetrySocketValue | null>(null);

/**
 * Opens the one WebSocket connection for this browser tab and shares it via
 * context, so every consumer (CommandView, ObserverView, panels, the debug
 * view) reads the same feed instead of each opening its own socket.
 * Waits for a login token before connecting, and sends it as the first
 * message once open (never in the URL) — the server won't broadcast
 * anything until that handshake succeeds.
 *
 * Auto-reconnects with exponential backoff after a dropout (guide §5) — a
 * cellular link will drop, and the dashboard must recover without a page
 * reload. Retrying stops only on an auth rejection (a bad/expired token needs
 * a fresh login, not a retry). The backoff resets once a handshake succeeds.
 */
export function TelemetrySocketProvider({ children }: { children: ReactNode }) {
  const { token } = useAuth();
  const [status, setStatus] = useState<ConnectionStatus>("connecting");
  const [telemetry, setTelemetry] = useState<TelemetryMessage | null>(null);
  const [detection, setDetection] = useState<DetectionMessage | null>(null);
  const [alerts, setAlerts] = useState<AlertMessage[]>([]);
  const [isActivePilot, setIsActivePilot] = useState(false);
  const socketRef = useRef<WebSocket | null>(null);
  const seqRef = useRef(0);

  useEffect(() => {
    if (!token) {
      setStatus("closed");
      return;
    }

    let stopped = false; // set on unmount / token change, to halt reconnects
    let attempt = 0;
    let retryTimer: number | null = null;

    const scheduleReconnect = () => {
      if (stopped) return;
      setStatus("connecting");
      retryTimer = window.setTimeout(connect, backoffDelay(attempt));
      attempt += 1;
    };

    const connect = () => {
      if (stopped) return;
      setStatus("connecting");
      const socket = new WebSocket(WS_URL);
      socketRef.current = socket;

      socket.onopen = () => {
        const authMessage: AuthMessage = { type: "auth", token };
        socket.send(JSON.stringify(authMessage));
      };

      socket.onclose = (event) => {
        setStatus("closed");
        setIsActivePilot(false); // no control while disconnected
        if (stopped) return;
        if (event.code === AUTH_REJECTED_CODE) return; // token bad/expired — don't loop
        scheduleReconnect();
      };
      // onerror is always followed by onclose, which drives reconnection.
      socket.onerror = () => {};

      socket.onmessage = (event) => {
        const message = JSON.parse(event.data) as ServerMessage;
        switch (message.type) {
          case "session":
            // First "session" message = the auth handshake just succeeded.
            setStatus("open");
            attempt = 0; // healthy connection — reset the backoff
            setIsActivePilot(message.is_active_pilot);
            break;
          case "telemetry":
            setTelemetry(message);
            break;
          case "detection":
            setDetection(message);
            break;
          case "alert":
            setAlerts((prev) => [message, ...prev].slice(0, MAX_ALERTS));
            break;
        }
      };
    };

    connect();

    return () => {
      stopped = true;
      if (retryTimer !== null) clearTimeout(retryTimer);
      socketRef.current?.close();
    };
  }, [token]);

  const sendControl: TelemetrySocketValue["sendControl"] = (axes, buttons) => {
    const socket = socketRef.current;
    if (!socket || socket.readyState !== WebSocket.OPEN) return;
    const message: ControlMessage = {
      type: "control",
      seq: seqRef.current++,
      axes,
      buttons,
    };
    socket.send(JSON.stringify(message));
  };

  const value: TelemetrySocketValue = {
    status,
    telemetry,
    detection,
    alerts,
    isActivePilot,
    sendControl,
  };

  return <TelemetrySocketContext.Provider value={value}>{children}</TelemetrySocketContext.Provider>;
}

export function useTelemetrySocket(): TelemetrySocketValue {
  const ctx = useContext(TelemetrySocketContext);
  if (!ctx) {
    throw new Error("useTelemetrySocket must be used within a TelemetrySocketProvider");
  }
  return ctx;
}
