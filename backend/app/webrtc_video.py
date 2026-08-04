"""WebRTC video republish (guide §1 key rule + §3.2 north boundary).

Clean video travels over **WebRTC**, separate from the WebSocket that carries
telemetry/detection/alert JSON — that separation is the whole architectural
point (low-latency piloting *and* annotated surveillance). The browser draws
detection boxes on a canvas layered over this video; boxes never get burned
into the frames.

This is Phase 3, step 2. Like the telemetry step, the transport + signaling
are the real thing; only the *source* is a stand-in. Here the source is a
synthetic animated pattern (`SyntheticVideoTrack`) instead of the drone's
H.264-over-RTP feed. Phase 3 swaps in `screamrx` -> this same WebRTC republish
with no change to the frontend or the signaling contract.

Signaling: a WHEP-style single-shot SDP offer/answer over HTTPS (see
routers/webrtc.py). Non-trickle ICE — the answer is returned only after ICE
gathering completes, which is fine on a LAN and keeps the client simple.
"""

from __future__ import annotations

import asyncio
import logging

import numpy as np
from aiortc import RTCPeerConnection, RTCSessionDescription, VideoStreamTrack
from av import VideoFrame

logger = logging.getLogger(__name__)

VIDEO_CLOCK_RATE = 90000  # RTP timestamp clock for video (aiortc default)

# Live peer connections, so they can be closed on shutdown (and so a failed
# connection cleans itself up rather than leaking).
_peer_connections: set[RTCPeerConnection] = set()


class SyntheticVideoTrack(VideoStreamTrack):
    """A moving test pattern, as a stand-in for the real drone video.

    Renders an animated gradient plus a box that sweeps across the frame, so
    it's obvious at a glance that live frames are flowing (and roughly how
    smooth/latent the link is). `VideoStreamTrack.next_timestamp()` paces this
    to ~30 fps on its own.
    """

    def __init__(self, width: int = 640, height: int = 480) -> None:
        super().__init__()
        self.width = width
        self.height = height
        # Precompute the horizontal ramp reused as the red channel every frame.
        self._ramp = np.linspace(0, 255, width, dtype=np.uint8)

    async def recv(self) -> VideoFrame:
        pts, time_base = await self.next_timestamp()
        t = pts / VIDEO_CLOCK_RATE  # seconds since the track started

        frame = np.empty((self.height, self.width, 3), dtype=np.uint8)
        frame[:, :, 0] = self._ramp  # R: static horizontal ramp
        frame[:, :, 1] = np.uint8((np.sin(t * 0.8) + 1) * 127)  # G: slow pulse over time
        frame[:, :, 2] = np.uint8((np.cos(t * 0.5) + 1) * 127)  # B: slower pulse

        # A white box sweeping left<->right so motion (and dropped frames) show.
        box = 60
        span = max(self.width - box, 1)
        bx = int((np.sin(t) * 0.5 + 0.5) * span)
        by = (self.height - box) // 2
        frame[by : by + box, bx : bx + box, :] = 255

        video_frame = VideoFrame.from_ndarray(frame, format="rgb24")
        video_frame.pts = pts
        video_frame.time_base = time_base
        return video_frame


async def handle_offer(sdp: str, offer_type: str) -> RTCSessionDescription:
    """Complete one WHEP-style negotiation: take the client's SDP offer, attach
    the video track, and return the SDP answer (after ICE gathering finishes).
    """
    offer = RTCSessionDescription(sdp=sdp, type=offer_type)
    pc = RTCPeerConnection()
    _peer_connections.add(pc)

    @pc.on("connectionstatechange")
    async def on_connectionstatechange() -> None:
        logger.info("webrtc connection state: %s", pc.connectionState)
        if pc.connectionState in ("failed", "closed", "disconnected"):
            await _discard(pc)

    pc.addTrack(SyntheticVideoTrack())

    await pc.setRemoteDescription(offer)
    answer = await pc.createAnswer()
    await pc.setLocalDescription(answer)
    await _wait_ice_complete(pc)

    return pc.localDescription


async def _wait_ice_complete(pc: RTCPeerConnection) -> None:
    """Block until ICE gathering finishes so the answer carries all candidates
    (non-trickle). Fine on a LAN; revisit with trickle ICE if we ever need to
    traverse harsher NATs than the WireGuard tunnel."""
    if pc.iceGatheringState == "complete":
        return
    done = asyncio.Event()

    @pc.on("icegatheringstatechange")
    def _on_state() -> None:
        if pc.iceGatheringState == "complete":
            done.set()

    await done.wait()


async def _discard(pc: RTCPeerConnection) -> None:
    if pc in _peer_connections:
        _peer_connections.discard(pc)
        try:
            await pc.close()
        except Exception:
            pass


async def close_all() -> None:
    """Close every live peer connection (called on app shutdown)."""
    coros = [pc.close() for pc in list(_peer_connections)]
    _peer_connections.clear()
    await asyncio.gather(*coros, return_exceptions=True)
