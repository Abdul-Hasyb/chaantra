import { Clapperboard, FolderOpen, Mic, PenLine, Sparkles, WandSparkles } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useCrumbs } from "../App";
import { picUrl, type Pic } from "../components/characters";
import { AudioIcon, Drop, LiveScene, Wave } from "../components/desk";
import { Choice } from "../components/form";
import { leaveFrom } from "../components/motion";
import { LoadingPage, ProjectGate, useProject } from "../components/project";
import { countWords, Remove, ScriptEditor, spoken } from "../components/scripts";
import { StageTrack } from "../components/stages";
import { Button, Input, Modal, Note, Page, PageHeader, Select, Tabs, clsx, useAction } from "../components/ui";
import { Thumb } from "../components/video";
import { DEFAULT_VOICE, VoicePicker, voiceLanguage, type VoiceCfg } from "../components/voice";
import { api, type Project, type Sample, type Video } from "../lib/api";
import { useApi, useLocal } from "../lib/hooks";
import { cleanTitle } from "../lib/format";
import { onChanged } from "../lib/work";
import { Section } from "./Overview";

const AUDIO = ".mp3,.wav,.m4a,.aac,.ogg,.flac,.opus,audio/*";
const spokenLine = (r: string) => !!r.trim() && !r.trim().startsWith("#");
/** A voiceover you added stays while you look at other pages. */
const held = new Map<number, File>();

export default function Studio() {
  const { pid, project: p, error, reload } = useProject();
  useCrumbs([{ label: "Projects", to: "/projects" }, { label: p?.name ?? "…", to: `/p/${pid}` }, { label: "Make a video" }]);
  const { data: vids, reload: rv } = useApi<Video[]>(p?.kind === "story" ? `/api/videos?project=${pid}&limit=300` : null, { poll: 3000 });
  if (!p) return <ProjectGate error={error}><LoadingPage /></ProjectGate>;
  if (p.kind !== "story") return (
    <><PageHeader title="This project cuts clips" description={`${p.name} makes Shorts from streams. Videos from a script live in their own kind of project, so each style keeps its own channel and schedule.`} />
      <Page><div className="flex gap-2"><Link to={`/p/${p.id}/generate`}><Button variant="primary">Cut clips</Button></Link><Link to="/projects/new"><Button icon={<Sparkles size={14} />}>Create a project for videos</Button></Link></div></Page></>
  );
  return <Desk key={p.id} p={p} vids={vids ?? []} reload={rv} reloadProject={reload} />;
}

function Desk({ p, vids, reload, reloadProject }: { p: Project; vids: Video[]; reload: () => void; reloadProject: () => void }) {
  const [mode, setMode] = useLocal<"own" | "ai">(`desk-mode-${p.id}`, p.story?.script_mode === "ai" ? "ai" : "own");
  const drawn = !!p.drawn;
  const [title, setTitle] = useLocal(`desk-title-${p.id}`, "");
  const [text, setText] = useLocal(`desk-text-${p.id}`, "");
  const [voice, setVoiceFile] = useState<File | null>(held.get(p.id) ?? null);
  const setVoice = (f: File | null) => { if (f) held.set(p.id, f); else held.delete(p.id); setVoiceFile(f); };
  const [line, setLine] = useState(0);
  const [picking, setPicking] = useState(false);
  const [kinds, setKinds] = useState(false);
  const { run, busy } = useAction();
  const words = countWords(text), ready = !!text.trim() || !!voice;
  const rows = useMemo(() => text.split("\n"), [text]);
  const at = useMemo(() => { for (let i = Math.min(line, rows.length - 1); i >= 0; i--) if (rows[i]?.trim() && !rows[i].trim().startsWith("#")) return i; return Math.max(0, rows.findIndex((r) => r.trim())); }, [rows, line]);
  const [say, wish] = (rows[at] ?? "").split("|").map((x) => x.trim());
  const caret = (e: React.SyntheticEvent<HTMLTextAreaElement>) => setLine(e.currentTarget.value.slice(0, e.currentTarget.selectionStart).split("\n").length - 1);
  const add = async () => {
    if (voice) {
      const fd = new FormData();
      fd.append("file", voice); fd.append("title", title); fd.append("text", text);
      return api.post<Video>(`/api/projects/${p.id}/scripts/own-voiceover`, fd);
    }
    return api.post<Video>(`/api/projects/${p.id}/scripts/own`, { title, text });
  };
  const clear = () => { setTitle(""); setText(""); setVoice(null); setLine(0); reload(); };
  const make = () => run("make", async () => {
    const v = await add();
    await api.post("/api/videos/bulk", { ids: [v.id], action: "produce" });
    clear();
    setTimeout(() => document.getElementById("desk")?.scrollIntoView({ behavior: "smooth", block: "start" }), 250);
  }, "Making your video. You can follow it below");
  const keep = () => run("keep", async () => { await add(); clear(); }, "Saved. It waits below until you press Make it");
  const setKind = (genre: string) => run("kind", async () => { await api.patch(`/api/projects/${p.id}`, { story: { ...(p.story ?? {}), genre } }); setKinds(false); reloadProject(); }, "Changed");
  return (
    <>
      <PageHeader title="Make a video" description={mode === "ai" ? "Give a topic. The writer drafts the scripts, and nothing is made until you have read and approved them." : drawn ? "Your words and your voice in, a finished drawn video out." : "Your words in, a finished video out."}
        actions={<Tabs label="Where the script comes from" value={mode} onChange={setMode} items={[{ value: "own", label: <><PenLine size={14} />My own script</> }, { value: "ai", label: <><WandSparkles size={14} />Write it for me</> }]} />} />
      <Page className="space-y-14">
        <div className="grid items-start gap-x-10 gap-y-9 @min-[900px]:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)]">
          <div className="space-y-4">
            {mode === "ai" ? <Topic p={p} reload={reload} /> : <>
              <div className="overflow-hidden rounded-2xl bg-paper text-paper-ink" style={{ boxShadow: "0 18px 40px -26px rgba(0,0,0,.6)" }}>
                <input value={title} onChange={(e) => setTitle(e.target.value)} aria-label="Title" placeholder="Title" className="display w-full bg-transparent px-7 pb-1 pt-6 text-[25px] outline-none placeholder:text-paper-faint focus-visible:outline-none" />
                <textarea value={text} onChange={(e) => { setText(e.target.value); caret(e); }} onSelect={caret} dir="auto" aria-label="Script" spellCheck={false}
                  placeholder={voice ? "You can leave this empty: the words are heard from your voiceover. With the script here, captions are spelled exactly your way." : "Paste or write your script here.\nStart a new line for each thought."}
                  className="ruled block h-[min(46vh,460px)] w-full resize-none bg-transparent px-7 pb-2 pt-0 text-[16px] leading-[29px] outline-none placeholder:text-paper-faint focus-visible:outline-none" />
                <div className="flex flex-wrap items-center gap-x-5 gap-y-1 border-t border-paper-line px-7 py-3 text-small text-paper-faint">
                  <span className="num">{words ? `${words.toLocaleString()} words, ${spoken(words)} of speaking` : "Lines starting with # are notes and are skipped"}</span>
                  {words > 0 && <span className="ml-auto">{drawn ? "Want something special? Write it after a | on that line" : "Words after a | choose the footage for that line"}</span>}</div>
              </div>
              {voice ? <Wave key={`${voice.name}${voice.size}`} file={voice} onRemove={() => setVoice(null)} />
                : <Drop slim accept={AUDIO} icon={<AudioIcon size={18} />} label="Add your voiceover" hint="Drop the file here. Without one, a voice is made from your script." onFiles={(f) => setVoice(f[0])} />}
              {!voice && <VoiceLine p={p} onChange={() => setPicking(true)} />}
            </>}
          </div>
          <aside className="space-y-8">
            {drawn ? <DrawnSide p={p} say={say ?? ""} wish={wish ?? ""} line={rows.slice(0, at + 1).filter(spokenLine).length} total={rows.filter(spokenLine).length} /> : <FootageSide p={p} />}
            <p className="border-t border-line pt-4 text-small text-muted">{drawn ? "This project draws its videos." : "This project uses real footage."} <button onClick={() => setKinds(true)} className="underline decoration-line-strong underline-offset-4 hover:text-text">Change the kind of video</button></p>
          </aside>
        </div>
        {mode === "own" && (
          <div className="sticky bottom-5 z-20 !mt-8 flex justify-center">
            <div className="flex w-full max-w-3xl flex-wrap items-center gap-2 rounded-2xl border border-line-strong bg-panel py-2.5 pl-6 pr-2.5" style={{ boxShadow: "var(--shadow)" }}>
              <span className="mr-auto min-w-0 py-1 text-muted">{!ready ? "Add your script or your voiceover first" : <><span className="text-text">{[words ? `${words.toLocaleString()} words` : null, voice ? "your voice" : "a made voice", drawn ? "drawn scene by scene" : "real footage"].filter(Boolean).join(", ")}</span><span className="block text-small">You can close the window while it works. It keeps going in the tray.</span></>}</span>
              <Button variant="ghost" disabled={!ready || !!busy} loading={busy === "keep"} onClick={keep}>Save for later</Button>
              <Button variant="primary" className="!h-11 !px-5 !text-[14px]" icon={<Clapperboard size={16} />} loading={busy === "make"} disabled={!ready || busy === "keep"} onClick={make}>Make my video</Button>
            </div>
          </div>
        )}
        <OnDesk p={p} vids={vids} reload={reload} />
      </Page>
      <VoiceModal p={p} open={picking} onClose={() => setPicking(false)} reload={reloadProject} />
      <Modal open={kinds} onClose={() => setKinds(false)} title="What kind of video?">
        <Choice label="Kind of video" className="grid-cols-1" value={drawn ? "stickman" : "story"} onChange={setKind} items={[
          { value: "stickman", title: "Drawn by hand", text: "The whole story drawn scene by scene, with your stickman as the storyteller. Nobody gets a face." },
          { value: "story", title: "Real footage", text: "Real video clips for each line, from your own folder or found for you." }]} />
        <p className="mt-4 text-small text-muted">This counts for new videos in this project. Finished ones stay as they are.</p>
      </Modal>
    </>
  );
}

/** What the director would draw for the line you are on, and the look and storyteller it uses. */
function DrawnSide({ p, say, wish, line, total }: { p: Project; say: string; wish: string; line: number; total: number }) {
  const { data: look, setData, reload } = useApi<{ current: string; looks: { key: string; name: string; copied: boolean }[] }>(`/api/projects/${p.id}/look`, { poll: 15000 });
  const { data: cast } = useApi<{ main: Pic[] }>(`/api/projects/${p.id}/stickman/files`);
  const { run } = useAction();
  useEffect(() => onChanged("look", reload), [reload]);
  const faces = [...new Map((cast?.main ?? []).filter((m) => m.known).map((m) => [m.reaction, m])).values()];
  const now = look?.looks.find((l) => l.key === look.current);
  return (
    <>
      <LiveScene pid={p.id} text={say || "Imagine going into battle with a reputation this big."} direction={wish} wide={p.wide} stamp={look?.current}>
        {say ? <>Line {line} of {total}, as the director sees it now. Click another line in your script to see that one.</> : "An example. Write your script and this shows the line you are on."}</LiveScene>
      <div>
        <div className="mb-2 flex items-baseline justify-between"><h2 className="font-medium">Look{now ? <span className="ml-2 font-normal text-muted">{now.name}</span> : null}</h2><Link to={`/p/${p.id}/references`} className="text-small text-muted underline decoration-line-strong underline-offset-4 hover:text-text">Copy the style of a video</Link></div>
        <ul className="flex flex-wrap gap-2">{look?.looks.map((l) => (
          <li key={l.key} className="shrink-0"><button title={l.name} aria-label={l.name} aria-pressed={l.key === look.current} onClick={() => run("look", async () => setData(await api.post(`/api/projects/${p.id}/look`, { use: l.key })))}
            className={clsx("block h-12 w-[85px] overflow-hidden rounded-lg border-2 transition-colors", l.key === look.current ? "border-text" : "border-transparent hover:border-line-strong")}><img src={`/api/projects/${p.id}/look/${l.key}/picture`} alt="" loading="lazy" className="h-full w-full object-cover" /></button></li>))}</ul>
      </div>
      <div>
        <div className="mb-2 flex items-baseline justify-between"><h2 className="font-medium">Your storyteller</h2><Link to={`/p/${p.id}/references`} className="text-small text-muted underline decoration-line-strong underline-offset-4 hover:text-text">{faces.length ? "Change him" : "Add your stickman"}</Link></div>
        {faces.length ? <ul className="flex flex-wrap gap-2">{faces.map((m) => <li key={m.file} title={m.reaction} className="h-16 w-14 shrink-0 rounded-lg bg-paper p-1"><img src={picUrl(p.id, "main", m.file)} alt={m.reaction} loading="lazy" className="h-full w-full object-contain" /></li>)}</ul>
          : <p className="text-muted">No pictures yet, so a simple drawn stickman stands in.</p>}
      </div>
    </>
  );
}

/** Where real footage comes from, and the videos whose pace it learned. */
function FootageSide({ p }: { p: Project }) {
  const { data: samples, reload } = useApi<Sample[]>(`/api/projects/${p.id}/samples`, { poll: 8000 });
  const { data: integ } = useApi<{ pexels?: boolean; story?: { pexels?: boolean } } & Record<string, unknown>>("/api/integrations");
  const { run, busy } = useAction();
  const [link, setLink] = useState("");
  const pexels = JSON.stringify(integ ?? {}).includes('"pexels":true');
  const add = () => run("add", async () => {
    if (!/^https?:\/\//.test(link.trim())) throw new Error("Paste a link that starts with https://");
    await api.post(`/api/projects/${p.id}/samples`, { links: link.trim() }); setLink(""); reload();
  }, "Added. It downloads and studies it in the background");
  return (
    <>
      <div>
        <h2 className="display text-sub">Footage</h2>
        <p className="mt-1 text-muted">Each line gets a {p.wide ? "landscape" : "vertical"} clip: first from your own folder, matched by file name, then free stock footage from Pexels.</p>
        <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2"><Button icon={<FolderOpen size={14} />} onClick={() => run("open", () => api.post(`/api/projects/${p.id}/open-folder?sub=broll`))}>Open your footage</Button>
          {integ && <span className="flex items-center gap-2 text-small text-muted"><span className={clsx("h-1.5 w-1.5 rounded-full", pexels ? "bg-ok" : "bg-cue")} />{pexels ? "Pexels is connected" : <span>Pexels needs a free key. <Link to="/integrations" className="underline underline-offset-4 hover:text-text">Add it</Link></span>}</span>}</div>
      </div>
      <div>
        <h2 className="display text-sub">Style to learn from</h2>
        <p className="mt-1 text-muted">Videos you like. It learns their pace and feel; nothing is copied into yours.</p>
        <form className="mt-3 flex gap-2" onSubmit={(e) => { e.preventDefault(); add(); }}><Input value={link} onChange={(e) => setLink(e.target.value)} placeholder="Paste a video link" aria-label="Video link" className="flex-1" /><Button type="submit" loading={busy === "add"} disabled={!link.trim()}>Add</Button></form>
        {!!samples?.length && <ul className="mt-3 space-y-1.5">{samples.slice(0, 5).map((s) => <li key={s.id} className="flex items-center gap-2 text-small"><span className={clsx("h-1.5 w-1.5 shrink-0 rounded-full", s.status === "ready" ? "bg-ok" : s.status === "failed" ? "bg-bad" : "live-dot bg-cue")} /><span className="min-w-0 flex-1 truncate">{s.title || s.url}</span><span className="text-muted">{s.status === "ready" ? "learned" : s.status === "failed" ? "couldn't download" : "downloading"}</span></li>)}</ul>}
      </div>
    </>
  );
}

function Topic({ p, reload }: { p: Project; reload: () => void }) {
  const long = !!p.wide;
  const [topic, setTopic] = useState("");
  const [n, setN] = useState(long ? 1 : 10);
  const { run, busy } = useAction();
  return (
    <form className="rounded-2xl bg-paper px-7 pb-6 pt-7 text-paper-ink" onSubmit={(e) => { e.preventDefault(); if (topic.trim()) run("w", async () => { await api.post(`/api/projects/${p.id}/scripts`, { topic, count: n }); setTopic(""); reload(); }, `Writing ${n} script${n > 1 ? "s" : ""}. ${n > 1 ? "They show" : "It shows"} up below when ready`); }}>
      <label htmlFor="topic" className="text-paper-faint">What should {n > 1 ? "they" : "it"} be about?</label>
      <textarea id="topic" value={topic} onChange={(e) => setTopic(e.target.value)} rows={3} placeholder="Countries with strange borders" className="display mt-1 w-full resize-none bg-transparent text-[27px] leading-snug outline-none placeholder:text-paper-faint/70 focus-visible:outline-none" />
      <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-paper-line pt-4">
        <Select value={n} onChange={(e) => setN(Number(e.target.value))} aria-label="How many scripts" className="w-32">{(long ? [1, 2, 3, 5] : [5, 10, 15, 20, 30]).map((x) => <option key={x} value={x}>{x} script{x > 1 ? "s" : ""}</option>)}</Select>
        {long && <span>about {p.story?.minutes ?? 8} minutes each</span>}
        <button type="submit" disabled={!topic.trim() || busy === "w"} className="ml-auto inline-flex h-10 items-center gap-2 rounded-lg bg-paper-ink px-5 font-medium text-paper transition hover:opacity-90 active:scale-[0.97] disabled:opacity-40"><Sparkles size={15} />{busy === "w" ? "Asking the writer" : "Write"}</button>
      </div>
      {!p.style?.n_refs && !p.drawn && <p className="mt-4 text-small text-paper-faint">Scripts match your taste better after you add a few videos under Style.</p>}
    </form>
  );
}

type Labels = { voiceover: { labels: Record<string, string>; emotions: Record<string, string> }; edge: Record<string, Record<string, string>> };
function VoiceLine({ p, onChange }: { p: Project; onChange: () => void }) {
  const { data } = useApi<Labels>("/api/tts/voices");
  const s = p.story ?? {}, v = s.voice ?? DEFAULT_VOICE.voice!;
  const name = s.tts === "edge" ? Object.values(data?.edge ?? {}).find((g) => g[v])?.[v] ?? v : data?.voiceover.labels[v] ?? v;
  return (
    <p className="flex items-center gap-2.5 px-1 text-muted"><Mic size={15} />The made voice is <span className="text-text">{name}{s.emotion ? `, ${(data?.voiceover.emotions[s.emotion] ?? s.emotion).toLowerCase()}` : ""}</span><button onClick={onChange} className="underline decoration-line-strong underline-offset-4 hover:text-text">Hear or change it</button></p>
  );
}

function VoiceModal({ p, open, onClose, reload }: { p: Project; open: boolean; onClose: () => void; reload: () => void }) {
  const st = p.story ?? {};
  const [v, setV] = useState<VoiceCfg>(st.voice ? { tts: st.tts ?? "edge", voice: st.voice, emotion: st.emotion ?? "", speed: st.speed ?? 1, rate: st.rate ?? "" } : DEFAULT_VOICE);
  const { run, busy } = useAction();
  return (
    <Modal open={open} onClose={onClose} title="The voice of this project" footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button>
      <Button variant="primary" loading={busy === "v"} onClick={() => run("v", async () => { await api.patch(`/api/projects/${p.id}`, { story: { ...st, ...v, language: voiceLanguage(v) } }); reload(); onClose(); }, "Voice saved")}>Use this voice</Button></>}>
      <p className="mb-4 text-muted">Used when you don't add your own voiceover. Each line is voiced on its own, so captions and pictures land exactly on it.</p>
      <VoicePicker value={v} onChange={setV} />
    </Modal>
  );
}

/** Everything in this project that isn't on YouTube yet, with the stage it is in and the next thing to do. */
function OnDesk({ p, vids, reload }: { p: Project; vids: Video[]; reload: () => void }) {
  const [sp, setSp] = useSearchParams();
  const [open, setOpen] = useState<number | null>(Number(sp.get("open")) || null);
  const [more, setMore] = useState(false);
  const { run, busy } = useAction();
  const rank: Record<string, number> = { processing: 0, draft: 1, review: 2, failed: 3, approved: 4, scheduled: 5, rejected: 6 };
  const list = vids.filter((v) => v.group in rank && !v.video_id).sort((a, b) => rank[a.group] - rank[b.group] || Number(b.status === "script") - Number(a.status === "script") || b.id - a.id);
  const ready = vids.filter((v) => v.status === "script_ok");
  const seen = useRef(false);
  useEffect(() => { if (!seen.current && open && list.some((v) => v.id === open)) { seen.current = true; setTimeout(() => document.getElementById(`row-${open}`)?.scrollIntoView({ behavior: "smooth", block: "start" }), 200); setSp({}, { replace: true }); } }, [open, list, setSp]);
  if (!list.length) return null;
  const produce = (ids: number[], action: "produce" | "remake", key: string, said: string) => run(key, async () => { await api.post("/api/videos/bulk", { ids, action }); reload(); }, said);
  return (
    <div id="desk" className="scroll-mt-6"><Section title="On the desk">
      {ready.length > 1 && <div className="-mt-1 mb-4"><Button icon={<Clapperboard size={14} />} loading={busy === "all"} onClick={() => produce(ready.map((v) => v.id), "produce", "all", `Making ${ready.length} videos`)}>Make all {ready.length} approved scripts</Button></div>}
      <ul className="divide-y divide-line border-y border-line">{list.slice(0, more ? 200 : 8).map((v) => {
        const words = v.script?.lines?.reduce((n, l) => n + l.text.split(/\s+/).filter(Boolean).length, 0) ?? 0, script = v.group === "draft", on = open === v.id && script;
        return (
          <li key={v.id} id={`row-${v.id}`} className="scroll-mt-4">
            <div className="grid items-center gap-x-6 gap-y-3 py-4 @min-[900px]:grid-cols-[112px_minmax(0,1fr)_minmax(0,1.3fr)_216px]">
              <span data-pic className={clsx("hidden overflow-hidden rounded-lg bg-raised @min-[900px]:block", v.wide ? "aspect-video w-28" : "aspect-[9/16] h-20")}>{v.has_thumb ? <Thumb v={{ ...v, duration: 0 }} className="h-full w-full" /> : <span aria-hidden className="flex h-full flex-col justify-center gap-1.5 bg-paper px-4">{[80, 100, 64].map((w) => <span key={w} className="h-[3px] rounded-full bg-paper-line" style={{ width: `${w}%` }} />)}</span>}</span>
              <span className="min-w-0"><span className="display block truncate text-sub">{cleanTitle(v.title) || v.script?.title || "Untitled"}</span><span className="block truncate text-small text-muted num">{[words > 1 && `${words.toLocaleString()} words`, v.voiceover && `voice: ${v.voiceover}`, v.script?.drawn && `${v.script.drawn} scenes`].filter(Boolean).join(", ")}</span></span>
              <StageTrack v={v} />
              <span className="flex items-center justify-end gap-1">
                {v.status === "script" && <Button size="sm" variant={on ? "secondary" : "primary"} aria-expanded={on} onClick={() => setOpen(on ? null : v.id)}>{on ? "Close" : "Read it"}</Button>}
                {v.status === "script_ok" && <><Button size="sm" variant="ghost" aria-expanded={on} onClick={() => setOpen(on ? null : v.id)}>{on ? "Close" : "Edit"}</Button><Button size="sm" variant="primary" loading={busy === `m${v.id}`} onClick={() => produce([v.id], "produce", `m${v.id}`, "Making it")}>Make it</Button></>}
                {v.has_file && <Link to={`/p/${v.project_id}/editor/${v.id}`} onClick={(e) => leaveFrom(`v${v.id}`, e.currentTarget.closest("li")?.querySelector("[data-pic]"))}><Button size="sm" variant={v.group === "review" ? "primary" : "secondary"}>Watch</Button></Link>}
                {!script && v.group !== "processing" && <Button size="sm" variant="ghost" loading={busy === `m${v.id}`} onClick={() => produce([v.id], "remake", `m${v.id}`, "Making it again")}>Make again</Button>}
                <Remove v={v} reload={reload} what={script ? "this script" : "this video"} />
              </span>
            </div>
            <div className="unfold" data-open={on}><div>{on && <ScriptEditor key={v.id} p={p} v={v} reload={reload} onDone={() => setOpen(null)} />}</div></div>
          </li>
        );
      })}</ul>
      {list.length > 8 && <Button variant="ghost" className="mt-2" onClick={() => setMore(!more)}>{more ? "Show fewer" : `Show all ${list.length}`}</Button>}
      {vids.some((v) => v.group === "failed") && <div className="mt-4"><Note>A failed video keeps its script. “Make again” starts it fresh, and the reason it failed is on its line.</Note></div>}
    </Section></div>
  );
}

