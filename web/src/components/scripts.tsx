import { Check, ChevronDown, Trash2, WandSparkles } from "lucide-react";
import { useState } from "react";
import { api, type Project, type Script, type Video } from "../lib/api";
import { LiveScene } from "./desk";
import { Scribble } from "./motion";
import { Button, Note, clsx, useAction, useToast } from "./ui";

const IDEAS = ["Make it more creative", "Add some humour and a funny moment", "Stronger hook in the first line", "Shorter and punchier", "Simpler words", "More suspense", "Better ending"];
/** Directions the older engine filled in by itself; the new director doesn't use them. */
const AUTO = /^(talking|idle|happy|sad|angry|shocked|thinking|pointing|praying|laughing|scared|walking|bored)(;|$)/i;
const toBody = (lines: { text: string; visual?: string }[]) => lines.map((l) => (l.visual ? `${l.text} | ${l.visual}` : l.text)).join("\n");
export const fromBody = (body: string) => body.split("\n").filter((r) => r.trim()).map((r) => { const [t, ...vis] = r.split("|"); return { text: t.trim(), visual: vis.join("|").trim() }; });
export const countWords = (t: string) => t.split("\n").filter((l) => !l.trim().startsWith("#")).map((l) => l.split("|")[0]).join(" ").split(/\s+/).filter(Boolean).length;
export const spoken = (words: number) => (words >= 150 ? `about ${Math.round(words / 150)} min` : `about ${Math.max(1, Math.round((words / 150) * 60))} s`);

/** One script: read it, change it by hand or by asking, approve it. */
export function ScriptEditor({ p, v, reload, onDone }: { p: Project; v: Video; reload: () => void; onDone?: () => void }) {
  const s = v.script as Script & { voiceover?: string; own?: boolean };
  const approved = v.status === "script_ok";
  const [title, setTitle] = useState(v.title);
  const [body, setBody] = useState(toBody(s.lines));
  const [ask, setAsk] = useState("");
  const [undo, setUndo] = useState<{ title: string; body: string; changes: string } | null>(null);
  const [scenes, setScenes] = useState(false);
  const { run, busy } = useAction();
  const toast = useToast();
  const words = countWords(body), dirty = title !== v.title || body !== toBody(s.lines);
  const save = (action?: string) => run(action ?? "save", async () => {
    await api.patch(`/api/videos/${v.id}`, { title, script: { ...s, title, lines: fromBody(body) }, ...(action ? { action } : {}) });
    setUndo(null); reload();
    if (action) onDone?.();
  }, action === "approve_script" ? "Script approved. Press Make it when you're ready" : "Saved");
  const rewrite = async (instruction: string) => {
    if (!instruction.trim()) return;
    await run("ai", async () => {
      const r = await api.post<{ title: string; lines: { text: string; visual: string }[]; changes: string }>(`/api/videos/${v.id}/script/rewrite`, { instruction, title, lines: fromBody(body) });
      setUndo({ title, body, changes: r.changes || "Changed as asked." });
      setTitle(r.title || title); setBody(toBody(r.lines)); setAsk("");
    });
  };
  return (
    <div className="space-y-4 pb-6">
      <div className="overflow-hidden rounded-2xl bg-paper text-paper-ink">
        <input value={title} onChange={(e) => setTitle(e.target.value)} aria-label="Title" placeholder="Title" className="display w-full bg-transparent px-6 pb-1 pt-5 text-[21px] outline-none placeholder:text-paper-faint focus-visible:outline-none" />
        <textarea value={body} onChange={(e) => setBody(e.target.value)} dir="auto" aria-label="Script" rows={Math.min(18, Math.max(5, body.split("\n").length + 2))}
          placeholder={s.voiceover ? "No script. Scenes and captions come from your voiceover." : ""} className="w-full resize-y bg-transparent px-6 pb-3 text-[15px] leading-[1.75] outline-none placeholder:text-paper-faint focus-visible:outline-none" />
        <div className="flex flex-wrap items-center gap-x-4 border-t border-paper-line px-6 py-2.5 text-small text-paper-faint"><span className="num">{words.toLocaleString()} words, {spoken(words)}</span>{s.voiceover && <span>Your voiceover</span>}
          <span className="ml-auto">{p.drawn ? "Want something special in a scene? Write it after a | on that line." : "Words after a | choose the footage for that line."}</span></div>
      </div>

      {undo && (
        <div className="anim-pop flex items-center gap-3 rounded-xl bg-cue-soft px-4 py-2.5 text-small">
          <WandSparkles size={14} className="shrink-0 text-cue" /><span className="flex-1">{undo.changes} Not saved yet.</span>
          <button className="font-medium text-cue hover:underline" onClick={() => { setTitle(undo.title); setBody(undo.body); setUndo(null); toast("Back to the version before", "muted"); }}>Undo</button>
        </div>
      )}
      <div data-busy={busy === "ai"} className="ask overflow-hidden rounded-2xl border border-line-strong bg-panel px-4 py-3">
        <div className="flex items-center gap-3">
          {busy === "ai" ? <Scribble className="text-cue" /> : <WandSparkles size={15} className="shrink-0 text-muted" />}
          <input value={ask} onChange={(e) => setAsk(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") rewrite(ask); }} aria-label="What should the AI change?"
            placeholder="Change it with AI: add a funny moment in the middle, make the hook scarier" className="h-8 min-w-0 flex-1 bg-transparent outline-none placeholder:text-faint focus-visible:outline-none" />
          <Button size="sm" loading={busy === "ai"} disabled={!ask.trim()} onClick={() => rewrite(ask)}>Change</Button>
        </div>
        <div className="mt-2 flex flex-wrap gap-1.5">{IDEAS.map((i) => <button key={i} disabled={busy === "ai"} onClick={() => rewrite(i)} className="h-7 rounded-lg bg-raised px-2.5 text-small text-muted transition-colors hover:text-text disabled:opacity-50">{i}</button>)}</div>
      </div>
      {s.voiceover && dirty && <Note tone="cue">Your voiceover stays as recorded. If the words no longer match it, captions follow what's said in the recording. Record it again for big changes.</Note>}
      {!!s.fact_check?.length && <Note tone="cue">Check these facts: {s.fact_check.join("; ")}</Note>}
      {fromBody(body).length > 0 && (
        <div>
          <button onClick={() => setScenes(!scenes)} aria-expanded={scenes} className="flex items-center gap-1.5 text-muted hover:text-text">{p.drawn ? "See an idea for each line" : "See the footage words for each line"}<ChevronDown size={14} className={clsx("transition-transform", scenes && "rotate-180")} /></button>
          <div className="unfold" data-open={scenes}><div>{scenes && <Lines p={p} lines={fromBody(body)} />}</div></div>
        </div>
      )}
      <div className="flex flex-wrap items-center gap-2">
        {!approved && <Button variant="primary" icon={<Check size={15} />} loading={busy === "approve_script"} onClick={() => save("approve_script")}>Approve script</Button>}
        <Button variant={approved ? "primary" : "secondary"} disabled={!dirty} loading={busy === "save"} onClick={() => save()}>Save</Button>
      </div>
    </div>
  );
}

function Lines({ p, lines }: { p: Project; lines: { text: string; visual: string }[] }) {
  const [at, setAt] = useState(0);
  const now = lines[Math.min(at, lines.length - 1)];
  return (
    <div className={clsx("mt-3 grid gap-6", p.drawn && "@min-[760px]:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]")}>
      <ol className="max-h-[360px] overflow-y-auto rounded-xl border border-line">{lines.map((l, i) => {
        const body = <><span className="w-6 shrink-0 text-faint num">{i + 1}</span><span className="min-w-0 flex-1">{l.text}<span className="block text-small text-muted">{p.drawn ? (l.visual && !AUTO.test(l.visual) ? l.visual : "") : l.visual || "chosen from the words"}</span></span></>;
        return <li key={i} className="border-b border-line last:border-0">{p.drawn ? <button onClick={() => setAt(i)} aria-pressed={i === at} className={clsx("flex w-full gap-2 px-4 py-2.5 text-left transition-colors", i === at ? "bg-raised" : "hover:bg-raised/50")}>{body}</button> : <div className="flex gap-2 px-4 py-2.5">{body}</div>}</li>;
      })}</ol>
      {p.drawn && now && <LiveScene pid={p.id} text={now.text} direction={AUTO.test(now.visual) ? "" : now.visual} wide={p.wide}>Line {Math.min(at, lines.length - 1) + 1}. The director plans the real scenes when the video is made, usually two or three for a line.</LiveScene>}
    </div>
  );
}

/** Delete with a second look, in place. */
export function Remove({ v, reload, what = "this video" }: { v: Video; reload: () => void; what?: string }) {
  const [sure, setSure] = useState(false);
  const { run, busy } = useAction();
  if (v.video_id || v.status === "producing") return null;
  return sure ? <span className="anim-fade flex items-center gap-1"><span className="mr-1 text-small text-muted">Delete {what}?</span><Button size="sm" variant="ghost" onClick={() => setSure(false)}>Keep it</Button>
    <Button size="sm" variant="danger" loading={busy === "del"} onClick={() => run("del", async () => { await api.del(`/api/videos/${v.id}`); reload(); }, "Deleted")}>Delete</Button></span>
    : <Button size="sm" variant="ghost" aria-label={`Delete ${what}`} title="Delete" icon={<Trash2 size={14} />} onClick={() => setSure(true)} />;
}
