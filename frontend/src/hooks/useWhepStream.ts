import { useEffect, useState, type RefObject } from "react";

/**
 * Plays a WebRTC stream published to MediaMTX, using WHEP.
 *
 * WHEP is deliberately minimal as protocols go: POST an SDP offer to the
 * endpoint, get an SDP answer back plus a `Location` header naming the
 * session, DELETE that when you're done. No signalling server of our own,
 * no socket, no state machine — which is why we chose it over hand-rolling
 * `webrtcbin` (guide §3.2 flags WHEP as the standard option).
 *
 * The stream is H.264 passthrough from the drone — never decoded anywhere in
 * the backend — so the decoder that heap-corrupts under WSL2 stays entirely
 * out of the pilot-critical path (guide §7 risk #8).
 */

export type WhepStatus = "connecting" | "playing" | "failed";

export function useWhepStream(url: string, videoRef: RefObject<HTMLVideoElement | null>) {
  const [status, setStatus] = useState<WhepStatus>("connecting");

  useEffect(() => {
    let cancelled = false;
    let pc: RTCPeerConnection | null = null;
    let resourceUrl: string | null = null;

    async function connect() {
      setStatus("connecting");
      pc = new RTCPeerConnection();
      pc.addTransceiver("video", { direction: "recvonly" });

      pc.ontrack = (event) => {
        if (cancelled) return;
        const video = videoRef.current;
        if (video && event.streams[0]) {
          video.srcObject = event.streams[0];
          setStatus("playing");
        }
      };

      pc.onconnectionstatechange = () => {
        if (cancelled || !pc) return;
        if (pc.connectionState === "failed" || pc.connectionState === "disconnected") {
          setStatus("failed");
        }
      };

      const offer = await pc.createOffer();
      await pc.setLocalDescription(offer);

      // Non-trickle: hand over one complete offer rather than streaming
      // candidates. Simpler, and MediaMTX is happy with it. The timeout stops
      // a host that never reports `complete` from hanging us indefinitely.
      await waitForIceGathering(pc, 3000);

      try {
        const response = await fetch(url, {
          method: "POST",
          headers: { "Content-Type": "application/sdp" },
          body: pc.localDescription?.sdp ?? offer.sdp ?? "",
        });
        if (!response.ok) throw new Error(`WHEP responded ${response.status}`);

        resourceUrl = response.headers.get("Location");
        const answer = await response.text();
        if (cancelled) return;
        await pc.setRemoteDescription({ type: "answer", sdp: answer });
      } catch {
        if (!cancelled) setStatus("failed");
      }
    }

    connect().catch(() => {
      if (!cancelled) setStatus("failed");
    });

    return () => {
      cancelled = true;
      // Tell the server to tear the session down rather than leaving it to
      // time out — otherwise a page refresh leaks a session each time.
      if (resourceUrl) {
        const absolute = new URL(resourceUrl, url).toString();
        void fetch(absolute, { method: "DELETE" }).catch(() => {});
      }
      pc?.close();
    };
  }, [url, videoRef]);

  return status;
}

function waitForIceGathering(pc: RTCPeerConnection, timeoutMs: number): Promise<void> {
  if (pc.iceGatheringState === "complete") return Promise.resolve();
  return new Promise((resolve) => {
    const done = () => {
      pc.removeEventListener("icegatheringstatechange", onChange);
      clearTimeout(timer);
      resolve();
    };
    const onChange = () => {
      if (pc.iceGatheringState === "complete") done();
    };
    const timer = setTimeout(done, timeoutMs);
    pc.addEventListener("icegatheringstatechange", onChange);
  });
}
