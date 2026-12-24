import { ChevronLeft, ChevronRight, Film, Youtube } from "lucide-react";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { thumbUrl, type Channel, type Video } from "../lib/api";
import { cleanTitle, fmtDateTime, fmtTime, zoned, zparts } from "../lib/format";
import { useLocal } from "../lib/hooks";
import { IconButton, Tabs, clsx } from "./ui";

export const uploading = (v: Video) => v.group === "scheduled" && v.progress_note === "Uploading to YouTube";
/** One colour and one word for how far a video is on its way out. */
export function outState(v: Video): { word: string; dot: string; ring: string } {
  if (uploading(v)) return { word: `Uploading, ${Math.round((v.progress ?? 0) * 100)}%`, dot: "bg-sched live-dot", ring: "border-sched" };
  if (v.upload_failed) return { word: "Upload failed", dot: "bg-bad", ring: "border-bad" };
  switch (v.group) {
    case "approved": return { word: "Waiting for a time", dot: "bg-line-strong", ring: "border-dashed border-line-strong" };
    case "scheduled": return { word: "Will upload", dot: "bg-sched", ring: "border-dashed border-sched" };
    case "uploaded": return { word: (v.publish_at ?? 9e12) < Date.now() / 1000 ? "Its time has come. Checking that it's public" : "On YouTube, not public yet", dot: "bg-sched", ring: "border-sched" };
    case "published": return { word: "Public", dot: "bg-ok", ring: "border-ok" };
    case "private": return { word: "Stuck private", dot: "bg-bad", ring: "border-bad" };
    default: return { word: v.group, dot: "bg-faint", ring: "border-line-strong" };
  }
}

type Scale = "3" | "7" | "14";
const DAY = 86400;

/** Every channel as a lane of time: what went out is left of the line, what comes next is right of it. */
export function Lanes({ videos, channels, sel, onSelect }: { videos: Video[]; channels: Channel[]; sel: number | null; onSelect: (v: Video | null) => void }) {
  const [scale, setScale] = useLocal<Scale>("lanes-scale", "7");
  const [now, setNow] = useState(() => Date.now() / 1000);
  const box = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(900);
  useEffect(() => { const t = setInterval(() => setNow(Date.now() / 1000), 30000); return () => clearInterval(t); }, []);
  useLayoutEffect(() => {
    const el = box.current; if (!el) return;
    const ro = new ResizeObserver(() => setW(el.clientWidth));
    ro.observe(el); setW(el.clientWidth);
    return () => ro.disconnect();
  }, []);
  const timed = useMemo(() => videos.filter((v) => v.publish_at && v.group !== "approved"), [videos]);
  const p = zparts(now), midnight = zoned(p.y, p.m, p.d);
  const last = Math.max(midnight + 7 * DAY, ...timed.map((v) => v.publish_at!));
  const back = 7, from = midnight - back * DAY, days = Math.min(60, Math.ceil((last - from) / DAY) + 1);
  const dw = Math.max(64, w / Number(scale));
  const x = useCallback((t: number) => ((t - from) / DAY) * dw, [from, dw]);
  const toNow = useCallback((smooth: boolean) => box.current?.scrollTo({ left: x(Date.now() / 1000) - box.current.clientWidth * 0.2, behavior: smooth ? "smooth" : "auto" }), [x]);
  useLayoutEffect(() => { toNow(false); }, [scale, w > 0]); // eslint-disable-line react-hooks/exhaustive-deps
  const step = (n: number) => box.current?.scrollBy({ left: n * box.current.clientWidth * 0.8, behavior: "smooth" });

  const keys = useMemo(() => [...new Set(timed.filter((v) => v.publish_at! >= from).map((v) => v.channel_key))].sort(), [timed, from]);
  const lanes = useMemo(() => keys.map((k) => {
    const rows: number[] = [];
    const items = timed.filter((v) => v.channel_key === k && v.publish_at! >= from).sort((a, b) => a.publish_at! - b.publish_at!).map((v) => {
      const width = v.wide ? 74 : 42, at = x(v.publish_at!);
      let r = rows.findIndex((end) => end + 5 <= at - width / 2);
      if (r < 0) { if (rows.length < 3) { rows.push(0); r = rows.length - 1; } else r = rows.indexOf(Math.min(...rows)); }
      rows[r] = at + width / 2;
      return { v, at, width, row: r };
    });
    return { key: k, items, rows: Math.max(1, rows.length) };
  }), [keys, timed, from, x]);
  const H = 90;
  if (!lanes.length) return null;
  return (
    <section aria-label="Upload timeline">
      <div className="mb-3 flex flex-wrap items-center gap-x-5 gap-y-2">
        <Tabs label="How much to show" value={scale} onChange={setScale} items={[{ value: "3", label: "3 days" }, { value: "7", label: "Week" }, { value: "14", label: "2 weeks" }]} />
        <span className="flex items-center"><IconButton label="Earlier" onClick={() => step(-1)}><ChevronLeft size={16} /></IconButton><IconButton label="Later" onClick={() => step(1)}><ChevronRight size={16} /></IconButton>
          <button onClick={() => toNow(true)} className="h-8 rounded-md px-2.5 text-muted transition-colors hover:bg-raised hover:text-text">Now</button></span>
        <ul className="ml-auto flex flex-wrap gap-x-4 gap-y-1 text-small text-muted">
          {[["border-dashed border-sched", "Will upload"], ["border-sched", "Uploaded, goes public then"], ["border-ok", "Public"], ["border-bad", "Problem"]].map(([c, l]) => <li key={l} className="flex items-center gap-1.5"><span className={clsx("h-3 w-2.5 rounded-[3px] border-[1.5px]", c)} />{l}</li>)}
        </ul>
      </div>
      <div className="flex overflow-hidden rounded-2xl border border-line bg-panel">
        <div className="z-10 w-[168px] shrink-0 border-r border-line @max-[760px]:w-12">
          <div className="h-10 border-b border-line" />
          {lanes.map((l) => {
            const c = channels.find((q) => q.key === l.key);
            const due = l.items.filter((i) => i.v.publish_at! > now).length;
            return (
              <div key={l.key} className="flex items-center gap-2.5 border-b border-line px-3 last:border-0 @max-[760px]:justify-center @max-[760px]:px-0" style={{ height: l.rows * H + 10 }} title={c?.title || l.key}>
                {c?.thumbnail ? <img src={c.thumbnail} alt="" className="h-8 w-8 shrink-0 rounded-full" /> : <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-raised text-faint"><Youtube size={15} /></span>}
                <span className="min-w-0 @max-[760px]:hidden"><span className="block truncate font-medium">{c?.title || l.key || "No channel"}</span><span className="block text-small text-muted">{due ? `${due} to go out` : "Nothing planned"}</span></span>
              </div>
            );
          })}
        </div>
        <div ref={box} className="relative min-w-0 flex-1 overflow-x-auto [scrollbar-width:thin]">
          <div className="relative" style={{ width: days * dw }}>
            <div className="flex h-10 border-b border-line">
              {Array.from({ length: days }, (_, i) => {
                const q = zparts(from + i * DAY + 12 * 3600), today = i === back;
                return <div key={i} className={clsx("shrink-0 truncate border-l border-line px-2 pt-2.5 text-small first:border-0", today ? "font-medium text-text" : "text-muted")} style={{ width: dw }}>{today ? "Today" : `${q.wd} ${q.d}`}</div>;
              })}
            </div>
            <div className="relative">
              {Array.from({ length: days }, (_, i) => <span key={i} className={clsx("pointer-events-none absolute inset-y-0 border-l border-line/70", i < back && "bg-canvas/40")} style={{ left: i * dw, width: dw }} />)}
              {lanes.map((l) => (
                <div key={l.key} className="relative border-b border-line last:border-0" style={{ height: l.rows * H + 10 }}>
                  {l.items.map(({ v, at, width, row }) => {
                    const s = outState(v), on = sel === v.id;
                    return (
                      <button key={v.id} onClick={() => onSelect(on ? null : v)} aria-pressed={on} title={`${fmtDateTime(v.publish_at)}: ${cleanTitle(v.title)} (${s.word})`}
                        className={clsx("group/q absolute text-center transition-[left,transform] duration-300 ease-[cubic-bezier(.2,.8,.2,1)] hover:z-20 hover:-translate-y-1", on ? "z-20 -translate-y-1" : "z-[1]")}
                        style={{ left: at - width / 2, top: 8 + row * H, width }}>
                        <span className={clsx("relative block h-[64px] overflow-hidden rounded-md border-2 bg-raised transition-shadow", s.ring, on && "shadow-[0_0_0_2px_var(--canvas),0_0_0_4px_var(--text)]", v.group === "published" && !on && "opacity-80 group-hover/q:opacity-100")}>
                          {v.has_thumb ? <img src={thumbUrl(v.id)} alt="" loading="lazy" className="h-full w-full object-cover" /> : <span className="flex h-full items-center justify-center text-faint"><Film size={14} /></span>}
                          {uploading(v) && <span className="absolute inset-x-0 bottom-0 h-1.5 bg-black/60"><span className="bar-live block h-full bg-sched transition-[width] duration-700" style={{ width: `${(v.progress ?? 0) * 100}%` }} /></span>}
                        </span>
                        <span className="mt-0.5 block text-micro leading-tight text-muted num">{fmtTime(v.publish_at)}</span>
                      </button>
                    );
                  })}
                </div>
              ))}
              <span className="pointer-events-none absolute -top-2 bottom-0 z-[2] w-px bg-cue" style={{ left: x(now) }}><span className="absolute -left-[3.5px] -top-[1px] h-2 w-2 rounded-full bg-cue" /></span>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
