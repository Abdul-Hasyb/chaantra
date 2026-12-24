import { Check, ChevronDown, Download, ExternalLink, Pencil, Play, Scissors, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useCrumbs } from "../App";
import { leaveFrom, Scribble, Tick } from "../components/motion";
import { Tape } from "../components/production";
import { LoadingPage, ProjectGate, useProject } from "../components/project";
import { Button, Input, Modal, Page, PageHeader, Skeleton, Tabs, Textarea, clsx, useAction } from "../components/ui";
import { CARD_GRID, cardAction, VideoCard } from "../components/video";
import { api, fileUrl, type Job, type Video } from "../lib/api";
import { useApi } from "../lib/hooks";
import { ago, cleanTitle, timecode } from "../lib/format";
import { Section } from "./Overview";

const STAGES = [["download", "Download"], ["style", "Learn style"], ["transcribe", "Listen"], ["match", "Skip posted"], ["hunt", "Find moments"], ["edit", "Cut clips"], ["done", "Done"]] as const;
const LAYOUT: Record<string, string> = { auto: "as learned from your samples", blur_fill: "with a blurred background", face_crop: "following the face", split: "with the facecam on top", center_crop: "cropped to the centre" };

function stageIndex(j: Job) {
  if (j.status === "done") return STAGES.length - 1;
  return STAGES.findIndex(([k]) => k === (j.stage || "queued").split(" ")[0]);
}

/** The steps a stream goes through, filling up as they are really done. */
export function JobProgress({ j }: { j: Job }) {
  const at = stageIndex(j), bad = j.status === "failed";
  return (
    <ol className="flex" aria-label="Steps">{STAGES.map(([k, l], n) => {
      const done = n < at || j.status === "done", here = n === Math.max(at, 0) && j.status !== "done";
      return (
        <li key={k} aria-current={here ? "step" : undefined} className="min-w-0 flex-1 pr-1">
          <span className="flex items-center"><span className={clsx("flex h-5 w-5 shrink-0 items-center justify-center rounded-full", done ? "bg-text text-canvas" : here ? (bad ? "bg-bad" : "bg-cue") : "border border-line-strong")}>{done ? <Tick /> : here && !bad ? <span className="live-dot h-2 w-2 rounded-full bg-canvas" /> : null}</span>
            {n < STAGES.length - 1 && <span className={clsx("ml-1 h-[2px] flex-1 rounded-full", n < at ? "bg-text" : "bg-line-strong")} />}</span>
          <span className={clsx("mt-1.5 block truncate text-small", here ? "font-medium text-text" : done ? "text-muted" : "text-faint")}>{l}{k === "edit" && here && j.stage?.includes(" ") ? ` ${j.stage.slice(5)}` : ""}</span>
        </li>
      );
    })}</ol>
  );
}

export default function ClipGenerator() {
  const { pid, project: p, error } = useProject();
  useCrumbs([{ label: "Projects", to: "/projects" }, { label: p?.name ?? "…", to: `/p/${pid}` }, { label: "Cut clips" }]);
  const { data: jobs, reload } = useApi<Job[]>(p && p.kind !== "story" ? `/api/projects/${pid}/jobs` : null, { poll: 4000 });
  const { data: clips, reload: again } = useApi<Video[]>(p && p.kind !== "story" ? `/api/videos?project=${pid}&limit=500` : null, { poll: 5000 });
  const [open, setOpen] = useState<number | null | undefined>(undefined);
  useEffect(() => { if (jobs?.length && open === undefined) setOpen(jobs[0].id); }, [jobs, open]);
  const posted = (clips ?? []).some((v) => ["published", "uploaded", "scheduled"].includes(v.group));
  const [urls, setUrls] = useState("");
  const [mode, setMode] = useState<"whole" | "after_last" | "time">("whole");
  const [hms, setHms] = useState("00:00:00");
  const { run, busy } = useAction();
  if (!p) return <ProjectGate error={error}><LoadingPage /></ProjectGate>;
  if (p.kind === "story") return <><PageHeader title="This project makes videos from scripts" description="Clips are cut in a clipping project, so each style keeps its own channel and schedule." />
    <Page><div className="flex gap-2"><Link to={`/p/${p.id}/studio`}><Button variant="primary">Make a video</Button></Link><Link to="/projects/new"><Button>Create a clipping project</Button></Link></div></Page></>;
  const start = () => {
    let st: string | number | null = null;
    if (mode === "after_last") st = "after_last";
    if (mode === "time") { const [h, m, s] = hms.split(":").map(Number); st = (h || 0) * 3600 + (m || 0) * 60 + (s || 0); }
    run("go", async () => { const r = await api.post<{ jobs: number[] }>(`/api/projects/${pid}/jobs`, { urls, start: st }); setUrls(""); setOpen(r.jobs[0]); reload(); }, "Started. It downloads the video, then looks for moments");
  };
  const busyJob = jobs?.find((j) => j.status === "running" || j.status === "queued");
  return (
    <>
      <PageHeader title={busyJob ? <>Working on “{busyJob.info?.title ?? "your stream"}”</> : "Cut clips from a stream"} description="Chaantra listens to the whole stream, finds the moments that look like your best Shorts, and cuts them in your style." />
      <Page className="space-y-14">
        <section>
          <form onSubmit={(e) => { e.preventDefault(); if (urls.trim()) start(); }} className="ask overflow-hidden rounded-2xl border border-line-strong bg-panel">
            <Textarea value={urls} onChange={(e) => setUrls(e.target.value)} rows={2} aria-label="Links" placeholder={"Paste a YouTube or Twitch link\nOne on each line, or a file on this computer"}
              className="min-h-[76px] !resize-none !rounded-none !border-0 !bg-transparent !px-5 !pt-4 !text-[17px]" />
            <div className="flex flex-wrap items-center gap-3 px-4 pb-4">
              <Tabs label="Where to start" value={mode} onChange={setMode} items={[{ value: "whole", label: "Whole video" }, ...(posted ? [{ value: "after_last" as const, label: "After my last posted Short" }] : []), { value: "time", label: "From a time" }]} />
              {mode === "time" && <Input value={hms} onChange={(e) => setHms(e.target.value)} className="anim-fade w-28 text-center num" aria-label="Start time, hours, minutes and seconds" />}
              <Button type="submit" variant="primary" className="ml-auto !h-10 !px-5" icon={<Scissors size={15} />} loading={busy === "go"} disabled={!urls.trim()}>Find clips</Button>
            </div>
          </form>
          <p className="mt-3 px-1 text-small text-muted">{mode === "after_last" ? "It finds every Short you already posted inside the video, never cuts them again, and starts after the newest one. " : ""}Upright 9:16 clips, {LAYOUT[String(p.edit?.layout ?? "auto")] ?? String(p.edit?.layout)}, {p.edit?.captions === false ? "without captions" : "with word-by-word captions"}. <Link to={`/p/${p.id}/settings`} className="underline decoration-line-strong underline-offset-4 hover:text-text">Change this</Link>. Only clip streams whose owner gave you permission.</p>
        </section>
        {!jobs ? <div className="space-y-6">{[0, 1].map((i) => <Skeleton key={i} className="h-16 w-full" />)}</div>
          : jobs.length === 0 ? <section className="rounded-2xl border border-dashed border-line-strong px-8 py-12 text-center"><h2 className="display text-section">Your first stream goes here</h2><p className="mx-auto mt-2 max-w-[56ch] text-muted">A stream of several hours takes a while. You can leave this page or close the window, it keeps going in the tray.</p></section>
            : <Section title={`${jobs.length} stream${jobs.length === 1 ? "" : "s"}`}>
              <ul className="space-y-9">{jobs.map((j) => {
                const on = open === j.id;
                return (
                  <li key={j.id}>
                    <Tape j={j} project={pid} clips={clips ?? []} tall={on} />
                    <button onClick={() => setOpen(on ? null : j.id)} aria-expanded={on} className="mt-1 flex items-center gap-1.5 text-small text-muted hover:text-text">{on ? "Hide its clips" : `Show its clips`}<ChevronDown size={13} className={clsx("transition-transform", on && "rotate-180")} /><span className="ml-2 text-faint">added {ago(j.created)}</span></button>
                    <div className="unfold" data-open={on}><div>{on && <JobDetail job={j} clips={(clips ?? []).filter((c) => c.job_id === j.id)} reload={() => { again(); reload(); }} />}</div></div>
                  </li>
                );
              })}</ul>
            </Section>}
      </Page>
    </>
  );
}

function JobDetail({ job, clips, reload }: { job: Job; clips: Video[]; reload: () => void }) {
  const mine = [...clips].sort((a, b) => (a.start ?? 0) - (b.start ?? 0));
  const nav = useNavigate();
  const [err, setErr] = useState(false);
  const [preview, setPreview] = useState<Video | null>(null);
  const [sel, setSel] = useState<Set<number>>(new Set());
  const { run, busy } = useAction();
  const act = (id: number, action: string, msg: string) => run(`${action}${id}`, async () => { await api.patch(`/api/videos/${id}`, { action }); reload(); }, msg);
  const review = mine.filter((c) => c.group === "review");
  const working = job.status === "running" || job.status === "queued";
  return (
    <div className="space-y-6 pb-4 pt-5">
      {(working || job.status === "failed") && <JobProgress j={job} />}
      {job.status === "failed" && job.error && (
        <div><p className="max-w-[80ch]">{job.why}</p>
          <Button className="my-3" loading={busy === "again"} onClick={() => run("again", async () => { await api.post(`/api/jobs/${job.id}/retry`); reload(); }, "Going on with it. What was already done is kept")}>Try again</Button>
          <button onClick={() => setErr(!err)} aria-expanded={err} className="flex items-center gap-1 text-small text-muted hover:text-text"><ChevronDown size={14} className={clsx("transition-transform", err && "rotate-180")} />Technical details</button>
          <div className="unfold" data-open={err}><div><pre className="mt-2 max-h-56 overflow-auto whitespace-pre-wrap rounded-xl bg-raised p-4 font-mono text-micro">{job.error.slice(-2500)}</pre></div></div></div>
      )}
      <div className="flex min-h-9 flex-wrap items-center gap-x-4 gap-y-2 text-muted">
        {job.info?.uploader && <span>From {job.info.uploader}</span>}
        {job.options?.start && <span>{job.options.start === "after_last" ? "Continuing after your last posted Short" : `Starting at ${timecode(Number(job.options.start))}`}</span>}
        {job.url.startsWith("http") && <a href={job.url} target="_blank" rel="noreferrer" className="flex items-center gap-1.5 hover:text-text"><ExternalLink size={13} />Open the stream</a>}
        <span className="ml-auto flex gap-2">
          {review.length > 0 && sel.size === 0 && <Button size="sm" onClick={() => setSel(new Set(review.map((c) => c.id)))}>Select the {review.length} ready</Button>}
          {sel.size > 0 && <><Button size="sm" variant="ghost" onClick={() => setSel(new Set())}>Clear</Button><Button size="sm" variant="primary" loading={busy === "bulk"} onClick={() => run("bulk", async () => { await api.post("/api/videos/bulk", { ids: [...sel], action: "approve" }); setSel(new Set()); reload(); }, "Approved and scheduled")}>Approve {sel.size}</Button></>}
        </span>
      </div>
      {mine.length === 0 ? <p className="flex items-center gap-3 text-muted">{working && <Scribble className="text-cue" />}{job.status === "done" ? "No moment was strong enough in this one." : job.status === "failed" ? "It stopped before any clip was cut." : "Clips show up here as they are cut."}</p> : (
        <div className={CARD_GRID}>{mine.map((c) => (
          <VideoCard key={c.id} v={c} to={`/p/${c.project_id}/editor/${c.id}`} sourceTotal={job.info?.duration} selected={sel.has(c.id)}
            onSelect={c.group === "review" ? () => setSel((s) => { const n = new Set(s); if (n.has(c.id)) n.delete(c.id); else n.add(c.id); return n; }) : undefined}>
            <button onClick={() => setPreview(c)} aria-label="Watch" title="Watch" className={cardAction}><Play size={14} /></button>
            <button onClick={(e) => { leaveFrom(`v${c.id}`, e.currentTarget.closest(".group")?.querySelector(".frame")); nav(`/p/${c.project_id}/editor/${c.id}`); }} aria-label="Edit" title="Edit" className={cardAction}><Pencil size={14} /></button>
            {c.has_file && <a href={`${fileUrl(c.id)}?download=true`} aria-label="Download" title="Download" className={cardAction}><Download size={14} /></a>}
            {["review", "failed", "approved", "scheduled"].includes(c.group) && <button onClick={() => act(c.id, "reject", "Rejected")} title="Reject" aria-label="Reject" className={cardAction}><Trash2 size={14} /></button>}
            {c.group === "review" && <button onClick={() => act(c.id, "approve", "Approved and scheduled")} title="Approve" aria-label="Approve" className={clsx(cardAction, "bg-white text-black hover:!bg-white/85")}><Check size={15} /></button>}
          </VideoCard>))}</div>
      )}
      <Modal open={!!preview} onClose={() => setPreview(null)} wide title={cleanTitle(preview?.title) || "Clip"}
        footer={preview?.group === "review" ? <><Button variant="danger" onClick={() => { act(preview.id, "reject", "Rejected"); setPreview(null); }}>Reject</Button><Button variant="primary" icon={<Check size={14} />} onClick={() => { act(preview.id, "approve", "Approved and scheduled"); setPreview(null); }}>Approve</Button></> : undefined}>
        {preview && <PreviewBody v={preview} />}
      </Modal>
    </div>
  );
}

export function PreviewBody({ v }: { v: Video }) {
  return (
    <div className="flex gap-6">
      {v.has_file ? <video src={fileUrl(v.id)} controls autoPlay className="aspect-[9/16] h-[56vh] rounded-xl bg-black" />
        : v.video_id ? <iframe title={v.title} src={`https://www.youtube.com/embed/${v.video_id}`} className="aspect-[9/16] h-[56vh] rounded-xl" allowFullScreen />
          : <p className="text-muted">No video file.</p>}
      <div className="min-w-0 flex-1 space-y-4">
        {v.start != null && v.job_id && <div><div className="text-small text-muted">In the stream</div><div className="num">{timecode(v.start)} to {timecode(v.end)}</div></div>}
        {v.moment_type && <div><div className="text-small text-muted">Kind of moment</div><div className="first-letter:uppercase">{v.moment_type.replace("_", " ")}</div></div>}
        {v.transcript && <div><div className="text-small text-muted">What's said</div><div className="leading-relaxed">{v.transcript}</div></div>}
        <ul className="space-y-1 text-small">{v.checks.map((c) => <li key={c.name} className={clsx(c.ok ? "text-muted" : c.hard ? "text-bad" : "text-cue")}>{c.ok ? "Good" : c.hard ? "Problem" : "Look at"}: {c.name}, {c.detail}</li>)}</ul>
      </div>
    </div>
  );
}
