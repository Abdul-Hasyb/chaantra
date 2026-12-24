import { ArrowUp, Check, MessageCircle, Play, Trash2, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useMatch } from "react-router-dom";
import { api } from "../lib/api";
import { useLocal } from "../lib/hooks";
import { setWork, useWork } from "../lib/work";
import { Ideas, runSteps, StepList, type Run, type Step } from "./assistant";
import { Scribble, usePresence } from "./motion";
import { useProjects } from "./shell";
import { Button, IconButton, clsx } from "./ui";

type Past = { label: string; ok?: boolean | null; said?: string | null };
type Msg = { id: number; role: "user" | "assistant"; text: string; steps?: Step[]; runs?: Run[]; started?: boolean; note?: string | null; past?: Past[]; ideas?: string[]; made?: number };
/** Steps that are quick and can be taken back run at once; the rest wait for your click. */
const AT_ONCE = new Set(["scene", "undo", "look", "copying"]);

/** The chat beside your work. It knows the open project, video and scene, and remembers each project's conversation. */
export function ChatDock() {
  const [open, setOpen] = useLocal("chat-open", false);
  const { projects, reload } = useProjects();
  const m = useMatch("/p/:pid/*");
  const project = projects.find((p) => p.id === Number(m?.params.pid)) ?? null;
  const pid = m ? Number(m.params.pid) || null : null;
  const work = useWork();
  const [talks, setTalks] = useState<Record<string, Msg[]>>({});
  const [ai, setAi] = useState(true);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const box = useRef<HTMLTextAreaElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const loads = useRef<Record<string, Promise<void>>>({});
  const key = String(pid ?? "all");
  const msgs = talks[key] ?? [];
  const put = useCallback((k: string, f: (x: Msg[]) => Msg[]) => setTalks((t) => ({ ...t, [k]: f(t[k] ?? []) })), []);

  /** The saved conversation is read once for each project, before anything new is added to it. */
  const load = useCallback((k: string, p: number | null) => (loads.current[k] ??= api.get<{ ai: boolean; messages: Msg[] }>(`/api/chat${p ? `?project=${p}` : ""}`)
    .then((r) => { put(k, (now) => [...r.messages, ...now]); setAi(r.ai); })
    .catch(() => { delete loads.current[k]; })), [put]);
  useEffect(() => { if (open) load(key, pid); }, [open, key, pid, load]);
  useEffect(() => { setWork({ chat: open }); }, [open]);
  useEffect(() => { list.current?.scrollTo({ top: list.current.scrollHeight }); }, [msgs, busy, open]);
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "j") { e.preventDefault(); setOpen((o) => !o); } };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [setOpen]);
  useEffect(() => { if (open) box.current?.focus(); }, [open]);
  useEffect(() => { const b = box.current; if (b) { b.style.height = "0"; b.style.height = `${Math.min(b.scrollHeight, 160)}px`; } }, [text, open]);

  const run = useCallback(async (k: string, p: number | null, id: number, steps: Step[]) => {
    put(k, (x) => x.map((q) => (q.id === id ? { ...q, started: true } : q)));
    const results = await runSteps(steps, p, (i, r) => put(k, (x) => x.map((q) => (q.id === id ? { ...q, runs: (q.runs ?? []).map((o, n) => (n === i ? r : o)) } : q))),
      (made) => put(k, (x) => x.map((q) => (q.id === id ? { ...q, made } : q))));
    api.post(`/api/chat/${id}/result`, { results }).catch(() => {});
    const at = steps.filter((s, i) => s.done === "scene" && results[i]?.state === "ok").pop()?.call?.url.match(/scenes\/(\d+)\//);
    if (at) setWork({ scene: Number(at[1]) });  // the storyboard goes there, and "now make it smaller" means this one
    reload();
  }, [put, reload]);

  const say = useCallback(async (t: string) => {
    if (!t.trim() || busy) return;
    const k = key, p = pid;
    setText(""); setBusy(true);
    await load(k, p);
    put(k, (x) => [...x, { id: -Date.now(), role: "user", text: t.trim() }]);
    try {
      const a = await api.post<{ id: number; reply: string; steps: Step[]; ideas?: string[]; note: string | null; ai: boolean }>("/api/chat", { text: t.trim(), project: p, video: work.video, scene: work.scene });
      setAi(a.ai);
      put(k, (x) => [...x, { id: a.id, role: "assistant", text: a.reply, steps: a.steps, runs: a.steps.map(() => ({ state: "wait" })), note: a.note, ideas: a.ideas }]);
      const calls = a.steps.filter((s) => s.call);
      if (calls.length && calls.every((s) => !s.confirm && AT_ONCE.has(s.done ?? ""))) await run(k, p, a.id, a.steps);
    } catch (e) {
      put(k, (x) => [...x, { id: -Date.now(), role: "assistant", text: (e as Error).message }]);
    } finally { setBusy(false); }
  }, [busy, key, pid, work.video, work.scene, load, put, run]);

  // something elsewhere asked the chat (a scene in the storyboard)
  const seen = useRef(0);
  useEffect(() => {
    if (!work.asked || work.asked.at === seen.current) return;
    seen.current = work.asked.at;
    setOpen(true);
    say(work.asked.text);
  }, [work.asked, say, setOpen]);

  const { here } = usePresence(open, 300);
  if (!here) return (
    <button onClick={() => setOpen(true)} aria-label="Open chat" title="Chat (Ctrl J)"
      className="anim-pop fixed bottom-5 right-5 z-30 flex h-12 w-12 items-center justify-center rounded-2xl bg-cue text-canvas transition hover:brightness-110 active:scale-95" style={{ boxShadow: "var(--shadow)" }}>
      <MessageCircle size={21} strokeWidth={2.2} />
    </button>
  );
  const about = work.video && work.scene != null ? `scene ${work.scene + 1}` : work.video ? "this video" : project ? project.name : "everything";
  const ideas = work.video ? [ai ? "Which scenes are weak?" : "Is everything right?", "Copy the style of a video", "Scene 12, put it at night"] : project?.kind === "story" ? ["What's happening?", "Use the chalkboard look", "Copy the style of a video"] : ["What's happening right now?", "How are my videos doing?", "Why did videos fail?"];
  return (
    <aside aria-label="Chat" inert={!open} data-open={open} className="dock z-30 h-full shrink-0 overflow-hidden max-[860px]:fixed max-[860px]:inset-y-0 max-[860px]:right-0">
     <div className="flex h-full w-[var(--dock)] flex-col border-l border-line bg-panel">
      <header className="flex h-16 shrink-0 items-center gap-2 pl-5 pr-2">
        <div className="min-w-0 flex-1"><div className="display text-[17px] leading-tight">Chat</div><div className="truncate text-[12px] text-muted">About {about}</div></div>
        {msgs.length > 0 && <IconButton label="Clear this conversation" onClick={() => api.del(`/api/chat${pid ? `?project=${pid}` : ""}`).then(() => put(key, () => []))}><Trash2 size={15} /></IconButton>}
        <IconButton label="Close chat" onClick={() => setOpen(false)}><X size={17} /></IconButton>
      </header>
      <div ref={list} className="min-h-0 flex-1 space-y-4 overflow-y-auto px-5 pb-4" aria-live="polite">
        {msgs.length === 0 && (
          <div className="pt-6">
            <p className="text-[15px] leading-relaxed">{work.video ? "Tell me what you want changed in this video. Name a scene by its number or its time." : project?.kind === "story" ? "Ask me anything about this project, or send me a link to a video whose drawing style you like." : "Ask me anything, or tell me what to do."}</p>
            <div className="mt-4 flex flex-col items-start gap-2">{ideas.map((i) => (
              <button key={i} onClick={() => (i.startsWith("Copy the style") ? (setText("Copy the animation style of "), box.current?.focus()) : say(i))} className="rounded-lg bg-raised px-3 py-1.5 text-left text-muted transition-colors hover:text-text">{i}</button>))}</div>
          </div>
        )}
        {msgs.map((q) => q.role === "user" ? (
          <p key={q.id} className="anim-pop ml-auto w-fit max-w-[88%] whitespace-pre-wrap break-words rounded-2xl rounded-br-md bg-raised px-3.5 py-2">{q.text}</p>
        ) : (
          <div key={q.id} className="anim-pop max-w-full">
            {q.text && <p className="whitespace-pre-wrap break-words text-[14px] leading-relaxed">{q.text}</p>}
            {q.steps && <StepList steps={q.steps} runs={q.runs ?? []} started={!!q.started} newProject={q.made} />}
            {q.steps?.some((s) => s.call) && !q.started && (
              <Button className="mt-3" variant="primary" icon={<Play size={13} />} onClick={() => run(key, pid, q.id, q.steps!)}>{q.steps.some((s) => s.confirm) ? "Yes, do it" : "Do it"}</Button>)}
            {q.past && q.past.length > 0 && (
              <ul className="mt-1 space-y-1 text-[13px] text-muted">{q.past.map((x, i) => (
                <li key={i} className="flex gap-2">
                  {x.ok ? <Check size={14} className="mt-0.5 shrink-0 text-ok" /> : x.ok === false ? <X size={14} className="mt-0.5 shrink-0 text-bad" /> : <span className="mt-2 h-1 w-1 shrink-0 rounded-full bg-faint" />}
                  <span>{x.label}{x.said ? <span className="block text-[12px]">{x.said}</span> : x.ok == null ? <span className="block text-[12px]">Not run</span> : null}</span>
                </li>))}</ul>)}
            <Ideas list={q.ideas} onPick={say} />
            {q.note && <p className="mt-2 text-[12px] text-faint">{q.note}</p>}
          </div>
        ))}
        {busy && <p className="anim-fade flex items-center gap-2.5 text-muted" role="status"><Scribble className="text-cue" /> {ai ? "Thinking" : "Working on it"}</p>}
      </div>
      {!ai && <p className="mx-5 mb-3 rounded-lg bg-cue-soft px-3 py-2 text-[12px] leading-relaxed text-cue">I understand the usual requests. To talk freely with me and get scenes designed by AI, <Link to="/integrations" className="underline underline-offset-2">connect an AI</Link>.</p>}
      <form onSubmit={(e) => { e.preventDefault(); say(text); }} data-busy={busy} className="ask mx-4 mb-4 flex items-end gap-2 overflow-hidden rounded-2xl border border-line-strong bg-canvas py-2 pl-4 pr-2">
        <textarea ref={box} rows={1} value={text} onChange={(e) => setText(e.target.value)} aria-label="Message" placeholder={work.scene != null ? `Change scene ${work.scene + 1}` : "Write a message"}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); say(text); } }} className="max-h-40 flex-1 resize-none self-center bg-transparent leading-relaxed outline-none placeholder:text-faint" />
        <button type="submit" aria-label="Send" disabled={!text.trim() || busy} className={clsx("flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-cue text-canvas transition enabled:hover:brightness-110 disabled:bg-raised disabled:text-faint")}><ArrowUp size={16} strokeWidth={2.4} /></button>
      </form>
     </div>
    </aside>
  );
}
