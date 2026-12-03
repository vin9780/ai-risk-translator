import { DESKS, LAND_DOTS, MAP_H, MAP_W } from "./worldDots";

/** Sign-in background: a dotted world map with the app's three desks (Toronto, New York, London) linked by
 *  glowing arcs (no labels). Drawn in code from public-domain map data; decorative only, no figures. */
type P = readonly [number, number];

/** A curved "flight path" between two points, bulging upward by a share of its length. */
function arc([x1, y1]: P, [x2, y2]: P, lift = 0.35): string {
  const mx = (x1 + x2) / 2, my = (y1 + y2) / 2, len = Math.hypot(x2 - x1, y2 - y1);
  return `M${x1} ${y1} Q${mx} ${my - len * lift} ${x2} ${y2}`;
}

// Unlabelled on purpose: the sign-in page shows nothing about how the desk is organised.
const CITIES: P[] = [DESKS.toronto, DESKS.newYork, DESKS.london];

export default function MarketBackdrop() {
  // Show longitudes -130 to +110 so the three desks sit left of the sign-in card on wide screens.
  const x0 = (50 / 360) * MAP_W, w = (240 / 360) * MAP_W;
  const routes = [
    arc(DESKS.toronto, DESKS.newYork, 0.9),
    arc(DESKS.newYork, DESKS.london, 0.28),
    arc(DESKS.toronto, DESKS.london, 0.33),
  ];
  return (
    <svg className="backdrop" viewBox={`${x0} -20 ${w} ${MAP_H + 40}`} preserveAspectRatio="xMidYMid slice" aria-hidden>
      <defs>
        <radialGradient id="bd-glow" cx="50%" cy="50%" r="50%">
          <stop offset="0%" stopColor="#5b8def" stopOpacity="0.55" />
          <stop offset="100%" stopColor="#5b8def" stopOpacity="0" />
        </radialGradient>
        <linearGradient id="bd-route" x1="0" x2="1">
          <stop offset="0%" stopColor="#4caf7d" />
          <stop offset="100%" stopColor="#5b8def" />
        </linearGradient>
      </defs>
      <path d={LAND_DOTS} stroke="#3a4458" strokeWidth="3.4" strokeLinecap="round" opacity="0.55" />
      {routes.map((d, i) => (
        <g key={i}>
          <path d={d} fill="none" stroke="url(#bd-route)" strokeWidth="2" opacity="0.35" />
          <path d={d} fill="none" stroke="url(#bd-route)" strokeWidth="2.4" strokeLinecap="round"
            className="route-flow" style={{ animationDelay: `${i * 1.3}s` }} />
        </g>
      ))}
      {CITIES.map(([x, y], i) => (
        <g key={i}>
          <circle cx={x} cy={y} r="26" fill="url(#bd-glow)" className="city-pulse" />
          <circle cx={x} cy={y} r="5" fill="#4caf7d" stroke="#0f1115" strokeWidth="2" />
        </g>
      ))}
    </svg>
  );
}
