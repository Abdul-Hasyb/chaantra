// Times are shown in the app's time zone (Settings), never the browser's guess.
let ZONE = "Asia/Karachi";
export const setZone = (z: string) => { ZONE = z; };
export const zone = () => ZONE;

const fmt = (o: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat("en-GB", { timeZone: ZONE, ...o });

export const fmtDateTime = (ts?: number | null) =>
  ts ? fmt({ weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hour12: false }).format(ts * 1000) : "—";
export const fmtDate = (ts?: number | null) => (ts ? fmt({ day: "numeric", month: "short", year: "numeric" }).format(ts * 1000) : "—");
export const fmtTime = (ts?: number | null) => (ts ? fmt({ hour: "2-digit", minute: "2-digit", hour12: false }).format(ts * 1000) : "—");

/** Parts of a timestamp in the app zone. */
export function zparts(ts: number) {
  const p = fmt({ year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false, weekday: "short" })
    .formatToParts(ts * 1000);
  const g = (t: string) => p.find((x) => x.type === t)?.value ?? "";
  return { y: +g("year"), m: +g("month"), d: +g("day"), h: +g("hour") % 24, min: +g("minute"), wd: g("weekday") };
}

/** Unix seconds for a wall-clock time in the app zone. */
export function zoned(y: number, m: number, d: number, h = 0, min = 0): number {
  const guess = Date.UTC(y, m - 1, d, h, min) / 1000;
  const p = zparts(guess);
  const asUtc = Date.UTC(p.y, p.m - 1, p.d, p.h, p.min) / 1000;
  return guess - (asUtc - guess);
}

export const dayKey = (ts: number) => { const p = zparts(ts); return `${p.y}-${String(p.m).padStart(2, "0")}-${String(p.d).padStart(2, "0")}`; };

export function timecode(s?: number | null) {
  if (s == null || isNaN(s)) return "--:--";
  const t = Math.max(0, s);
  const h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60), sec = Math.floor(t % 60);
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(sec).padStart(2, "0")}` : `${m}:${String(sec).padStart(2, "0")}`;
}

export const compact = (n?: number | null) =>
  n == null ? "—" : new Intl.NumberFormat("en", { notation: n >= 10000 ? "compact" : "standard", maximumFractionDigits: 1 }).format(n);

export function ago(ts?: number | null) {
  if (!ts) return "—";
  const s = Date.now() / 1000 - ts;
  if (s < 0) {
    const f = -s;
    if (f < 3600) return `in ${Math.round(f / 60)} min`;
    if (f < 86400) return `in ${Math.round(f / 3600)} h`;
    return `in ${Math.round(f / 86400)} days`;
  }
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return `${Math.round(s / 86400)} days ago`;
}

/** A title for lists: without the hashtags (#shorts...), which are for YouTube, not for reading. */
export function cleanTitle(t: string | null | undefined): string {
  const s = (t ?? "").replace(/(^|\s)#[\p{L}\p{N}_]+/gu, " ").replace(/\s{2,}/g, " ").trim();
  return s || (t ?? "");
}
