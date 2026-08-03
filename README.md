# fyp-drone — GCS Dashboard

Final year UAV (drone) group project: a Ground Control Station web dashboard with two jobs — **piloting/observability** (live video + telemetry) and **surveillance** (face recognition alerts + map).

The full design — architecture, interface contracts, decisions, and build order — lives in [`GCS_Dashboard_Clarity_Guide.md`](./GCS_Dashboard_Clarity_Guide.md). That doc is the canonical spec; this README just gets you running.

## Architecture, in short

Video and annotations travel on **separate channels**: clean video over WebRTC (low latency, for piloting), face-detection metadata + telemetry over WebSocket as small JSON messages. The browser draws bounding boxes on a `<canvas>` layered over the video, lined up using a frame timestamp. Face recognition runs on the GCS backend, not the drone. See the guide's Section 1 for the full picture and diagram.

**Two separate account/identity systems — don't conflate them:**
- **Operator accounts** — the humans logging into the dashboard (pilot/observer/admin). New: a `users` table, JWT sessions, single-active-pilot enforcement (see below).
- **Enrolled faces** — the face-recognition watchlist the drone looks for (`POST /api/enrol` etc.). Unrelated concern, now persisted in SQLite alongside recognition events (mock enrolment metadata for now; real FaceNet embeddings arrive with the recognition step).

## Repo layout

```
fyp-drone/
├── GCS_Dashboard_Clarity_Guide.md   # canonical spec — contracts, decisions, build plan
├── backend/                         # Python + FastAPI — WebSocket + REST, mock data for now
│   ├── .env                         # JWT_SECRET etc. (gitignored — copy from .env.example)
│   └── app/
│       ├── main.py                  # app entrypoint, starts the mock generators
│       ├── schemas.py               # the wire contract (Pydantic)
│       ├── db.py                    # sqlite: `users` (operator accounts) + `identities`/`events` (watchlist + history)
│       ├── auth.py                  # password hashing, JWT issue/verify, FastAPI auth dependencies
│       ├── seed_user.py             # CLI to create operator accounts (the only way to create one)
│       ├── connection_manager.py    # broadcasts to all authenticated WS clients
│       ├── pilot_registry.py        # single-active-pilot tracking ("newest pilot wins")
│       ├── mock_generators.py       # Phase 1 fake telemetry/detection/alert
│       └── routers/                 # auth.py (/api/login etc.), ws.py (/ws), rest.py (/api/*)
└── frontend/                        # React + TypeScript (Vite)
    └── src/
        ├── types/contracts.ts       # the wire contract, mirrored (keep in sync with schemas.py)
        ├── context/AuthProvider.tsx           # login state, in-memory token
        ├── context/TelemetrySocketProvider.tsx  # the one WebSocket per tab, shared via context
        ├── components/RequireAuth.tsx  # route guard: login + role gating
        ├── hooks/useControlInput.ts # gamepad + keyboard fallback -> control messages
        ├── components/              # OsdHorizon, DetectionOverlay, VideoStage, FlightDeck
        ├── views/                   # LoginView, CommandView (pilot), ObserverView (read-only)
        ├── panels/                  # Alerts, Map, Health, Enrolment (pilot/admin only)
        ├── layout/DashboardLayout.tsx
        └── debug/MockFeedDebugView.tsx  # raw feed viewer, still mounted at /debug
```

## Prerequisites

- Node.js ≥ 24, npm ≥ 11
- Python ≥ 3.13
- [uv](https://docs.astral.sh/uv/) for Python dependency/venv management

## Backend — setup & run

```
cd backend
uv sync                                        # creates backend/.venv, installs deps
cp .env.example .env                           # then fill in JWT_SECRET (see below)
uv run uvicorn app.main:app --reload --port 8000
```

`JWT_SECRET` is required — the app refuses to start without it. Generate one with:

```
python -c "import secrets; print(secrets.token_hex(32))"
```

Then seed at least one operator account (there's no signup endpoint — this is the only way accounts get created):

```
uv run python -m app.seed_user <username> <password> pilot     # exactly one of these
uv run python -m app.seed_user <username> <password> observer  # as many as you like
```

- Health check: `curl http://localhost:8000/api/health`
- Run tests: `uv run pytest`

### Real telemetry (Phase 3, step 1)

By default the backend serves fabricated telemetry. To decode **real MAVLink**
instead — from an actual drone or from ArduPilot SITL — set `TELEMETRY_SOURCE=mavlink`
(and optionally `MAVLINK_ENDPOINT`, default `udpin:0.0.0.0:14550`). Detection and
alert traffic stay mock until their own Phase 3 steps land.

No drone or SITL handy? A small simulator streams real MAVLink v2 over UDP so you
can exercise the path end-to-end:

```
# terminal 1 — stream fake MAVLink to UDP 14550
uv run python -m tools.mavlink_sim

# terminal 2 — run the backend against it
TELEMETRY_SOURCE=mavlink uv run uvicorn app.main:app --reload --port 8000
```

Swapping in ArduPilot **SITL** is the real validation step and needs no backend
change — it emits the same MAVLink messages the simulator does.

## Frontend — setup & run

```
cd frontend
npm install
npm run dev                                    # http://localhost:5173
```

Open the frontend URL and log in with an account you seeded above. Where you land depends on role: pilot → `/` (Command — gamepad/keyboard control), everyone else → `/observer` (read-only). `/debug` (raw feed JSON) is reachable by any logged-in role. Log back in after a page refresh — the session token is kept in memory only, not persisted.

Video now arrives over **WebRTC** (Phase 3, step 2). The backend republishes a synthetic animated test pattern as a stand-in for the drone's H.264 feed, so the Command/Observer views show real live video with the detection overlay on top — no `sample.mp4` needed. If the video area shows "No video source", the backend isn't running or WebRTC negotiation didn't complete. The real drone feed (`screamrx` → this same WebRTC channel) is the remaining swap.

## Status (see guide §6 for the full build plan)

- [x] **Phase 0 — Contracts & setup.** Stack picked (React+TS, FastAPI, uv), repo scaffolded. *Still needs: the whole team signing off on the south boundary (backend ↔ drone) contract in guide §3.1.*
- [x] **Phase 1 — Mock backend.** WebSocket serves fake telemetry/detection/alert traffic; REST stubs for enrolment/identities/events/health.
- [x] **Phase 2 — Full frontend against the mock.** Command View (video + canvas overlay + artificial horizon + gamepad/keyboard control) and Observer View (read-only) share one `FlightDeck`; Alerts/Map/Health/Enrolment panels wired to live data.
- [x] **Auth & access control (added after Phase 2).** Operator accounts (pilot/observer/admin), JWT sessions, WebSocket auth handshake, single-active-pilot enforcement ("newest pilot wins"). Separate from the enrolled-faces watchlist, which is unchanged.
- [ ] **Phase 3 — Real backend, piece by piece.** Telemetry (MAVLink/SITL) → video (screamrx/WebRTC) → recognition (FaceNet) → enrolment+events (SQLite) → control (MANUAL_CONTROL).
  - [x] **Telemetry.** Real MAVLink decode (`app/mavlink_telemetry.py`) emits the same `telemetry` contract as the mock, selected with `TELEMETRY_SOURCE=mavlink` (mock stays the default). See "Real telemetry" below.
  - [x] **Video.** Real WebRTC republish (`app/webrtc_video.py`, `POST /api/webrtc/offer`) with a synthetic source standing in for the drone feed; frontend `VideoStage` is a real WebRTC client. Swapping in `screamrx`/H.264 is a source change behind the same signaling contract.
  - [x] **Enrolment + events persistence.** Identities and recognition events moved from in-memory dicts to SQLite (`app/db.py`), so they survive a restart; mock alerts are logged as events. (Done ahead of recognition, which needs this store to match against and log to.)
  - [x] **Control uplink.** Active-pilot `control` messages are encoded as MAVLink `MANUAL_CONTROL` (`app/mavlink_control.py`) and sent to the flight controller. **Disabled by default** (`CONTROL_SINK=mavlink` to enable) — ⚠️ manual flight over cellular is risky and often needs authorization (guide §7.2); prefer guided/waypoint control and confirm with your supervisor. Test against SITL first.
  - [~] **Recognition (FaceNet).** Matching core done: enrolment computes and stores a mean embedding, and `app/recognition.py` matches a probe against the watchlist by cosine similarity + threshold (→ identity or "Unknown"), all behind a `FaceEmbedder` seam. **Remaining (the actual CV subproject, guide §7.6):** a FaceNet-backed embedder + face detector implementing that seam, run on decoded video frames — needs real face-bearing video (the WebRTC source is a synthetic pattern) and a chosen ML stack, so it's best assigned its own owner. Until then the detection/alert stream stays mock.
- [ ] **Phase 4 — Integrate with the real drone/embedded stack.**
- [ ] **Phase 5 — Harden.** Reconnection, failsafe UI, memory caps, error states.
  - [x] **Reconnection.** The WebSocket (`TelemetrySocketProvider`) and WebRTC video (`useWebRTCVideo`) auto-reconnect with exponential backoff (1s→10s, shared `lib/backoff.ts`) after a dropout — no page reload. WS stops retrying only on an auth rejection (expired token → re-login); backoff resets on a healthy handshake.
  - [ ] Failsafe UI, memory caps, error states — still to do.
