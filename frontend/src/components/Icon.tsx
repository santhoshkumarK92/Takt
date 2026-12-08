type P = { name: string; size?: number; className?: string; stroke?: number };

const PATHS: Record<string, string> = {
  command: "M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z",
  gauge: "M12 14l4-4M3.5 15a8.5 8.5 0 1117 0M12 14a1 1 0 100 .01",
  loss: "M3 3v18h18M7 15l4-4 3 3 5-6",
  wrench: "M14.7 6.3a4 4 0 00-5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 005.4-5.4l-2.5 2.5-2.4-.6-.6-2.4z",
  tool: "M12 3c1.5 2 1.5 4 0 6s-1.5 4 0 6 1.5 4 0 6M7 6h10M7 12h10M7 18h10",
  shield: "M12 3l8 3v6c0 4.5-3.4 8.3-8 9-4.6-.7-8-4.5-8-9V6zM9 12l2 2 4-4",
  trend: "M3 17l6-6 4 4 8-8M15 7h6v6",
  layers: "M12 3l9 5-9 5-9-5zM3 13l9 5 9-5M3 17.5l9 5 9-5",
  box: "M21 8l-9-5-9 5v8l9 5 9-5zM3 8l9 5 9-5M12 13v8",
  agents: "M12 8a3 3 0 100-6 3 3 0 000 6zM5 21a3 3 0 100-6 3 3 0 000 6zM19 21a3 3 0 100-6 3 3 0 000 6zM12 8v4M7 17l3-4M17 17l-3-4",
  chat: "M21 12a8 8 0 01-11.6 7.1L4 20l1-4.6A8 8 0 1121 12zM8 11h8M8 14h5",
  mic: "M12 3a3 3 0 00-3 3v6a3 3 0 006 0V6a3 3 0 00-3-3zM5 11a7 7 0 0014 0M12 18v3",
  settings: "M12 15a3 3 0 100-6 3 3 0 000 6zM19.4 15a1.6 1.6 0 00.3 1.8l.1.1a2 2 0 11-2.8 2.8l-.1-.1a1.6 1.6 0 00-2.7 1.1V21a2 2 0 11-4 0v-.1A1.6 1.6 0 007.4 19.4l-.1.1a2 2 0 11-2.8-2.8l.1-.1A1.6 1.6 0 003 13.9H3a2 2 0 110-4h.1A1.6 1.6 0 004.6 7.4l-.1-.1a2 2 0 112.8-2.8l.1.1A1.6 1.6 0 0010 3.1V3a2 2 0 114 0v.1a1.6 1.6 0 002.7 1.1l.1-.1a2 2 0 112.8 2.8l-.1.1a1.6 1.6 0 00.3 1.8V9a1.6 1.6 0 001.5 1H21a2 2 0 110 4h-.1a1.6 1.6 0 00-1.5 1z",
  logout: "M9 21H5a2 2 0 01-2-2V5a2 2 0 012-2h4M16 17l5-5-5-5M21 12H9",
  search: "M11 19a8 8 0 100-16 8 8 0 000 16zM21 21l-4.3-4.3",
  spark: "M12 3l1.8 5.4L19 10l-5.2 1.6L12 17l-1.8-5.4L5 10l5.2-1.6zM19 17l.8 2.2L22 20l-2.2.8L19 23l-.8-2.2L16 20l2.2-.8z",
  calendar: "M4 6h16v15H4zM4 10h16M9 3v5M15 3v5",
  alert: "M12 3l10 18H2zM12 10v5M12 18v.01",
  check: "M5 12l5 5L20 7",
  x: "M6 6l12 12M18 6L6 18",
  copy: "M9 9h11v11H9zM5 15H4V4h11v1",
  edit: "M4 20h4L19 9l-4-4L4 16zM14 6l4 4",
  plus: "M12 5v14M5 12h14",
  arrow: "M5 12h14M13 6l6 6-6 6",
  play: "M7 4l13 8-13 8z",
  refresh: "M20 11a8 8 0 00-14.9-3M4 4v4h4M4 13a8 8 0 0014.9 3M20 20v-4h-4",
  clock: "M12 21a9 9 0 100-18 9 9 0 000 18zM12 7v5l3 2",
  bolt: "M13 2L4 14h7l-1 8 9-12h-7z",
  factory: "M3 21V10l6 4V10l6 4V6l6 3v12zM7 17h2M12 17h2M17 17h2",
  coil: "M7 4h10M5 8c0 1.5 14 1.5 14 3s-14 1.5-14 3 14 1.5 14 3-14 1.5-14 3",
  scrap: "M4 7h16l-1.5 13h-13zM9 7V4h6v3M9 11v6M15 11v6",
  user: "M12 12a4 4 0 100-8 4 4 0 000 8zM4 21a8 8 0 0116 0",
  eye: "M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12zM12 15a3 3 0 100-6 3 3 0 000 6z",
  "eye-off": "M3 3l18 18M10.6 5.1A10 10 0 0112 5c6 0 10 7 10 7a17 17 0 01-3.2 3.9M6.6 6.6C3.8 8.4 2 12 2 12s4 7 10 7a9.7 9.7 0 005.4-1.6M9.9 9.9a3 3 0 004.2 4.2",
  menu: "M4 6h16M4 12h16M4 18h16",
  mail: "M3 5h18v14H3zM3 6l9 7 9-7",
  send: "M22 2L11 13M22 2l-7 20-4-9-9-4z",
  lock: "M6 11h12v10H6zM8 11V7a4 4 0 018 0v4",
  plant: "M12 21V11M12 11c0-4 3-7 8-7 0 5-3 7-8 7zM12 14c0-3-2.5-5-7-5 0 4 2.5 5 7 5z",
  cpu: "M6 6h12v12H6zM9 9h6v6H9zM9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4",
  target: "M12 21a9 9 0 100-18 9 9 0 000 18zM12 16a4 4 0 100-8 4 4 0 000 8zM12 12h.01",
  database: "M12 8c4.4 0 8-1.3 8-3s-3.6-3-8-3-8 1.3-8 3 3.6 3 8 3zM4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3",
};

export function Icon({ name, size = 18, className, stroke = 1.8 }: P) {
  const d = PATHS[name] ?? PATHS.spark;
  return (
    <svg className={className} width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth={stroke} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={d} />
    </svg>
  );
}

/** KERNEL AI mark: a precision spring under a press line. */
export function Logo({ size = 34 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" aria-label="KERNEL AI">
      <defs>
        <linearGradient id="klg" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#E6F1FA" />
          <stop offset=".45" stopColor="#A0C5E3" />
          <stop offset="1" stopColor="#3080C3" />
        </linearGradient>
      </defs>
      <rect x="1" y="1" width="62" height="62" rx="15" fill="#0B1A2E" stroke="rgba(160,197,227,.3)" />
      <path d="M17 13h30" stroke="#3080C3" strokeWidth="4" strokeLinecap="round" />
      <path d="M14 21c0 4 36 4 36 8s-36 4-36 8 36 4 36 8-36 4-36 8" fill="none" stroke="url(#klg)" strokeWidth="4.2" strokeLinecap="round" />
    </svg>
  );
}
