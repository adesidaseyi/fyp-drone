# fyp-drone — GCS Dashboard

Final year UAV (drone) group project: a Ground Control Station web dashboard with two jobs — **piloting/observability** (live video + telemetry) and **surveillance** (face recognition alerts + map).

The full design — architecture, interface contracts, decisions, and build order — lives in [`GCS_Dashboard_Clarity_Guide.md`](./GCS_Dashboard_Clarity_Guide.md). That doc is the canonical spec; this README gets you set up once. For day-to-day running (startup/shutdown, switching telemetry sources, what's real vs. still mocked), see [`RUNBOOK.md`](./RUNBOOK.md).

## Architecture, in short

Video and annotations travel on **separate channels**: clean video over WebRTC (low latency, for piloting), face-detection metadata + telemetry over WebSocket as small JSON messages. The browser draws bounding boxes on a `<canvas>` layered over the video, lined up using a frame timestamp. Face recognition runs on the GCS backend, not the drone. See the guide's Section 1 for the full picture and diagram.

**Two separate account/identity systems — don't conflate them:**
- **Operator accounts** — the humans logging into the dashboard (pilot/observer/admin). New: a `users` table, JWT sessions, single-active-pilot enforcement (see below).
- **Enrolled faces** — the face-recognition watchlist the drone looks for (`POST /api/enrol` etc.). Unrelated, pre-existing, still in-memory mock data.

## Repo layout

```
fyp-drone/
├── GCS_Dashboard_Clarity_Guide.md   # canonical spec — contracts, decisions, build plan
├── backend/                         # Python + FastAPI — WebSocket + REST, mock data for now
│   ├── .env                         # JWT_SECRET etc. (gitignored — copy from .env.example)
│   └── app/
│       ├── main.py                  # app entrypoint, starts the mock generators
│       ├── schemas.py               # the wire contract (Pydantic)
│       ├── db.py                    # sqlite `users` table (operator accounts)
│       ├── auth.py                  # password hashing, JWT issue/verify, FastAPI auth dependencies
│       ├── seed_user.py             # CLI to create operator accounts (the only way to create one)
│       ├── connection_manager.py    # broadcasts to all authenticated WS clients
│       ├── pilot_registry.py        # single-active-pilot tracking ("newest pilot wins")
│       ├── mock_generators.py       # fake detection/alert (and telemetry, if TELEMETRY_SOURCE=mock)
│       ├── mavlink_telemetry.py     # real telemetry over MAVLink (TELEMETRY_SOURCE=mavlink)
│       └── routers/                 # auth.py (/api/login etc.), ws.py (/ws), rest.py (/api/*)
├── video/                           # video receive + republish (runs in WSL2)
│   ├── start-receiver.sh            # starts MediaMTX + the screamrx pipeline
│   └── mediamtx.yml                 # WebRTC/WHEP republish config
└── frontend/                        # React + TypeScript (Vite)
    └── src/
        ├── types/contracts.ts       # the wire contract, mirrored (keep in sync with schemas.py)
        ├── hooks/useWhepStream.ts   # WebRTC/WHEP client for the live drone video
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

- **Backend runs in WSL2 (Ubuntu) only** — not Windows-native. Not a style choice: video needs to bind an address only WSL2 can own (guide §7 risk #7), and running `uv` from both Windows and WSL2 against the same `backend/.venv` corrupts it (same physical directory via `/mnt/c`). Install Node/Python/uv *inside* WSL2 for backend work.
- Node.js ≥ 24, npm ≥ 11 (frontend — Windows is fine here, wherever you've had it running)
- Python ≥ 3.13
- [uv](https://docs.astral.sh/uv/) for Python dependency/venv management

## Backend — setup & run

All of this is inside a WSL2 Ubuntu terminal:

```bash
cd /mnt/c/Users/HomePC/Documents/fyp-drone/backend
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

- Health check: `curl http://localhost:8000/api/health` — the `mode` field tells you `mock` or `mavlink`
- Run tests: `uv run pytest`
- Real telemetry instead of mock, day-to-day startup, switching sources: see [`RUNBOOK.md`](./RUNBOOK.md)

## Frontend — setup & run

```
cd frontend
npm install
npm run dev                                    # http://localhost:5173
```

Open the frontend URL and log in with an account you seeded above. Where you land depends on role: pilot → `/` (Command — gamepad/keyboard control), everyone else → `/observer` (read-only). `/debug` (raw feed JSON) is reachable by any logged-in role. Log back in after a page refresh — the session token is kept in memory only, not persisted.

Live drone video needs the video chain running too — `./video/start-receiver.sh` in WSL2. Without it the video area explains what's missing rather than showing a dead black rectangle. See [`RUNBOOK.md`](./RUNBOOK.md).

## Status (see guide §6 for the full build plan)

- [x] **Phase 0 — Contracts & setup.** Stack picked (React+TS, FastAPI, uv), repo scaffolded. *Still needs: the whole team signing off on the south boundary (backend ↔ drone) contract in guide §3.1.*
- [x] **Phase 1 — Mock backend.** WebSocket serves fake telemetry/detection/alert traffic; REST stubs for enrolment/identities/events/health.
- [x] **Phase 2 — Full frontend against the mock.** Command View (video + canvas overlay + artificial horizon + gamepad/keyboard control) and Observer View (read-only) share one `FlightDeck`; Alerts/Map/Health/Enrolment panels wired to live data.
- [x] **Auth & access control (added after Phase 2).** Operator accounts (pilot/observer/admin), JWT sessions, WebSocket auth handshake, single-active-pilot enforcement ("newest pilot wins"). Separate from the enrolled-faces watchlist, which is unchanged.
- [ ] **Phase 3 — Real backend, piece by piece.**
  - [x] **Telemetry** — real MAVLink, verified against the live drone (`TELEMETRY_SOURCE=mavlink`). `position` is `null` until a GPS module is fitted (none yet).
  - [x] **Video** — live H.264 from the drone via `screamrx` (SCReAM feedback loop closed, verified converging at ~750 kbit/s), republished through MediaMTX and played in the browser over WHEP. Passthrough, never decoded on the GCS. See [`video/`](./video/).
  - [ ] Recognition (FaceNet) — must run as a separate supervised process, not inline (guide §7 risk #8: a decoder crash must not take telemetry/logging down with it).
  - [ ] Enrolment + events (SQLite) — still in-memory.
  - [ ] Control — reopened as guided/waypoint vs. `MANUAL_CONTROL`, pending supervisor sign-off (guide Decision #4); received/logged but not forwarded either way yet.
- [ ] **Phase 4 — Integrate with the real drone/embedded stack.**
- [ ] **Phase 5 — Harden.** Reconnection, failsafe UI, memory caps, error states.
