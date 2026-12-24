import { FileAudio, Pause, Play, RefreshCw, Upload, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { timecode } from "../lib/format";
import { Scribble } from "./motion";
import { IconButton, Note, clsx } from "./ui";

/** Drop files here, or press it to choose them. */
export function Drop({ accept, label, hint, onFiles, icon, multiple, busy, className, slim }: {
  accept: string; label: ReactNode; hint?: ReactNode; onFiles: (f: File[]) => void; icon?: ReactNode; multiple?: boolean; busy?: boolean; className?: string; slim?: boolean;
}) {
  const ref = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  return (
    <div role="button" tabIndex={0} aria-busy={busy} onClick={() => ref.current?.click()} onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); ref.current?.click(); } }}
      onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
      onDrop={(e) => { e.preventDefault(); setOver(false); const f = [...e.dataTransfer.files]; if (f.length) onFiles(f); }}
      className={clsx("flex cursor-pointer items-center gap-3.5 rounded-xl border border-dashed px-4 transition-colors", slim ? "py-2.5" : "py-5", over ? "border-text bg-raised" : "border-line-strong hover:border-faint hover:bg-raised/40", className)}>
      <span className={clsx("text-muted transition-transform duration-200", over && "-translate-y-0.5 text-text")}>{busy ? <Scribble className="text-cue" /> : icon ?? <Upload size={18} />}</span>
      <div className="min-w-0"><div>{busy ? "Adding…" : over ? "Let go to add it" : label}</div>{hint && <div className="text-small text-muted">{hint}</div>}</div>
      <input ref={ref} type="file" hidden accept={accept} multiple={multiple} onChange={(e) => { const f = [...(e.target.files ?? [])]; e.target.value = ""; if (f.length) onFiles(f); }} />
    </div>
  );
}

/** Your voiceover as it sounds: press anywhere on it to listen from there. */
export function Wave({ file, onRemove }: { file: File; onRemove: () => void }) {
  const url = useMemo(() => URL.createObjectURL(file), [file]);
  const audio = useRef<HTMLAudioElement>(null);
  const [peaks, setPeaks] = useState<number[] | null>(null);
  const [at, setAt] = useState(0);
  const [dur, setDur] = useState(0);
  const [on, setOn] = useState(false);
  useEffect(() => () => URL.revokeObjectURL(url), [url]);
  useEffect(() => {
    let alive = true;
    (async () => {
      try { // 8 kHz is plenty for a picture and keeps a long recording small in memory
        const buf = await new OfflineAudioContext(1, 1, 8000).decodeAudioData(await file.arrayBuffer());
        const d = buf.getChannelData(0), n = 180, step = Math.max(1, Math.floor(d.length / n)), out: number[] = [];
        for (let i = 0; i < n; i++) { let m = 0; for (let k = i * step; k < Math.min(d.length, (i + 1) * step); k += 4) m = Math.max(m, Math.abs(d[k])); out.push(m); }
        const top = Math.max(0.01, ...out);
        if (alive) { setPeaks(out.map((x) => x / top)); setDur(buf.duration); }
      } catch { if (alive) setPeaks([]); }
    })();
    return () => { alive = false; };
  }, [file]);
  const go = (x: number) => { const a = audio.current; if (a && dur) { a.currentTime = x * dur; setAt(x); } };
  return (
    <div className="flex items-center gap-4 rounded-xl border border-line bg-panel p-3">
      <audio ref={audio} src={url} onPlay={() => setOn(true)} onPause={() => setOn(false)} onLoadedMetadata={(e) => Number.isFinite(e.currentTarget.duration) && setDur(e.currentTarget.duration)} onTimeUpdate={(e) => setAt(e.currentTarget.currentTime / (e.currentTarget.duration || 1))} />
      <button aria-label={on ? "Pause your voiceover" : "Play your voiceover"} onClick={() => { const a = audio.current!; if (a.paused) a.play().catch(() => {}); else a.pause(); }} className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-text text-canvas transition hover:opacity-90 active:scale-95">{on ? <Pause size={16} fill="currentColor" /> : <Play size={16} fill="currentColor" className="ml-0.5" />}</button>
      <div className="min-w-0 flex-1">
        <div className="flex items-baseline gap-3 text-small"><span className="truncate font-medium text-body">{file.name}</span><span className="ml-auto shrink-0 text-muted num">{dur ? `${timecode(at * dur)} of ${timecode(dur)}` : ""}</span></div>
        {peaks == null ? <div className="mt-1.5 flex h-9 items-center gap-2 text-small text-muted"><Scribble className="text-cue" /> Reading it</div>
          : <div role="slider" tabIndex={0} aria-label="Position in the voiceover" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(at * 100)} onKeyDown={(e) => { if (e.key === "ArrowRight") go(Math.min(1, at + 0.02)); if (e.key === "ArrowLeft") go(Math.max(0, at - 0.02)); }}
              onClick={(e) => { const r = e.currentTarget.getBoundingClientRect(); go((e.clientX - r.left) / r.width); }} className="mt-1.5 flex h-9 cursor-pointer items-center gap-px">
              {(peaks.length ? peaks : Array.from({ length: 90 }, () => 0.12)).map((p, i, a) => <span key={i} className={clsx("min-w-0 flex-1 rounded-full", i / a.length <= at ? "bg-text" : "bg-line-strong")} style={{ height: `${Math.max(6, p * 100)}%` }} />)}
            </div>}
      </div>
      <IconButton label="Remove the voiceover" onClick={onRemove}><X size={16} /></IconButton>
    </div>
  );
}
export const AudioIcon = FileAudio;

/** What the director would draw for a line, in this project's look. The last picture stays until the new one is ready. */
export function LiveScene({ pid, text, direction = "", wide, stamp = "", className, children }: { pid: number; text: string; direction?: string; wide?: boolean; stamp?: string; className?: string; children?: ReactNode }) {
  const [n, setN] = useState(0);
  const [shown, setShown] = useState<string | null>(null);
  const [state, setState] = useState<"busy" | "ok" | "bad">("busy");
  const src = `/api/projects/${pid}/stickman/preview?direction=${encodeURIComponent(direction)}&text=${encodeURIComponent(text)}&n=${n}&look=${encodeURIComponent(stamp)}`;
  useEffect(() => { setN(0); }, [text, direction]);
  useEffect(() => {
    let alive = true;
    const t = setTimeout(() => {
      if (!alive) return;
      setState("busy");
      const im = new Image();
      im.onload = () => { if (alive) { setShown(src); setState("ok"); } };
      im.onerror = () => { if (alive) setState("bad"); };
      im.src = src;
    }, shown ? 500 : 0);
    return () => { alive = false; clearTimeout(t); };
  }, [src]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <figure className={className}>
      <div className={clsx("relative overflow-hidden rounded-2xl bg-paper", wide ? "aspect-video" : "mx-auto aspect-[9/16] max-h-[440px]")}>
        {shown && <img key={shown} src={shown} alt={`An idea for: ${text || direction}`} className="anim-fade absolute inset-0 h-full w-full object-cover" />}
        {state === "busy" && <span className="absolute inset-0 flex items-center justify-center bg-paper/40 text-paper-ink"><Scribble className="!h-5 !w-16" /></span>}
      </div>
      <figcaption className="mt-2.5 flex items-start gap-3 text-small text-muted"><span className="min-w-0 flex-1">{children}</span>
        <button onClick={() => setN(n + 1)} disabled={state === "busy"} className="group flex shrink-0 items-center gap-1.5 hover:text-text disabled:opacity-50"><RefreshCw size={12} className="transition-transform duration-500 group-hover:rotate-180" />Another idea</button></figcaption>
      {state === "bad" && <div className="mt-2"><Note tone="cue">That note couldn't be followed. Without an AI it understands places (night, camp, city, map), bigger or smaller, and adding or removing writing. With an AI connected in Settings you can ask for anything.</Note></div>}
    </figure>
  );
}
