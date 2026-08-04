"""
camera.py — threaded CSI-camera capture for OpenCV on a Raspberry Pi.

WHY THIS FILE EXISTS
--------------------
On Raspberry Pi OS *Bookworm* the legacy camera stack is gone. A CSI camera
(the ribbon-cable Pi Camera v2 / IMX219) is driven by **libcamera**, NOT by
the V4L2 `/dev/video0` path that OpenCV's `cv2.VideoCapture()` expects. So the
usual `cv2.VideoCapture(0)` returns nothing on a CSI camera (or, worse,
silently grabs a USB webcam if one happens to be plugged in). The supported
way to get frames is the **Picamera2** library, which hands you a plain NumPy
array. We capture with Picamera2, then everything downstream is ordinary
OpenCV working on that array — OpenCV never talks to the camera directly.

DESIGN: BOUNDED QUEUE + FRAME DROPPING
--------------------------------------
Capture runs in a background thread and pushes frames into a small bounded
queue (`maxsize=2`). If the consumer (your CV loop) falls behind, the queue
fills and we **drop** the newest frame instead of blocking the camera thread.

This is deliberate. On a moving drone we care about *low latency* — acting on
a fresh frame — far more than processing every single frame. A frame that is
200 ms stale is worse than useless when you're flying. Dropping keeps the
pipeline near real-time and stops a backlog from ever building up. The
`dropped` counter lets you *see* how often this happens: a steadily climbing
count means your processing loop can't keep up with 30 fps and you need to do
less work per frame (or resize down further).
"""

from __future__ import annotations

import queue
import threading
import time
from typing import Optional, Tuple

import numpy as np

# Import Picamera2 lazily-but-loudly: if it's missing we want a message that
# tells the user *exactly* how to fix it, because the pip package is a trap
# (it needs the system libcamera bindings that only the apt package wires up).
try:
    from picamera2 import Picamera2
except ImportError as exc:  # pragma: no cover - only reachable off-Pi
    raise ImportError(
        "Picamera2 not found. On Raspberry Pi OS Bookworm install it with:\n"
        "    sudo apt install -y python3-picamera2\n"
        "Do NOT 'pip install picamera2' inside a venv — it relies on the "
        "system libcamera bindings that only the apt package sets up. If you "
        "need a venv, create it with 'python3 -m venv --system-site-packages'."
    ) from exc


# A frame plus the monotonic timestamp taken the instant it was captured.
# We use time.monotonic() (never goes backwards, unaffected by NTP/clock
# changes) because these timestamps are for measuring *elapsed time between
# frames*, not for telling wall-clock time.
Frame = Tuple[np.ndarray, float]


class CameraStream:
    """Run Picamera2 in a background thread and expose the latest frame.

    Typical use::

        with CameraStream() as cam:
            while True:
                frame, ts = cam.read()
                if frame is None:
                    continue
                # ... frame is an (H, W, 3) uint8 NumPy array, ready for OpenCV
    """

    def __init__(
        self,
        size: Tuple[int, int] = (640, 480),
        framerate: int = 30,
        fmt: str = "RGB888",
        queue_size: int = 2,
    ) -> None:
        """
        size       -- (width, height). 640x480 is a good balance: enough detail
                      for detection, small enough to hit 30 fps on a Pi.
        framerate  -- target frames per second. libcamera will aim for this but
                      the real rate depends on exposure/sensor limits — always
                      verify with verify_camera.py rather than trusting it.
        fmt        -- Picamera2 pixel format string. See the CHANNEL ORDER note
                      below before changing this.
        queue_size -- how many frames may buffer before we start dropping. Keep
                      this tiny (2) so latency stays bounded.
        """
        self.size = size
        self.framerate = framerate
        self.fmt = fmt

        self._picam2 = Picamera2()

        # A *video* configuration is tuned for a continuous stream (vs the
        # *still* configuration, which is optimised for one-shot high-res
        # photos). "main" is the primary output stream we'll read from.
        #
        # CHANNEL ORDER — the #1 gotcha with Picamera2 + OpenCV:
        #   OpenCV stores/expects colour as **BGR**. Picamera2's format names
        #   are byte-order names and are famously "backwards" relative to what
        #   you'd guess: requesting "RGB888" here gives you a NumPy array whose
        #   channels are already in **B, G, R** order — i.e. exactly what
        #   cv2.imshow / cv2.imwrite want. So with "RGB888" you normally need NO
        #   conversion. If your reds and blues ever come out swapped, that's the
        #   knob: wrap the frame in `cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)`.
        config = self._picam2.create_video_configuration(
            main={"size": size, "format": fmt},
            controls={"FrameRate": framerate},
        )
        self._picam2.configure(config)

        # Bounded queue: this single object *is* our drop policy. put_nowait()
        # raises queue.Full when it already holds `queue_size` frames, and we
        # catch that to drop rather than block.
        self._queue: "queue.Queue[Frame]" = queue.Queue(maxsize=queue_size)
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

        # Counters. Only the capture thread writes these, and only the main
        # thread reads them, so a plain int is safe in CPython (each += is a
        # single bytecode step guarded by the GIL). No lock needed.
        self.dropped = 0     # frames thrown away because the queue was full
        self.captured = 0    # frames successfully handed to the queue

    # -- lifecycle ---------------------------------------------------------

    def start(self) -> "CameraStream":
        """Power on the sensor and start the capture thread."""
        self._picam2.start()
        self._thread = threading.Thread(
            target=self._capture_loop, name="picam2-capture", daemon=True
        )
        self._thread.start()
        return self

    def _capture_loop(self) -> None:
        """Runs in the background thread: grab -> timestamp -> enqueue/drop."""
        while not self._stop_event.is_set():
            # capture_array() blocks until the next frame is ready, so this
            # loop naturally paces itself to the camera's frame rate — no
            # sleep() needed. It returns a fresh (H, W, 3) uint8 NumPy array.
            frame = self._picam2.capture_array("main")
            ts = time.monotonic()
            try:
                self._queue.put_nowait((frame, ts))
                self.captured += 1
            except queue.Full:
                # Consumer is behind. Drop this frame and keep the camera
                # thread free-running so the *next* read() gets fresh data.
                self.dropped += 1

    def read(self, timeout: float = 1.0) -> Frame:
        """Return the next available (frame, capture_timestamp).

        Blocks up to `timeout` seconds waiting for a frame. Returns
        (None, None) if none arrived in time (e.g. the camera stalled) so the
        caller can decide what to do instead of hanging forever.

        Because the queue holds at most `queue_size` (2) frames, whatever you
        get here is at most ~2 frame-intervals old — that's the latency bound
        the drop policy buys us.
        """
        try:
            return self._queue.get(timeout=timeout)
        except queue.Empty:
            return None, None  # type: ignore[return-value]

    def stop(self) -> None:
        """Stop the thread and release the camera. Safe to call more than once."""
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
        # close() releases the sensor; guard so a double stop() won't blow up.
        try:
            self._picam2.stop()
            self._picam2.close()
        except Exception:
            pass

    # -- context-manager sugar so `with CameraStream() as cam:` just works ---

    def __enter__(self) -> "CameraStream":
        return self.start()

    def __exit__(self, exc_type, exc, tb) -> None:
        self.stop()
