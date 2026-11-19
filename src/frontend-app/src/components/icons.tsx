export function Logo() {
  return (
    <svg width="26" height="26" viewBox="0 0 26 26" aria-hidden="true" style={{ flex: "none" }}>
      <path d="M5 20C5 11 21 15 21 6" style={{ fill: "none", stroke: "var(--main)", strokeWidth: 3, strokeLinecap: "round" }} />
      <circle cx="5" cy="20" r="3.5" style={{ fill: "var(--main)" }} />
      <circle cx="21" cy="6" r="3.5" style={{ fill: "var(--flag)", stroke: "var(--ink)", strokeWidth: 1.5 }} />
    </svg>
  );
}

export function Arrow({ color = "var(--on-invert)" }: { color?: string }) {
  return (
    <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
      <path d="M3 8h10M9 4l4 4-4 4" style={{ fill: "none", stroke: color, strokeWidth: 2, strokeLinecap: "round", strokeLinejoin: "round" }} />
    </svg>
  );
}

export function Chevron({ color = "var(--ink)" }: { color?: string }) {
  return (
    <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true" style={{ flex: "none" }}>
      <path d="M7 4l5 5-5 5" style={{ fill: "none", stroke: color, strokeWidth: 2, strokeLinecap: "round", strokeLinejoin: "round" }} />
    </svg>
  );
}

export function Down() {
  return (
    <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true">
      <path d="M3 5l4 4 4-4" style={{ fill: "none", stroke: "var(--ink)", strokeWidth: 2, strokeLinecap: "round", strokeLinejoin: "round" }} />
    </svg>
  );
}

export function Check({ size = 18 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 18 18" aria-hidden="true" style={{ flex: "none" }}>
      <circle cx="9" cy="9" r="9" style={{ fill: "var(--main)" }} />
      <path d="M5 9.4l2.7 2.7L13 6.6" style={{ fill: "none", stroke: "var(--surface)", strokeWidth: 2, strokeLinecap: "round", strokeLinejoin: "round" }} />
    </svg>
  );
}

export function BigCheck() {
  return (
    <svg width="64" height="64" viewBox="0 0 64 64" aria-hidden="true" style={{ flex: "none" }}>
      <circle cx="32" cy="32" r="32" style={{ fill: "var(--main)" }} />
      <path d="M19 33l9 9 17-19" style={{ fill: "none", stroke: "var(--surface)", strokeWidth: 5, strokeLinecap: "round", strokeLinejoin: "round" }} />
    </svg>
  );
}

export function Trend({ dir, color = "var(--on-hero)" }: { dir: "up" | "down"; color?: string }) {
  return (
    <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true" style={{ flex: "none" }}>
      <path d={dir === "up" ? "M6 1l5 9H1z" : "M6 11L1 2h10z"} style={{ fill: color }} />
    </svg>
  );
}

export function Clock() {
  return (
    <svg width="20" height="20" viewBox="0 0 20 20" aria-hidden="true" style={{ flex: "none" }}>
      <path d="M3.5 10a6.5 6.5 0 1 0 2-4.7M3 3v3.4h3.4M10 6.4V10l2.4 1.6" style={{ fill: "none", stroke: "var(--on-flag)", strokeWidth: 1.8, strokeLinecap: "round", strokeLinejoin: "round" }} />
    </svg>
  );
}
