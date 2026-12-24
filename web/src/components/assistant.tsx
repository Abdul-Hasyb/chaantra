import { ArrowUp, CircleAlert, Play, X } from "lucide-react";
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, type EventRow, type Project } from "../lib/api";
import { setZone } from "../lib/format";
import { changed } from "../lib/work";
import { Scribble, Tick } from "./motion";
import { Button, IconButton, clsx } from "./ui";

export type Step = {
  label: string; open?: string; confirm?: string | null; done?: string | null;
  call?: { method: "GET" | "POST" | "PATCH" | "DELETE"; url: string; body: Record<string, unknown> };
};
export type Answer = { reply: string; steps: Step[]; ideas?: string[]; note: string | null; ai: boolean };
export type Run = { state: "wait" | "run" | "ok" | "bad"; text?: string; to?: string; img?: string };
type Turn = { id: number; ask: string; answer?: Answer; error?: string; runs: Run[]; project: number | null; started?: number; newProject?: number };

type Ctx = { turns: Turn[]; ask: (text: string, project: number | null) => Promise<void>; run: (id: number) => Promise<void>; clear: () => void };
const AssistantCtx = createContext<Ctx>({ turns: [], ask: async () => {}, run: async () => {}, clear: () => {} });
export const useAssistant = () => useContext(AssistantCtx);

/** What a finished call really returned, in words. Background work says "started", never "done". */
function outcome(s: Step, r: Record<string, unknown>, pid: number | null): { text: string; to?: string; img?: string } {
  const n = (k: string) => Number(r?.[k] ?? 0);
  switch (s.done) {
    case "project": return { text: "Created", to: `/p/${r.id}` };
    case "jobs": return { text: "Started. It downloads the video first, then looks for moments", to: pid ? `/p/${pid}/generate` : undefined };
    case "samples": return n("added") ? { text: `${n("added")} added, learning started`, to: pid ? `/p/${pid}/references` : undefined } : { text: "Nothing new was added; those links may already be there" };
    case "bulk": return n("done") ? { text: `${n("done")} done${n("skipped") ? `, ${n("skipped")} skipped` : ""}`, to: pid ? `/p/${pid}/videos` : "/videos" } : { text: "Nothing changed; those videos had moved on already" };
    case "scene": return { text: String(r.did ?? "Changed"), img: `${s.call!.url.replace(/\/change$/, "/still")}?t=${Date.now()}` };
    case "undo": return { text: String(r.did ?? "Taken back"), img: `${s.call!.url.replace(/undo$/, "")}${r.scene}/still?t=${Date.now()}` };
    case "look": return { text: "Chosen. Videos in this project are drawn this way from now on" };
    case "copying": return { text: "Started. It downloads the video and studies how it is drawn, which takes a few minutes. The new look then shows up under Make a video" };
    case "making": return { text: "Started. You can watch the progress in the editor" };
    case "planned": return { text: n("planned") ? `${n("planned")} planned` : "No approved videos were waiting for a time", to: "/calendar" };
    case "setting": return { text: "Saved" };
    case "timetable": return { text: "Saved", to: pid ? `/p/${pid}/schedule` : undefined };
    case "started": return { text: "Started in the background", to: "/activity" };
    default: return { text: "Done" };
  }
}

/** Run steps one after another; what each one shows is what the app really answered. */
export async function runSteps(steps: Step[], project: number | null, set: (i: number, r: Run) => void, onProject?: (id: number) => void): Promise<Run[]> {
  let made: number | null = null;
  const all: Run[] = steps.map(() => ({ state: "wait" }));
  const show = set;
  set = (i, r) => { all[i] = r; show(i, r); };
  for (let i = 0; i < steps.length; i++) {
    const s = steps[i];
    if (!s.call) continue;
    set(i, { state: "run" });
    const url = s.call.url.replace("{project}", String(made ?? ""));
    try {
      const { method, body } = s.call;
      const r = (method === "PATCH" ? await api.patch(url, body) : method === "DELETE" ? await api.del(url) : await api.post(url, body)) as Record<string, unknown>;
      if (s.done === "project") { made = Number(r.id); onProject?.(made); }
      if (typeof body["learner.timezone"] === "string") setZone(body["learner.timezone"]);  // every time on screen follows
      set(i, { state: "ok", ...outcome(s, r, made ?? project) });
      if (["scene", "undo", "making"].includes(s.done ?? "")) changed("scenes");
      if (["look", "copying"].includes(s.done ?? "")) changed("look");
    } catch (e) {
      set(i, { state: "bad", text: (e as Error).message });
      break; // later steps can depend on this one
    }
  }
  return all;
}

export function AssistantProvider({ children, onChange }: { children: ReactNode; onChange: () => void }) {
  const [turns, setTurns] = useState<Turn[]>([]);
  const nav = useNavigate();
  const ref = useRef<Turn[]>([]);
  ref.current = turns;
  const patch = useCallback((id: number, f: (t: Turn) => Turn) => setTurns((x) => x.map((t) => (t.id === id ? f(t) : t))), []);

  const ask = useCallback(async (text: string, project: number | null) => {
    const id = Date.now();
    setTurns((x) => [...x.slice(-5), { id, ask: text, runs: [], project }]);
    try {
      const a = await api.post<Answer>("/api/assistant", { text, project });
      patch(id, (t) => ({ ...t, answer: a, runs: a.steps.map(() => ({ state: "wait" })) }));
      if (a.steps.length === 1 && a.steps[0].open && !a.reply) nav(a.steps[0].open);
    } catch (e) {
      patch(id, (t) => ({ ...t, error: (e as Error).message }));
    }
  }, [nav, patch]);

  const run = useCallback(async (id: number) => {
    const t = ref.current.find((x) => x.id === id);
    if (!t?.answer || t.started) return;
    patch(id, (x) => ({ ...x, started: Date.now() / 1000 }));
    await runSteps(t.answer.steps, t.project, (i, r) => patch(id, (x) => ({ ...x, runs: x.runs.map((o, k) => (k === i ? r : o)) })), (made) => patch(id, (x) => ({ ...x, newProject: made })));
    onChange();
  }, [onChange, patch]);

  return <AssistantCtx.Provider value={{ turns, ask, run, clear: () => setTurns([]) }}>{children}</AssistantCtx.Provider>;
}

/** What the bots reported since these steps ran: the app's own activity log, live. */
function Live({ since }: { since: number }) {
  const [rows, setRows] = useState<EventRow[]>([]);
  useEffect(() => {
    const load = () => api.get<EventRow[]>("/api/activity?limit=30").then((r) => setRows(r.filter((e) => e.at >= since - 1).slice(0, 4))).catch(() => {});
    load();
    const t = setInterval(load, 3000);
    const stop = setTimeout(() => clearInterval(t), 10 * 60 * 1000);
    return () => { clearInterval(t); clearTimeout(stop); };
  }, [since]);
  if (!rows.length) return null;
  return (
    <ul className="mt-3 space-y-1 border-l border-line-strong pl-3 text-[12px] text-muted" aria-label="Live activity">
      {rows.map((e) => <li key={e.id} className={clsx("line-clamp-2", e.level === "error" && "text-bad")}><span className="text-text/80">{e.bot}</span> {e.message}</li>)}
    </ul>
  );
}

export function StepList({ steps, runs, started, newProject }: { steps: Step[]; runs: Run[]; started: boolean; newProject?: number }) {
  const failed = runs.some((r) => r.state === "bad");
  const link = (s: Step) => s.open?.replace("{project}", String(newProject ?? ""));
  if (!steps.length) return null;
  return (
          <ol className="mt-3 [&>li]:mb-1.5">
            {steps.map((s, i) => {
              const r = runs[i];
              const to = link(s);
              if (to && !s.call) return (
                <li key={i} className={clsx("inline-block", i > 0 && steps[i - 1]?.open && !steps[i - 1]?.call && "ml-1.5")}>{to.includes("//")
                  ? <span title="Ready as soon as the project is created" className="inline-flex h-8 items-center rounded-lg border border-dashed border-line px-3 text-faint">{s.label}</span>
                  : <Link to={to} className={clsx("inline-flex h-8 items-center rounded-lg border border-line-strong px-3 font-medium transition-colors hover:border-faint hover:bg-raised", newProject && "anim-pop")}>{s.label}</Link>}</li>
              );
              return (
                <li key={i} className="flex gap-3">
                  <span className={clsx("mt-px flex h-5 w-5 shrink-0 items-center justify-center rounded-full border transition-colors",
                    r?.state === "ok" ? "border-ok bg-ok text-canvas" : r?.state === "bad" ? "border-bad bg-bad text-canvas" : "border-line-strong text-faint")}>
                    {r?.state === "ok" ? <Tick /> : r?.state === "bad" ? <X size={12} strokeWidth={3} /> : r?.state === "run" ? <span className="live-dot h-2 w-2 rounded-full bg-cue" /> : null}
                  </span>
                  <span className="min-w-0">
                    <span className="font-medium">{s.label}</span>
                    {s.confirm && !started && <span className="mt-0.5 flex items-start gap-1.5 text-[12px] text-cue"><CircleAlert size={13} className="mt-0.5 shrink-0" />{s.confirm}</span>}
                    {r?.text && <span className={clsx("block text-[12px]", r.state === "bad" ? "text-bad" : "text-muted")}>{r.text}{r.to && <> <Link to={r.to} className="text-text underline decoration-line-strong underline-offset-2 hover:decoration-text">Open</Link></>}</span>}
                    {r?.img && <img src={r.img} alt="The scene now" className="mt-2 w-full max-w-[300px] rounded-lg border border-line" />}
                    {failed && r?.state === "wait" && <span className="block text-[12px] text-faint">Not run, because the step before it failed</span>}
                  </span>
                </li>
              );
            })}
          </ol>
  );
}

/** Ready-made answers, when a request needs one more word from you. */
export function Ideas({ list, onPick }: { list?: string[]; onPick: (t: string) => void }) {
  if (!list?.length) return null;
  return <div className="mt-3 flex flex-wrap gap-2">{list.map((i) => <button key={i} onClick={() => onPick(i)} className="min-h-8 rounded-lg bg-raised px-3 py-1 text-left text-muted transition-colors hover:bg-line-strong/60 hover:text-text">{i[0].toUpperCase() + i.slice(1)}</button>)}</div>;
}

function TurnView({ t }: { t: Turn }) {
  const { run, ask } = useAssistant();
  const calls = t.answer?.steps.filter((s) => s.call) ?? [];
  const busy = t.runs.some((r) => r.state === "run");
  return (
    <li className="anim-pop border-t border-line px-5 py-4 first:border-0">
      <p className="text-[13px] text-muted">{t.ask}</p>
      {!t.answer && !t.error && <p className="mt-2 flex items-center gap-2.5 text-muted" role="status"><Scribble className="text-cue" /> Working out the steps</p>}
      {t.error && <p className="mt-2 text-bad">{t.error}</p>}
      {t.answer && <>
        {t.answer.reply && <p className="mt-1.5 max-w-[72ch] text-[14px] leading-relaxed">{t.answer.reply}</p>}
        <StepList steps={t.answer.steps} runs={t.runs} started={!!t.started} newProject={t.newProject} />
        {calls.length > 0 && !t.started && (
          <div className="mt-4 flex items-center gap-3">
            <Button variant="primary" icon={<Play size={13} />} onClick={() => run(t.id)}>{calls.length > 1 ? `Run ${calls.length} steps` : calls[0].confirm ? "Yes, do it" : "Do it"}</Button>
            <span className="text-[12px] text-faint">Nothing has changed yet</span>
          </div>
        )}
        <Ideas list={t.answer.ideas} onPick={(x) => ask(x, t.project)} />
        {t.started && !busy && calls.some((s) => ["jobs", "samples", "started", "bulk"].includes(s.done ?? "")) && <Live since={t.started} />}
        {t.answer.note && <p className="mt-2 text-[12px] text-faint">{t.answer.note}</p>}
      </>}
    </li>
  );
}

/** The command box. On Home it covers the whole app; inside a project it already knows which one you mean. */
export function CommandCenter({ project, ideas, autoFocus, big, placeholder }: { project?: Pick<Project, "id" | "name"> | null; ideas: string[]; autoFocus?: boolean; big?: boolean; placeholder?: string }) {
  const { turns, ask, clear } = useAssistant();
  const [text, setText] = useState("");
  const box = useRef<HTMLTextAreaElement>(null);
  const end = useRef<HTMLDivElement>(null);
  const mine = turns.filter((t) => t.project === (project?.id ?? null));
  const busy = mine.some((t) => (!t.answer && !t.error) || t.runs.some((r) => r.state === "run"));
  useEffect(() => { const b = box.current; if (b) { b.style.height = "0"; b.style.height = `${Math.min(b.scrollHeight, 180)}px`; } }, [text]);
  useEffect(() => { end.current?.scrollIntoView({ block: "nearest", behavior: "smooth" }); }, [mine.length]);
  const send = (t: string) => { if (!t.trim()) return; ask(t.trim(), project?.id ?? null); setText(""); };
  return (
    <div data-busy={busy} className="ask overflow-hidden rounded-2xl border border-line-strong bg-panel">
      {mine.length > 0 && (
        <div className="relative">
          <ol className="max-h-[46vh] overflow-y-auto" aria-live="polite">{mine.map((t) => <TurnView key={t.id} t={t} />)}</ol>
          <div ref={end} />
          <IconButton label="Clear" onClick={clear} className="absolute right-3 top-2.5"><X size={15} /></IconButton>
        </div>
      )}
      <form onSubmit={(e) => { e.preventDefault(); send(text); }} className={clsx("flex items-end gap-3 px-5", big ? "py-4" : "py-3", mine.length > 0 && "border-t border-line")}>
        <textarea ref={box} rows={1} autoFocus={autoFocus} value={text} onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(text); } }}
          aria-label={project ? `Ask about ${project.name}` : "Ask Chaantra"}
          placeholder={placeholder ?? (project ? `Ask or tell ${project.name} what to do` : "Paste a link, or say what you want made")}
          className={clsx("max-h-44 flex-1 resize-none self-center bg-transparent leading-relaxed outline-none placeholder:text-faint", big ? "text-[17px]" : "text-[14px]")} />
        <button type="submit" aria-label="Send" disabled={!text.trim()}
          className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-cue text-canvas transition enabled:hover:brightness-110 enabled:active:scale-95 disabled:bg-raised disabled:text-faint"><ArrowUp size={18} strokeWidth={2.4} /></button>
      </form>
      {ideas.length > 0 && !text && mine.length === 0 && (
        <div className="flex flex-wrap gap-2 px-5 pb-4">
          {ideas.map((i) => <button key={i} onClick={() => send(i)} className="h-8 rounded-lg bg-raised px-3 text-[13px] text-muted transition-colors hover:bg-line-strong/60 hover:text-text">{i}</button>)}
        </div>
      )}
    </div>
  );
}
