import { Check, Clapperboard, FileAudio, ImagePlus, Link2, Trash2, Upload, X } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { Button, Input, Note, Select, StatusPill, Textarea, clsx, useAction } from "../components/ui";
import { LookPicker } from "../components/looks";
import { api, type Project, type Video } from "../lib/api";
import { useApi } from "../lib/hooks";

type Pic = { file: string; reaction: string; known: boolean; part?: boolean; left?: boolean; owner: string };
type Files = { main: Pic[]; others: Pic[]; backgrounds: Pic[]; reactions: string[] };
type Sample = { id: number; url: string | null; status: string; error: string | null; title: string | null };

const AUDIO = ".mp3,.wav,.m4a,.aac,.ogg,.flac,.opus";

/** One page for a whole video: kind, script, voiceover, characters, style link, make. */
export default function MakeVideo({ p, vids, reload, reloadProject, onAdvanced }: {
  p: Project; vids: Video[]; reload: () => void; reloadProject: () => void; onAdvanced: () => void;
}) {
  const { run, busy } = useAction();
  const stick = p.story?.genre === "stickman";
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [voice, setVoice] = useState<File | null>(null);
  const [voiceUrl, setVoiceUrl] = useState<string | null>(null);
  useEffect(() => {
    if (!voice) { setVoiceUrl(null); return; }
    const u = URL.createObjectURL(voice);
    setVoiceUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [voice]);

  const setKind = (genre: string) => run("kind", async () => {
    await api.patch(`/api/projects/${p.id}`, { story: { ...(p.story ?? {}), genre } });
    reloadProject();
  });

  const make = () => run("make", async () => {
    if (!text.trim() && !voice) throw new Error("Paste your script or add your voiceover first.");
    let v: Video;
    if (voice) {
      const fd = new FormData();
      fd.append("file", voice); fd.append("title", title); fd.append("text", text);
      v = await api.post<Video>(`/api/projects/${p.id}/scripts/own-voiceover`, fd);
    } else {
      v = await api.post<Video>(`/api/projects/${p.id}/scripts/own`, { title, text });
    }
    await api.post("/api/videos/bulk", { ids: [v.id], action: "produce" });
    setTitle(""); setText(""); setVoice(null);
    reload();
    setTimeout(() => document.getElementById("making")?.scrollIntoView({ behavior: "smooth", block: "start" }), 300);
  }, "Making your video — it shows below");

  const mine = vids.filter((v) => v.moment_type === "own script" || v.script?.own || v.voiceover);
  const makingNow = mine.filter((v) => v.status === "producing");
  const ready = (text.trim() || voice) ? true : false;

  return (
    <div className="max-w-3xl space-y-4">
      <div id="making" className="scroll-mt-4">
        {makingNow.map((v) => <Making key={v.id} v={v} />)}
      </div>
      <p className="text-muted">Fill in the boxes from top to bottom, then press <b className="text-text">Make my video</b>. Everything else is done for you.</p>

      <Step n={1} title="What kind of video?" done>
        <div className="grid grid-cols-2 gap-2">
          {([["story", "Stock footage", "Real video clips for each scene, found for you."],
             ["stickman", "Stickman animation", "The whole story drawn by hand, scene by scene, with your stickman as the storyteller."]] as const).map(([k, l, d]) => {
            const on = k === "stickman" ? stick : !stick;
            return (
              <button key={k} disabled={busy === "kind"} onClick={() => !on && setKind(k)}
                className={clsx("rounded-lg border p-3 text-left", on ? "border-text bg-raised" : "border-line hover:border-muted")}>
                <div className="flex items-center gap-2 font-medium">{on && <Check size={14} />}{l}</div>
                <div className="text-[12px] text-muted mt-1">{d}</div>
              </button>
            );
          })}
        </div>
      </Step>

      <Step n={2} title="Your script" done={!!text.trim()}>
        <Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Title (optional) — e.g. Khalid ibn al-Walid" aria-label="Title" />
        <Textarea value={text} onChange={(e) => setText(e.target.value)} rows={8} className="mt-2"
          placeholder="Paste your whole script here. Each line or paragraph becomes one scene." aria-label="Script" />
        <p className="text-[12px] text-muted mt-1.5">{text.trim() ? `${text.trim().split(/\s+/).length} words` : "If you add a voiceover you can skip this — the words are heard from the audio."}</p>
      </Step>

      <Step n={3} title="Your voiceover" done={!!voice}>
        {voice ? (
          <div className="flex items-center gap-3 rounded-md border border-line bg-raised p-3">
            <FileAudio size={18} className="text-muted shrink-0" />
            <div className="min-w-0 flex-1">
              <div className="truncate font-medium">{voice.name}</div>
              {voiceUrl && <audio controls src={voiceUrl} className="mt-2 h-8 w-full" />}
            </div>
            <Button size="sm" variant="ghost" icon={<X size={14} />} onClick={() => setVoice(null)}>Remove</Button>
          </div>
        ) : (
          <Drop accept={AUDIO} label="Drop your voiceover here, or click to choose" hint="mp3, wav, m4a…" onFiles={(f) => setVoice(f[0])} icon={<FileAudio size={18} />} />
        )}
        {!voice && <p className="text-[12px] text-muted mt-1.5">No voiceover? Leave this empty and a voice is made from your script.</p>}
      </Step>

      {stick && <CharactersStep p={p} />}

      {stick ? <Step n={5} title="How it is drawn" done><LookPicker pid={p.id} /></Step> : <StyleStep p={p} n={4} />}

      <div className="flex items-center gap-3 pt-1">
        <Button variant="primary" icon={<Clapperboard size={15} />} loading={busy === "make"} disabled={!ready} onClick={make}>Make my video</Button>
        <span className="text-[12px] text-muted">{ready ? stick ? "It plans, draws and checks every scene. A long video takes a while; you can close this page and it keeps going." : "Takes a few minutes. You can close this page and it keeps going." : "Add your script or voiceover first."}</span>
      </div>

      {mine.length > 0 && (
        <section className="pt-6">
          <h3 className="font-medium mb-2">Your videos in this project</h3>
          <ul className="rounded-2xl border border-line divide-y divide-line bg-panel">
            {mine.map((v) => <VideoRow key={v.id} v={v} reload={reload} />)}
          </ul>
        </section>
      )}

      <p className="pt-4 text-[12px] text-faint">
        Want to check each step yourself (AI-written scripts, changing scenes, voice settings)? <button className="underline hover:text-text" onClick={onAdvanced}>Open all steps</button>
      </p>
    </div>
  );
}

function Making({ v }: { v: Video }) {
  const pct = Math.round((v.progress ?? 0.02) * 100);
  return (
    <section className="mb-4 rounded-2xl border border-text bg-panel p-4" aria-live="polite">
      <div className="flex items-baseline justify-between gap-3">
        <div className="min-w-0">
          <div className="text-[12px] text-muted">Being made now</div>
          <div className="truncate font-medium">{v.title || "Untitled"}</div>
        </div>
        <div className="text-[22px] font-semibold num">{pct}%</div>
      </div>
      <div className="mt-3 h-2 overflow-hidden rounded-full bg-raised">
        <div className="h-full rounded-full bg-text transition-[width] duration-700" style={{ width: `${pct}%` }} />
      </div>
      <div className="mt-2 text-[12px] text-muted">{v.progress_note || "Starting…"} · you can close the app window, it keeps going in the tray</div>
    </section>
  );
}

function Step({ n, title, done, children }: { n: number; title: string; done?: boolean; children: ReactNode }) {
  return (
    <section className="rounded-2xl border border-line bg-panel p-4">
      <div className="mb-3 flex items-center gap-2.5">
        <span className={clsx("flex h-6 w-6 items-center justify-center rounded-full border text-[11px] num",
          done ? "border-text text-text" : "border-line text-muted")}>{done ? <Check size={12} /> : n}</span>
        <h3 className="font-medium">{title}</h3>
      </div>
      {children}
    </section>
  );
}

function Drop({ accept, label, hint, onFiles, icon, multiple, busy }: {
  accept: string; label: string; hint?: string; onFiles: (f: File[]) => void; icon?: ReactNode; multiple?: boolean; busy?: boolean;
}) {
  const ref = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  return (
    <div role="button" tabIndex={0} onClick={() => ref.current?.click()} onKeyDown={(e) => { if (e.key === "Enter") ref.current?.click(); }}
      onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
      onDrop={(e) => { e.preventDefault(); setOver(false); const f = [...e.dataTransfer.files]; if (f.length) onFiles(f); }}
      className={clsx("flex cursor-pointer items-center gap-3 rounded-md border border-dashed px-4 py-5",
        over ? "border-text bg-raised" : "border-line hover:border-muted")}>
      <span className="text-muted">{icon ?? <Upload size={18} />}</span>
      <div><div>{busy ? "Adding…" : label}</div>{hint && <div className="text-[12px] text-muted">{hint}</div>}</div>
      <input ref={ref} type="file" hidden accept={accept} multiple={multiple}
        onChange={(e) => { const f = [...(e.target.files ?? [])]; e.target.value = ""; if (f.length) onFiles(f); }} />
    </div>
  );
}

function CharactersStep({ p }: { p: Project }) {
  const { data, reload } = useApi<Files>(`/api/projects/${p.id}/stickman/files`);
  const { run, busy } = useAction();
  const [extra, setExtra] = useState(false);
  const upload = (who: string, files: File[]) => run(who, async () => {
    const fd = new FormData();
    files.forEach((f) => fd.append("files", f));
    const r = await api.post<{ saved: string[]; skipped: string[] }>(`/api/projects/${p.id}/stickman/upload?who=${who}`, fd);
    reload();
    if (r.skipped.length) throw new Error(`Added ${r.saved.length}. Skipped ${r.skipped.length} that weren't pictures it can use (${r.skipped.slice(0, 3).join(", ")}).`);
  }, "Added");
  const rename = (file: string, reaction: string) => run("rn", async () => { await api.post(`/api/projects/${p.id}/stickman/rename`, { file, reaction }); reload(); });
  const remove = (who: string, file: string) => run("rm", async () => { await api.del(`/api/projects/${p.id}/stickman/picture?who=${who}&file=${encodeURIComponent(file)}`); reload(); });
  const all = data?.main ?? [];
  const parts = all.filter((m) => m.part);
  const unknown = all.filter((m) => !m.part && !m.known);
  const groups = new Map<string, Pic[]>();
  for (const m of all) if (m.known) groups.set(m.reaction, [...(groups.get(m.reaction) ?? []), m]);
  const main = all.filter((m) => !m.part);
  const moveAll = (list: Pic[], reaction: string) => run("rn", async () => {
    for (const m of list) await api.post(`/api/projects/${p.id}/stickman/rename`, { file: m.file, reaction });
    reload();
  });
  const removeAll = (list: Pic[]) => run("rm", async () => {
    for (const m of list) await api.del(`/api/projects/${p.id}/stickman/picture?who=main&file=${encodeURIComponent(m.file)}`);
    reload();
  });
  const pic = (who: string, file: string) => `/api/projects/${p.id}/stickman/picture?who=${who}&file=${encodeURIComponent(file)}`;
  return (
    <Step n={4} title="Your stickman" done={groups.size > 0}>
      <Drop accept=".zip,.png,.webp" multiple busy={busy === "main"} icon={<ImagePlus size={18} />}
        label="Drop your stickman zip (or PNG pictures) here, or click to choose"
        hint="Full-body pictures, one per reaction. Named by reaction is best: talking.png, shocked.png, sad.png…"
        onFiles={(f) => upload("main", f)} />
      {groups.size > 0 && (
        <>
          <div className="mt-3 grid grid-cols-4 sm:grid-cols-6 gap-2">
            {[...groups.entries()].map(([r, list]) => (
              <figure key={r} className="group relative rounded-md border border-line p-1.5">
                <img src={pic("main", (list.find((m) => !m.left) ?? list[0]).file)} alt={r} className="h-24 w-full object-contain bg-white rounded" />
                {list.length > 1 && <span className="absolute left-2.5 top-2.5 rounded bg-panel/90 px-1.5 text-[10px] num">{list.length} pictures</span>}
                <button aria-label={`Remove ${r}`} onClick={() => removeAll(list)}
                  className="absolute right-1 top-1 hidden group-hover:flex h-6 w-6 items-center justify-center rounded bg-panel border border-line"><Trash2 size={12} /></button>
                <Select value={r} onChange={(e) => moveAll(list, e.target.value)} className="mt-1.5 h-7 text-[12px]" aria-label="Reaction">
                  {(data?.reactions ?? []).map((x) => <option key={x} value={x}>{x}</option>)}
                </Select>
              </figure>
            ))}
          </div>
          <p className="mt-2 text-[12px] text-muted">
            {groups.has("talking") || groups.has("idle") ? "" : "Tip: set one picture to talking or idle — they're used most. "}
            {groups.has("walking") && (groups.get("walking")?.length ?? 0) > 2 ? "Walk frames play as a walk. " : ""}
            Missing reactions use the closest one you have.
          </p>
        </>
      )}
      {unknown.length > 0 && (
        <div className="mt-3">
          <Note tone="cue">{unknown.length === 1 ? "This picture's name doesn't say which reaction it is" : `These ${unknown.length} pictures' names don't say which reaction they are`} — pick one, or leave them and they're not used.</Note>
          <div className="mt-2 grid grid-cols-4 sm:grid-cols-6 gap-2">
            {unknown.map((m) => (
              <figure key={m.file} className="group relative rounded-md border border-cue p-1.5">
                <img src={pic("main", m.file)} alt={m.file} className="h-24 w-full object-contain bg-white rounded" />
                <button aria-label={`Remove ${m.file}`} onClick={() => remove("main", m.file)}
                  className="absolute right-1 top-1 hidden group-hover:flex h-6 w-6 items-center justify-center rounded bg-panel border border-line"><Trash2 size={12} /></button>
                <figcaption className="mt-1 truncate text-[10px] text-muted">{m.file}</figcaption>
                <Select value="" onChange={(e) => rename(m.file, e.target.value)} className="mt-1 h-7 text-[12px]" aria-label="Reaction">
                  <option value="">Pick one…</option>
                  {(data?.reactions ?? []).map((r) => <option key={r} value={r}>{r}</option>)}
                </Select>
              </figure>
            ))}
          </div>
        </div>
      )}
      {parts.length > 0 && (
        <p className="mt-3 text-[12px] text-muted">
          {parts.length} body-part pictures (arms, legs, head, scarf…) are kept but not used — scenes use the full-body pictures.{" "}
          <button className="underline hover:text-text" onClick={() => removeAll(parts)}>Remove them</button>
        </p>
      )}
      {main.length === 0 && <p className="mt-2 text-[12px] text-muted">Nothing added yet — a simple drawn stickman stands in until you do.</p>}
      <div className="mt-3 border-t border-line pt-3">
        <button className="text-[12px] text-muted hover:text-text" onClick={() => setExtra(!extra)}>
          {extra ? "Hide" : "Optional:"} your own backgrounds {data && (data.others.length + data.backgrounds.length) > 0 ? `(${data.others.length + data.backgrounds.length} added)` : ""}
        </button>
        {extra && (
          <div className="mt-3 grid grid-cols-2 gap-3">
            <div>
              <div className="text-[12px] mb-1.5">Other people <span className="text-muted">are drawn for you in the style you choose, and never with a face.{(data?.others.length ?? 0) > 0 ? " The pictures you added before are kept, but not used." : ""}</span></div>
              <Names list={data?.others ?? []} onRemove={(f) => remove("others", f)} />
            </div>
            <div>
              <div className="text-[12px] mb-1.5">Backgrounds <span className="text-muted">— named by place: desert.jpg, battlefield.png</span></div>
              <Drop accept=".zip,.png,.jpg,.jpeg,.webp" multiple busy={busy === "backgrounds"} label="Drop pictures or a zip" onFiles={(f) => upload("backgrounds", f)} />
              <Names list={data?.backgrounds ?? []} onRemove={(f) => remove("backgrounds", f)} />
            </div>
          </div>
        )}
      </div>
    </Step>
  );
}

function Names({ list, onRemove }: { list: Pic[]; onRemove: (file: string) => void }) {
  if (!list.length) return null;
  return (
    <ul className="mt-2 flex flex-wrap gap-1.5">
      {list.map((x) => (
        <li key={x.file} className="flex items-center gap-1 rounded-full border border-line pl-2.5 pr-1 h-6 text-[11px]">
          {x.file}<button aria-label={`Remove ${x.file}`} onClick={() => onRemove(x.file)} className="text-muted hover:text-text"><X size={12} /></button>
        </li>
      ))}
    </ul>
  );
}

function StyleStep({ p, n }: { p: Project; n: number }) {
  const { data, reload } = useApi<Sample[]>(`/api/projects/${p.id}/samples`, { poll: 8000 });
  const { run, busy } = useAction();
  const [link, setLink] = useState("");
  const add = () => run("add", async () => {
    if (!/^https?:\/\//.test(link.trim())) throw new Error("Paste a YouTube link (starting with https://).");
    await api.post(`/api/projects/${p.id}/samples`, { links: link.trim() });
    setLink(""); reload();
  }, "Added — it downloads and studies it in the background");
  const list = data ?? [];
  return (
    <Step n={n} title="Style inspiration (optional)" done={list.some((s) => s.status === "ready")}>
      <div className="flex gap-2">
        <Input value={link} onChange={(e) => setLink(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") add(); }}
          placeholder="Paste a YouTube link of a video you like" className="flex-1" aria-label="Style link" />
        <Button icon={<Link2 size={14} />} loading={busy === "add"} onClick={add}>Add</Button>
      </div>
      <p className="text-[12px] text-muted mt-1.5">It learns the pace and background colour from it. Nothing is copied into your video.</p>
      {list.length > 0 && (
        <ul className="mt-2 space-y-1">
          {list.slice(0, 6).map((s) => (
            <li key={s.id} className="flex items-center gap-2 text-[12px]">
              <span className={clsx("h-1.5 w-1.5 rounded-full", s.status === "ready" ? "bg-text" : s.status === "failed" ? "bg-bad" : "bg-cue")} />
              <span className="truncate flex-1">{s.title || s.url}</span>
              <span className="text-muted">{s.status === "ready" ? "learned" : s.status === "failed" ? (s.error || "couldn't download") : "downloading…"}</span>
            </li>
          ))}
        </ul>
      )}
    </Step>
  );
}

function VideoRow({ v, reload }: { v: Video; reload: () => void }) {
  const { run, busy } = useAction();
  const [sure, setSure] = useState(false);
  const making = v.status === "producing";
  const remove = () => run("del", async () => { await api.del(`/api/videos/${v.id}`); reload(); }, "Deleted");
  const remake = () => run("re", async () => { await api.post("/api/videos/bulk", { ids: [v.id], action: "remake" }); reload(); }, "Making it again");
  const again = () => run("go", async () => { await api.post("/api/videos/bulk", { ids: [v.id], action: "produce" }); reload(); }, "Making it");
  return (
    <li className="flex items-center gap-3 px-4 py-3">
      <div className="min-w-0 flex-1">
        <div className="truncate font-medium">{v.title || "Untitled"}</div>
        <div className="text-[12px] text-muted truncate">
          {making ? `Being made — ${Math.round((v.progress ?? 0) * 100)}% · ${v.progress_note || "starting"}` : v.voiceover ? `Voiceover: ${v.voiceover}` : "Voice made from the script"}
          {v.script?.drawn ? ` · ${v.script.drawn} scenes` : v.script?.lines ? ` · ${v.script.lines.length} lines` : ""}
        </div>
      </div>
      <StatusPill group={v.group} />
      {v.has_file && <Link to={`/p/${v.project_id}/editor/${v.id}`}><Button size="sm">Watch</Button></Link>}
      {v.status === "script_ok" && <Button size="sm" loading={busy === "go"} onClick={again}>Make it</Button>}
      {v.status !== "script_ok" && !making && !v.video_id && v.status !== "posted" && (
        <Button size="sm" loading={busy === "re"} onClick={remake}>Make again</Button>
      )}
      {!making && !v.video_id && (sure ? (
        <span className="flex items-center gap-1">
          <Button size="sm" variant="ghost" onClick={() => setSure(false)}>Keep</Button>
          <Button size="sm" variant="danger" loading={busy === "del"} onClick={remove}>Delete</Button>
        </span>
      ) : <Button size="sm" variant="ghost" aria-label="Delete" icon={<Trash2 size={14} />} onClick={() => setSure(true)} />)}
    </li>
  );
}
