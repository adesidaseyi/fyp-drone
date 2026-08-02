/**
 * REST client for the backend's non-realtime endpoints (guide §3.2): operator
 * login/session and the face-recognition watchlist (identities/enrolment) plus
 * health. Realtime traffic (telemetry/detection/alert/control) goes over the
 * WebSocket instead — see context/TelemetrySocketProvider.tsx.
 *
 * Every authenticated call takes the in-memory session token (see
 * AuthProvider) and sends it as a Bearer header; the token is never persisted.
 */

import type {
  HealthStatus,
  IdentityRecord,
  MeResponse,
  TokenResponse,
} from "../types/contracts";

// Same host the WebSocket uses (TelemetrySocketProvider). The :5173 dev server
// and :8000 backend are different origins; CORS on the backend allows :5173.
const API_BASE = "http://localhost:8000";

/** Pull FastAPI's `{ "detail": ... }` out of an error response for a useful message. */
async function errorMessage(response: Response, fallback: string): Promise<string> {
  try {
    const body = await response.json();
    if (typeof body?.detail === "string") return body.detail;
  } catch {
    // non-JSON body — fall through
  }
  return fallback;
}

function authHeaders(token: string): HeadersInit {
  return { Authorization: `Bearer ${token}` };
}

// --- Operator accounts -------------------------------------------------------

export async function login(username: string, password: string): Promise<TokenResponse> {
  const response = await fetch(`${API_BASE}/api/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password }),
  });
  if (!response.ok) {
    throw new Error(await errorMessage(response, "Login failed."));
  }
  return response.json();
}

export async function logout(token: string): Promise<void> {
  await fetch(`${API_BASE}/api/logout`, {
    method: "POST",
    headers: authHeaders(token),
  });
}

export async function getMe(token: string): Promise<MeResponse> {
  const response = await fetch(`${API_BASE}/api/me`, { headers: authHeaders(token) });
  if (!response.ok) {
    throw new Error(await errorMessage(response, "Could not fetch session."));
  }
  return response.json();
}

// --- Face-recognition watchlist (identities / enrolment) ---------------------

export async function getIdentities(token: string): Promise<IdentityRecord[]> {
  const response = await fetch(`${API_BASE}/api/identities`, { headers: authHeaders(token) });
  if (!response.ok) {
    throw new Error(await errorMessage(response, "Could not load identities."));
  }
  return response.json();
}

export async function enrolIdentity(
  name: string,
  images: File[],
  token: string,
): Promise<IdentityRecord> {
  const form = new FormData();
  form.append("name", name);
  // Backend field is `images` (list[UploadFile]); it requires 5+ (guide §3.2).
  for (const image of images) {
    form.append("images", image);
  }
  const response = await fetch(`${API_BASE}/api/enrol`, {
    method: "POST",
    headers: authHeaders(token), // no Content-Type: the browser sets the multipart boundary
    body: form,
  });
  if (!response.ok) {
    throw new Error(await errorMessage(response, "Enrolment failed."));
  }
  return response.json();
}

export async function deleteIdentity(id: string, token: string): Promise<void> {
  const response = await fetch(`${API_BASE}/api/identities/${encodeURIComponent(id)}`, {
    method: "DELETE",
    headers: authHeaders(token),
  });
  if (!response.ok) {
    throw new Error(await errorMessage(response, "Could not delete identity."));
  }
}

// --- WebRTC signaling --------------------------------------------------------

/** An SDP offer or answer, as exchanged with POST /api/webrtc/offer. */
export interface RtcSdp {
  sdp: string;
  type: string;
}

/** WHEP-style single-shot: send our SDP offer, get the backend's SDP answer. */
export async function postWebRTCOffer(offer: RtcSdp, token: string): Promise<RtcSdp> {
  const response = await fetch(`${API_BASE}/api/webrtc/offer`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...authHeaders(token) },
    body: JSON.stringify(offer),
  });
  if (!response.ok) {
    throw new Error(await errorMessage(response, "Video negotiation failed."));
  }
  return response.json();
}

// --- Health (unauthenticated) ------------------------------------------------

export async function getHealth(): Promise<HealthStatus> {
  const response = await fetch(`${API_BASE}/api/health`);
  if (!response.ok) {
    throw new Error(await errorMessage(response, "Backend unreachable."));
  }
  return response.json();
}
