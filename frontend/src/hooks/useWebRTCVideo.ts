import { useEffect, useState } from "react";
import { postWebRTCOffer } from "../lib/api";

export type VideoStatus = "idle" | "connecting" | "live" | "failed";

/**
 * Negotiates a WebRTC connection to the backend and returns the incoming video
 * MediaStream. This is the clean, low-latency video channel (guide §1) —
 * detection boxes are drawn separately on a canvas over it, never into it.
 *
 * Signaling is the WHEP-style single-shot in lib/api.ts: create an offer,
 * gather ICE fully (non-trickle, matching the backend), POST it, apply the
 * answer. Happy-path only — reconnect/backoff is Phase 5 hardening.
 */
export function useWebRTCVideo(token: string | null): {
  stream: MediaStream | null;
  status: VideoStatus;
} {
  const [stream, setStream] = useState<MediaStream | null>(null);
  const [status, setStatus] = useState<VideoStatus>("idle");

  useEffect(() => {
    if (!token) {
      setStatus("idle");
      setStream(null);
      return;
    }

    let cancelled = false;
    // No ICE servers: the backend is on the LAN / WireGuard subnet, so host
    // candidates connect directly with no STUN/TURN.
    const pc = new RTCPeerConnection();
    pc.addTransceiver("video", { direction: "recvonly" });

    pc.ontrack = (event) => {
      if (!cancelled) setStream(event.streams[0]);
    };
    pc.onconnectionstatechange = () => {
      if (cancelled) return;
      const state = pc.connectionState;
      if (state === "connected") setStatus("live");
      else if (state === "failed" || state === "disconnected" || state === "closed") {
        setStatus("failed");
      }
    };

    setStatus("connecting");
    (async () => {
      try {
        await pc.setLocalDescription(await pc.createOffer());
        await waitForIceGathering(pc);
        const local = pc.localDescription;
        if (!local) throw new Error("no local description");
        const answer = await postWebRTCOffer({ sdp: local.sdp, type: local.type }, token);
        if (cancelled) return;
        await pc.setRemoteDescription(answer as RTCSessionDescriptionInit);
      } catch {
        if (!cancelled) setStatus("failed");
      }
    })();

    return () => {
      cancelled = true;
      setStream(null);
      pc.close();
    };
  }, [token]);

  return { stream, status };
}

/** Resolve once ICE gathering completes, so the offer carries all candidates. */
function waitForIceGathering(pc: RTCPeerConnection): Promise<void> {
  if (pc.iceGatheringState === "complete") return Promise.resolve();
  return new Promise((resolve) => {
    const check = () => {
      if (pc.iceGatheringState === "complete") {
        pc.removeEventListener("icegatheringstatechange", check);
        resolve();
      }
    };
    pc.addEventListener("icegatheringstatechange", check);
  });
}
