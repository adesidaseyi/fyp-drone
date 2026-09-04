import { useRef } from "react";
import type { DetectionMessage } from "../types/contracts";
import { DetectionOverlay } from "./DetectionOverlay";
import { useWhepStream } from "../hooks/useWhepStream";
import "./VideoStage.css";

/** MediaMTX's WHEP endpoint for the drone's republished stream. */
const WHEP_URL = "http://localhost:8889/drone/whep";

interface VideoStageProps {
  detection: DetectionMessage | null;
}

/**
 * Live drone video over WebRTC (WHEP), with the detection overlay drawn on a
 * transparent canvas above it — the guide's §1 rule that clean video and
 * annotations travel on separate channels and are recombined in the browser.
 *
 * If the stream isn't up (drone not streaming, MediaMTX down, receiver
 * pipeline stopped) this shows why rather than a dead black rectangle,
 * because "connected but no video" is a state the drone team specifically
 * warned is otherwise indistinguishable from a camera that has silently
 * timed out (guide §7 risk #9).
 */
export function VideoStage({ detection }: VideoStageProps) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const status = useWhepStream(WHEP_URL, videoRef);

  return (
    <div className="video-stage">
      <video
        ref={videoRef}
        className="video-stage__video"
        autoPlay
        muted
        playsInline
      />

      {status !== "playing" && (
        <div className="video-stage__placeholder">
          {status === "connecting" ? (
            <p>Connecting to video stream…</p>
          ) : (
            <>
              <p>No video stream.</p>
              <p>
                Check the drone is streaming, and that MediaMTX and the receiver pipeline are
                running in WSL2 — see <code>RUNBOOK.md</code>.
              </p>
            </>
          )}
        </div>
      )}

      <DetectionOverlay detection={detection} videoEl={status === "playing" ? videoRef.current : null} />
    </div>
  );
}
