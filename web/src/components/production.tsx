import { Film } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { thumbUrl, type Group, type Job, type Video } from "../lib/api";
import { cleanTitle, compact, dayKey, fmtTime, timecode, zparts, zoned } from "../lib/format";
import { useApi } from "../lib/hooks";
import { leaveFrom, Scribble } from "./motion";
import { useProjects } from "./shell";
import { GROUP_META, Skeleton, StatusDot, clsx, toneDot } from "./ui";

/** One video as a frame of film, in its own shape. Everything on it is read from the video. */
export function Frame({ v, className, label }: { v: Video; className?: string; label?: string }) {
  const making = v.group === "processing";
  return (
    <Link to={`/p/${v.project_id}/editor/${v.id}`} title={`${cleanTitle(v.title) || "Untitled"} (${GROUP_META[v.group]?.label})`} onClick={(e) => leaveFrom(`v${v.id}`, e.currentTarget)}
      className={clsx("frame group/f relative block shrink-0 overflow-hidden rounded-lg bg-raised", className ?? "h-24")}>
      {v.has_thumb ? <img src={thumbUrl(v.id)} alt={cleanTitle(v.title)} loading="lazy" className="h-full w-auto min-w-[54px] max-w-[172px] object-cover" />
        : <span className="flex h-full w-[54px] items-center justify-center text-faint"><Film size={16} /></span>}
      {label && <span className="absolute inset-x-0 bottom-0 bg-gradient-to-t from-black/80 to-transparent px-1.5 pb-1 pt-4 text-[11px] font-medium text-white num">{label}</span>}
      <span className={clsx("absolute right-1.5 top-1.5 h-2 w-2 rounded-full ring-2 ring-black/40", toneDot(v.group), making && "animate-pulse")} />
      {making && v.progress != null && (
        <span className="absolute inset-x-0 bottom-0 h-1 bg-black/50"><span className="bar-live block h-full bg-cue transition-[width] duration-700" style={{ width: `${Math.round(v.progress * 100)}%` }} /></span>
      )}
    </Link>
  );
}

const STAGES: { key: string; label: string; groups: Group[]; empty: string }[] = [
  { key: "make", label: "Being made", groups: ["draft", "processing"], empty: "Nothing is being made" },
  { key: "review", label: "Waiting for you", groups: ["review"], empty: "Nothing to review" },
  { key: "sched", label: "Scheduled", groups: ["approved", "scheduled", "uploaded"], empty: "Nothing scheduled" },
  { key: "live", label: "On YouTube", groups: ["published"], empty: "Nothing published yet" },
];

/** Where every video stands, left to right, from the videos' own status. */
export function ProductionLine({ project }: { project?: number }) {
  const { data } = useApi<Video[]>(`/api/videos?limit=400${project ? `&project=${project}` : ""}`, { poll: 8000 });
  const { projects } = useProjects();
  if (!data) return <div className="grid gap-8 @min-[560px]:grid-cols-2 @min-[980px]:grid-cols-4">{[0, 1, 2, 3].map((i) => <div key={i} className="border-t-2 border-line pt-3"><Skeleton className="h-7 w-32" /><div className="mt-3 flex gap-1.5">{[0, 1, 2].map((k) => <Skeleton key={k} className="h-24 w-[54px]" />)}</div></div>)}</div>;
  const base = project ? `/p/${project}` : "", odd = data.filter((v) => v.group === "failed" || v.group === "private").length;
  const cutting = projects.filter((p) => (!project || p.id === project) && p.counts.sources > 0), streams = cutting.reduce((n, p) => n + p.counts.sources, 0);
  return (
    <>
    <ol className="grid gap-x-8 gap-y-6 @min-[560px]:grid-cols-2 @min-[980px]:grid-cols-4">
      {STAGES.map((s) => {
        const items = data.filter((v) => s.groups.includes(v.group)).sort((a, b) =>
          s.key === "sched" ? (a.publish_at ?? 9e12) - (b.publish_at ?? 9e12) : s.key === "live" ? (b.publish_at ?? 0) - (a.publish_at ?? 0)
            : Number(b.group === "processing") - Number(a.group === "processing") || b.id - a.id);
        const now = items.find((v) => v.group === "processing" && v.progress != null);
        const hot = s.key === "review" && items.length > 0;
        return (
          <li key={s.key} className="min-w-0">
            <Link to={`${base}/videos?group=${s.groups.join(",")}`} className="group flex items-baseline gap-2.5 border-t-2 pt-3 transition-colors hover:border-text"
              style={{ borderColor: hot ? "var(--cue)" : items.length ? "var(--line-strong)" : "var(--line)" }}>
              <span className={clsx("display text-[28px] leading-none num", hot ? "text-cue" : !items.length && "text-faint")}>{items.length}</span>
              <span className="text-muted group-hover:text-text">{s.label}</span>
            </Link>
            <div className="run-off -mt-1 flex h-[108px] gap-1.5 overflow-hidden pt-4">
              {items.length === 0 ? <span className="pt-1 text-[12px] text-faint">{s.empty}</span>
                : items.slice(0, 6).map((v) => <Frame key={v.id} v={v} label={s.key === "live" && v.views != null ? compact(v.views) : undefined} />)}
            </div>
            {now && <p className="mt-2 flex items-center gap-2 truncate text-[12px] text-muted"><Scribble className="!w-7 text-cue" /><span className="num text-text">{Math.round(now.progress! * 100)}%</span> {now.progress_note || "working"}</p>}
            {s.key === "make" && streams > 0 && <Link to={`/p/${cutting[0].id}/generate`} className="mt-2 flex items-center gap-2 truncate text-[12px] text-muted hover:text-text"><Scribble className="!w-7 text-cue" />{streams === 1 ? "A stream is" : `${streams} streams are`} being searched for clips</Link>}
          </li>
        );
      })}
    </ol>
    {odd > 0 && <Problems n={odd} to={`${base}/videos?group=failed`} />}
    </>
  );
}

/** Videos that need a look because something went wrong, named apart from the ones ready for review. */
export const Problems = ({ n, to, word = "video" }: { n: number; to: string; word?: string }) => (
  <Link to={to} className="group mt-5 inline-flex items-center gap-2 text-small text-muted hover:text-text"><span className="h-1.5 w-1.5 rounded-full bg-bad" /><span className="underline decoration-line-strong underline-offset-4">{n} {word}{n === 1 ? " has" : "s have"} a problem</span></Link>
);

/** The next seven days as they are really booked. */
export function WeekStrip({ project }: { project?: number }) {
  const t = zparts(Date.now() / 1000);
  const start = zoned(t.y, t.m, t.d);
  const { data } = useApi<Video[]>(`/api/calendar?start=${start}&end=${start + 7 * 86400}${project ? `&project=${project}` : ""}`, { poll: 20000 });
  if (!data) return <Skeleton className="h-48 w-full rounded-2xl" />;
  const days = Array.from({ length: 7 }, (_, i) => start + i * 86400 + 3600 * 3);
  return (
    <ol className="grid grid-cols-7 gap-px overflow-hidden rounded-2xl border border-line bg-line @max-[720px]:grid-cols-1">
      {days.map((ts, i) => {
        const p = zparts(ts);
        const items = data.filter((v) => dayKey(v.publish_at!) === dayKey(ts));
        return (
          <li key={ts} className={clsx("min-h-[172px] p-3 @max-[720px]:min-h-0", i === 0 ? "bg-raised" : "bg-panel")}>
            <div className="flex items-baseline gap-1.5"><span className="display text-[17px] num">{p.d}</span><span className="text-[12px] text-muted">{i === 0 ? "Today" : p.wd}</span></div>
            <div className="mt-2.5 flex flex-wrap gap-1.5">
              {items.slice(0, 4).map((v) => <Frame key={v.id} v={v} className="h-[74px] max-w-full" label={fmtTime(v.publish_at)} />)}
              {items.length > 4 && <Link to={project ? `/p/${project}/calendar` : "/calendar"} className="self-end text-[12px] text-muted hover:text-text">{items.length - 4} more</Link>}
              {items.length === 0 && <span className="text-[12px] text-faint">Free</span>}
            </div>
          </li>
        );
      })}
    </ol>
  );
}

const JOB: Record<string, string> = { queued: "Waiting to start", download: "Downloading", style: "Learning the style", transcribe: "Listening", match: "Checking what was posted", hunt: "Looking for moments", edit: "Cutting clips", done: "Done" };

/** Each source stream as a strip of tape, with the clips that were cut from it marked where they happened. */
export function SourceTapes({ project, clips }: { project: number; clips: Video[] }) {
  const { data } = useApi<Job[]>(`/api/projects/${project}/jobs`, { poll: 5000 });
  if (!data) return <div className="space-y-6">{[0, 1].map((i) => <div key={i}><Skeleton className="h-4 w-56" /><Skeleton className="mt-2 h-9 w-full" /></div>)}</div>;
  if (!data.length) return <p className="text-muted">No streams yet. Paste a link above and Chaantra looks for the moments worth posting.</p>;
  return <ul className="space-y-7">{data.slice(0, 5).map((j) => <li key={j.id}><Tape j={j} project={project} clips={clips} /></li>)}</ul>;
}

export function Tape({ j, project, clips, tall }: { j: Job; project: number; clips: Video[]; tall?: boolean }) {
  const [over, setOver] = useState<Video | null>(null);
  const mine = clips.filter((c) => c.job_id === j.id && c.start != null).sort((a, b) => a.start! - b.start!);
  const total = j.info?.duration || 0;
  const busy = j.status === "running" || j.status === "queued";
  const [k, n] = (j.stage || "queued").split(" ");
  const at = (t: number) => Math.min(100, (t / total) * 100);
  return (
    <div onMouseLeave={() => setOver(null)}>
      <div className="flex items-baseline gap-3">
        <Link to={`/p/${project}/generate`} className="min-w-0 truncate font-medium hover:underline">{j.info?.title || j.url}</Link>
        <span className={clsx("ml-auto flex shrink-0 items-center gap-2 text-small", j.status === "failed" ? "text-bad" : busy ? "text-cue" : "text-muted")}>
          {busy && <Scribble className="!w-7" />}{j.status === "failed" ? "Failed" : busy ? `${JOB[k] ?? k}${n ? ` ${n}` : ""}` : `${j.clips} clip${j.clips === 1 ? "" : "s"}`}</span>
      </div>
      <div className="relative">
        <div className={clsx("relative mt-2 overflow-hidden rounded-lg bg-raised", tall ? "h-14" : "h-9", busy && "tape-run")}>
          {total > 0 && mine.map((c) => (
            <Link key={c.id} to={`/p/${project}/editor/${c.id}`} aria-label={`${cleanTitle(c.title)}, at ${timecode(c.start)}`} onMouseEnter={() => setOver(c)} onFocus={() => setOver(c)} onBlur={() => setOver(null)}
              className="group/m absolute inset-y-0 -mx-1 min-w-[12px] px-1" style={{ left: `${at(c.start!)}%`, width: `calc(${at(c.end! - c.start!)}% + 8px)` }}>
              <span className={clsx("block h-full min-w-[4px] rounded-[2px] transition duration-150 group-hover/m:brightness-125", toneDot(c.group), over && over.id !== c.id && "opacity-50")} />
            </Link>
          ))}
        </div>
        {over && total > 0 && (
          <div className="anim-pop pointer-events-none absolute bottom-full z-20 mb-1.5 flex w-60 gap-3 rounded-xl border border-line-strong bg-panel p-2 transition-[left] duration-200 ease-out"
            style={{ left: `clamp(0px, calc(${at(over.start!)}% - 120px), calc(100% - 240px))`, boxShadow: "var(--shadow)" }}>
            {over.has_thumb && <img src={thumbUrl(over.id)} alt="" className="h-20 w-[45px] shrink-0 rounded-md object-cover" />}
            <span className="min-w-0 text-small"><span className="line-clamp-2 font-medium">{cleanTitle(over.title) || "Untitled"}</span>
              <span className="mt-0.5 block text-muted num">{timecode(over.start)} to {timecode(over.end)}</span><StatusDot group={over.group} className="mt-0.5" /></span>
          </div>
        )}
      </div>
      {total > 0 && <div className="mt-1 flex justify-between text-micro text-faint num"><span>0:00</span><span>{timecode(total)}</span></div>}
    </div>
  );
}
