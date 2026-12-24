import { Eye, Film } from "lucide-react";
import { Link } from "react-router-dom";
import { thumbUrl, type Video } from "../lib/api";
import { cleanTitle, compact, fmtDateTime, timecode } from "../lib/format";
import { leaveFrom } from "./motion";
import { StatusDot, clsx } from "./ui";

/** Signature element: where this clip sits inside its whole source stream. */
export function SourceStrip({ start, end, total, className }: { start: number; end: number; total: number | null | undefined; className?: string }) {
  if (!total || total <= 0) return null;
  const l = Math.max(0, Math.min(100, (start / total) * 100));
  const w = Math.max(0.8, Math.min(100 - l, ((end - start) / total) * 100));
  return (
    <div className={clsx("relative h-1 w-full overflow-hidden rounded-full bg-raised", className)} title={`${timecode(start)} to ${timecode(end)} of ${timecode(total)}`}>
      <div className="absolute inset-y-0 min-w-[4px] rounded-full bg-text" style={{ left: `${l}%`, width: `${w}%` }} />
    </div>
  );
}

export function Thumb({ v, className }: { v: Pick<Video, "id" | "has_thumb" | "duration">; className?: string }) {
  return (
    <div className={clsx("relative overflow-hidden bg-raised", className)}>
      {v.has_thumb ? <img src={thumbUrl(v.id)} alt="" loading="lazy" className="h-full w-full object-cover" /> : <div className="flex h-full w-full items-center justify-center text-faint"><Film size={18} /></div>}
      {v.duration > 0 && <span className="absolute bottom-1.5 right-1.5 rounded bg-black/70 px-1 text-micro text-white num">{timecode(v.duration)}</span>}
    </div>
  );
}

/** A video as a print on the wall: the picture, its name, where it stands. What you can do with it comes up when you point at it. */
export function VideoCard({ v, to, selected, onSelect, sourceTotal, children }: {
  v: Video; to?: string; selected?: boolean; onSelect?: () => void; sourceTotal?: number | null; children?: React.ReactNode;
}) {
  const picture = (
    <span className={clsx("frame relative block overflow-hidden rounded-xl bg-raised", v.wide ? "aspect-video" : "aspect-[9/16]", selected && "shadow-[0_0_0_2px_var(--canvas),0_0_0_4px_var(--text)]")}>
      <Thumb v={v} className="h-full w-full" />
      {v.group === "processing" && v.progress != null && <span className="absolute inset-x-0 bottom-0 h-1.5 bg-black/60"><span className="bar-live block h-full bg-cue transition-[width] duration-700" style={{ width: `${Math.round(v.progress * 100)}%` }} /></span>}
    </span>
  );
  return (
    <div className={clsx("group relative min-w-0", v.wide && "col-span-2 self-start")}>
      <div className="relative">
        {to ? <Link to={to} onClick={(e) => leaveFrom(`v${v.id}`, e.currentTarget)} aria-label={cleanTitle(v.title) || "Untitled"}>{picture}</Link> : picture}
        {onSelect && <label className={clsx("absolute left-1 top-1 z-10 flex h-9 w-9 cursor-pointer items-center justify-center transition-opacity", !selected && "opacity-0 focus-within:opacity-100 group-hover:opacity-100")}>
          <input type="checkbox" aria-label={`Select ${cleanTitle(v.title)}`} checked={!!selected} onChange={onSelect} className="h-[18px] w-[18px] accent-[var(--text)]" /></label>}
        {children && <div className="absolute inset-x-1.5 bottom-1.5 z-10 flex translate-y-1 items-center gap-0.5 rounded-lg bg-black/75 p-0.5 text-white opacity-0 backdrop-blur-sm transition duration-150 focus-within:translate-y-0 focus-within:opacity-100 group-hover:translate-y-0 group-hover:opacity-100">{children}</div>}
      </div>
      {v.start != null && v.end != null && v.job_id && <SourceStrip start={v.start} end={v.end} total={sourceTotal} className="mt-2" />}
      <div className="mt-2">
        <div className="line-clamp-2 font-medium leading-snug">{to ? <Link to={to} className="hover:underline">{cleanTitle(v.title) || "Untitled"}</Link> : cleanTitle(v.title) || "Untitled"}</div>
        <div className="mt-1 flex items-center gap-2.5"><StatusDot group={v.group} className="min-w-0 truncate" />{v.views != null && <span className="flex items-center gap-1 text-micro text-muted num"><Eye size={12} />{compact(v.views)}</span>}</div>
        <div className="mt-0.5 text-micro text-faint num">{v.publish_at ? fmtDateTime(v.publish_at) : v.start != null && v.job_id ? `${timecode(v.start)} to ${timecode(v.end)}` : ""}</div>
      </div>
    </div>
  );
}
export const CARD_GRID = "grid grid-cols-[repeat(auto-fill,minmax(132px,1fr))] gap-x-4 gap-y-7";
export const cardAction = "flex h-8 flex-1 items-center justify-center rounded-md transition-colors hover:bg-white/20";
