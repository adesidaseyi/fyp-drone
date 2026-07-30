/**
 * Mirrors backend/app/schemas.py exactly. That file is the source of truth
 * (GCS_Dashboard_Clarity_Guide.md, Section 3.2) — keep both in sync.
 */

export interface Attitude {
  roll: number;
  pitch: number;
  yaw: number;
}

export interface Position {
  lat: number;
  lon: number;
  alt_m: number;
  rel_alt_m: number;
}

export interface Battery {
  voltage: number;
  current_a: number;
  remaining_pct: number;
}

export interface GpsFix {
  fix_type: number;
  satellites: number;
  hdop: number;
}

export interface Vfr {
  groundspeed_ms: number;
  heading: number;
}

export interface TelemetryMessage {
  type: "telemetry";
  ts: number;
  attitude: Attitude;
  position: Position;
  battery: Battery;
  gps: GpsFix;
  vfr: Vfr;
  mode: string;
  armed: boolean;
  ekf_ok: boolean;
}

export interface Box {
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface GpsPoint {
  lat: number;
  lon: number;
}

export interface Detection {
  box: Box;
  identity: string;
  confidence: number;
  gps: GpsPoint;
}

export interface DetectionMessage {
  type: "detection";
  frame_ts: number;
  detections: Detection[];
}

export interface AlertMessage {
  type: "alert";
  id: string;
  ts: number;
  identity: string;
  confidence: number;
  gps: GpsPoint;
  thumbnail?: string;
}

// --- Auth (new — additions to the contract, not changes to the above) ------

/** Client -> server, must be the first message sent after the socket opens. */
export interface AuthMessage {
  type: "auth";
  token: string;
}

/**
 * Server -> client, sent once auth succeeds and again if a pilot connection
 * is superseded by a newer one (the "newest pilot wins" access model).
 */
export interface SessionMessage {
  type: "session";
  role: string;
  is_active_pilot: boolean;
}

/** Server -> client WebSocket messages, discriminated on `type`. */
export type ServerMessage = TelemetryMessage | DetectionMessage | AlertMessage | SessionMessage;

/** Client -> server WebSocket message (pilot gamepad input only). */
export interface ControlMessage {
  type: "control";
  seq: number;
  axes: { x: number; y: number; z: number; r: number };
  buttons: number;
}

// --- REST resources ---------------------------------------------------------

export interface IdentityRecord {
  id: string;
  name: string;
  sample_count: number;
  enrolled_at: number;
}

export interface EventRecord {
  id: string;
  ts: number;
  identity: string;
  confidence: number;
  gps: GpsPoint;
}

export interface HealthStatus {
  status: string;
  mode: string;
  websocket_clients: number;
  uptime_s: number;
}

// --- Operator accounts (new) -------------------------------------------------

export type Role = "pilot" | "observer" | "admin";

export interface LoginRequest {
  username: string;
  password: string;
}

export interface TokenResponse {
  token: string;
  username: string;
  role: Role;
}

export interface MeResponse {
  username: string;
  role: Role;
}
