import { CalendarClock, ExternalLink, Play, Undo2, Upload, X } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useCrumbs } from "../App";
import { Clip } from "../components/deck";
import { Lanes, outState, uploading } from "../components/lanes";
import { Bar, leaveFrom, Tick } from "../components/motion";
import { PublishTime } from "../components/publishTime";
import { Button, Empty, ErrorBox, IconButton, Note, Page, PageHeader, Skeleton, Tabs, clsx, useAction } from "../components/ui";
import { Thumb } from "../components/video";
import { api, type Channel, type Video } from "../lib/api";
import { useApi } from "../lib/hooks";
import { ago, cleanTitle, compact, dayKey, fmtDateTime, fmtTime, zparts } from "../lib/format";

const QUEUES = [
  ["queue", "Going out", "approved,scheduled,uploaded"], ["published", "Public", "published"], ["problems", "Problems", "private"],
] as const;
type Q = typeof QUEUES[number][0];
const failed = (v: Video) => !!v.upload_failed;
const inQueue = (v: Video, q: Q) => (q === "problems" ? v.group === "private" || failed(v) : QUEUES.find((x) => x[0] === q)![2].split(",").includes(v.group));

function dayName(ts: number): string {
  const k = dayKey(ts), t = Date.now() / 1000;
  if (k === dayKey(t)) return "Today";
  if (k === dayKey(t + 86400)) return "Tomorrow";
  if (k === dayKey(t - 86400)) return "Yesterday";
  const p = zparts(ts);
  return `${{ Mon: "Monday", Tue: "Tuesday", Wed: "Wednesday", Thu: "Thursday", Fri: "Friday", Sat: "Saturday", Sun: "Sunday" }[p.wd] ?? p.wd} ${p.d} ${["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"][p.m - 1]}`;
}

export default function Uploads() {
  useCrumbs([{ label: "Publishing", to: "/uploads" }, { label: "Uploads" }]);
  const [q, setQ] = useState<Q>("queue");
  const [sel, setSel] = useState<number | null>(null);
  const { data, error, reload } = useApi<Video[]>("/api/videos?group=approved,scheduled,uploaded,published,private&limit=1000", { poll: 5000 });
  const { data: channels } = useApi<Channel[]>("/api/channels", { poll: 60000 });
  const { data: ov } = useApi<{ scheduler: { last_seen: number | null } }>("/api/overview", { poll: 20000 });
  const { run, busy } = useAction();
  const all = useMemo(() => data ?? [], [data]);
  const list = all.filter((v) => inQueue(v, q)).sort((a, b) => (q === "published" ? (b.publish_at ?? 0) - (a.publish_at ?? 0) : (a.publish_at ?? 9e12) - (b.publish_at ?? 9e12)));
  const next = all.filter((v) => ["scheduled", "uploaded"].includes(v.group) && (v.publish_at ?? 0) > Date.now() / 1000).sort((a, b) => a.publish_at! - b.publish_at!)[0];
  const coming = all.filter((v) => ["approved", "scheduled", "uploaded"].includes(v.group)).length;
  const now = all.find(uploading);
  const last = ov?.scheduler.last_seen, live = !!last && Date.now() / 1000 - last < 40 * 60;
  const chosen = all.find((v) => v.id === sel) ?? null;
  const groups = useMemo(() => {
    const out: { name: string; items: Video[] }[] = [];
    for (const v of list.slice(0, 120)) {
      const name = v.group === "approved" && !v.publish_at ? "Waiting for a time" : v.publish_at ? dayName(v.publish_at) : "No time";
      const g = out.find((x) => x.name === name);
      if (g) g.items.push(v); else out.push({ name, items: [v] });
    }
    return out;
  }, [list]);
  return (
    <>
      <PageHeader title={!data ? "Uploads" : now ? `Uploading “${cleanTitle(now.title)}”` : coming ? `${coming} video${coming === 1 ? "" : "s"} on the way to YouTube` : "Nothing is on its way to YouTube"}
        description={next ? <>Next: “{cleanTitle(next.title)}”, {fmtDateTime(next.publish_at)}. Videos go up to two days early with their time set, so they are public on time.</> : "Approve a video in a project and it gets a time here."}
        actions={<>
          <Button icon={<CalendarClock size={15} />} loading={busy === "plan"} onClick={() => run("plan", async () => { const r = await api.post<{ planned: number }>("/api/schedule/plan"); reload(); return r; }, (r) => (r.planned ? `${r.planned} got a time` : "No approved videos were waiting for a time"))}>Plan approved videos</Button>
          <Button variant="primary" icon={<Play size={14} />} loading={busy === "run"} onClick={() => run("run", () => api.post("/api/schedule/run"), "The uploader is running. Videos that are due go up now")}>Run uploader now</Button>
        </>}>
        <p className="mt-3 flex items-center gap-2 text-small text-muted"><span className={clsx("h-1.5 w-1.5 rounded-full", live ? "bg-ok" : "bg-cue")} />{live ? `The uploader is running. Last check ${ago(last)}` : last ? `The uploader last ran ${ago(last)}. Keep Chaantra open so videos go out` : "The uploader hasn't run yet. Keep Chaantra open so videos go out"}</p>
        {now && <Bar value={now.progress ?? 0} live tone="bg-sched" className="mt-4 max-w-xl" />}
      </PageHeader>
      <Page className="space-y-10">
        {error && <ErrorBox error={error} retry={reload} />}
        {!data ? <Shape /> : <>
          <div><Lanes videos={all} channels={channels ?? []} sel={sel} onSelect={(v) => setSel(v?.id ?? null)} />
          <div className="unfold" data-open={!!chosen}><div>{chosen && <Inspector key={chosen.id} v={chosen} reload={reload} onClose={() => setSel(null)} />}</div></div></div>
          <section>
            <Tabs value={q} onChange={setQ} className="mb-6" label="Which videos" items={QUEUES.map(([k, l]) => ({ value: k, label: l, count: all.filter((v) => inQueue(v, k)).length }))} />
            {q === "problems" && list.some((v) => v.group === "private") && <div className="mb-6"><Note tone="bad">“Stuck private” means YouTube received the video but kept it private. That happens until your Google API project passes YouTube's audit. You can switch them to public in YouTube Studio.</Note></div>}
            {list.length === 0 ? <Empty title={q === "queue" ? "Nothing waiting to go out" : q === "problems" ? "No problems" : "Nothing public yet"}>{q === "queue" ? "Approve videos in a project to put them in line." : q === "problems" ? "Every upload went through." : "Videos appear here once their time has passed."}</Empty> : (
              <div className="space-y-9">{groups.map((g) => (
                <section key={g.name}>
                  <h2 className="display mb-1 text-sub">{g.name}</h2>
                  <ul className="divide-y divide-line border-y border-line">{g.items.map((v) => <Row key={v.id} v={v} reload={reload} on={sel === v.id} />)}</ul>
                </section>))}
                {list.length > 120 && <p className="text-muted">Showing the first 120. The rest are under <Link to="/videos" className="underline underline-offset-4">Videos</Link>.</p>}
              </div>
            )}
          </section>
        </>}
      </Page>
    </>
  );
}

const Shape = () => <div className="space-y-6"><Skeleton className="h-56 w-full rounded-2xl" />{[0, 1, 2, 3].map((i) => <div key={i} className="flex items-center gap-5"><Skeleton className="h-6 w-14" /><Skeleton className="h-16 w-9" /><Skeleton className="h-4 w-64" /></div>)}</div>;

/** The three doors every video goes through on its way out. */
function Doors({ v }: { v: Video }) {
  const at = v.group === "published" ? 3 : v.group === "uploaded" || v.group === "private" ? 2 : 1;
  const bad = v.group === "private" || failed(v);
  return (
    <ol className="flex items-center gap-1.5 text-small" aria-label="Progress">
      {["Approved", "On YouTube", "Public"].map((l, i) => {
        const done = i < at, wrong = bad && i === at;
        return (
          <li key={l} className="flex items-center gap-1.5">
            {i > 0 && <span className={clsx("h-px w-4", done ? "bg-text" : "bg-line-strong")} />}
            <span className={clsx("flex h-3.5 w-3.5 items-center justify-center rounded-full", done ? "bg-text text-canvas" : wrong ? "bg-bad" : i === 1 && uploading(v) ? "live-dot bg-sched" : "border border-line-strong")}>{done && <Tick size={9} />}</span>
            <span className={done ? "text-text" : wrong ? "text-bad" : "text-faint"}>{l}</span>
          </li>
        );
      })}
    </ol>
  );
}

function useMoves(v: Video, reload: () => void) {
  const { run, busy } = useAction();
  return {
    busy,
    now: () => run("now", async () => { const r = await api.post<{ said: string }>(`/api/videos/${v.id}/publish-now`); reload(); return r; }, (r) => r.said),
    back: () => run("back", async () => { await api.patch(`/api/videos/${v.id}`, { action: "unschedule" }); reload(); }, "Taken off the schedule. It's back under Ready for review"),
    studio: () => window.open(`https://studio.youtube.com/video/${v.video_id}/edit`, "_blank"),
  };
}

function Row({ v, reload, on }: { v: Video; reload: () => void; on: boolean }) {
  const m = useMoves(v, reload), s = outState(v);
  return (
    <li className={clsx("group grid items-center gap-x-5 gap-y-1 py-3 transition-colors @min-[820px]:grid-cols-[64px_minmax(0,1.4fr)_minmax(0,1fr)_auto]", on && "bg-raised/50")}>
      <span className="display text-[19px] num">{v.publish_at ? fmtTime(v.publish_at) : ""}</span>
      <Link to={`/p/${v.project_id}/editor/${v.id}`} onClick={(e) => leaveFrom(`v${v.id}`, e.currentTarget.querySelector("[data-pic]"))} className="flex min-w-0 items-center gap-4">
        <span data-pic className="block shrink-0"><Thumb v={{ ...v, duration: 0 }} className={clsx("rounded-md", v.wide ? "h-10 w-[72px]" : "h-16 w-9")} /></span>
        <span className="min-w-0"><span className="line-clamp-2 font-medium group-hover:underline">{cleanTitle(v.title)}</span>
          <span className="mt-0.5 flex items-center gap-1.5 truncate text-small text-muted"><span className="h-2 w-2 shrink-0 rounded-[2px]" style={{ background: v.project_color }} />{v.project_name}{v.channel_key ? `, ${v.channel_key}` : ""}{v.visibility !== "public" ? `, ${v.visibility}` : ""}</span></span>
      </Link>
      <span className="min-w-0"><Doors v={v} />
        <span className={clsx("mt-1 block truncate text-small", failed(v) || v.group === "private" ? "text-bad" : "text-muted")} title={v.note ?? undefined}>{uploading(v) ? s.word : v.note && !v.note.startsWith("You set") ? v.note : v.group === "published" ? `${compact(v.views)} views` : s.word}</span>
        {uploading(v) && <Bar value={v.progress ?? 0} live tone="bg-sched" className="mt-1.5" />}</span>
      <span className="flex items-center justify-end gap-1 transition-opacity @min-[820px]:opacity-0 @min-[820px]:focus-within:opacity-100 @min-[820px]:group-hover:opacity-100">
        {["approved", "scheduled"].includes(v.group) && !uploading(v) && <Button size="sm" variant="ghost" icon={<Upload size={13} />} loading={m.busy === "now"} onClick={m.now}>Upload now</Button>}
        {v.group === "scheduled" && !uploading(v) && <Button size="sm" variant="ghost" icon={<Undo2 size={13} />} loading={m.busy === "back"} onClick={m.back}>Take off</Button>}
        {v.video_id && <Button size="sm" variant="ghost" icon={<ExternalLink size={13} />} onClick={m.studio}>YouTube Studio</Button>}
      </span>
    </li>
  );
}

/** The video you picked on the line: watch it, move it, or send it now. */
function Inspector({ v, reload, onClose }: { v: Video; reload: () => void; onClose: () => void }) {
  const m = useMoves(v, reload), s = outState(v);
  return (
    <div className={clsx("mt-5 grid gap-7 rounded-2xl border border-line bg-panel p-5", v.wide ? "@min-[760px]:grid-cols-[360px_1fr]" : "grid-cols-[150px_1fr]")}>
      <Clip v={v} className={clsx("relative", v.wide ? "aspect-video" : "aspect-[9/16]")} />
      <div className="flex min-w-0 flex-col">
        <div className="flex items-start gap-3"><h3 className="display min-w-0 flex-1 text-section leading-tight">{cleanTitle(v.title)}</h3><IconButton label="Close" onClick={onClose}><X size={16} /></IconButton></div>
        <p className="mt-1 text-muted">{v.project_name}{v.channel_key ? ` on ${v.channel_key}` : ""}</p>
        <div className="mt-4"><Doors v={v} /></div>
        <p className="mt-2 flex items-center gap-2 text-small text-muted"><span className={clsx("h-1.5 w-1.5 rounded-full", s.dot)} />{s.word}{v.views != null ? `, ${compact(v.views)} views` : ""}</p>
        {uploading(v) && <Bar value={v.progress ?? 0} live tone="bg-sched" className="mt-2 max-w-sm" />}
        {v.note && <p className={clsx("mt-2 text-small", failed(v) ? "text-bad" : "text-muted")}>{v.note}</p>}
        <div className="mt-4"><span className="block text-small text-muted">{v.group === "published" ? "Went public" : "Goes public"}</span><PublishTime v={v} reload={reload} className="mt-0.5 text-lead" /></div>
        <div className="mt-auto flex flex-wrap gap-2 pt-5">
          {["approved", "scheduled"].includes(v.group) && !uploading(v) && <Button icon={<Upload size={14} />} loading={m.busy === "now"} onClick={m.now}>Upload now</Button>}
          {v.group === "scheduled" && !uploading(v) && <Button variant="ghost" icon={<Undo2 size={14} />} loading={m.busy === "back"} onClick={m.back}>Take off the schedule</Button>}
          {v.video_id && <Button icon={<ExternalLink size={14} />} onClick={m.studio}>Open in YouTube Studio</Button>}
          <Link to={`/p/${v.project_id}/editor/${v.id}`} onClick={(e) => leaveFrom(`v${v.id}`, e.currentTarget.closest(".grid")?.querySelector("[data-clip]"))}><Button variant="ghost">Open in the editor</Button></Link>
        </div>
      </div>
    </div>
  );
}
