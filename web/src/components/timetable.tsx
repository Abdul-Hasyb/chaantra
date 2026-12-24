import { Copy, Plus, X } from "lucide-react";
import { useMemo, useRef, useState } from "react";
import { thumbUrl, type Timetable, type Video } from "../lib/api";
import { cleanTitle, compact, dayKey, fmtTime, zoned, zparts } from "../lib/format";
import { Button, Select, clsx } from "./ui";

export const DAYS: [string, string][] = [["mon", "Mon"], ["tue", "Tue"], ["wed", "Wed"], ["thu", "Thu"], ["fri", "Fri"], ["sat", "Sat"], ["sun", "Sun"]];
export const EMPTY_TT: Timetable = { enabled: false, slots: { mon: [], tue: [], wed: [], thu: [], fri: [], sat: [], sun: [] } };
export const perWeek = (t?: Timetable | null) => DAYS.reduce((n, [d]) => n + (t?.slots[d]?.length ?? 0), 0);

const mins = (t: string) => { const [h, m] = t.split(":").map(Number); return h * 60 + (m || 0); };
const text = (m: number) => `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;
/** n times a day, spread over the hours you want. */
export const spread = (n: number, from: number, to: number) => Array.from({ length: n }, (_, k) => text(Math.min(1435, Math.round((n > 1 ? from + (k * (to - from)) / (n - 1) : (from + to) / 2) / 5) * 5)));

/** Your posting week: press an empty spot to add a time, pull a time up or down to move it. */
export function TimetableEditor({ value, onChange }: { value: Timetable; onChange: (t: Timetable) => void }) {
  const H = 21; // pixels for one hour
  const grid = useRef<HTMLDivElement>(null);
  const [drag, setDrag] = useState<{ day: string; from: string; at: number } | null>(null);
  const [ghost, setGhost] = useState<{ day: string; at: number } | null>(null);
  const [n, setN] = useState(() => Math.max(1, Math.round(perWeek(value) / 7) || 2));
  const [from, setFrom] = useState("600"), [to, setTo] = useState("1320");
  const set = (day: string, times: string[]) => onChange({ ...value, slots: { ...value.slots, [day]: [...new Set(times)].sort() } });
  const at = (e: { clientY: number }, el: Element) => Math.max(0, Math.min(1425, Math.round((((e.clientY - el.getBoundingClientRect().top) / H) * 60) / 15) * 15));
  const grab = (day: string, t: string) => (e: React.PointerEvent<HTMLElement>) => {
    if ((e.target as HTMLElement).closest("[data-x]")) return;
    e.preventDefault(); e.stopPropagation();
    const col = e.currentTarget.parentElement!, start = e.clientY;
    let last = mins(t), moved = false;
    const move = (ev: PointerEvent) => { if (Math.abs(ev.clientY - start) > 3) moved = true; if (moved) { last = at(ev, col); setDrag({ day, from: t, at: last }); } };
    const up = () => {
      window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up);
      setDrag(null);
      if (moved) set(day, [...value.slots[day].filter((x) => x !== t), text(last)]);
    };
    window.addEventListener("pointermove", move); window.addEventListener("pointerup", up);
  };
  const key = (day: string, t: string) => (e: React.KeyboardEvent) => {
    const d = e.key === "ArrowUp" ? -15 : e.key === "ArrowDown" ? 15 : 0;
    if (d) { e.preventDefault(); const m = Math.max(0, Math.min(1425, mins(t) + d)); set(day, [...value.slots[day].filter((x) => x !== t), text(m)]); setTimeout(() => grid.current?.querySelector<HTMLElement>(`[data-t="${day}-${text(m)}"]`)?.focus()); }
    if (e.key === "Delete" || e.key === "Backspace") { e.preventDefault(); set(day, value.slots[day].filter((x) => x !== t)); }
  };
  const hours = Array.from({ length: 12 }, (_, i) => String(i * 120));
  const fill = () => { const s = spread(n, Number(from), Math.max(Number(from) + 60, Number(to))); onChange({ ...value, slots: Object.fromEntries(DAYS.map(([d]) => [d, s])) }); };
  return (
    <div>
      <div className="mb-5 flex flex-wrap items-center gap-x-2 gap-y-2 text-muted">
        <span>Post</span><Select value={n} onChange={(e) => setN(Number(e.target.value))} className="w-16" aria-label="Posts a day">{[1, 2, 3, 4, 5, 6, 8, 10, 12].map((x) => <option key={x}>{x}</option>)}</Select>
        <span>a day between</span><Select value={from} onChange={(e) => setFrom(e.target.value)} className="w-24" aria-label="From">{hours.map((h) => <option key={h} value={h}>{text(Number(h))}</option>)}</Select>
        <span>and</span><Select value={to} onChange={(e) => setTo(e.target.value)} className="w-24" aria-label="Until">{hours.slice(1).map((h) => <option key={h} value={h}>{text(Number(h))}</option>)}</Select>
        <Button onClick={fill}>Fill the week</Button>
        <span className="ml-auto text-small num">{perWeek(value)} posts a week</span>
      </div>
      <div ref={grid} className="overflow-x-auto rounded-2xl border border-line bg-panel">
        <div className="grid min-w-[640px]" style={{ gridTemplateColumns: "48px repeat(7, minmax(0, 1fr))" }}>
          <div className="border-b border-line" />
          {DAYS.map(([d, l]) => (
            <div key={d} className="group/d flex h-10 items-center gap-2 border-b border-l border-line pl-3 pr-1">
              <span className="font-medium">{l}</span><span className="text-small text-faint num">{value.slots[d]?.length || ""}</span>
              {(value.slots[d]?.length ?? 0) > 0 && <button onClick={() => onChange({ ...value, slots: Object.fromEntries(DAYS.map(([x]) => [x, [...value.slots[d]]])) })} title={`Use ${l}'s times on every day`} aria-label={`Use ${l}'s times on every day`}
                className="ml-auto flex h-7 w-7 items-center justify-center rounded-md text-faint opacity-0 transition-opacity hover:bg-raised hover:text-text focus-visible:opacity-100 group-hover/d:opacity-100"><Copy size={13} /></button>}
            </div>
          ))}
          <div className="relative" style={{ height: 24 * H }}>{[3, 6, 9, 12, 15, 18, 21].map((h) => <span key={h} className="absolute right-2 -translate-y-1/2 text-micro text-faint num" style={{ top: h * H }}>{text(h * 60)}</span>)}</div>
          {DAYS.map(([d, l]) => (
            <div key={d} className="relative cursor-copy border-l border-line" style={{ height: 24 * H, backgroundImage: `linear-gradient(var(--line) 1px, transparent 1px)`, backgroundSize: `100% ${3 * H}px` }}
              onMouseMove={(e) => { if (!drag && e.target === e.currentTarget) setGhost({ day: d, at: at(e, e.currentTarget) }); else if (ghost) setGhost(null); }} onMouseLeave={() => setGhost(null)}
              onClick={(e) => { if (e.target === e.currentTarget) { set(d, [...(value.slots[d] ?? []), text(at(e, e.currentTarget))]); setGhost(null); } }}>
              {ghost?.day === d && <span className="pointer-events-none absolute inset-x-1 flex h-[21px] items-center gap-1 rounded-md border border-dashed border-line-strong px-1.5 text-small text-muted num" style={{ top: (ghost.at / 60) * H - 10 }}><Plus size={11} />{text(ghost.at)}</span>}
              {(value.slots[d] ?? []).map((t) => {
                const held = drag?.day === d && drag.from === t, m = held ? drag!.at : mins(t);
                return (
                  <div key={t} data-t={`${d}-${t}`} role="slider" tabIndex={0} aria-label={`${l} at ${t}`} aria-valuemin={0} aria-valuemax={1425} aria-valuenow={m} aria-valuetext={text(m)} onPointerDown={grab(d, t)} onKeyDown={key(d, t)}
                    className={clsx("group/s absolute inset-x-1 flex h-[21px] cursor-ns-resize select-none items-center rounded-md bg-sched px-1.5 text-small font-medium text-canvas num", held ? "z-20 shadow-lg" : "z-10 transition-[top] duration-200")} style={{ top: (m / 60) * H - 10 }}>
                    <span className="flex-1">{text(m)}</span>
                    <button data-x tabIndex={-1} aria-label={`Remove ${l} ${t}`} onClick={() => set(d, value.slots[d].filter((x) => x !== t))} className="opacity-0 transition-opacity group-hover/s:opacity-100 group-focus/s:opacity-100"><X size={12} /></button>
                  </div>
                );
              })}
            </div>
          ))}
        </div>
      </div>
      <p className="mt-2.5 text-small text-muted">Press an empty spot to add a time. Pull a time up or down to move it, or use the arrow keys.</p>
    </div>
  );
}

export type Arms = Record<string, { mean: number; n: number; typical?: number | null }>;
/** The part of the week the scheduler likes best so far, if a typical video there really did better than usual. */
export function bestArm(arms: Arms | undefined, usual: number | null | undefined) {
  const b = Object.entries(arms ?? {}).filter(([, a]) => a.n > 0 && a.mean > 0).sort((x, y) => y[1].mean - x[1].mean)[0];
  if (!b || b[1].typical == null || b[1].typical <= (usual ?? 0)) return null;
  return { when: `${b[0].startsWith("weekend") ? "weekends" : "weekdays"} from ${b[0].match(/(\d+)-/)?.[1]}:00`, name: b[0].replace("_", " "), views: b[1].typical, n: b[1].n };
}
export const inTheFirst = (hours = 24) => (hours === 24 ? "in the first day" : `in the first ${hours} hours`);
const block = (k: string) => { const m = k.match(/^(weekday|weekend) (\d+)-(\d+)h$/); return m ? { end: m[1] === "weekend", a: Number(m[2]), b: Number(m[3]) } : null; };

/** The next seven days of one project: booked videos where they go out, its own times still free, or how good each hour has been so far. */
export function WeekRails({ videos, slots, arms, height = 132 }: { videos: Video[]; slots?: Record<string, string[]>; arms?: Arms; height?: number }) {
  const p = zparts(Date.now() / 1000), start = zoned(p.y, p.m, p.d);
  const y = (m: number) => (m / 1440) * height;
  const top = useMemo(() => Math.max(0.01, ...Object.values(arms ?? {}).map((a) => a.mean)), [arms]);
  return (
    <div className="grid gap-1.5" style={{ gridTemplateColumns: "18px repeat(7, minmax(0, 1fr))" }}>
      <div className="relative mt-[24px]" aria-hidden>{[6, 12, 18].map((h) => <span key={h} className="absolute right-0 -translate-y-1/2 text-[10px] text-faint num" style={{ top: y(h * 60) }}>{String(h).padStart(2, "0")}</span>)}</div>
      {Array.from({ length: 7 }, (_, i) => {
        const ts = start + i * 86400 + 12 * 3600, q = zparts(ts), k = dayKey(ts), wd = q.wd.toLowerCase().slice(0, 3);
        const mine = videos.filter((v) => v.publish_at && dayKey(v.publish_at) === k);
        const busy = mine.map((v) => { const z = zparts(v.publish_at!); return z.h * 60 + z.min; });
        const now = p.h * 60 + p.min;
        const free = (slots?.[wd] ?? []).filter((t) => !busy.some((b) => Math.abs(b - mins(t)) < 20) && !(i === 0 && mins(t) < now));
        return (
          <div key={k} className="min-w-0">
            <div className="mb-1.5 truncate text-small"><span className={i === 0 ? "font-medium" : "text-muted"}>{i === 0 ? "Today" : `${q.wd} ${q.d}`}</span></div>
            <div className="relative overflow-hidden rounded-lg bg-raised/60" style={{ height, backgroundImage: "linear-gradient(var(--line) 1px, transparent 1px)", backgroundSize: `100% ${height / 4}px` }}>
              {Object.entries(arms ?? {}).map(([key, a]) => { const b = block(key); if (!b || b.end !== ["sat", "sun"].includes(wd) || a.mean <= 0.02) return null;
                return <span key={key} className="absolute inset-x-0 bg-sched" style={{ top: y(b.a * 60), height: y((b.b - b.a) * 60), opacity: 0.1 + 0.34 * (a.mean / top) }} />; })}
              {i === 0 && <span className="absolute inset-x-0 border-t border-cue" style={{ top: y(now) }} />}
              {free.map((t) => <span key={t} title={`Free: ${t}`} className="absolute inset-x-1.5 h-[5px] rounded-full border border-sched" style={{ top: y(mins(t)) - 2 }} />)}
              {mine.map((v, n) => <span key={v.id} title={`${fmtTime(v.publish_at)}: ${cleanTitle(v.title)}`} className={clsx("absolute inset-x-1 flex h-[18px] items-center gap-1 overflow-hidden rounded-[5px] pr-1 text-[10px] font-medium leading-none num", v.group === "published" ? "bg-ok text-canvas" : "bg-sched text-canvas")} style={{ top: Math.min(height - 19, Math.max(1, y(busy[n]) - 9)) }}>
                {v.has_thumb && <img src={thumbUrl(v.id)} alt="" className="h-full w-[13px] shrink-0 object-cover" />}{fmtTime(v.publish_at)}</span>)}
            </div>
          </div>
        );
      })}
    </div>
  );
}

/** What videos really got, by the part of the week they went out in. Faint: only one or two videos. */
export function BestTimes({ arms }: { arms: Arms }) {
  const list = Object.entries(arms).map(([k, a]) => ({ ...block(k)!, ...a, views: a.n ? Math.round(a.typical ?? 0) : null })).filter((x) => x.b).sort((a, b) => a.a - b.a);
  const max = Math.max(1, ...list.map((x) => x.views ?? 0));
  return (
    <div className="space-y-5">
      {[false, true].map((end) => (
        <div key={String(end)}>
          <h3 className="mb-2 text-muted">{end ? "Saturday and Sunday" : "Monday to Friday"}</h3>
          <div className="grid gap-1" style={{ gridTemplateColumns: `repeat(${list.filter((x) => x.end === end).length}, minmax(0, 1fr))` }}>
            {list.filter((x) => x.end === end).map((x) => (
              <div key={x.a} title={`${text(x.a * 60)} to ${text((x.b % 24) * 60)}: ${x.views == null ? "not tried yet" : `${x.views.toLocaleString()} views, typical of ${x.n} video${x.n === 1 ? "" : "s"}`}`} className="min-w-0 text-center">
                <div className={clsx("flex h-16 items-end overflow-hidden rounded-md", x.views == null ? "border border-dashed border-line" : "bg-raised/60")}>{x.views != null && <span className="block w-full bg-sched transition-[height] duration-500" style={{ height: `${Math.max(3, (x.views / max) * 100)}%`, opacity: x.n < 3 ? 0.5 : 1 }} />}</div>
                <div className="mt-1 text-micro text-faint num">{String(x.a).padStart(2, "0")}</div>
                <div className="truncate text-micro num @max-[720px]:hidden">{x.views == null ? "" : compact(x.views)}</div>
              </div>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}
