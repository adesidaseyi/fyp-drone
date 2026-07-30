# GCS Dashboard — Clarity & Build Guide

*Your single source of truth: one reconciled architecture, the interface contracts to build against, the decisions that are now settled, and the order to build things in.*

---

## 0. How to use this document

You have a consolidated FYP doc that was written by several people toward slightly different goals. This guide reconciles it into **one system**, so the team stops re-debating the same choices. Read it top to bottom once. Then keep it open while you build and update it when a decision changes.

The most valuable parts for you are **Section 3 (the interfaces)** and **Section 6 (the build plan)** — those are what turn "we're overwhelmed" into "do this next."

> **One assumption baked in:** I'm assuming your flight controller runs **ArduPilot** (because you mentioned Mission Planner). If it's actually PX4, a few MAVLink details change — flag it and we'll adjust.

---

## 1. What you're actually building

**One dashboard, two jobs:**

1. **Piloting + live observability** — fly the drone and watch its video/telemetry with low latency.
2. **Surveillance monitoring** — run face recognition on the video, raise alerts, and plot detections on a map.

Your original doc contained two *different* video designs for these two jobs, and they were quietly fighting each other. Here is the single rule that lets both live in one system:

> ### The key architectural rule
> **Keep the video and the annotations on separate channels.**
> - Clean video travels over **WebRTC** (low latency — good for a pilot).
> - Face-detection results (boxes, names, confidence) travel over **WebSocket** as small JSON messages, *alongside* the telemetry.
> - The **browser draws the boxes** onto a transparent `<canvas>` layered on top of the video, using a frame timestamp to line them up.
>
> **Never burn bounding boxes into the video frames** and stream those (the base64-JPEG-over-WebSocket approach). It's simple but it's high-latency, heavy on bandwidth, and it makes piloting impossible. The separate-channels approach is the modern, correct way to do annotated live video.

### Where does face recognition run?

**On the GCS backend — not on the drone.** Your Raspberry Pi 4 is already busy encoding H.264, running SCReAM, and routing packets; it has no realistic headroom to run FaceNet at frame rate. The backend (a proper Linux/Windows host) decodes the incoming video, runs recognition, and emits the results as metadata. See the risks in Section 7 about what hardware the backend needs.

### The reconciled system, in one picture

```mermaid
flowchart LR
  subgraph DRONE["UAV — teammates' domain"]
    CAM["Camera"] --> ENC["H.264 encode + SCReAM"]
    FC["Flight Controller"] --> MR["mavlink-router"]
  end

  ENC -->|"H.264 / RTP"| VPN
  MR -->|"MAVLink"| VPN
  VPN[["WireGuard VPN over 4G"]]

  subgraph BACKEND["GCS Backend — YOU"]
    RX["screamrx + RTCP feedback"]
    WRTC["WebRTC media server"]
    FR["Face recognition<br/>decode + FaceNet"]
    TEL["MAVLink decode → telemetry"]
    WS["WebSocket server"]
    REST["REST API + SQLite<br/>enrolment + events"]
    CTRL["Control → MANUAL_CONTROL"]
  end

  VPN --> RX
  RX --> WRTC
  RX --> FR
  VPN --> TEL
  TEL --> WS
  FR -->|"detections"| WS
  FR --> REST

  subgraph FRONTEND["GCS Frontend — React, YOU"]
    PILOT["Command View<br/>video + overlay + OSD + gamepad"]
    OBS["Observer View<br/>read-only"]
    PANELS["Alerts / Map / Health / Enrolment"]
  end

  WRTC -->|"WebRTC video"| PILOT
  WRTC -->|"WebRTC video"| OBS
  WS -->|"telemetry + detections + alerts"| PILOT
  WS -->|"telemetry + detections + alerts"| OBS
  WS --> PANELS
  PILOT -->|"gamepad"| WS
  WS --> CTRL
  CTRL --> VPN
  REST --- PANELS
```

---

## 2. Component responsibilities (who does what)

| Component | Responsibility | Tech | Owner |
|---|---|---|---|
| Camera + encoder | Capture video, hardware H.264 encode, congestion-controlled RTP | Pi Camera, GStreamer, SCReAM (`screamtx`) | Embedded teammate(s) |
| Flight controller | Stabilization, navigation, telemetry source | ArduPilot on STM32F4/Pixhawk | Embedded teammate(s) |
| Telemetry router | Forward MAVLink to the GCS over the VPN | `mavlink-router` | Embedded teammate(s) |
| VPN link | Traverse carrier NAT, encrypt the tunnel | WireGuard over 4G | Embedded teammate(s) |
| **Backend — video in** | Receive RTP, send SCReAM RTCP feedback, republish as WebRTC | GStreamer `screamrx`, WebRTC server | **You** |
| **Backend — recognition** | Decode video, run FaceNet, produce detection metadata + log events | Python, FaceNet, OpenCV | **You** |
| **Backend — telemetry** | Decode MAVLink, publish telemetry JSON | pymavlink / MAVLink lib | **You** |
| **Backend — control** | Turn gamepad input into MAVLink `MANUAL_CONTROL` | pymavlink | **You** |
| **Backend — API + store** | Enrolment, identity DB, historical events, config | REST server + SQLite | **You** |
| **Frontend — Command View** | Pilot UI: video, box overlay, OSD, gamepad control | React, WebRTC, Canvas, Gamepad API | **You** |
| **Frontend — Observer View** | Read-only monitoring (no control) | React | **You** |
| **Frontend — panels** | Alerts feed, Leaflet map, system health, enrolment form | React, Leaflet.js | **You** |

---

## 3. The interfaces (contracts) — build to these

This is the section that de-risks everything. There are **two boundaries**. Agree them in writing, then both sides (and your mocks) build to them.

### 3.1 South boundary — Backend ↔ Drone (where you integrate with the embedded team)

You don't own this side, so you must **agree it explicitly** with your teammates. Nail down:

- **Video in:** H.264 over RTP, paced by SCReAM (`screamtx` on the drone ↔ `screamrx` on your backend), arriving on **UDP 2222** through WireGuard. *Confirm the exact resolution, frame rate, and H.264 profile they send* — your recognition path has to decode it.
- **Telemetry in:** MAVLink v2, forwarded to your backend on **UDP 14550** through WireGuard.
- **Control out:** your backend sends MAVLink **`MANUAL_CONTROL`** back to the flight controller through WireGuard. Agree the target `system id` / `component id`, and confirm which ArduPilot flight mode will accept it and how RC failsafe behaves.
- **Network:** WireGuard subnet + ports + keepalive (your doc already has UAV `10.66.66.2`, GCS `10.66.66.1`, UDP `51820`, `PersistentKeepalive=25`).

### 3.2 North boundary — Backend ↔ Frontend (fully yours; also what your mock emits)

**Video:** WebRTC. For signaling, either use a simple offer/answer exchanged over your existing WebSocket, or the **WHEP** protocol (the same one ADOS uses — a standard, well-documented choice).

**WebSocket messages** (server → client). Every message has a `type`. Suggested shapes:

```jsonc
// Telemetry (a few times per second)
{
  "type": "telemetry",
  "ts": 1719835200.123,                 // server unix time (seconds)
  "attitude": { "roll": -2.3, "pitch": 1.1, "yaw": 187.4 },   // degrees
  "position": { "lat": 6.6018, "lon": 3.3515, "alt_m": 83.2, "rel_alt_m": 81.0 },
  "battery":  { "voltage": 15.6, "current_a": 12.1, "remaining_pct": 50 },
  "gps":      { "fix_type": 3, "satellites": 14, "hdop": 0.9 },
  "vfr":      { "groundspeed_ms": 6.1, "heading": 325 },
  "mode": "GUIDED",
  "armed": true,
  "ekf_ok": true
}
```

```jsonc
// Detection metadata (whenever a frame is processed)
{
  "type": "detection",
  "frame_ts": 1719835200.100,           // timestamp of the video frame these boxes belong to
  "detections": [
    {
      "box": { "x": 0.42, "y": 0.31, "w": 0.08, "h": 0.13 },  // normalized 0..1 of the video frame
      "identity": "Jane Doe",           // or "Unknown"
      "confidence": 0.87,
      "gps": { "lat": 6.6019, "lon": 3.3516 }                 // drone GPS at frame time
    }
  ]
}
```

```jsonc
// Alert (only when a known identity is recognized)
{
  "type": "alert",
  "id": "evt_00123",
  "ts": 1719835200.100,
  "identity": "Jane Doe",
  "confidence": 0.87,
  "gps": { "lat": 6.6019, "lon": 3.3516 },
  "thumbnail": "data:image/jpeg;base64,..."   // small face crop (optional)
}
```

```jsonc
// Control uplink (client → server, pilot only, ~20-50 Hz)
{
  "type": "control",
  "seq": 4412,
  "axes": { "x": 0.0, "y": 0.0, "z": 0.5, "r": -0.2 },   // normalized -1..1
  "buttons": 0
}
```

> **Why normalized coordinates for boxes?** So the frontend can scale them to whatever size the video element is on screen, on any device. **Why `frame_ts`?** So the browser lines the boxes up with the right moment of video instead of drifting.

**REST endpoints** (config, enrolment, history — anything that isn't real-time):

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/enrol` | Multipart upload: `name`, optional `id`, 5+ images → computes mean FaceNet embedding, stores it |
| `GET` | `/api/identities` | List enrolled identities |
| `DELETE` | `/api/identities/:id` | Remove an identity |
| `GET` | `/api/events?from=&to=&identity=` | Query historical recognition events |
| `GET` | `/api/health` | Backend + pipeline status |

---

## 4. Decisions that are now settled (stop re-debating these)

| # | Decision | Choice | Why | Tradeoff you accept |
|---|---|---|---|---|
| 1 | Video vs. annotations | **Separate channels** — WebRTC video + WebSocket metadata + canvas overlay | Only way to get low-latency piloting *and* annotated surveillance | Client-side sync work; boxes can lag video slightly |
| 2 | Where face recognition runs | **GCS backend** | Pi 4 can't run FaceNet at frame rate | Backend needs real compute (see §7) |
| 3 | Calibration & PID tuning | **Do it in Mission Planner, not in your dashboard** | Safety-critical, mature tools exist, zero FYP payoff to rebuild | Dashboard assumes an already-configured aircraft |
| 4 | Manual control message | **`MANUAL_CONTROL`**, not `RC_CHANNELS_OVERRIDE` | Standard joystick path; raw RC override fights the FC's RC failsafe | Slightly different MAVLink setup |
| 5 | Build on ADOS or from scratch | **Build a focused frontend to your own contracts; use ADOS as a reference and parts-bin** | ADOS is a huge, GPL-3.0 project built around *its own* Rust agent; taming it is a novice time-trap. You defend a small codebase you understand. | You write more yourself instead of inheriting a mature UI |
| 6 | Development approach | **Mock-first / contract-first** (Section 3 + Section 6) | Lets you build the whole frontend with no drone; integration "just works" if the mock matches the contract | A little upfront discipline writing the contracts down |

**On ADOS specifically:** run it in its demo mode (`npm run demo`, simulated drones, no hardware) to see what a polished web GCS looks and feels like, and to study *how* it mocks a drone. Then lift specific proven pieces — a MAVLink-over-WebSocket parser, an artificial-horizon widget, the map, gamepad handling — rather than adopting its architecture. Note it's **GPL-3.0**: if you reuse its code and later distribute your project, yours inherits GPL-3.0. Fine for academic work; check your department's IP rules.

---

## 5. Requirements

### Functional — what it must do
- Show live video from the UAV with < ~150 ms glass-to-glass latency (piloting-grade).
- Overlay bounding boxes + identity labels on recognized faces, roughly in sync with the video.
- Display live telemetry: attitude (artificial horizon), battery, GPS fix, altitude, mode, speed.
- Let a **pilot** send control via gamepad/keyboard; let **observers** watch read-only.
- Maintain a chronological **alert feed** of recognition events (name, confidence, time, GPS).
- Show detections and the UAV position on an interactive **map**.
- Provide an **enrolment** flow: upload 5+ photos + a name → store a representative embedding.
- Let operators query **historical** events.

### Non-functional — how well
- **Latency:** video ≤ ~150 ms; telemetry ≤ ~250 ms; control uplink ≤ ~200 ms round-trip (see safety note in §7).
- **Resilience:** frontend auto-reconnects WebSocket/WebRTC after a cellular dropout without a page reload.
- **Multi-client:** several observers can watch at once without duplicating the cellular uplink (that's what the local WebRTC re-broadcast is for).
- **Bounded memory:** long missions shouldn't leak — cap in-memory buffers (alerts, telemetry history).
- **Portability:** any device on the LAN can open the dashboard in a browser, no installs.

---

## 6. The build plan (do it in this order)

You're novices, so the order matters as much as the tasks. Each phase has a clear "done."

### Phase 0 — Agree the contracts & set up
- Turn **Section 3** into a short shared spec doc the whole team signs off on (especially the south boundary with the embedded team).
- Create the repo(s), pick your stack (React frontend; Python backend pairs well with FaceNet/pymavlink).
- **Done when:** everyone agrees on the message shapes and endpoints.

### Phase 1 — Build the mock backend
- A small script that: pushes fake `telemetry` on a timer, emits fake `detection` + `alert` messages, and serves a **looping sample video** (an MP4 is fine at this stage — WebRTC can come later).
- **Done when:** you can connect a WebSocket client and watch fake data stream, with no drone anywhere.

### Phase 2 — Build the entire frontend against the mock
- Command View (video element + canvas box overlay + OSD), Observer View, Alerts panel, Leaflet map, System Health panel, Enrolment form.
- Wire the gamepad → `control` messages (they just go to the mock for now).
- **Done when:** the whole UI works end-to-end against the mock. This is a huge, motivating milestone — a fully working dashboard with zero hardware.

### Phase 3 — Build the real backend, one piece at a time
Swap mock pieces for real ones incrementally:
1. **Telemetry:** MAVLink in → telemetry JSON out. (Test against ArduPilot **SITL**, the software-in-the-loop simulator — no real drone needed.)
2. **Video:** `screamrx` → WebRTC republish. Replace the MP4 with the real WebRTC feed.
3. **Recognition:** decode video → FaceNet → `detection` metadata. Start on a downscaled, low-frame-rate copy.
4. **Enrolment + events:** REST + SQLite.
5. **Control:** `control` messages → `MANUAL_CONTROL`.
- **Done when:** each real component drops in behind the same contract the mock used.

### Phase 4 — Integrate with the real drone/embedded stack
- Bring it up in this order: **telemetry → video → control → recognition.** Never all at once.
- **Done when:** the dashboard runs against the actual UAV over the real 4G/WireGuard link.

### Phase 5 — Harden
- Reconnection logic, failsafe behavior, pre-arm/health checks in the UI, memory caps, error states.
- **Done when:** it survives a cellular dropout and a backend restart gracefully.

---

## 7. Open questions & risks (nail these down early)

1. **Backend compute for FaceNet.** What machine is the GCS backend? Does it have a GPU? This sets how many frames per second you can recognize. Plan to run recognition on a **downscaled, lower-frame-rate** copy of the video, not every full-res frame.
2. **⚠️ Manual flight over cellular — safety & legality.** Hand-flying a drone beyond visual line of sight over 4G means control inputs travel with variable, unbounded latency. This is genuinely risky and often **not legal without authorization**. **Raise this with your supervisor:** do you actually need raw stick control, or is **guided/waypoint** control (much safer over cellular) enough? This may simplify Decision #4 a lot.
3. **Video ↔ overlay sync.** Decide your timestamp strategy (e.g., attach a frame timestamp on the backend and match it on the client). Some drift is acceptable for surveillance.
4. **Recognition quality.** Aerial faces are small, angled, and low-res — expect more "Unknown" and false matches than a ground-level demo. Set a sensible confidence threshold and be honest about limits in your report.
5. **Firmware confirmation.** Confirm ArduPilot vs PX4 — it changes MAVLink command details in Sections 3–4.
6. **Who owns the recognition subsystem?** It's a substantial computer-vision workstream on its own. Make sure it's clearly assigned, since it sits inside "your" backend but is really its own project.

---

*Keep this doc alive. When a decision changes, update Section 4 so the team always has one truth to point at.*
