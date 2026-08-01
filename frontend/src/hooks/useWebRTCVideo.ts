import { useEffect, useState } from "react";
import { backoffDelay } from "../lib/backoff";
import { postWebRTCOffer } from "../lib/api";

export type VideoStatus = "idle" | "connecting" | "live" | "failed";

/**
 * Negotiates a WebRTC connection to the backend and returns the incoming video
 * MediaStream. This is the clean, low-latency video channel (guide §1) —
 * detection boxes are drawn separately on a canvas over it, never into it.
 *
 * Signaling is the WHEP-style single-shot in lib/api.ts: create an offer,
 * gather ICE fully (non-trickle, matching the backend), POST it, apply the
 * answer. Auto-reconnects with exponential backoff if the peer connection
 * fails or drops (guide §5) — a cellular dropout renegotiates a fresh
 * connection rather than leaving a frozen frame until a page reload.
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

    let stopped = false; // set on unmount / token change, to halt reconnects
    let attempt = 0;
    let retryTimer: number | null = null;
    let pc: RTCPeerConnection | null = null;

    const scheduleReconnect = () => {
      if (stopped) return;
      retryTimer = window.setTimeout(connect, backoffDelay(attempt));
      attempt += 1;
    };

    // Tear the connection down once and retry. Detaching the handler first
    // stops the self-inflicted "closed" transition from scheduling a second
    // reconnect.
    const teardownAndRetry = () => {
      if (stopped || pc === null) return;
      const dead = pc;
      pc = null;
      dead.onconnectionstatechange = null;
      dead.ontrack = null;
      try {
        dead.close();
      } catch {
        // already closed
      }
      setStream(null);
      setStatus("failed");
      scheduleReconnect();
    };

    const connect = async () => {
      if (stopped) return;
      setStatus("connecting");
      // No ICE servers: the backend is on the LAN / WireGuard subnet, so host
      // candidates connect directly with no STUN/TURN.
      const thisPc = new RTCPeerConnection();
      pc = thisPc;
      thisPc.addTransceiver("video", { direction: "recvonly" });

      thisPc.ontrack = (event) => {
        if (!stopped) setStream(event.streams[0]);
      };
      thisPc.onconnectionstatechange = () => {
        if (stopped || pc !== thisPc) return;
        const state = thisPc.connectionState;
        if (state === "connected") {
          setStatus("live");
          attempt = 0; // healthy — reset the backoff
        } else if (state === "failed" || state === "disconnected" || state === "closed") {
          teardownAndRetry();
        }
      };

      try {
        await thisPc.setLocalDescription(await thisPc.createOffer());
        await waitForIceGathering(thisPc);
        const local = thisPc.localDescription;
        if (!local) throw new Error("no local description");
        const answer = await postWebRTCOffer({ sdp: local.sdp, type: local.type }, token);
        if (stopped || pc !== thisPc) return;
        await thisPc.setRemoteDescription(answer as RTCSessionDescriptionInit);
      } catch {
        // Signaling failed (e.g. backend down) — retry on the same backoff.
        if (!stopped && pc === thisPc) teardownAndRetry();
      }
    };

    connect();

    return () => {
      stopped = true;
      if (retryTimer !== null) clearTimeout(retryTimer);
      setStream(null);
      if (pc) pc.close();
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
