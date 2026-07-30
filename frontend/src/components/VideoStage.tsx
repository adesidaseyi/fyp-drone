import { useRef, useState } from "react";
import type { DetectionMessage } from "../types/contracts";
import { DetectionOverlay } from "./DetectionOverlay";
import "./VideoStage.css";

interface VideoStageProps {
  detection: DetectionMessage | null;
}

/**
 * Real video arrives over WebRTC in Phase 3; for now this plays a local
 * looping sample.mp4 (see public/SAMPLE_VIDEO_README.txt). No file ships
 * with the repo, so a missing/failed source falls back to a placeholder
 * instead of a broken-image icon, keeping the overlay/OSD demoable either way.
 */
export function VideoStage({ detection }: VideoStageProps) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const [videoAvailable, setVideoAvailable] = useState(true);

  return (
    <div className="video-stage">
      {videoAvailable ? (
        <video
          ref={videoRef}
          className="video-stage__video"
          src="/sample.mp4"
          autoPlay
          loop
          muted
          playsInline
          onError={() => setVideoAvailable(false)}
        />
      ) : (
        <div className="video-stage__placeholder">
          <p>No video source.</p>
          <p>
            Drop a looping <code>sample.mp4</code> in <code>frontend/public/</code> (see{" "}
            <code>public/SAMPLE_VIDEO_README.txt</code>). Real video arrives via WebRTC in Phase 3.
          </p>
        </div>
      )}
      <DetectionOverlay detection={detection} videoEl={videoAvailable ? videoRef.current : null} />
    </div>
  );
}
