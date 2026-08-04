#!/usr/bin/env python3
"""
record.py — capture video to a timestamped file + a sidecar CSV of timestamps.

WHY RECORD AT ALL
-----------------
Iterating on CV algorithms *live on the Pi* is slow and painful: you can't
reproduce a moment, and the Pi is not where you want to be editing code. Far
better to record a real clip once, copy it to your laptop, and develop against
the same frames over and over. That's what this does.

WHAT YOU GET (two files, same timestamped basename)
---------------------------------------------------
  recording_YYYYmmdd_HHMMSS.avi  — the video
  recording_YYYYmmdd_HHMMSS.csv  — one row per frame:
        frame_index, capture_monotonic_s, wall_clock_iso

WHY THE SIDECAR CSV MATTERS
---------------------------
A video file has *one* nominal frame rate baked into its header, but a real
camera's timing jitters and drops frames. The CSV records the actual capture
time of every frame, so on your laptop you can reconstruct true inter-frame
timing, detect dropped frames, and line video up against telemetry logs. The
video's own fps field is only playback metadata — trust the CSV for timing.

CODEC NOTE
----------
We default to MJPG in an .avi container. MJPG (motion-JPEG: each frame is a
standalone JPEG) is almost always available in OpenCV's bundled backend on the
Pi, decodes trivially on any laptop, and keeps good image quality for algorithm
work. Real H.264 (.mp4) often needs an OpenCV build with FFmpeg/GStreamer that
apt's python3-opencv may not include, so it's not the safe default.

Run on the Pi::

    python3 record.py --duration 30            # ~30 seconds
    python3 record.py --max-frames 900         # exactly 900 frames
    python3 record.py --output-dir recordings  # choose folder
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import os
import time

import cv2

from camera import CameraStream


def main() -> None:
    parser = argparse.ArgumentParser(description="Record CSI video + timestamp CSV.")
    parser.add_argument("--output-dir", default="recordings",
                        help="Folder for the .avi + .csv (default: ./recordings).")
    parser.add_argument("--duration", type=float, default=0.0,
                        help="Record for this many seconds (0 = ignore).")
    parser.add_argument("--max-frames", type=int, default=0,
                        help="Record this many frames (0 = ignore).")
    parser.add_argument("--fps", type=int, default=30,
                        help="Nominal fps written into the video header (default: 30). "
                             "Actual timing lives in the CSV.")
    args = parser.parse_args()

    if not args.duration and not args.max_frames:
        # Guardrail: without a stop condition this would run until Ctrl-C and
        # could fill the SD card. Default to a short clip.
        print("No --duration or --max-frames given; defaulting to 10 seconds.")
        args.duration = 10.0

    os.makedirs(args.output_dir, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    base = os.path.join(args.output_dir, f"recording_{stamp}")
    video_path = f"{base}.avi"
    csv_path = f"{base}.csv"

    size = (640, 480)  # (width, height) — must match the writer below

    # FourCC is a 4-byte codec code. VideoWriter needs it plus the frame size
    # and fps up front, and the size must match the frames we feed it exactly.
    fourcc = cv2.VideoWriter_fourcc(*"MJPG")
    writer = cv2.VideoWriter(video_path, fourcc, float(args.fps), size)
    if not writer.isOpened():
        raise RuntimeError(
            f"Could not open VideoWriter for {video_path}. Your OpenCV build "
            "may lack the MJPG encoder — try a different --fps or codec."
        )

    print(f"Recording -> {video_path}")
    print(f"Timestamps -> {csv_path}")
    print("Press Ctrl-C to stop early.")

    n = 0
    start = time.monotonic()
    with CameraStream(size=size, framerate=args.fps) as cam, \
            open(csv_path, "w", newline="") as csvfile:
        csv_writer = csv.writer(csvfile)
        csv_writer.writerow(["frame_index", "capture_monotonic_s", "wall_clock_iso"])

        try:
            while True:
                frame, cap_ts = cam.read()
                if frame is None:
                    continue

                writer.write(frame)
                csv_writer.writerow([
                    n,
                    f"{cap_ts:.6f}",                       # monotonic, for timing math
                    dt.datetime.now().isoformat(timespec="milliseconds"),  # human ref
                ])
                n += 1

                if args.max_frames and n >= args.max_frames:
                    break
                if args.duration and (time.monotonic() - start) >= args.duration:
                    break
        except KeyboardInterrupt:
            print("\nStopping early.")
        finally:
            writer.release()  # flush and close the video file cleanly

    elapsed = time.monotonic() - start
    eff_fps = n / elapsed if elapsed > 0 else 0.0
    print(f"\nDone: {n} frames in {elapsed:.1f}s (~{eff_fps:.1f} fps effective, "
          f"{cam.dropped} dropped).")
    print(f"Video:      {video_path}")
    print(f"Timestamps: {csv_path}")


if __name__ == "__main__":
    main()
