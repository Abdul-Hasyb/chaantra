import { ArrowDownRight, ArrowUpRight } from "lucide-react";
import { useLayoutEffect, useMemo, useRef, useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { thumbUrl } from "../lib/api";
import { cleanTitle, compact, fmtDateTime, zparts } from "../lib/format";
import { clsx } from "./ui";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

// One series per chart (never two y-scales). Series colour = --sched; text stays in text tokens.
const axis = { stroke: "var(--faint)", fontSize: 11, tickLine: false, axisLine: false } as const;

function Tip({ active, payload, label, unit, labelFmt }: { active?: boolean; payload?: { value: number }[]; label?: string | number; unit: string; labelFmt?: (l: string | number) => string }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-md border border-line bg-panel px-2.5 py-1.5 text-[12px]" style={{ boxShadow: "var(--shadow)" }}>
      <div className="text-muted">{labelFmt ? labelFmt(label!) : label}</div>
      <div className="font-medium num">{payload[0].value.toLocaleString()} {unit}</div>
    </div>
  );
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export function BarSeries<T extends Record<string, any>>({ data, x, y, unit, height = 220, xFmt, labelFmt, highlight }: {
  data: T[]; x: keyof T & string; y: keyof T & string; unit: string; height?: number;
  xFmt?: (v: string | number) => string; labelFmt?: (v: string | number) => string; highlight?: (row: T) => boolean;
}) {
  return (
    <div style={{ height }} role="img" aria-label={`${y} by ${x}`}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 6, right: 4, bottom: 0, left: -4 }} barCategoryGap={2}>
          <CartesianGrid vertical={false} stroke="var(--line)" />
          <XAxis dataKey={x as string} {...axis} tickFormatter={xFmt} interval="preserveStartEnd" minTickGap={16} />
          <YAxis {...axis} width={48} allowDecimals={false} tickFormatter={(v) => (v >= 1000 ? `${Math.round(v / 100) / 10}k` : v)} />
          <Tooltip cursor={{ fill: "var(--raised)" }} content={<Tip unit={unit} labelFmt={labelFmt ?? xFmt} />} />
          <Bar dataKey={y as string} radius={[4, 4, 0, 0]} maxBarSize={28} isAnimationActive={false}
            shape={(props: unknown) => {
              const p = props as { x: number; y: number; width: number; height: number; payload: T };
              const hot = highlight?.(p.payload);
              return <rect x={p.x} y={p.y} width={p.width} height={Math.max(0, p.height)} rx={Math.min(4, p.width / 2)} fill={hot ? "var(--text)" : "var(--sched)"} />;
            }} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

/** The difference from the time before, in words and a small arrow. Never shown when there is nothing to compare with. */
export function Change({ now, was, className }: { now: number | null | undefined; was: number | null | undefined; className?: string }) {
  if (now == null || was == null || was === 0) return null;
  if (now === was) return <span className={clsx("text-muted", className)}>The same as before</span>;
  const up = now > was, pct = Math.round((Math.abs(now - was) / was) * 100), times = now / was;
  // from 1 to 4 is not "300% more", and "1281% more" is easier as "14 times as many"
  const said = was < 10 ? <span className="text-muted">{up ? "More" : "Less"} than before</span> : times >= 3 ? <><span className="num">{Math.round(times)} times</span> <span className="text-muted">as many as before</span></> : <><span className="num">{Math.max(1, pct)}%</span> <span className="text-muted">{up ? "more" : "less"} than before</span></>;
  return <span className={clsx("inline-flex items-center gap-1", up ? "text-ok" : "text-bad", className)}>{up ? <ArrowUpRight size={14} /> : <ArrowDownRight size={14} />}{said}</span>;
}

export type Dot = { id: number; title: string; publish_at: number; views: number; day1: number | null; project_id: number; has_thumb: boolean; wide: boolean };
const nice = (m: number) => { const p = 10 ** Math.floor(Math.log10(Math.max(1, m))); return [1, 1.2, 1.6, 2, 2.4, 3, 4, 5, 6, 8, 10].map((k) => k * p).find((x) => x >= m) ?? m; };

/** Every video as one bar, in the order it went out, so hits, misses and the direction are all in one picture. */
export function EveryVideo({ list, typical, onOpen }: { list: Dot[]; typical: number | null; onOpen: (d: Dot, el: Element | null) => void }) {
  const box = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(900);
  const [over, setOver] = useState<number | null>(null);
  useLayoutEffect(() => { const el = box.current!; const ro = new ResizeObserver(() => setW(el.clientWidth)); ro.observe(el); setW(el.clientWidth); return () => ro.disconnect(); }, []);
  const H = 230, L = 46, R = typical != null && list.length > 2 ? 58 : 0, n = list.length, max = nice(Math.max(1, ...list.map((d) => d.views)) * 1.04), step = (w - L - R) / Math.max(n, 1), bw = Math.max(2, Math.min(34, step - 2));
  const x = (i: number) => L + step * i + (step - bw) / 2, h = (v: number) => (v / max) * H;
  const best = list.reduce((b, d, i) => (d.views > (list[b]?.views ?? -1) ? i : b), 0);
  const marks = useMemo(() => { // a date where there is room for one
    const out: number[] = []; let last = -99;
    list.forEach((_, i) => { if (x(i) - last > 74) { out.push(i); last = x(i); } });
    return out;
  }, [list, w]); // eslint-disable-line react-hooks/exhaustive-deps
  const at = (e: React.MouseEvent) => { const r = box.current!.getBoundingClientRect(); const i = Math.floor((e.clientX - r.left - L) / step); setOver(i >= 0 && i < n ? i : null); };
  const d = over != null ? list[over] : null;
  return (
    <div ref={box} className="relative select-none" style={{ height: H + 26 }} onMouseMove={at} onMouseLeave={() => setOver(null)} role="group" aria-label={`Views of ${n} videos in the order they went out`}>
      {[0, 0.5, 1].map((t) => <span key={t} className="pointer-events-none absolute border-t border-line" style={{ left: L, right: R, top: H - t * H }}><span className="absolute -left-[46px] -top-2 w-10 text-right text-micro text-faint num">{compact(Math.round(t * max))}</span></span>)}
      {list.map((v, i) => (
        <button key={v.id} onClick={(e) => onOpen(v, e.currentTarget)} onFocus={() => setOver(i)} onBlur={() => setOver(null)} aria-label={`${cleanTitle(v.title)}, ${v.views.toLocaleString()} views, ${fmtDateTime(v.publish_at)}`}
          className={clsx("absolute rounded-t-[4px] transition-[height,left,width,opacity] duration-500 ease-[cubic-bezier(.2,.8,.2,1)]", over == null || over === i ? "opacity-100" : "opacity-45", over === i ? "bg-text" : "bg-sched")} style={{ left: x(i), width: bw, height: Math.max(2, h(v.views)), bottom: 26 }} />
      ))}
      {n > 0 && <span className="pointer-events-none absolute -translate-x-1/2 text-small font-medium num" style={{ left: Math.min(w - 24, Math.max(L + 18, x(best) + bw / 2)), bottom: 26 + h(list[best].views) + 3 }}>{compact(list[best].views)}</span>}
      {typical != null && n > 2 && <span className="pointer-events-none absolute border-t border-dashed border-text/70" style={{ left: L, right: R - 6, bottom: 26 + h(typical) }}><span className="absolute left-full top-0 ml-1.5 -translate-y-1/2 text-small leading-tight"><span className="block text-muted">typical</span><span className="num">{compact(typical)}</span></span></span>}
      {marks.map((i) => { const p = zparts(list[i].publish_at); return <span key={i} className="pointer-events-none absolute bottom-0 -translate-x-1/2 whitespace-nowrap text-micro text-faint num" style={{ left: Math.min(w - 20, x(i) + bw / 2) }}>{p.d} {MONTHS[p.m - 1]}</span>; })}
      {d && (
        <div className="anim-fade pointer-events-none absolute z-20 flex w-[270px] gap-3 rounded-xl border border-line-strong bg-panel p-2.5" style={{ left: Math.min(Math.max(0, x(over!) - 135), w - 270), bottom: 26 + Math.min(h(d.views) + 26, H - 40), boxShadow: "var(--shadow)" }}>
          {d.has_thumb && <img src={thumbUrl(d.id)} alt="" className={clsx("shrink-0 rounded-md object-cover", d.wide ? "h-12 w-[84px]" : "h-[84px] w-[47px]")} />}
          <span className="min-w-0"><span className="line-clamp-2 font-medium">{cleanTitle(d.title)}</span><span className="mt-0.5 block text-small text-muted num">{fmtDateTime(d.publish_at)}</span>
            <span className="mt-1 block num"><b className="font-semibold">{d.views.toLocaleString()}</b> views{d.day1 != null && <span className="block text-small text-muted">about {compact(Math.round(d.day1))} in its first day</span>}</span></span>
        </div>
      )}
    </div>
  );
}

/** When posts did well: seven days down, the hours across. Darker is quieter, brighter got more views. */
export function WeekHeat({ cells }: { cells: { day: number; hour: number; videos: number; views: number }[] }) {
  const [over, setOver] = useState<string | null>(null);
  const grid = useMemo(() => {
    const g = new Map<string, { videos: number; views: number }>();
    for (const c of cells) { const k = `${c.day}-${Math.floor(c.hour / 2)}`, e = g.get(k) ?? { videos: 0, views: 0 }; e.videos += c.videos; e.views += c.views; g.set(k, e); }
    return g;
  }, [cells]);
  const top = Math.max(1, ...[...grid.values()].map((c) => c.views / c.videos));
  const days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"], hh = (h: number) => `${String(h % 24).padStart(2, "0")}:00`;
  const o = over ? grid.get(over) : null, [od, oh] = (over ?? "0-0").split("-").map(Number);
  return (
    <div>
      <div className="grid gap-1" style={{ gridTemplateColumns: "34px repeat(12, minmax(0, 1fr))" }} onMouseLeave={() => setOver(null)}>
        {days.map((d, i) => [
          <span key={d} className="self-center text-small text-muted">{d.slice(0, 3)}</span>,
          ...Array.from({ length: 12 }, (_, b) => {
            const k = `${i}-${b}`, c = grid.get(k);
            return <span key={k} onMouseEnter={() => setOver(k)} className="relative block h-8 overflow-hidden rounded-[5px] bg-raised/50" aria-label={c ? `${d} ${hh(b * 2)}: ${c.videos} videos, ${Math.round(c.views / c.videos)} views on average` : undefined}>
              {c && <span className={clsx("absolute inset-0 rounded-[5px] bg-sched transition-shadow", over === k && "shadow-[inset_0_0_0_2px_var(--text)]")} style={{ opacity: 0.18 + 0.82 * (c.views / c.videos / top) }} />}</span>;
          })])}
        <span />{Array.from({ length: 12 }, (_, b) => <span key={b} className="text-center text-micro text-faint num">{String(b * 2).padStart(2, "0")}</span>)}
      </div>
      <p className="mt-3 h-5 text-small text-muted num">{over ? o ? `${days[od]}, ${hh(oh * 2)} to ${hh(oh * 2 + 2)}: ${Math.round(o.views / o.videos).toLocaleString()} views on average, ${o.videos} video${o.videos === 1 ? "" : "s"}` : `${days[od]}, ${hh(oh * 2)} to ${hh(oh * 2 + 2)}: nothing posted yet` : "Point at a square to see it. Few videos in a square means it's a rough guess."}</p>
    </div>
  );
}
