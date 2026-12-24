import { ArrowLeft, Check, ChevronDown, CircleAlert, CircleCheck, Download, ExternalLink, Film, Pause, Play, RotateCcw, Upload, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, Navigate, useNavigate, useParams } from "react-router-dom";
import { useCrumbs } from "../App";
import { Bar, leaveFrom, Scribble, useArrive } from "../components/motion";
import { uploading } from "../components/lanes";
import { LoadingPage, ProjectGate, useProject } from "../components/project";
import { PublishTime } from "../components/publishTime";
import { StageTrack } from "../components/stages";
import { Storyboard } from "../components/storyboard";
import { Button, Empty, Field, Input, Note, Select, StatusPill, Tabs, Textarea, Toggle, clsx, toneDot, useAction } from "../components/ui";
import { Thumb } from "../components/video";
import { api, fileUrl, thumbUrl, type Check as Checkup, type Video } from "../lib/api";
import { cleanTitle, compact, timecode } from "../lib/format";
import { useApi, useLocal } from "../lib/hooks";

type Word = { start: number; end: number; word: string };
const RANK: Record<string, number> = { review: 0, failed: 1, processing: 2, draft: 3 };

export default function Editor() {
  const { pid, project: p, error } = useProject();
  const { vid } = useParams();
  const nav = useNavigate();
  const { data: list } = useApi<Video[]>(`/api/videos?project=${pid}&limit=300`, { poll: 10000 });
  const [filter, setFilter] = useLocal<"open" | "all">("editor-filter", "open");
  useCrumbs([{ label: "Projects", to: "/projects" }, { label: p?.name ?? "…", to: `/p/${pid}` }, { label: "Editor" }]);
  if (!p) return <ProjectGate error={error}><LoadingPage /></ProjectGate>;
  const items = (list ?? []).filter((v) => filter === "all" || !["published", "rejected"].includes(v.group) || String(v.id) === vid);
  if (!vid) {
    const first = [...(list ?? [])].sort((a, b) => (RANK[a.group] ?? 9) - (RANK[b.group] ?? 9) || b.id - a.id)[0];
    return !list ? <LoadingPage /> : first ? <Navigate to={`/p/${pid}/editor/${first.id}`} replace /> : <Empty icon={<Film size={28} />} title="No videos yet" action={<Link to={`/p/${pid}`}><Button>Back to the project</Button></Link>}>{p.kind === "story" ? "Make a video" : "Cut some clips"} and it opens here.</Empty>;
  }
  const wide = items.some((v) => v.wide);
  return (
    <div className="@container flex h-[calc(100vh-64px)] min-h-[560px]">
      <aside aria-label="Videos in this project" className={clsx("hidden shrink-0 flex-col border-r border-line @min-[860px]:flex", wide ? "w-[128px]" : "w-[92px]")}>
        <Link to={`/p/${pid}/videos`} className="flex h-12 shrink-0 items-center gap-1.5 px-3.5 text-small text-muted hover:text-text"><ArrowLeft size={14} />{p.kind === "story" ? "Videos" : "Clips"}</Link>
        <ul className="min-h-0 flex-1 space-y-2.5 overflow-y-auto px-3.5 pb-3 [scrollbar-width:none]">
          {items.map((v) => (
            <li key={v.id}><button onClick={(e) => { leaveFrom(`v${v.id}`, e.currentTarget); nav(`/p/${pid}/editor/${v.id}`); }} title={cleanTitle(v.title) || "Untitled"} aria-label={cleanTitle(v.title) || "Untitled"} aria-current={String(v.id) === vid ? "true" : undefined}
              className={clsx("relative block w-full overflow-hidden rounded-lg border-2 transition-[border-color,opacity] duration-200", String(v.id) === vid ? "border-text" : "border-transparent opacity-65 hover:opacity-100")}>
              <Thumb v={{ ...v, duration: 0 }} className={v.wide ? "aspect-video" : "aspect-[9/16]"} />
              <span className={clsx("absolute right-1.5 top-1.5 h-2 w-2 rounded-full ring-2 ring-black/40", toneDot(v.group), v.group === "processing" && "live-dot")} />
            </button></li>
          ))}
        </ul>
        <button onClick={() => setFilter(filter === "all" ? "open" : "all")} className="h-10 shrink-0 border-t border-line text-small text-muted hover:text-text">{filter === "all" ? "Only open ones" : "Show all"}</button>
      </aside>
      <EditorBody key={vid} id={Number(vid)} />
    </div>
  );
}

function EditorBody({ id }: { id: number }) {
  const { data: v, error, reload } = useApi<Video>(`/api/videos/${id}`, { poll: 4000 });
  const { data: tr } = useApi<{ words: Word[] }>(`/api/videos/${id}/transcript`);
  const { project } = useProject();
  const { run, busy } = useAction();
  const [mode, setMode] = useState<"render" | "source">("render");
  const player = useRef<HTMLVideoElement>(null);
  const stage = useArrive<HTMLDivElement>(`v${id}`, !!v);
  const [range, setRange] = useState<[number, number] | null>(null);
  const [text, setText] = useState<{ title: string; description: string; tags: string; visibility: string } | null>(null);
  const [look, setLook] = useState<Record<string, unknown>>({});
  const [tab, setTab] = useState<"details" | "look" | "checks">("details");
  useEffect(() => {
    if (v && !text) setText({ title: v.title, description: v.description, tags: v.tags.join(", "), visibility: v.visibility });
    if (v && !range && v.start != null && v.end != null) setRange([v.start, v.end]);
  }, [v]); // eslint-disable-line react-hooks/exhaustive-deps
  if (error) return <div className="flex-1"><Empty title="This video isn't here" action={<Link to={project ? `/p/${project.id}/videos` : "/videos"}><Button>All videos</Button></Link>}>{error}</Empty></div>;
  if (!v || !text) return <div className="flex flex-1 items-center justify-center text-muted"><Scribble className="!h-5 !w-16" /></div>;
  const recut = !!v.source?.available;
  const edit = { ...(project?.edit ?? {}), ...look } as Record<string, unknown>;
  const dirtyText = text.title !== v.title || text.description !== v.description || text.tags !== v.tags.join(", ") || text.visibility !== v.visibility;
  const dirtyCut = !!range && (Math.abs(range[0] - (v.start ?? 0)) > 0.05 || Math.abs(range[1] - (v.end ?? 0)) > 0.05);
  const dirtyLook = Object.keys(look).length > 0;
  const rendering = v.group === "processing", sending = uploading(v);
  const wide = !!v.wide, drawn = (v.script?.drawn ?? 0) > 0, bad = v.checks.filter((c) => !c.ok);
  const saveText = () => run("save", async () => {
    await api.patch(`/api/videos/${id}`, { title: text.title, description: text.description, visibility: text.visibility, tags: text.tags.split(",").map((t) => t.trim()).filter(Boolean) });
    reload();
  }, v.video_id ? "Saved, and changed on YouTube" : "Saved");
  const render = () => run("render", async () => { await api.post(`/api/videos/${id}/render`, { start: range?.[0], end: range?.[1], ...look }); setLook({}); reload(); }, "Making the new cut. It updates here when it's done");
  const act = (action: string, said: string) => run(action, async () => { await api.patch(`/api/videos/${id}`, { action }); reload(); }, said);
  const shape = wide ? "aspect-video w-full max-h-full" : "aspect-[9/16] h-full max-w-full";
  return (
    <div className="flex min-w-0 flex-1 flex-col">
      <header className="flex min-h-14 flex-wrap items-center gap-x-3 gap-y-2 border-b border-line px-5 py-2">
        <h1 className="display min-w-0 max-w-[52ch] truncate text-sub">{cleanTitle(v.title) || "Untitled"}</h1>{sending ? <span className="flex items-center gap-2 text-small text-muted"><span className="live-dot h-2 w-2 rounded-full bg-sched" />Uploading, {Math.round((v.progress ?? 0) * 100)}%</span> : <StatusPill group={v.group} />}
        <span className="ml-auto flex flex-wrap items-center gap-2">
          {recut && <Tabs label="Which version" value={mode} onChange={setMode} items={[{ value: "render", label: "Finished clip" }, { value: "source", label: "From the stream" }]} />}
          {v.has_file && <a href={`${fileUrl(id)}?download=true`} className="flex h-9 items-center gap-1.5 rounded-lg px-3 font-medium text-muted transition-colors hover:bg-raised hover:text-text"><Download size={15} /><span className="@max-[1100px]:sr-only">Download</span></a>}
          {v.video_id && <a href={`https://youtube.com/${wide ? "watch?v=" : "shorts/"}${v.video_id}`} target="_blank" rel="noreferrer" className="flex h-9 items-center gap-1.5 rounded-lg px-3 font-medium text-muted transition-colors hover:bg-raised hover:text-text"><ExternalLink size={15} />On YouTube</a>}
          {["review", "approved", "scheduled"].includes(v.group) && !sending && <Button icon={<Upload size={14} />} loading={busy === "now"} onClick={() => run("now", async () => { const r = await api.post<{ said: string }>(`/api/videos/${id}/publish-now`); reload(); return r; }, (r) => r.said)}>Upload now</Button>}
          {v.group === "review" && <><Button variant="danger" icon={<X size={15} />} loading={busy === "reject"} onClick={() => act("reject", "Rejected")}>Reject</Button><Button variant="primary" icon={<Check size={15} />} loading={busy === "approve"} onClick={() => act("approve", "Approved and scheduled")}>Approve</Button></>}
        </span>
      </header>
      <div className="flex min-h-0 flex-1">
        <div className="flex min-w-0 flex-1 flex-col">
          <div className="flex min-h-0 flex-1 items-center justify-center bg-[color-mix(in_srgb,var(--canvas),black_28%)] p-5">
            <div ref={stage} className={clsx("relative flex items-center justify-center overflow-hidden rounded-xl", mode === "render" || !recut ? shape : "h-full")}>
              {rendering ? <>
                {v.has_thumb && <img src={thumbUrl(id)} alt="" className="absolute inset-0 h-full w-full object-cover opacity-30" />}
                <div className="relative w-64 text-center"><Scribble className="mx-auto !h-6 !w-20 text-cue" />{v.progress != null && <div className="display mt-3 text-[40px] leading-none num">{Math.round(v.progress * 100)}%</div>}<p className="mt-1.5 text-muted">{v.progress_note || "Making it"}</p></div></>
                : mode === "source" && recut && range ? <SourcePlayer jobId={v.source!.job_id} range={range} />
                  : v.has_file ? <video ref={player} key={`${id}-${v.end}-${v.status}`} src={`${fileUrl(id)}?t=${v.end}-${v.status}`} poster={v.has_thumb ? thumbUrl(id) : undefined} controls className="h-full w-full bg-black" />
                    : v.video_id ? <iframe title={v.title} src={`https://www.youtube.com/embed/${v.video_id}`} className="h-full w-full" allowFullScreen />
                      : v.has_thumb ? <img src={thumbUrl(id)} alt="" className="h-full w-full object-cover" /> : <p className="text-muted">No video file yet.</p>}
            </div>
          </div>
          <div className="max-h-[46%] shrink-0 overflow-y-auto border-t border-line bg-panel">
            {recut && range && v.source?.duration ? <Timeline total={v.source.duration} range={range} setRange={setRange} words={tr?.words ?? []} peak={v.peak} />
              : drawn ? <Storyboard id={id} player={player} locked={!!v.video_id || rendering} reload={reload} wide={wide} />
                : v.script ? <div className="px-5 py-4"><StageTrack v={v} /></div>
                  : <p className="px-5 py-4 text-muted">{v.job_id ? "The stream this clip came from is no longer on this computer, so it can't be cut again. Its text and publishing can still change." : "This video came in finished, so it can't be cut here. Its text and publishing can still change."}</p>}
          </div>
        </div>
        <aside className="flex w-[330px] shrink-0 flex-col border-l border-line bg-panel @max-[900px]:w-[280px]">
          <div className={clsx("px-5 pt-4", !recut && !v.checks.length ? "hidden" : "pb-1")}><Tabs label="Panel" value={tab} onChange={setTab} className="w-full" items={[{ value: "details", label: "Details" }, ...(recut ? [{ value: "look" as const, label: "Look" }] : []), ...(v.checks.length ? [{ value: "checks" as const, label: bad.length ? `Checks, ${bad.length} to see` : "Checks" }] : [])]} /></div>
          <div className="min-h-0 flex-1 overflow-y-auto px-5 pb-24 pt-4">
            {tab === "details" && <div key="d" className="anim-fade space-y-4">
              {sending && <div className="rounded-xl bg-raised/60 px-3 py-3"><div className="flex justify-between"><span>Going to YouTube</span><span className="text-muted num">{Math.round((v.progress ?? 0) * 100)}%</span></div><Bar value={v.progress ?? 0} live tone="bg-sched" className="mt-2" /><p className="mt-2 text-small text-muted">Its text and time can be changed as soon as it's up.</p></div>}
              {(v.publish_at || v.group === "approved") && <div className="flex items-center justify-between rounded-xl bg-raised/60 px-3 py-2"><span className="text-muted">{v.group === "published" ? "Went public" : "Goes public"}</span><PublishTime v={v} reload={reload} /></div>}
              {v.views != null && <dl className="grid grid-cols-3 gap-3 rounded-xl bg-raised/60 px-3 py-2.5">{([["views", v.views], ["likes", v.likes], ["comments", v.comments]] as const).map(([l, n]) => <div key={l}><dd className="display text-sub leading-tight num">{compact(n)}</dd><dt className="text-small text-muted">{l}</dt></div>)}</dl>}
              {v.note && <Note tone={v.group === "failed" ? "bad" : "muted"}>{v.note}</Note>}
              <Field label="Title" hint={`${text.title.length} of 100`}><Input value={text.title} maxLength={100} onChange={(e) => setText({ ...text, title: e.target.value })} /></Field>
              <Field label="Description"><Textarea rows={5} value={text.description} onChange={(e) => setText({ ...text, description: e.target.value })} /></Field>
              <Field label="Tags" hint="Put a comma between them"><Input value={text.tags} onChange={(e) => setText({ ...text, tags: e.target.value })} /></Field>
              <Field label="Who can see it" hint={text.visibility === "public" ? "Goes public at its time." : "Uploaded, but not public."}>
                <Select value={text.visibility} onChange={(e) => setText({ ...text, visibility: e.target.value })}><option value="public">Public at its time</option><option value="unlisted">Unlisted</option><option value="private">Private</option></Select></Field>
              <p className="text-small text-faint">Made for kids: no</p>
            </div>}
            {tab === "look" && recut && <div key="l" className="anim-fade space-y-5">
              <Field label="Layout"><Select value={String(edit.layout ?? "auto")} onChange={(e) => setLook({ ...look, layout: e.target.value })}>
                <option value="auto">Auto, as learned</option><option value="blur_fill">Blurred background</option><option value="face_crop">Follows the face</option><option value="split">Facecam on top</option><option value="center_crop">Centre crop</option></Select></Field>
              <Toggle checked={edit.captions !== false} onChange={(c) => setLook({ ...look, captions: c })} label="Word-by-word captions" />
              <Field label={`Caption height, ${Math.round(Number(edit.caption_y ?? project?.style?.caption_y ?? 0.7) * 100)}% down`}>
                <input type="range" min={0.3} max={0.9} step={0.01} value={Number(edit.caption_y ?? project?.style?.caption_y ?? 0.7)} onChange={(e) => setLook({ ...look, caption_y: Number(e.target.value) })} className="w-full accent-[var(--text)]" /></Field>
              <Field label="Words in one caption"><Select value={String(edit.words_per_caption ?? 3)} onChange={(e) => setLook({ ...look, words_per_caption: Number(e.target.value) })}>{[1, 2, 3, 4, 5].map((n) => <option key={n}>{n}</option>)}</Select></Field>
              <Field label="Punch zoom on the best moment"><Select value={String(edit.punch_zoom ?? "auto")} onChange={(e) => setLook({ ...look, punch_zoom: e.target.value })}><option value="auto">Auto, as learned</option><option value="on">On</option><option value="off">Off</option></Select></Field>
            </div>}
            {tab === "checks" && <Checked key="c" checks={v.checks} />}
          </div>
          <Dock show={dirtyText || dirtyCut || dirtyLook}>
            {(dirtyCut || dirtyLook) && <><p className="mb-2 text-small text-muted num">{dirtyCut && range ? `New cut: ${timecode(range[0])} to ${timecode(range[1])}, ${Math.round(range[1] - range[0])} s` : "The look has changed"}</p>
              <Button variant="primary" className="w-full" disabled={rendering} loading={busy === "render"} onClick={render} icon={<RotateCcw size={14} />}>Make the new cut</Button></>}
            {dirtyText && <Button variant={dirtyCut || dirtyLook ? "secondary" : "primary"} className={clsx("w-full", (dirtyCut || dirtyLook) && "mt-2")} loading={busy === "save"} onClick={saveText}>Save details</Button>}
          </Dock>
        </aside>
      </div>
    </div>
  );
}

/** Buttons that come up only when there is something to save. */
function Dock({ show, children }: { show: boolean; children: React.ReactNode }) {
  return <div className="unfold shrink-0" data-open={show}><div><div className="border-t border-line bg-panel p-4">{children}</div></div></div>;
}

const CHECKS: Record<string, string> = {
  resolution: "Picture size", "frame rate": "Frame rate", length: "Length", audio: "Has sound", loudness: "Loudness", silence: "No long silences", "black frames": "No black frames",
  sharpness: "Sharp picture", "clean edges": "Starts and ends cleanly", hook: "Talks from the start", "not a duplicate": "Not a repeat", "voice glitches": "Voice glitches", produce: "Making it",
};

/** What Chaantra checked by itself. One line when all is well; what isn't comes first. */
function Checked({ checks }: { checks: Checkup[] }) {
  const bad = checks.filter((c) => !c.ok);
  const [open, setOpen] = useState(bad.length === 0);
  const row = (c: Checkup) => (
    <li key={c.name} className="flex gap-2.5">
      {c.ok ? <CircleCheck size={15} className="mt-[2px] shrink-0 text-ok" /> : <CircleAlert size={15} className={clsx("mt-[2px] shrink-0", c.hard ? "text-bad" : "text-cue")} />}
      <span className="min-w-0"><span className="block">{CHECKS[c.name] ?? c.name}</span><span className="block break-words text-small text-muted">{c.detail}</span></span>
    </li>
  );
  return (
    <div className="anim-fade space-y-5">
      {bad.length === 0 ? <p className="display text-sub">All {checks.length} checks passed</p> : <ul className="space-y-3">{bad.map(row)}</ul>}
      {checks.some((c) => c.ok) && <div>{bad.length > 0 && <button onClick={() => setOpen(!open)} aria-expanded={open} className="mb-3 flex items-center gap-1 text-small text-muted hover:text-text">{open ? "Hide what passed" : `${checks.length - bad.length} passed`} <ChevronDown size={13} className={clsx("transition-transform", open && "rotate-180")} /></button>}
        <div className="unfold" data-open={open}><div><ul className="space-y-3">{checks.filter((c) => c.ok).map(row)}</ul></div></div></div>}
    </div>
  );
}

function SourcePlayer({ jobId, range }: { jobId: number; range: [number, number] }) {
  const ref = useRef<HTMLVideoElement>(null);
  const [playing, setPlaying] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.currentTime = range[0];
    const t = () => { if (el.currentTime >= range[1]) { el.currentTime = range[0]; } };
    el.addEventListener("timeupdate", t);
    return () => el.removeEventListener("timeupdate", t);
  }, [range]);
  return (
    <div className="flex h-full flex-col items-center gap-3">
      <video ref={ref} src={`/api/jobs/${jobId}/source#t=${range[0]}`} className="min-h-0 max-w-full flex-1 rounded-xl bg-black" onPlay={() => setPlaying(true)} onPause={() => setPlaying(false)} />
      <Button size="sm" icon={playing ? <Pause size={14} /> : <Play size={14} />} onClick={() => { const el = ref.current!; if (el.paused) el.play(); else el.pause(); }}>{playing ? "Pause" : "Play this cut from the stream"}</Button>
    </div>
  );
}

/** Where the clip sits in the stream: pull the edges, or press a word to start there. */
function Timeline({ total, range, setRange, words, peak }: { total: number; range: [number, number]; setRange: (r: [number, number]) => void; words: Word[]; peak: number | null }) {
  const ref = useRef<HTMLDivElement>(null);
  const first = useRef(range);
  const pad = Math.max(15, (range[1] - range[0]) * 0.6);
  const [w0, w1] = useMemo(() => [Math.max(0, range[0] - pad), Math.min(total, range[1] + pad)], []); // eslint-disable-line react-hooks/exhaustive-deps
  const x = (t: number) => ((t - w0) / (w1 - w0)) * 100;
  const drag = (which: 0 | 1) => (e: React.PointerEvent) => {
    e.preventDefault();
    const el = ref.current!;
    const move = (ev: PointerEvent) => {
      const r = el.getBoundingClientRect();
      const t = w0 + Math.max(0, Math.min(1, (ev.clientX - r.left) / r.width)) * (w1 - w0);
      const n: [number, number] = which === 0 ? [Math.min(t, range[1] - 3), range[1]] : [range[0], Math.max(t, range[0] + 3)];
      setRange([Math.round(n[0] * 10) / 10, Math.round(n[1] * 10) / 10]);
    };
    const up = () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); };
    window.addEventListener("pointermove", move); window.addEventListener("pointerup", up);
  };
  const ticks: number[] = [];
  const step = (w1 - w0) > 120 ? 30 : (w1 - w0) > 60 ? 10 : 5;
  for (let t = Math.ceil(w0 / step) * step; t <= w1; t += step) ticks.push(t);
  const snap = (t: number, which: 0 | 1) => setRange(which === 0 ? [Math.min(t, range[1] - 3), range[1]] : [range[0], Math.max(t, range[0] + 3)]);
  const moved = Math.abs(range[0] - first.current[0]) > 0.05 || Math.abs(range[1] - first.current[1]) > 0.05;
  return (
    <div className="select-none px-5 pb-5 pt-3.5">
      <div className="mb-3 flex flex-wrap items-baseline gap-x-4 gap-y-1">
        <h3 className="display text-sub num">{timecode(range[0])} to {timecode(range[1])}</h3><span className="text-small text-muted num">{Math.round(range[1] - range[0])} seconds</span>
        {moved && <button onClick={() => setRange(first.current)} className="text-small text-muted underline decoration-line-strong underline-offset-4 hover:text-text">Back to the old cut</button>}
        <span className="ml-auto text-small text-muted">Pull the edges. Press a word to start there, right-click one to end there</span>
      </div>
      <div ref={ref} className="relative">
        <div className="relative h-5">{ticks.map((t) => <span key={t} className="absolute top-0 -translate-x-1/2 text-micro text-faint num" style={{ left: `${x(t)}%` }}>{timecode(t)}</span>)}</div>
        <div className="relative h-14 overflow-hidden rounded-lg bg-raised">
          <div className="absolute inset-y-0 bg-text/15" style={{ left: `${x(range[0])}%`, width: `${x(range[1]) - x(range[0])}%` }} />
          {peak != null && peak >= w0 && peak <= w1 && <div className="absolute inset-y-0 w-[2px] bg-cue" style={{ left: `${x(peak)}%` }} title="The best moment"><span className="absolute left-1.5 top-1 whitespace-nowrap text-micro text-cue">best moment</span></div>}
          {[0, 1].map((i) => (
            <div key={i} role="slider" aria-label={i ? "End" : "Start"} aria-valuemin={0} aria-valuemax={Math.round(total)} aria-valuenow={range[i]} aria-valuetext={timecode(range[i])} tabIndex={0}
              onKeyDown={(e) => { if (e.key === "ArrowLeft" || e.key === "ArrowRight") { e.preventDefault(); const d = e.key === "ArrowLeft" ? -0.5 : 0.5; snap(range[i] + d, i as 0 | 1); } }} onPointerDown={drag(i as 0 | 1)}
              className="group/h absolute inset-y-0 z-10 flex w-5 -translate-x-1/2 cursor-ew-resize touch-none items-center justify-center" style={{ left: `${x(range[i])}%` }}>
              <span className="h-full w-[5px] rounded-full bg-text transition-[width] group-hover/h:w-[7px]" />
            </div>
          ))}
        </div>
        <div className="relative mt-1.5 h-7 overflow-hidden">
          {words.filter((w) => w.end > w0 && w.start < w1).map((w, i) => (
            <button key={i} title={w.word} onClick={() => snap(w.start, 0)} onContextMenu={(e) => { e.preventDefault(); snap(w.end, 1); }}
              className={clsx("absolute top-1 h-5 truncate rounded-[4px] px-0.5 text-left text-[10px] transition-colors", w.start >= range[0] && w.end <= range[1] ? "bg-text/15 text-text hover:bg-text/30" : "bg-line/60 text-faint hover:text-text")}
              style={{ left: `${x(w.start)}%`, width: `${Math.max(0.4, x(w.end) - x(w.start))}%` }}>{w.word}</button>
          ))}
        </div>
      </div>
    </div>
  );
}
