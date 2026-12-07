export const pct = (v: number | null | undefined, d = 1) => (v === null || v === undefined || isNaN(v) ? "—" : `${(v * 100).toFixed(d)}%`);

export const num = (v: number | null | undefined, d = 0) =>
  v === null || v === undefined || isNaN(v) ? "—" : v.toLocaleString("en-IN", { maximumFractionDigits: d, minimumFractionDigits: 0 });

/** Display currency: ₹ (Indian notation) or € (for the German team). Rate is editable in the Trust Center. */
const CUR_KEY = "kernel.currency";
const RATE_KEY = "kernel.inrPerEur";
export const currency = {
  get code(): "INR" | "EUR" { try { return (localStorage.getItem(CUR_KEY) as any) === "EUR" ? "EUR" : "INR"; } catch { return "INR"; } },
  get rate(): number { try { return Number(localStorage.getItem(RATE_KEY)) || 95; } catch { return 95; } },
  set(code: "INR" | "EUR") { localStorage.setItem(CUR_KEY, code); window.dispatchEvent(new Event("kernel:currency")); },
  setRate(r: number) { localStorage.setItem(RATE_KEY, String(r)); window.dispatchEvent(new Event("kernel:currency")); },
};
const eur = (v: number) => {
  const e = v / currency.rate, a = Math.abs(e), s = e < 0 ? "−" : "";
  if (a >= 1e6) return `${s}€${(a / 1e6).toFixed(2)} M`;
  if (a >= 1e3) return `${s}€${(a / 1e3).toFixed(1)} k`;
  return `${s}€${a.toFixed(0)}`;
};

/** Indian notation: ₹ 4.2 L, ₹ 1.9 Cr — or € when the display currency is EUR */
export const inr = (v: number | null | undefined) => {
  if (v === null || v === undefined || isNaN(v)) return "—";
  if (currency.code === "EUR") return eur(v);
  const a = Math.abs(v);
  const s = v < 0 ? "−" : "";
  if (a >= 1e7) return `${s}₹${(a / 1e7).toFixed(2)} Cr`;
  if (a >= 1e5) return `${s}₹${(a / 1e5).toFixed(1)} L`;
  if (a >= 1e3) return `${s}₹${(a / 1e3).toFixed(1)} K`;
  return `${s}₹${a.toFixed(0)}`;
};

export const compact = (v: number | null | undefined) => {
  if (v === null || v === undefined || isNaN(v)) return "—";
  const a = Math.abs(v);
  if (a >= 1e7) return `${(v / 1e7).toFixed(1)}Cr`;
  if (a >= 1e5) return `${(v / 1e5).toFixed(1)}L`;
  if (a >= 1e3) return `${(v / 1e3).toFixed(1)}k`;
  return `${Math.round(v)}`;
};

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
export const dshort = (iso?: string | null) => {
  if (!iso) return "—";
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return `${String(d).padStart(2, "0")} ${MONTHS[m - 1]}${y !== 2026 ? " " + String(y).slice(2) : ""}`;
};
export const mshort = (iso?: string | null) => {
  if (!iso) return "—";
  const [y, m] = iso.slice(0, 10).split("-").map(Number);
  return `${MONTHS[m - 1]} ${String(y).slice(2)}`;
};
export const hours = (v: number | null | undefined) => (v === null || v === undefined ? "—" : `${num(v, 1)} h`);

export const statusColor = (s?: string | null) =>
  ({ good: "var(--good)", ok: "var(--good)", watch: "var(--watch)", warning: "var(--watch)", tight: "var(--watch)",
     critical: "var(--crit)", overload: "var(--crit)", idle: "var(--muted)" } as Record<string, string>)[s ?? ""] ?? "var(--accent)";

export const oeeColor = (v: number | null | undefined, target = 0.75) =>
  v === null || v === undefined ? "var(--muted)" : v >= target ? "var(--good)" : v >= target - 0.15 ? "var(--watch)" : "var(--crit)";

export const clamp = (v: number, a: number, b: number) => Math.max(a, Math.min(b, v));

/** Counts in k / M (used for press strokes) */
export const kcount = (v: number | null | undefined) => {
  if (v === null || v === undefined || isNaN(v)) return "—";
  const a = Math.abs(v);
  if (a >= 1e6) return `${(v / 1e6).toFixed(2)}M`;
  if (a >= 1e3) return `${(v / 1e3).toFixed(a >= 1e5 ? 0 : 1)}k`;
  return `${Math.round(v)}`;
};
