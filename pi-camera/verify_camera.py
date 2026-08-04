#!/usr/bin/env python3
"""
verify_camera.py — RUN THIS FIRST, on the Pi, before anything else.

It answers two questions, in order:
  1. Does the OS see the CSI camera at all?  -> `rpicam-hello --list-cameras`
  2. Are we ACTUALLY getting ~30 fps?        -> capture N frames with Picamera2
     and measure the real frame interval (median + p95), not the requested rate.

Requesting 30 fps and *receiving* 30 fps are different things: exposure time,
lighting, and sensor mode can silently cap you lower. This script measures the
truth so you don't build a pipeline on a false assumption.

Usage on the Pi::

    python3 verify_camera.py                 # detect + 150-frame fps test
    python3 verify_camera.py --frames 300    # longer, steadier measurement
    python3 verify_camera.py --detect-only   # just the camera list
"""

from __future__ import annotations

import argparse
import statistics
import subprocess
import sys
import time


def list_cameras() -> bool:
    """Run `rpicam-hello --list-cameras` and echo its output.

    Returns True if the command ran and reported at least one camera. This is
    the same command you'd run by hand; doing it here keeps 'step one' to a
    single script.
    """
    print("=" * 60)
    print("1) Detecting cameras: rpicam-hello --list-cameras")
    print("=" * 60)
    try:
        result = subprocess.run(
            ["rpicam-hello", "--list-cameras"],
            capture_output=True, text=True, timeout=15,
        )
    except FileNotFoundError:
        print("  rpicam-hello not found. On Bookworm it ships with the OS; if "
              "it's missing, install:  sudo apt install -y rpicam-apps")
        return False
    except subprocess.TimeoutExpired:
        print("  rpicam-hello timed out.")
        return False

    print(result.stdout or "(no stdout)")
    if result.stderr.strip():
        print("stderr:", result.stderr.strip())

    # rpicam prints "Available cameras" and an indented list when it finds one.
    ok = "Available cameras" in result.stdout and ":" in result.stdout
    print("  -> camera detected." if ok else
          "  -> NO camera detected. Check the ribbon cable seating/orientation "
          "and that the camera is enabled, then reboot.")
    return ok


def measure_fps(frames: int, width: int, height: int, target_fps: int) -> None:
    """Capture `frames` frames and report the real inter-frame timing."""
    print("\n" + "=" * 60)
    print(f"2) Measuring real fps over {frames} frames "
          f"({width}x{height}, target {target_fps})")
    print("=" * 60)

    try:
        from picamera2 import Picamera2
    except ImportError:
        print("  Picamera2 not installed. Run:  sudo apt install -y python3-picamera2")
        sys.exit(1)

    picam2 = Picamera2()
    config = picam2.create_video_configuration(
        main={"size": (width, height), "format": "RGB888"},
        controls={"FrameRate": target_fps},
    )
    picam2.configure(config)
    picam2.start()

    # Discard the first few frames: the sensor's auto-exposure/gain is still
    # settling and those intervals are not representative.
    for _ in range(5):
        picam2.capture_array("main")

    intervals_ms = []
    prev = time.monotonic()
    for _ in range(frames):
        picam2.capture_array("main")
        now = time.monotonic()
        intervals_ms.append((now - prev) * 1000.0)
        prev = now

    picam2.stop()
    picam2.close()

    intervals_ms.sort()
    median = statistics.median(intervals_ms)
    # p95 interval = the "slow" frames; nearest-rank is fine for a quick check.
    p95 = intervals_ms[min(len(intervals_ms) - 1, int(0.95 * len(intervals_ms)))]
    eff_fps = 1000.0 / median if median > 0 else 0.0

    print(f"  median frame interval: {median:6.2f} ms")
    print(f"  p95 frame interval:    {p95:6.2f} ms")
    print(f"  --> effective fps (from median): {eff_fps:5.1f}")

    # 30 fps == 33.3 ms/frame. Allow a little slack.
    if eff_fps >= target_fps * 0.9:
        print(f"  OK: hitting ~{target_fps} fps. Safe to build on this.")
    else:
        print(f"  WARNING: below {target_fps} fps. Common causes: dim lighting "
              "(long auto-exposure), an unsupported sensor mode, or CPU load. "
              "Add more light or lower the target before building on top.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify CSI camera + fps.")
    parser.add_argument("--frames", type=int, default=150)
    parser.add_argument("--width", type=int, default=640)
    parser.add_argument("--height", type=int, default=480)
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument("--detect-only", action="store_true")
    args = parser.parse_args()

    detected = list_cameras()
    if args.detect_only:
        return
    if not detected:
        print("\nSkipping fps test because no camera was detected.")
        sys.exit(1)
    measure_fps(args.frames, args.width, args.height, args.fps)


if __name__ == "__main__":
    main()
