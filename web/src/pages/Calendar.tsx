import { ChevronLeft, ChevronRight, Film } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useCrumbs } from "../App";
import { useProject } from "../components/project";
import { PublishTabs } from "../components/publishTabs";
import { useProjects } from "../components/shell";
import { Button, IconButton, Page, PageHeader, Select, Tabs, clsx, toneDot, useAction } from "../components/ui";
import { leaveFrom } from "../components/motion";
import { api, thumbUrl, type Video } from "../lib/api";
import { useApi, useLocal } from "../lib/hooks";
import { dayKey, fmtTime, zone, zoned, zparts, cleanTitle } from "../lib/format";

type View = "month" | "week" | "day";
const MOVABLE = new Set(["approved", "scheduled", "uploaded"]);

function todayParts() { return zparts(Date.now() / 1000); }
function addDays(y: number, m: number, d: number, n: number) { const t = new Date(Date.UTC(y, m - 1, d + n)); return [t.getUTCFullYear(), t.getUTCMonth() + 1, t.getUTCDate()] as const; }
function weekday(y: number, m: number, d: number) { return (new Date(Date.UTC(y, m - 1, d)).getUTCDay() + 6) % 7; } // Mon=0

export default function CalendarPage() {
  const { pid } = useParams();
  const { project: p } = useProject();
  useCrumbs(pid ? [{ label: "Projects", to: "/projects" }, { label: p?.name ?? "…", to: `/p/${pid}` }, { label: "Calendar" }] : [{ label: "Calendar" }]);
  return (
    <>
      <PageHeader title={pid ? "Calendar" : "Everything that goes out"} description={`Planned, uploaded and published videos. Times are in ${zone()}. Drag a planned video to move it.`} actions={pid ? <PublishTabs pid={pid} at="calendar" /> : undefined} />
      <Page><CalendarView projectId={pid ? Number(pid) : undefined} /></Page>
    </>
  );
}

export function CalendarView({ projectId, compactMode }: { projectId?: number; compactMode?: boolean }) {
  const { projects } = useProjects();
  const [view, setView] = useLocal<View>("cal-view", "week");
  const t = todayParts();
  const [anchor, setAnchor] = useState<[number, number, number]>([t.y, t.m, t.d]);
  const [proj, setProj] = useState<string>(projectId ? String(projectId) : "");
  const { run } = useAction();
  const [y, m, d] = anchor;
  const range = useMemo(() => {
    if (view === "day") return { days: [anchor], start: zoned(y, m, d), end: zoned(...addDays(y, m, d, 1)) };
    if (view === "week") {
      const s = addDays(y, m, d, -weekday(y, m, d));
      const days = Array.from({ length: 7 }, (_, i) => addDays(s[0], s[1], s[2], i));
      return { days, start: zoned(...s), end: zoned(...addDays(s[0], s[1], s[2], 7)) };
    }
    const first = [y, m, 1] as const;
    const s = addDays(y, m, 1, -weekday(...first));
    const days = Array.from({ length: 42 }, (_, i) => addDays(s[0], s[1], s[2], i));
    return { days, start: zoned(...s), end: zoned(...addDays(s[0], s[1], s[2], 42)) };
  }, [view, y, m, d]); // eslint-disable-line react-hooks/exhaustive-deps
  const url = `/api/calendar?start=${range.start}&end=${range.end}${proj ? `&project=${proj}` : ""}`;
  const { data, reload } = useApi<Video[]>(url, { poll: 20000 });
  const byDay = useMemo(() => {
    const out: Record<string, Video[]> = {};
    for (const v of data ?? []) (out[dayKey(v.publish_at!)] ??= []).push(v);
    return out;
  }, [data]);
  const step = (n: number) => {
    if (view === "month") { const mm = m + n; setAnchor([y + Math.floor((mm - 1) / 12), ((mm - 1) % 12 + 12) % 12 + 1, 1]); }
    else setAnchor(addDays(y, m, d, n * (view === "week" ? 7 : 1)) as [number, number, number]);
  };
  const move = (id: number, ts: number) => run("mv", async () => { await api.patch(`/api/videos/${id}`, { publish_at: ts }); reload(); }, "Moved");
  const title = view === "month" ? new Intl.DateTimeFormat("en-GB", { month: "long", year: "numeric", timeZone: "UTC" }).format(Date.UTC(y, m - 1, 1))
    : view === "week" ? `Week of ${range.days[0][2]} ${new Intl.DateTimeFormat("en-GB", { month: "short", timeZone: "UTC" }).format(Date.UTC(range.days[0][0], range.days[0][1] - 1, 1))}`
      : new Intl.DateTimeFormat("en-GB", { weekday: "long", day: "numeric", month: "long", timeZone: "UTC" }).format(Date.UTC(y, m - 1, d));
  const key = (a: readonly [number, number, number]) => `${a[0]}-${String(a[1]).padStart(2, "0")}-${String(a[2]).padStart(2, "0")}`;
  const todayKey = key([t.y, t.m, t.d]);

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <div className="flex items-center gap-1">
          <IconButton label="Previous" onClick={() => step(-1)}><ChevronLeft size={16} /></IconButton>
          <IconButton label="Next" onClick={() => step(1)}><ChevronRight size={16} /></IconButton>
          <Button size="sm" variant="ghost" onClick={() => setAnchor([t.y, t.m, t.d])}>Today</Button>
        </div>
        <h2 key={title} className="anim-fade display text-section">{title}</h2>
        <div className="flex-1" />
        {!projectId && (
          <Select value={proj} onChange={(e) => setProj(e.target.value)} className="w-48" aria-label="Project">
            <option value="">All projects</option>{projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </Select>
        )}
        {!compactMode && <Tabs value={view} onChange={setView} items={[{ value: "month", label: "Month" }, { value: "week", label: "Week" }, { value: "day", label: "Day" }]} />}
      </div>

      <div key={`${view}${range.start}`} className="anim-fade">{view === "month" ? (
        <div className="overflow-hidden rounded-2xl border border-line">
          <div className="grid grid-cols-7 bg-panel border-b border-line text-[12px] text-muted">
            {["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((w) => <div key={w} className="px-2 h-8 flex items-center">{w}</div>)}
          </div>
          <div className="grid grid-cols-7 gap-px bg-line">
            {range.days.map((dd) => {
              const k = key(dd);
              const items = byDay[k] ?? [];
              return (
                <DropCell key={k} onDrop={(id, v) => { const p0 = zparts(v.publish_at!); move(id, zoned(dd[0], dd[1], dd[2], p0.h, p0.min)); }} items={data}
                  className={clsx("min-h-[108px] p-1.5", dd[1] === m ? "bg-panel" : "bg-canvas")}>
                  <div className={clsx("mb-1 flex h-5 w-5 items-center justify-center rounded-full text-[11px] num", k === todayKey ? "bg-cue text-canvas font-semibold" : dd[1] === m ? "text-muted" : "text-faint")}>{dd[2]}</div>
                  <div className="space-y-0.5">
                    {items.slice(0, 4).map((v) => <Chip key={v.id} v={v} />)}
                    {items.length > 4 && <div className="px-1 text-[11px] text-faint">+{items.length - 4} more</div>}
                  </div>
                </DropCell>
              );
            })}
          </div>
        </div>
      ) : (
        <TimeGrid days={range.days} byDay={byDay} todayKey={todayKey} keyOf={key} data={data} onMove={move} />
      )}</div>
      <Legend />
    </div>
  );
}

function Legend() {
  return (
    <div className="mt-3 flex flex-wrap gap-4 text-[12px] text-muted">
      {([["scheduled", "Planned or uploaded"], ["published", "Published"], ["private", "Stuck private"]] as const).map(([g, l]) => (
        <span key={g} className="flex items-center gap-1.5"><span className={clsx("h-2 w-2 rounded-full", toneDot(g))} />{l}</span>
      ))}
      <span>The bar's colour is its project</span>
    </div>
  );
}

function Chip({ v }: { v: Video }) {
  const movable = MOVABLE.has(v.group);
  return (
    <Link to={`/p/${v.project_id}/editor/${v.id}`} draggable={movable}
      onDragStart={(e) => { e.dataTransfer.setData("text/plain", String(v.id)); e.dataTransfer.effectAllowed = "move"; }}
      className={clsx("flex items-center gap-1.5 rounded-[4px] bg-raised pl-1 pr-1.5 h-6 text-[11px] hover:bg-line", movable && "cursor-grab active:cursor-grabbing")}
      title={`${fmtTime(v.publish_at)} ${cleanTitle(v.title)}`}>
      <span className="h-3.5 w-[3px] rounded-full shrink-0" style={{ background: v.project_color || "var(--faint)" }} />
      <span className={clsx("h-1.5 w-1.5 rounded-full shrink-0", toneDot(v.group))} />
      <span className="num text-muted shrink-0">{fmtTime(v.publish_at)}</span>
      <span className="truncate">{cleanTitle(v.title)}</span>
    </Link>
  );
}

/** Cards sit at their time; ones too close together slide down instead of covering each other. */
function place(items: Video[], H: number) {
  let last = -99;
  return [...items].sort((a, b) => a.publish_at! - b.publish_at!).map((v) => {
    const p = zparts(v.publish_at!);
    last = Math.max((p.h + p.min / 60) * H + 1, last + 58);
    return { v, top: last };
  });
}

function Card({ v }: { v: Video }) {
  const movable = MOVABLE.has(v.group);
  return (
    <Link to={`/p/${v.project_id}/editor/${v.id}`} draggable={movable} title={`${fmtTime(v.publish_at)} ${cleanTitle(v.title)} (${v.project_name ?? ""}, ${v.channel_key || "no channel"})`}
      onClick={(e) => leaveFrom(`v${v.id}`, e.currentTarget.querySelector("img"))}
      onDragStart={(e) => { e.dataTransfer.setData("text/plain", String(v.id)); e.dataTransfer.effectAllowed = "move"; }}
      className={clsx("frame flex h-[54px] items-stretch gap-2 overflow-hidden rounded-lg bg-raised pr-2 @max-[720px]:gap-1.5 @max-[720px]:pr-0.5", movable && "cursor-grab active:cursor-grabbing", v.group === "published" && "opacity-75 hover:opacity-100")}>
      <span className="relative w-[30px] shrink-0 overflow-hidden border-l-[3px] @max-[720px]:w-[3px]" style={{ borderColor: v.project_color || "var(--faint)" }}>
        {v.has_thumb ? <img src={thumbUrl(v.id)} alt="" loading="lazy" draggable={false} className="h-full w-full object-cover" /> : <span className="flex h-full items-center justify-center text-faint"><Film size={13} /></span>}</span>
      <span className="min-w-0 flex-1 self-center text-[11.5px] leading-tight">
        <span className="flex items-center gap-1.5 font-medium num">{fmtTime(v.publish_at)}<span className={clsx("h-1.5 w-1.5 rounded-full", toneDot(v.group))} /></span>
        <span className="line-clamp-2 text-muted">{cleanTitle(v.title)}</span>
      </span>
    </Link>
  );
}

function DropCell({ onDrop, items, className, children }: { onDrop: (id: number, v: Video) => void; items?: Video[]; className?: string; children: React.ReactNode }) {
  const [over, setOver] = useState(false);
  return (
    <div className={clsx(className, over && "outline-2 outline-cue -outline-offset-2")}
      onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
      onDrop={(e) => { e.preventDefault(); setOver(false); const id = Number(e.dataTransfer.getData("text/plain")); const v = items?.find((x) => x.id === id); if (v) onDrop(id, v); }}>
      {children}
    </div>
  );
}

function TimeGrid({ days, byDay, todayKey, keyOf, data, onMove }: {
  days: readonly (readonly [number, number, number])[]; byDay: Record<string, Video[]>; todayKey: string;
  keyOf: (a: readonly [number, number, number]) => string; data?: Video[]; onMove: (id: number, ts: number) => void;
}) {
  const [now, setNow] = useState(() => zparts(Date.now() / 1000));
  useEffect(() => { const i = setInterval(() => setNow(zparts(Date.now() / 1000)), 60000); return () => clearInterval(i); }, []);
  const H = 58, cols = `56px repeat(${days.length}, minmax(0, 1fr))`;
  const [over, setOver] = useState<{ k: string; min: number } | null>(null);
  const minuteAt = (e: React.DragEvent) => { const r = e.currentTarget.getBoundingClientRect(); return Math.max(0, Math.min(1425, Math.round((((e.clientY - r.top) / H) * 60) / 15) * 15)); };
  const hours = Array.from({ length: 24 }, (_, i) => i);
  const scroller = useRef<HTMLDivElement>(null);
  const here = days.some((d) => keyOf(d) === todayKey), opened = useRef(false);
  const at = days.flatMap((d) => (byDay[keyOf(d)] ?? []).map((v) => zparts(v.publish_at!).h));
  useEffect(() => {  // once: where most of its videos are, and as close to now as that allows
    const box = scroller.current;
    if (opened.current || !box || !data) return;
    opened.current = true;
    const span = Math.max(4, Math.floor((box.clientHeight - 60) / H)), fit = (h: number) => at.filter((x) => x >= h && x < h + span).length, aim = here ? now.h - 2 : 8;
    const start = Array.from({ length: 25 - Math.min(24, span) }, (_, h) => h).sort((x, y) => fit(y) - fit(x) || Math.abs(x - aim) - Math.abs(y - aim))[0] ?? 0;
    box.scrollTo({ top: Math.max(0, start * H - 14) });
  }, [data]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div className="relative max-h-[calc(100vh-246px)] min-h-[464px] overflow-y-auto rounded-2xl border border-line bg-panel" ref={scroller}>
      {/* the days stay on top and share the columns below them exactly, also beside a scrollbar */}
      <div className="sticky top-0 z-40 grid border-b border-line bg-panel" style={{ gridTemplateColumns: cols }}>
        <div />
        {days.map((d) => {
          const k = keyOf(d);
          return (
            <div key={k} className="flex h-11 min-w-0 items-center gap-2 border-l border-line px-2 @max-[720px]:gap-1 @max-[720px]:px-1">
              <span className="text-[12px] text-muted">{["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][weekday(...d)]}</span>
              <span className={clsx("num flex h-6 w-6 shrink-0 items-center justify-center rounded-full font-medium", k === todayKey && "bg-cue text-canvas")}>{d[2]}</span>
              <span className="num ml-auto text-[11px] text-faint @max-[720px]:hidden">{byDay[k]?.length || ""}</span>
            </div>
          );
        })}
      </div>
        <div className="grid" style={{ gridTemplateColumns: cols }}>
          <div>{hours.map((h) => <div key={h} style={{ height: H }} className="pr-2 text-right text-[11px] text-faint num -translate-y-1.5">{h ? `${String(h).padStart(2, "0")}:00` : ""}</div>)}</div>
          {days.map((d) => {
            const k = keyOf(d);
            return (
              <div key={k} data-day={k} className={clsx("relative border-l border-line transition-colors", over?.k === k && "bg-raised/40")} style={{ height: 24 * H, backgroundImage: "linear-gradient(transparent calc(100% - 1px), color-mix(in srgb, var(--line) 60%, transparent) 1px)", backgroundSize: `100% ${H}px` }}
                onDragOver={(e) => { e.preventDefault(); const min = minuteAt(e); setOver((o) => (o?.k === k && o.min === min ? o : { k, min })); }}
                onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as globalThis.Node | null)) setOver(null); }}
                onDrop={(e) => { e.preventDefault(); const min = minuteAt(e), id = Number(e.dataTransfer.getData("text/plain")); setOver(null); if (data?.some((x) => x.id === id)) onMove(id, zoned(d[0], d[1], d[2], Math.floor(min / 60), min % 60)); }}>
                {over?.k === k && <div className="pointer-events-none absolute inset-x-0 z-30 border-t-2 border-text" style={{ top: (over.min / 60) * H }}><span className="absolute left-1 top-1 rounded-md bg-text px-1.5 py-0.5 text-small font-medium text-canvas num">{String(Math.floor(over.min / 60)).padStart(2, "0")}:{String(over.min % 60).padStart(2, "0")}</span></div>}
                {k === todayKey && (
                  <div className="pointer-events-none absolute inset-x-0 z-20 flex items-center" style={{ top: (now.h + now.min / 60) * H }}>
                    <span className="-ml-1 h-2 w-2 rounded-full bg-cue" /><span className="h-px flex-1 bg-cue" />
                  </div>
                )}
                {place(byDay[k] ?? [], H).map(({ v, top }) => <div key={v.id} className="absolute inset-x-1 z-10 @max-[720px]:inset-x-0.5" style={{ top }}><Card v={v} /></div>)}
              </div>
            );
          })}
        </div>
    </div>
  );
}
