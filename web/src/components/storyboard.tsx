import { ChevronDown, Clapperboard, Sparkles, Undo2 } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type RefObject } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../lib/api";
import { useApi } from "../lib/hooks";
import { timecode } from "../lib/format";
import { onChanged, setWork, tellChat, useWork } from "../lib/work";
import { Button, Modal, Skeleton, clsx, useAction } from "./ui";

type Scene = { i: number; start: number; end: number; text: string; set?: string | null; changed: boolean; ai: boolean; fixed: string[]; key: string };
type Board = { scenes: Scene[]; changed: number; fixed: number };

/** Every scene of a drawn video as it is planned now. The line shows the whole film; the pictures below follow it. */
export function Storyboard({ id, player, locked, reload, wide }: { id: number; player: RefObject<HTMLVideoElement | null>; locked: boolean; reload: () => void; wide: boolean }) {
  const { data, reload: again } = useApi<Board>(`/api/videos/${id}/scenes`);
  const { scene, chat } = useWork();
  const { run, busy } = useAction();
  const [sp, setSp] = useSearchParams();
  const [sure, setSure] = useState(false);
  const [fixes, setFixes] = useState(false);
  const [now, setNow] = useState(0);
  const [time, setTime] = useState(0);
  const strip = useRef<HTMLOListElement>(null);
  useEffect(() => onChanged("scenes", () => { again(); reload(); }), [again, reload]);
  useEffect(() => { setWork({ video: id, scene: null }); return () => setWork({ video: null, scene: null }); }, [id]);
  const show = useCallback((i: number) => strip.current?.children[i]?.scrollIntoView({ behavior: "smooth", block: "nearest", inline: "center" }), []);
  useEffect(() => {
    const v = player.current;
    if (!v || !data) return;
    const f = () => { setTime(v.currentTime); setNow((was) => {
      const i = data.scenes.findIndex((s) => v.currentTime < s.end);
      if (i >= 0 && i !== was) { if (!v.paused) show(i); return i; }
      return was;
    }); };
    v.addEventListener("timeupdate", f); v.addEventListener("seeking", f);
    return () => { v.removeEventListener("timeupdate", f); v.removeEventListener("seeking", f); };
  }, [player, data, show]);
  // the chosen scene stays in view, also when the chat opens and the strip gets narrower
  useEffect(() => { if (scene != null) { const t = setTimeout(() => show(scene), 320); return () => clearTimeout(t); } }, [scene, chat, show]);
  const pick = useCallback((s: Scene, keep = false) => {
    setWork({ scene: scene === s.i && !keep ? null : s.i });
    const v = player.current;
    if (v) { v.pause(); v.currentTime = s.start + Math.min(1, (s.end - s.start) * .7); setTime(v.currentTime); }
  }, [player, scene]);
  const asked = sp.get("scene");  // opened from a picture elsewhere
  useEffect(() => {
    if (!data || !asked) return;
    const s = data.scenes[Number(asked) - 1];
    const t = setTimeout(() => { if (s) pick(s, true); setSp({}, { replace: true }); }, 350);
    return () => clearTimeout(t);
  }, [data, asked]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!data) return <div className="p-5"><Skeleton className="h-6 w-full" /><div className="mt-4 flex gap-2">{[0, 1, 2, 3, 4, 5].map((i) => <Skeleton key={i} className={wide ? "h-[86px] w-[152px]" : "h-[138px] w-[78px]"} />)}</div></div>;
  if (!data.scenes.length) return null;
  const sel = scene != null ? data.scenes[scene] : null;
  const total = Math.max(1, data.scenes[data.scenes.length - 1].end);
  const apply = () => run("apply", async () => { await api.post(`/api/videos/${id}/scenes/apply`); setSure(false); again(); reload(); }, "Drawing your changes");
  const scrub = (e: React.PointerEvent<HTMLDivElement>) => {
    const box = e.currentTarget.getBoundingClientRect();
    const go = (x: number) => { const t = Math.max(0, Math.min(0.999, (x - box.left) / box.width)) * total, v = player.current; if (v) v.currentTime = t; setTime(t); return t; };
    let t = go(e.clientX);
    const move = (ev: PointerEvent) => { t = go(ev.clientX); };
    const up = () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); const i = data.scenes.findIndex((s) => t < s.end); if (i >= 0) { setNow(i); show(i); } };
    window.addEventListener("pointermove", move); window.addEventListener("pointerup", up);
  };
  return (
    <section aria-label="Storyboard" className="px-5 pb-4 pt-3.5">
      <div className="mb-2.5 flex min-h-8 flex-wrap items-center gap-2">
        <h3 className="display text-sub">{data.scenes.length} scenes</h3>
        <span className="text-small text-muted num">{timecode(time)} of {timecode(total)}</span>
        {data.fixed > 0 && <button onClick={() => setFixes(!fixes)} aria-expanded={fixes} className="flex items-center gap-1 rounded-md px-1.5 py-1 text-small text-muted transition-colors hover:bg-raised hover:text-text">
          {data.fixed} fixed by the reviewer <ChevronDown size={13} className={clsx("transition-transform", fixes && "rotate-180")} /></button>}
        <span className="flex-1" />
        {data.changed > 0 && !locked && <span className="anim-pop flex gap-2">
          <Button size="sm" variant="ghost" icon={<Undo2 size={13} />} onClick={() => run("undo", async () => { await api.post(`/api/videos/${id}/scenes/undo`); again(); }, "Taken back")}>Undo</Button>
          <Button size="sm" variant="primary" icon={<Clapperboard size={13} />} onClick={() => setSure(true)}>Draw {data.changed} change{data.changed > 1 ? "s" : ""}</Button></span>}
      </div>
      <div className="unfold" data-open={fixes}><div>{fixes && <ul className="mb-3 max-h-36 overflow-y-auto rounded-lg border border-line text-small">
        {data.scenes.filter((s) => s.fixed.length).map((s) => (
          <li key={s.i} className="border-b border-line last:border-0">
            <button onClick={() => { pick(s, true); show(s.i); }} className="flex w-full items-baseline gap-3 px-3 py-1.5 text-left hover:bg-raised">
              <span className="w-[68px] shrink-0 whitespace-nowrap text-muted num">Scene {s.i + 1}</span><span className="min-w-0 flex-1">{s.fixed.map((x) => x[0].toUpperCase() + x.slice(1)).join("; ")}</span>
            </button>
          </li>))}
      </ul>}</div></div>
      {/* the whole film: one block for each scene, as long as it lasts */}
      <div onPointerDown={scrub} className="relative h-7 cursor-ew-resize touch-none select-none overflow-hidden rounded-lg bg-raised" role="slider" tabIndex={0} aria-label="Position in the film" aria-valuemin={0} aria-valuemax={Math.round(total)} aria-valuenow={Math.round(time)} aria-valuetext={`Scene ${now + 1}, ${timecode(time)}`}
        onKeyDown={(e) => { const d = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0; if (d) { e.preventDefault(); const s = data.scenes[Math.max(0, Math.min(data.scenes.length - 1, now + d))]; pick(s, true); setNow(s.i); show(s.i); } }}>
        {data.scenes.map((s) => <span key={s.i} className={clsx("pointer-events-none absolute inset-y-0 border-r border-panel", scene === s.i ? "bg-cue" : s.changed ? "bg-cue/60" : now === s.i ? "bg-faint" : s.i % 2 ? "bg-line-strong/70" : "bg-line-strong/40")} style={{ left: `${(s.start / total) * 100}%`, width: `${((s.end - s.start) / total) * 100}%` }} />)}
        <span className="pointer-events-none absolute inset-y-0 w-[2px] bg-text" style={{ left: `calc(${(time / total) * 100}% - 1px)` }} />
      </div>
      <ol ref={strip} className="mt-3 flex gap-2 overflow-x-auto pb-2">
        {data.scenes.map((s) => (
          <li key={s.i} className="shrink-0">
            <button onClick={() => pick(s)} aria-pressed={scene === s.i} title={s.text} className={clsx("block text-left", wide ? "w-[152px]" : "w-[78px]")}>
              <span className={clsx("relative block overflow-hidden rounded-lg border-2 bg-paper transition-colors", wide ? "aspect-video" : "aspect-[9/16]", scene === s.i ? "border-cue" : now === s.i ? "border-text" : "border-transparent hover:border-line-strong")}>
                <img src={`/api/videos/${id}/scenes/${s.i}/still?k=${s.key}`} alt="" loading="lazy" className="h-full w-full object-cover" />
                <span className="absolute left-1 top-1 rounded bg-black/70 px-1 text-[10px] font-medium text-white num">{s.i + 1}</span>
                {s.changed && <span className="absolute right-1 top-1 rounded bg-cue px-1 text-[10px] font-semibold text-canvas">Changed</span>}
              </span>
              <span className="mt-1 block truncate text-micro text-muted"><span className="num">{timecode(s.start)}</span> {s.text}</span>
            </button>
          </li>
        ))}
      </ol>
      <div className="unfold" data-open={!!sel}><div>{sel && (
        <div className="flex flex-wrap items-center gap-2 pt-2">
          <p className="mr-2 min-w-0 max-w-[60ch] flex-1 basis-60"><span className="text-muted">Scene {sel.i + 1}:</span> {sel.text}{sel.fixed.length > 0 && <span className="block text-small text-faint">Reviewer: {sel.fixed.join("; ")}</span>}</p>
          {locked ? null : sel.set ? <span className="text-small text-muted">Your approved opening. Ask in the chat to restage it.</span> : <>
            {[["Another idea", "show a different idea"], ["Bigger", "make it bigger"], ["At night", "put it at night"], ["No writing", "remove the text"]].map(([l, t]) => (
              <Button key={l} size="sm" onClick={() => tellChat(`Scene ${sel.i + 1}: ${t}`)}>{l}</Button>))}
            <span className="flex items-center gap-1 text-small text-muted"><Sparkles size={13} className="text-cue" /> or say it in the chat</span>
          </>}
        </div>)}</div></div>
      <Modal open={sure} onClose={() => setSure(false)} title="Draw your changes?" footer={<><Button variant="ghost" onClick={() => setSure(false)}>Not yet</Button><Button variant="primary" loading={busy === "apply"} onClick={apply}>Draw them</Button></>}>
        The changed scenes are drawn and the video is put together again. The new version replaces the current one.
      </Modal>
    </section>
  );
}
