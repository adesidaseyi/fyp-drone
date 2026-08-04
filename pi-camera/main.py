#!/usr/bin/env python3
"""
main.py — the live processing loop.

Pulls frames from the threaded CameraStream, does (placeholder) per-frame CV
work, overlays a live FPS + dropped-frame readout, and either shows the result
in a window or — with --no-display — writes annotated frames to disk so you can
run it headless over SSH.

Run on the Pi::

    python3 main.py                      # windowed, press 'q' to quit
    python3 main.py --no-display         # headless: write JPEGs to ./captures
    python3 main.py --no-display --max-frames 300 --output-dir /tmp/run1

KEY CV CONCEPTS USED HERE
-------------------------
* A "frame" is just a NumPy array of shape (H, W, 3), dtype uint8. Every pixel
  is 3 bytes. OpenCV treats the last axis as **B, G, R** (see camera.py's note
  on why Picamera2's "RGB888" already lands in BGR order for us).
* Drawing text/boxes is done *in place* on that array with cv2.putText etc.,
  using BGR colour tuples. There's no separate "canvas" — you paint on pixels.
* "FPS" here is measured, not assumed: we time the gap between successive
  frames and smooth it, because the instantaneous value is noisy.
"""

from __future__ import annotations

import argparse
import os
import time
from collections import deque

import cv2

from camera import CameraStream
from timing import StageTimer


def draw_overlay(frame, fps: float, dropped: int, captured: int):
    """Paint an FPS / dropped-frame heads-up display onto the frame in place.

    cv2.putText args, briefly: (image, text, bottom-left origin in (x, y)
    pixels, font, scale, colour-as-BGR, thickness). We draw each line twice —
    a thick black copy first, then a thin coloured copy on top — so the text
    stays readable over both dark and bright backgrounds (a cheap outline).
    """
    lines = [
        f"FPS: {fps:5.1f}",
        f"dropped: {dropped}",
        f"captured: {captured}",
    ]
    font = cv2.FONT_HERSHEY_SIMPLEX
    y = 24
    for text in lines:
        cv2.putText(frame, text, (10, y), font, 0.7, (0, 0, 0), 3, cv2.LINE_AA)
        cv2.putText(frame, text, (10, y), font, 0.7, (0, 255, 0), 1, cv2.LINE_AA)
        y += 28
    return frame


def process(frame):
    """Placeholder for your real per-frame CV work.

    Right now it does one cheap, visible thing so the pipeline is complete and
    you can *see* it running: convert to greyscale and back. Grey is a single
    channel (brightness only) — most classic CV (edges, blobs, face/marker
    detection) runs on grey because colour is usually irrelevant and 1 channel
    is 3x less data. We convert back to BGR only so we can still draw coloured
    overlays on top. Replace this body with detection/tracking later.
    """
    grey = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    return cv2.cvtColor(grey, cv2.COLOR_GRAY2BGR)


def main() -> None:
    parser = argparse.ArgumentParser(description="Live CSI-camera CV loop.")
    parser.add_argument(
        "--no-display",
        action="store_true",
        help="Headless mode: write annotated frames to --output-dir instead of "
        "opening a window (use this over SSH with no display).",
    )
    parser.add_argument(
        "--output-dir",
        default="captures",
        help="Where to write frames in --no-display mode (default: ./captures).",
    )
    parser.add_argument(
        "--max-frames",
        type=int,
        default=0,
        help="Stop after this many frames (0 = run until 'q'/Ctrl-C).",
    )
    parser.add_argument(
        "--report-every",
        type=int,
        default=120,
        help="Print a timing report every N frames (default: 120).",
    )
    args = parser.parse_args()

    if args.no_display:
        os.makedirs(args.output_dir, exist_ok=True)
        print(f"[headless] writing annotated frames to {args.output_dir}/")

    timer = StageTimer()

    # Rolling window of recent frame arrival times, used to compute a smoothed
    # FPS. We keep ~1 second's worth (30 samples) and derive FPS from the time
    # span they cover — far steadier than 1/gap of the single last frame.
    frame_times: deque[float] = deque(maxlen=30)
    fps = 0.0
    n = 0

    with CameraStream(size=(640, 480), framerate=30) as cam:
        print("Camera started. Press 'q' in the window to quit (Ctrl-C headless).")
        try:
            while True:
                # --- stage: capture (waiting for + receiving a frame) --------
                with timer.measure("capture"):
                    frame, cap_ts = cam.read()
                if frame is None:
                    print("  (no frame within timeout — is the camera OK?)")
                    continue

                # --- FPS bookkeeping ----------------------------------------
                now = time.monotonic()
                frame_times.append(now)
                if len(frame_times) >= 2:
                    span = frame_times[-1] - frame_times[0]
                    if span > 0:
                        fps = (len(frame_times) - 1) / span

                # --- stage: process (your CV work) --------------------------
                with timer.measure("process"):
                    out = process(frame)

                # --- stage: annotate (draw the HUD) -------------------------
                with timer.measure("annotate"):
                    draw_overlay(out, fps, cam.dropped, cam.captured)

                # --- stage: output (display OR write to disk) ---------------
                with timer.measure("output"):
                    if args.no_display:
                        path = os.path.join(args.output_dir, f"frame_{n:06d}.jpg")
                        cv2.imwrite(path, out)
                    else:
                        cv2.imshow("pi-camera", out)
                        # waitKey is mandatory: it's what actually pumps the GUI
                        # event loop and repaints the window. The (... & 0xFF)
                        # masks off high bits so the ord('q') compare is portable.
                        if (cv2.waitKey(1) & 0xFF) == ord("q"):
                            break

                n += 1
                if args.report_every and n % args.report_every == 0:
                    print(
                        f"\n[{n} frames] fps~{fps:.1f} "
                        f"dropped={cam.dropped} captured={cam.captured}"
                    )
                    print(timer.format_report())

                if args.max_frames and n >= args.max_frames:
                    break
        except KeyboardInterrupt:
            print("\nInterrupted.")
        finally:
            if not args.no_display:
                cv2.destroyAllWindows()

    print(f"\nFinished: {n} frames shown, {cam.dropped} dropped.")
    print(timer.format_report())


if __name__ == "__main__":
    main()
