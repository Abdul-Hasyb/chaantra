import { Film, FolderOpen, RefreshCw, ScanSearch, Trash2 } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { Link, useParams } from "react-router-dom";
import { useCrumbs } from "../App";
import { Backgrounds, TryScene, YourStickman } from "../components/characters";
import { Drop } from "../components/desk";
import { LookPicker } from "../components/looks";
import { Scribble } from "../components/motion";
import { LoadingPage, ProjectGate, useProject } from "../components/project";
import { Tile, useProjects } from "../components/shell";
import { Button, Empty, Modal, Page, PageHeader, Select, Skeleton, Textarea, clsx, useAction } from "../components/ui";
import { api, type Project, type Sample, type Style } from "../lib/api";
import { useApi } from "../lib/hooks";
import { Section } from "./Overview";

export default function References() {
  const { pid } = useParams();
  const { project: p, error, reload } = useProject();
  if (!pid) return <Library />;
  if (!p) return <ProjectGate error={error}><LoadingPage /></ProjectGate>;
  return p.drawn ? <CharactersAndLook p={p} reload={reload} /> : <StylePage p={p} reload={reload} />;
}

const LAYOUT: Record<string, string> = { auto: "Auto", blur_fill: "Blurred background", face_crop: "Follows the face", split: "Facecam on top", center_crop: "Centre crop" };

/** What was learned, drawn as one clip: how long, where the peak lands, how often it cuts, where the captions sit. */
export function StylePicture({ s, empty }: { s?: Style | null; empty: ReactNode }) {
  if (!s?.n_refs) return <div className="max-w-[70ch] text-lead text-muted">{empty}</div>;
  const len = Math.max(1, s.duration_median ?? 30), cuts = Math.max(0, Math.round(((s.cuts_per_min ?? 0) * len) / 60)), peak = Math.min(1, Math.max(0, s.peak_position ?? 0.5));
  const facts: [string, string][] = [
    ["Length", `about ${Math.round(len)} s${s.duration_p25 && s.duration_p75 ? `, most between ${Math.round(s.duration_p25)} and ${Math.round(s.duration_p75)} s` : ""}`],
    ["Best moment", `lands ${Math.round(peak * 100)}% of the way in`], ["Pace", `${Math.round(s.cuts_per_min ?? 0)} cuts a minute${s.words_per_sec ? `, ${s.words_per_sec.toFixed(1)} words a second` : ""}`],
    ["Picture", `${LAYOUT[s.layout ?? ""] ?? (s.layout ?? "").replace("_", " ")}${s.punch_zoom ? ", with punch zooms" : ""}`],
    ["Captions", s.has_captions ? `on${s.caption_y ? `, ${Math.round(s.caption_y * 100)}% down the screen` : ""}` : "off"],
    ...(s.hook_speech_share != null ? [["Opening", `${Math.round(s.hook_speech_share * 100)}% start talking right away`] as [string, string]] : [])];
  return (
    <div className="grid gap-x-12 gap-y-7 @min-[760px]:grid-cols-[auto_minmax(0,1fr)]">
      <div className="relative mx-auto h-[230px] w-[130px] overflow-hidden rounded-xl bg-raised" aria-hidden>
        {s.layout === "split" ? <><span className="absolute inset-x-0 top-0 h-[38%] bg-line-strong" /><span className="absolute inset-x-0 bottom-0 top-[38%] bg-line" /></> : s.layout === "blur_fill" ? <span className="absolute inset-x-0 top-[34%] h-[32%] bg-line-strong" /> : <span className="absolute left-1/2 top-[30%] h-16 w-16 -translate-x-1/2 rounded-full bg-line-strong" />}
        {s.has_captions && <span className="absolute inset-x-4 flex justify-center gap-1" style={{ top: `${Math.round((s.caption_y ?? 0.7) * 100)}%` }}><span className="h-2.5 w-8 rounded-sm bg-text" /><span className="h-2.5 w-6 rounded-sm bg-text" /></span>}
      </div>
      <div className="min-w-0">
        <div className="relative h-10 overflow-hidden rounded-lg bg-raised" title={`One typical clip of ${Math.round(len)} seconds`}>
          {Array.from({ length: Math.min(60, cuts) }, (_, i) => <span key={i} className="absolute inset-y-0 w-px bg-canvas" style={{ left: `${((i + 1) / (cuts + 1)) * 100}%` }} />)}
          <span className="absolute inset-y-0 w-1.5 rounded-sm bg-text" style={{ left: `calc(${peak * 100}% - 3px)` }} />
        </div>
        <div className="relative mt-1 h-4 text-micro text-faint num"><span>0 s</span><span className="absolute right-0">{Math.round(len)} s</span><span className="absolute -translate-x-1/2 whitespace-nowrap text-muted" style={{ left: `${Math.min(88, Math.max(12, peak * 100))}%` }}>best moment</span></div>
        <dl className="mt-5 grid gap-x-10 gap-y-3 @min-[900px]:grid-cols-2">{facts.map(([k, v]) => <div key={k} className="flex gap-3"><dt className="w-24 shrink-0 text-muted">{k}</dt><dd>{v}</dd></div>)}</dl>
        {!!s.keywords?.length && <p className="mt-5 text-small leading-relaxed text-muted">They talk about {s.keywords.slice(0, 16).join(", ")}.</p>}
      </div>
    </div>
  );
}

function StylePage({ p, reload }: { p: Project; reload: () => void }) {
  useCrumbs([{ label: "Projects", to: "/projects" }, { label: p.name, to: `/p/${p.id}` }, { label: "Style" }]);
  const n = p.style?.n_refs ?? 0, ready = p.samples_ready ?? 0;
  const { run, busy } = useAction();
  const [asked, setAsked] = useState(false);  // the program needs a moment before it says so itself
  useEffect(() => { if (asked) { const t = setTimeout(() => setAsked(false), 25000); return () => clearTimeout(t); } }, [asked]);
  const studying = !!p.learning || asked;
  const study = () => run("rl", async () => { await api.post(`/api/projects/${p.id}/relearn`); setAsked(true); reload(); }, "Studying the videos. You can leave this page");
  return (
    <>
      <PageHeader title={studying ? "Studying your videos" : n ? `Style learned from ${n} video${n === 1 ? "" : "s"}` : ready ? `${ready} video${ready === 1 ? " is" : "s are"} ready to study` : "Show it the style you want"} description="It learns the moments, the pace, the layout and the captions of the videos you add. It never copies their footage."
        actions={studying ? <span className="flex h-9 items-center gap-2.5 text-muted" role="status"><Scribble className="text-cue" />Looking and listening</span> : n ? <Button icon={<RefreshCw size={14} />} loading={busy === "rl"} onClick={study}>Learn again</Button> : ready ? <Button variant="primary" icon={<ScanSearch size={15} />} loading={busy === "rl"} onClick={study}>Study them now</Button> : undefined} />
      <Page className="space-y-14"><StylePicture s={p.style} empty={studying ? <>It watches each video and listens to every word, so {ready > 20 ? `${ready} videos take a while` : "this takes a few minutes"}. The result shows up here by itself. <Link to="/activity" className="underline decoration-line-strong underline-offset-4 hover:text-text">See what it is doing</Link></> : ready ? "Nothing learned from them yet. Press Study them now, and new clips follow their length, pace, layout and captions." : "Nothing learned yet. Add a few videos below and Chaantra studies them by itself."} /><Samples p={p} reload={reload} /></Page>
    </>
  );
}

function CharactersAndLook({ p, reload }: { p: Project; reload: () => void }) {
  useCrumbs([{ label: "Projects", to: "/projects" }, { label: p.name, to: `/p/${p.id}` }, { label: "Characters and look" }]);
  const [look, setLook] = useState("");
  return (
    <>
      <PageHeader title="Characters and look" description="Your stickman tells the story. Everyone and everything else is drawn for each scene, in the look you choose here." />
      <Page className="space-y-16">
        <Section title="How it is drawn"><LookPicker pid={p.id} onPick={setLook} /></Section>
        <Section title="Your stickman"><YourStickman p={p} /></Section>
        <Section title="Try a scene"><TryScene p={p} stamp={look} /></Section>
        <div className="grid gap-x-14 gap-y-12 @min-[860px]:grid-cols-2">
          <Section title="Everyone else"><p className="max-w-[60ch] text-lead leading-relaxed text-muted">They are drawn for you and never have a face. Each side of a story has its own clothes and flag, so you can always tell them apart. Prophets and the best-known Companions are never drawn; other honoured people are a calm dark silhouette.</p></Section>
          <Section title="Your own backgrounds"><p className="-mt-2 mb-4 text-muted">Optional. Scenes set in that place use your picture instead of a drawn one.</p><Backgrounds p={p} /></Section>
        </div>
        <Samples p={p} reload={reload} title="Videos whose pace it learned" intro="These teach it length and pace. To copy how a video is drawn, use the link box above." />
      </Page>
    </>
  );
}

/** The videos a style is learned from: add them by link, by file or from a folder. */
function Samples({ p, reload, title = "The videos it learns from", intro }: { p: Project; reload: () => void; title?: string; intro?: string }) {
  const { data, reload: again } = useApi<Sample[]>(`/api/projects/${p.id}/samples`, { poll: 5000 });
  const [links, setLinks] = useState("");
  const [preview, setPreview] = useState<Sample | null>(null);
  const { run, busy } = useAction();
  const upload = (files: File[]) => {
    const fd = new FormData();
    files.forEach((f) => fd.append("files", f));
    run("up", async () => { await api.post(`/api/projects/${p.id}/samples/upload`, fd); again(); }, `${files.length} added. Studying ${files.length === 1 ? "it" : "them"} now`);
  };
  const ready = data?.filter((s) => s.status === "ready").length ?? 0, bad = data?.filter((s) => s.status === "failed") ?? [];
  return (
    <Section title={title}>
      <p className="-mt-2 mb-5 text-muted">{intro ? `${intro} ` : ""}{data ? data.length ? `${ready} of ${data.length} ready.${ready < 5 ? " Five to twenty works best." : ""}` : "Add 5 to 20 videos you would be proud to post." : ""}</p>
      <div className="grid gap-4 @min-[820px]:grid-cols-2">
        <form className="flex flex-col gap-2" onSubmit={(e) => { e.preventDefault(); run("add", async () => { const r = await api.post<{ added: number }>(`/api/projects/${p.id}/samples`, { links }); setLinks(""); again(); return r; }, (r) => (r.added ? `${r.added} added. Downloading` : "Those links were already here")); }}>
          <Textarea rows={3} value={links} onChange={(e) => setLinks(e.target.value)} placeholder={"Paste links, one on each line\nYouTube, Shorts or Instagram reels"} aria-label="Links" className="flex-1" />
          <Button type="submit" className="self-start" variant="primary" disabled={!links.trim()} loading={busy === "add"}>Add links</Button>
        </form>
        <div className="flex flex-col gap-2">
          <Drop accept="video/*" multiple busy={busy === "up"} label="Drop video files here, or press to choose" hint="They are copied into this project's folder" onFiles={upload} className="flex-1" />
          <div className="flex gap-1"><Button variant="ghost" icon={<FolderOpen size={14} />} onClick={() => run("open", () => api.post(`/api/projects/${p.id}/open-folder?sub=samples`))}>Open the folder</Button>
            <Button variant="ghost" icon={<ScanSearch size={14} />} loading={busy === "scan"} onClick={() => run("scan", async () => { const r = await api.post<{ added: number }>(`/api/projects/${p.id}/samples/scan`); again(); return r; }, (r) => (r.added ? `${r.added} new found` : "Nothing new in the folder"))}>Look for new files</Button></div>
        </div>
      </div>
      {!data ? <div className="mt-7 grid grid-cols-4 gap-3 @min-[760px]:grid-cols-8">{Array.from({ length: 8 }, (_, i) => <Skeleton key={i} className="aspect-[9/16] rounded-lg" />)}</div> : data.length > 0 && (
        <ul className="mt-7 grid grid-cols-3 gap-x-3 gap-y-4 @min-[560px]:grid-cols-5 @min-[900px]:grid-cols-8">{data.map((s) => (
          <li key={s.id} className="group relative">
            <button onClick={() => s.status === "ready" && setPreview(s)} title={s.error || s.title || s.url || ""} className="frame relative block aspect-[9/16] w-full overflow-hidden rounded-lg bg-raised">
              {s.has_thumb ? <img src={`/api/samples/${s.id}/thumb`} alt="" loading="lazy" className="h-full w-full object-cover" /> : <span className="absolute inset-0 flex items-center justify-center text-faint">{s.status === "ready" || s.status === "failed" ? <Film size={16} /> : <Scribble className="text-cue" />}</span>}
              {s.status !== "ready" && <span className={clsx("absolute inset-x-0 bottom-0 px-2 py-1 text-left text-micro font-medium", s.status === "failed" ? "bg-bad text-canvas" : "bg-black/70 text-white")}>{s.status === "failed" ? "Failed" : "Downloading"}</span>}
            </button>
            <button aria-label={`Remove ${s.title || "this video"}`} title="Remove" onClick={() => run(`d${s.id}`, async () => { await api.del(`/api/samples/${s.id}`); again(); reload(); }, "Removed")}
              className="absolute right-1.5 top-1.5 flex h-7 w-7 items-center justify-center rounded-lg bg-black/65 text-white opacity-0 transition-opacity focus-visible:opacity-100 group-hover:opacity-100"><Trash2 size={13} /></button>
            <span className="mt-1.5 line-clamp-2 text-micro leading-snug text-muted">{s.title || s.url}</span>
          </li>))}</ul>)}
      {bad.length > 0 && <p className="mt-4 text-small text-bad">{bad.length === 1 ? "One video couldn't be added" : `${bad.length} videos couldn't be added`}: {bad[0].error}</p>}
      <Modal open={!!preview} onClose={() => setPreview(null)} title={preview?.title || "Style video"}>{preview && <video src={`/api/samples/${preview.id}/file`} controls autoPlay className="mx-auto max-h-[60vh] rounded-xl bg-black" />}</Modal>
    </Section>
  );
}

function Library() {
  useCrumbs([{ label: "Settings", to: "/settings" }, { label: "Style library" }]);
  const { projects, loaded, reload } = useProjects();
  const { data: all } = useApi<Sample[]>("/api/samples");
  return (
    <>
      <PageHeader title="Style library" description="What each project learned from its own videos. Give one project's style to another to start it with the same feel." />
      <Page>
        {loaded && projects.length === 0 && <Empty title="No projects yet" />}
        <ul className="divide-y divide-line border-y border-line">{projects.map((p) => <OneStyle key={p.id} p={p} others={projects.filter((x) => x.id !== p.id)} samples={(all ?? []).filter((s) => s.project_id === p.id)} reload={reload} />)}</ul>
      </Page>
    </>
  );
}

function OneStyle({ p, others, samples, reload }: { p: Project; others: Project[]; samples: Sample[]; reload: () => void }) {
  const [to, setTo] = useState("");
  const { run, busy } = useAction();
  return (
    <li className="grid gap-x-10 gap-y-4 py-6 @min-[860px]:grid-cols-[250px_minmax(0,1fr)]">
      <div>
        <Link to={`/p/${p.id}/references`} className="flex items-center gap-2.5 hover:underline"><Tile color={p.color} story={p.kind === "story"} size={22} /><span className="display truncate text-sub">{p.name}</span></Link>
        <p className="mt-2 text-muted">{p.has_style ? "Style learned" : "No style learned yet"}{samples.length ? `, ${samples.length} video${samples.length === 1 ? "" : "s"}` : ""}</p>
        {p.has_style && others.length > 0 && <div className="mt-3 flex gap-2"><Select value={to} onChange={(e) => setTo(e.target.value)} className="min-w-0 flex-1" aria-label={`Give ${p.name}'s style to`}><option value="">Give it to</option>{others.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</Select>
          <Button disabled={!to} loading={busy === "cp"} onClick={() => run("cp", async () => { await api.post(`/api/projects/${to}/copy-style`, { from_project: p.id }); setTo(""); reload(); }, `${others.find((x) => String(x.id) === to)?.name ?? "The project"} has this style now`)}>Give</Button></div>}
      </div>
      <div className="run-off flex h-28 gap-2 overflow-hidden">
        {samples.slice(0, 20).map((s) => <Link key={s.id} to={`/p/${p.id}/references`} className="h-28 w-[63px] shrink-0 overflow-hidden rounded-lg bg-raised">{s.has_thumb ? <img src={`/api/samples/${s.id}/thumb`} alt="" loading="lazy" className="h-full w-full object-cover" /> : <span className="flex h-full items-center justify-center text-faint"><Film size={15} /></span>}</Link>)}
        {samples.length === 0 && <p className="self-center text-muted">No videos added. <Link to={`/p/${p.id}/references`} className="underline decoration-line-strong underline-offset-4 hover:text-text">Add some</Link></p>}
      </div>
    </li>
  );
}
