interface OsdHorizonProps {
  /** Degrees, positive = right wing down. */
  roll: number;
  /** Degrees, positive = nose up. */
  pitch: number;
  size?: number;
}

const PITCH_PX_PER_DEG = 2.2;
const MAX_PITCH_TRAVEL = 60;

/**
 * Hand-rolled SVG artificial horizon (guide §4 decision #5 avoids lifting
 * ADOS's widget to sidestep its GPL-3.0 obligations). Standard attitude
 * indicator convention: the sky/ground group rotates by -roll and
 * translates vertically with pitch; the aircraft symbol and bezel stay
 * fixed, since they represent the airframe, not the world.
 */
export function OsdHorizon({ roll, pitch, size = 140 }: OsdHorizonProps) {
  const clampedPitch = Math.max(-MAX_PITCH_TRAVEL, Math.min(MAX_PITCH_TRAVEL, pitch));
  const translateY = clampedPitch * PITCH_PX_PER_DEG;

  return (
    <svg width={size} height={size} viewBox="0 0 200 200" role="img" aria-label="Artificial horizon">
      <defs>
        <clipPath id="horizon-clip">
          <circle cx="100" cy="100" r="88" />
        </clipPath>
      </defs>

      <g clipPath="url(#horizon-clip)">
        <g transform={`rotate(${-roll} 100 100) translate(0 ${translateY})`}>
          <rect x="-300" y="-500" width="700" height="600" fill="#4a90d9" />
          <rect x="-300" y="100" width="700" height="600" fill="#8a5a34" />
          <line x1="-300" y1="100" x2="400" y2="100" stroke="white" strokeWidth="2" />
        </g>
      </g>

      <circle cx="100" cy="100" r="88" fill="none" stroke="#1f2937" strokeWidth="4" />

      <g stroke="#ffcc00" strokeWidth="3" strokeLinecap="round">
        <line x1="55" y1="100" x2="85" y2="100" />
        <line x1="115" y1="100" x2="145" y2="100" />
        <circle cx="100" cy="100" r="3" fill="#ffcc00" stroke="none" />
      </g>
    </svg>
  );
}
