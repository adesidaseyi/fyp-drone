import type {
  EventRecord,
  HealthStatus,
  IdentityRecord,
  LoginRequest,
  MeResponse,
  TokenResponse,
} from "../types/contracts";

const API_BASE = "http://localhost:8000/api";

function authHeaders(token: string): HeadersInit {
  return { Authorization: `Bearer ${token}` };
}

async function get<T>(path: string, token?: string): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: token ? authHeaders(token) : undefined,
  });
  if (!response.ok) throw new Error(`GET ${path} failed: ${response.status}`);
  return response.json() as Promise<T>;
}

// --- Operator accounts (unauthenticated login; the rest need a token) ------

export async function login(username: string, password: string): Promise<TokenResponse> {
  const body: LoginRequest = { username, password };
  const response = await fetch(`${API_BASE}/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) throw new Error("Incorrect username or password.");
  return response.json() as Promise<TokenResponse>;
}

export async function logout(token: string): Promise<void> {
  await fetch(`${API_BASE}/logout`, { method: "POST", headers: authHeaders(token) });
}

export function getMe(token: string): Promise<MeResponse> {
  return get<MeResponse>("/me", token);
}

// --- Health (left unauthenticated — liveness-check convention) -------------

export function getHealth(): Promise<HealthStatus> {
  return get<HealthStatus>("/health");
}

// --- Face-recognition watchlist (reads: any logged-in user; mutations: pilot/admin) --

export function getIdentities(token: string): Promise<IdentityRecord[]> {
  return get<IdentityRecord[]>("/identities", token);
}

export async function deleteIdentity(id: string, token: string): Promise<void> {
  const response = await fetch(`${API_BASE}/identities/${id}`, {
    method: "DELETE",
    headers: authHeaders(token),
  });
  if (!response.ok) throw new Error(`DELETE identity failed: ${response.status}`);
}

export function getEvents(
  token: string,
  params: { from?: number; to?: number; identity?: string } = {},
): Promise<EventRecord[]> {
  const search = new URLSearchParams();
  if (params.from !== undefined) search.set("from", String(params.from));
  if (params.to !== undefined) search.set("to", String(params.to));
  if (params.identity) search.set("identity", params.identity);
  const query = search.toString();
  return get<EventRecord[]>(`/events${query ? `?${query}` : ""}`, token);
}

export async function enrolIdentity(name: string, images: File[], token: string): Promise<IdentityRecord> {
  const form = new FormData();
  form.set("name", name);
  images.forEach((file) => form.append("images", file));

  const response = await fetch(`${API_BASE}/enrol`, {
    method: "POST",
    body: form,
    headers: authHeaders(token),
  });
  if (!response.ok) {
    const detail = (await response.json().catch(() => null)) as { detail?: string } | null;
    throw new Error(detail?.detail ?? `Enrol failed: ${response.status}`);
  }
  return response.json() as Promise<IdentityRecord>;
}
