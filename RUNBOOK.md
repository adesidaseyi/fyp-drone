# Running the GCS dashboard yourself

Practical day-to-day operation: startup, shutdown, switching telemetry
sources, and what's real vs. still mocked right now. `README.md` is setup;
this is operation.

## Where things run

**Backend: WSL2 (Ubuntu) only, from here on.** Not a preference — video will
need to bind an address only WSL2 can own (guide §7 risk #7), and mixing
Windows-side and WSL2-side `uv` against the same `backend/.venv` corrupts it
(they're the same physical directory via the `/mnt/c` mount — one rebuilds it
for the wrong platform and breaks the other). **Only ever run `uv`/`uv run`
for this backend from inside WSL2.** If you ever see `.venv/bin/python: No
such file or directory` or a `lib64`/permissions error from `uv`, that's this
happening — fix is `rm -rf .venv && uv sync`, from WSL2.

**Frontend: Windows is fine**, wherever you've been running it. The browser
reaches the backend at `localhost:8000` / the WS at `localhost:8000/ws`
regardless of which side it's actually running on — WSL2 forwards listening
TCP ports to Windows automatically. Nothing to configure.

## One-time setup

Already done if you've been following along, but for reference — all inside
a WSL2 Ubuntu terminal (`wsl -d Ubuntu`, or just open a WSL tab):

```bash
cd /mnt/c/Users/HomePC/Documents/fyp-drone/backend
uv sync                       # creates backend/.venv (Linux)
cp .env.example .env          # then edit .env, see below
uv run python -m app.seed_user <username> <password> pilot     # exactly one
uv run python -m app.seed_user <username> <password> observer  # as many as you like
```

`.env` needs `JWT_SECRET` set (generate with
`python -c "import secrets; print(secrets.token_hex(32))"`) — the app refuses
to start without it.

## Daily startup

**1. (Only if you want real telemetry, not mock) Bring the VPN up.** I can't
sudo in WSL2, so this step is always yours:

```bash
sudo wg-quick up wg0
ping -c 3 10.66.66.2           # confirm the drone answers
```

**2. Start the backend**, in a WSL2 terminal:

```bash
cd /mnt/c/Users/HomePC/Documents/fyp-drone/backend
uv run uvicorn app.main:app --reload --port 8000
```

Reads `TELEMETRY_SOURCE` from `.env` — defaults to `mock` if unset. To use
the real drone for this run instead, without editing `.env`:

```bash
TELEMETRY_SOURCE=mavlink uv run uvicorn app.main:app --reload --port 8000
```

Requires wg0 up (step 1). Needs `MAVLINK_ENDPOINT` reachable — the default in
`.env.example` is the real drone's dedicated endpoint
(`udpout:10.66.66.2:14557`); point it at `udpout:127.0.0.1:14550` instead if
you ever stand up ArduPilot SITL for offline testing.

**2b. (Only if you want live video) Start the video chain**, in a WSL2 terminal:

```bash
./video/start-receiver.sh          # start;  'stop' as an argument to stop
```

This starts MediaMTX and the screamrx receiver pipeline together. It refuses
to start (with a specific reason) if `wg0` is down, `screamrx` isn't
registered, `rtspclientsink` is missing, or MediaMTX isn't at
`~/mediamtx/mediamtx`. On success it prints the WHEP URL the dashboard reads.

The drone must actually be streaming, and **SCReAM must be enabled on the drone
and the receiver together** — enabling it on only one side is the trap that
looks like a video quality bug. The script always runs with SCReAM on, so the
drone needs `enabled = true` in its `config/video-stream.conf`.

Quickest sanity check, independent of our dashboard: open
`http://localhost:8889/drone` — that's MediaMTX's own player. If video plays
there but not in the dashboard, the fault is in our frontend, not the pipeline.

**3. Start the frontend**, in a separate terminal (Windows is fine):

```
cd frontend
npm run dev
```

**4. Open `http://localhost:5173`, log in.** Pilot lands on Command
(`/`), everyone else on Observer (`/observer`). Re-login after any page
refresh — the session token is memory-only, not persisted.

## How to tell what you're actually connected to

`GET /api/health` (or the System Health panel) reports `mode`: `"mock"` or
`"mavlink"` — this reflects `TELEMETRY_SOURCE` for real now, not a hardcoded
label. `websocket_clients` shows how many authenticated connections are
currently open.

## Shutdown

Ctrl+C the backend and frontend terminals. The video chain runs detached, so
it needs stopping explicitly:

```bash
./video/start-receiver.sh stop
```

If you brought the VPN up:

```bash
sudo wg-quick down wg0
```

Not required between sessions — fine to leave it up if you're going to test
again soon.

## What's real right now vs. still mocked (Phase 3 status)

| | Status |
|---|---|
| **Telemetry** | Real, verified against the live drone. `position` will read `null` until a GPS module is fitted — there isn't one yet, this is expected, not a bug. `armed`/`mode` reflect the real flight controller. |
| **Detection + alerts** | Still mock — fabricated, same as Phase 1. The boxes you see over the live video are fake; the video under them is real. |
| **Video** | Real. Live H.264 from the drone over the VPN, through `screamrx` with the SCReAM feedback loop closed, republished as WebRTC and played via WHEP. Passthrough — never decoded on the GCS. |
| **Enrolment/events storage** | Still in-memory, resets on backend restart. |
| **Control** | Received and logged, not forwarded to the flight controller yet. |

So right now: log in and watch **real** live camera video from the aircraft
with **real** attitude/mode/battery/GPS-status beside it — overlaid with
**fake** detection boxes and alerts. That mix is expected at this point, not
a bug. Recognition is the next piece that makes the boxes real.

Measured end-to-end video latency is ~390–470 ms, dominated by the two
relay hops (~155 ms of it, unavoidable without moving the relay). See guide
§5 — this is documented as a limitation, not something to optimise.

## Known rough edges

- **A `pilot` account named `seyi` already exists** in the seeded DB from
  earlier testing.
- **No GPS module on the airframe yet** — `position` stays `null` and the map
  won't show a UAV marker. This is real data, not a stub.
- **Bench power, no battery monitor** — telemetry's `battery.voltage` reads
  `0` for the same reason; not a parsing bug.
