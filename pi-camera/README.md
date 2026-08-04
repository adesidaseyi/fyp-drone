# pi-camera — CSI camera → OpenCV pipeline (Raspberry Pi, Bookworm)

The on-drone capture side of the project: get frames off a **CSI camera**
(Pi Camera v2 / IMX219) into OpenCV, with low latency, on Raspberry Pi OS
**Bookworm**. Mounts on the drone eventually; for now it runs on the Pi on a
bench.

## The one thing to understand first

This is a **CSI** camera (ribbon cable), **not USB**. On Bookworm the camera is
driven by **libcamera**, and OpenCV's `cv2.VideoCapture()` **does not work with
it**. We capture with **Picamera2** (which returns a NumPy array) and hand that
array to OpenCV. OpenCV never touches the camera directly.

## Install (apt, not pip)

```bash
sudo apt update
sudo apt install -y python3-picamera2 python3-opencv rpicam-apps
```

Use the **apt** packages. `pip install picamera2` / `opencv-python` pulls
builds that don't link against the system libcamera and will fail on a CSI
camera. If you insist on a virtualenv, create it with access to the system
packages: `python3 -m venv --system-site-packages .venv`.

## Step 1 — verify the camera BEFORE building on it

```bash
python3 verify_camera.py
```

This runs `rpicam-hello --list-cameras` (is the camera detected?) and then
captures ~150 frames to measure the **real** frame rate — median and p95 frame
interval — because *requesting* 30 fps and *getting* 30 fps are different
things (dim light, sensor mode, or CPU load can quietly cap you lower). Don't
build on top until this reports ~30 fps.

> Heads up: this must run **on the Pi**. It can't be validated on a laptop or
> in CI — there's no CSI camera there, and `libcamera`/`picamera2` aren't
> present. The scripts are written for the Pi.

## Files

| File               | What it does |
|--------------------|--------------|
| `verify_camera.py` | **Run first.** Detects the camera and measures true fps. |
| `camera.py`        | `CameraStream`: Picamera2 in a background thread, bounded queue (`maxsize=2`), **drops** frames when full for low latency. `.read()`, `.stop()`, and a `.dropped` counter. |
| `main.py`          | Live loop: process → overlay FPS + dropped count → `cv2.imshow` (press **q**). `--no-display` writes frames to disk for headless SSH runs. |
| `record.py`        | Records video to a timestamped `.avi` plus a sidecar CSV (`frame_index, capture_monotonic_s, wall_clock_iso`) so you can develop algorithms off-Pi. |
| `timing.py`        | Per-stage latency measurement reporting **median and p95**, not just the mean. |

## Run

```bash
# Live, windowed (needs a display / VNC). Press q to quit.
python3 main.py

# Headless over SSH: write annotated frames to ./captures instead.
python3 main.py --no-display --max-frames 300

# Record a 30-second clip + timestamp CSV into ./recordings
python3 record.py --duration 30
```

Copy the `recordings/*.avi` + matching `.csv` to your laptop and iterate there
instead of live on the Pi.

## Why the bounded-queue / drop design

On a moving drone, **latency beats completeness**. A frame that's 200 ms stale
is worse than no frame. The capture thread free-runs at the sensor's pace and
pushes into a 2-slot queue; when your processing loop falls behind, new frames
are **dropped** (and counted) rather than queued up into a growing backlog. A
steadily climbing `dropped` count is your signal that per-frame work is too
heavy for 30 fps — do less, or downscale further.

## Colour-order gotcha (BGR vs RGB)

OpenCV expects **BGR**. Picamera2's format names are byte-order names and read
"backwards": requesting `"RGB888"` gives a NumPy array already in **B, G, R**
order — exactly what `cv2.imshow` / `cv2.imwrite` want, so **no conversion is
normally needed**. If reds and blues ever look swapped, that's the fix:
`cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)`. This is explained inline in
`camera.py`.
