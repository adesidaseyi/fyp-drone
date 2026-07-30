import { useEffect, useRef } from "react";
import type { DetectionMessage } from "../types/contracts";

interface DetectionOverlayProps {
  detection: DetectionMessage | null;
  /** The loaded <video> element, or null when there's no real video (placeholder mode). */
  videoEl: HTMLVideoElement | null;
}

interface ContentRect {
  x: number;
  y: number;
  width: number;
  height: number;
}

/**
 * A <video> with `object-fit: contain` letterboxes/pillarboxes unless its
 * intrinsic aspect ratio exactly matches the element's box. Detection boxes
 * are normalized to the *video frame*, so they must be placed within this
 * actual content rect, not the element's full box, or they drift off the
 * real picture whenever the aspect ratios differ.
 */
function getContentRect(
  videoEl: HTMLVideoElement | null,
  width: number,
  height: number,
): ContentRect {
  if (!videoEl || !videoEl.videoWidth || !videoEl.videoHeight) {
    return { x: 0, y: 0, width, height };
  }

  const videoAspect = videoEl.videoWidth / videoEl.videoHeight;
  const boxAspect = width / height;

  if (videoAspect > boxAspect) {
    const contentHeight = width / videoAspect;
    return { x: 0, y: (height - contentHeight) / 2, width, height: contentHeight };
  }

  const contentWidth = height * videoAspect;
  return { x: (width - contentWidth) / 2, y: 0, width: contentWidth, height };
}

export function DetectionOverlay({ detection, videoEl }: DetectionOverlayProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    const parent = canvas?.parentElement;
    if (!canvas || !parent) return;

    const draw = () => {
      const { width, height } = parent.getBoundingClientRect();
      canvas.width = width;
      canvas.height = height;

      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      ctx.clearRect(0, 0, width, height);

      const content = getContentRect(videoEl, width, height);

      for (const item of detection?.detections ?? []) {
        const x = content.x + item.box.x * content.width;
        const y = content.y + item.box.y * content.height;
        const w = item.box.w * content.width;
        const h = item.box.h * content.height;
        const color = item.identity === "Unknown" ? "#e5484d" : "#30a46c";

        ctx.strokeStyle = color;
        ctx.lineWidth = 2;
        ctx.strokeRect(x, y, w, h);

        const label = `${item.identity} ${Math.round(item.confidence * 100)}%`;
        ctx.font = "12px system-ui, sans-serif";
        const labelWidth = ctx.measureText(label).width + 8;
        const labelHeight = 16;
        const labelY = Math.max(0, y - labelHeight);

        ctx.fillStyle = color;
        ctx.fillRect(x, labelY, labelWidth, labelHeight);
        ctx.fillStyle = "#fff";
        ctx.fillText(label, x + 4, labelY + 12);
      }
    };

    draw();
    const resizeObserver = new ResizeObserver(draw);
    resizeObserver.observe(parent);
    return () => resizeObserver.disconnect();
  }, [detection, videoEl]);

  return <canvas ref={canvasRef} className="detection-overlay" />;
}
