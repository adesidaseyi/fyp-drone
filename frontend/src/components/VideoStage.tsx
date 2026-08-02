import { useEffect, useRef } from "react";
import { useAuth } from "../context/AuthProvider";
import { useWebRTCVideo } from "../hooks/useWebRTCVideo";
import type { DetectionMessage } from "../types/contracts";
import { DetectionOverlay } from "./DetectionOverlay";
import "./VideoStage.css";

interface VideoStageProps {
  detection: DetectionMessage | null;
}

/**
 * Live video over WebRTC (guide §1 + Phase 3, step 2). The backend currently
 * republishes a synthetic test pattern as a stand-in for the drone's H.264
 * feed; the frontend can't tell the difference, which is the point — the real
 * feed drops in behind the same WebRTC contract. Detection boxes are drawn by
 * DetectionOverlay on a canvas layered on top, never burned into the frames.
 *
 * Until the stream is live (connecting, or negotiation failed because the
 * backend is down), a placeholder keeps the overlay/OSD demoable.
 */
export function VideoStage({ detection }: VideoStageProps) {
  const { token } = useAuth();
  const { stream, status } = useWebRTCVideo(token);
  const videoRef = useRef<HTMLVideoElement>(null);

  useEffect(() => {
    if (videoRef.current) videoRef.current.srcObject = stream;
  }, [stream]);

  const live = status === "live" && stream !== null;

  return (
    <div className="video-stage">
      <video
        ref={videoRef}
        className="video-stage__video"
        autoPlay
        muted
        playsInline
        style={{ display: live ? "block" : "none" }}
      />
      {!live && (
        <div className="video-stage__placeholder">
          {status === "connecting" ? (
            <p>Connecting to video…</p>
          ) : (
            <>
              <p>No video source.</p>
              <p>
                WebRTC negotiation didn't complete — check the backend is running. Real drone
                video drops in behind this same WebRTC channel in a later Phase 3 step.
              </p>
            </>
          )}
        </div>
      )}
      <DetectionOverlay detection={detection} videoEl={live ? videoRef.current : null} />
    </div>
  );
}
