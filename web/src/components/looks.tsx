import { Trash2, Wand2 } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { useApi } from "../lib/hooks";
import { onChanged } from "../lib/work";
import { Scribble, Tick } from "./motion";
import { Button, Input, Note, Skeleton, clsx, useAction } from "./ui";

export type Looks = { current: string; job: { source: string; state: string; error?: string } | null; looks: { key: string; name: string; copied: boolean; notes: string[]; source?: string }[] };

/** Choose how this project's videos are drawn, or copy the drawing style of any video. */
export function LookPicker({ pid, onPick }: { pid: number; onPick?: (key: string) => void }) {
  const { data, reload, setData } = useApi<Looks>(`/api/projects/${pid}/look`, { poll: 5000 });
  const { run, busy } = useAction();
  const [link, setLink] = useState("");
  useEffect(() => onChanged("look", reload), [reload]);
  if (!data) return <div className="grid grid-cols-2 gap-4 @min-[760px]:grid-cols-3">{[0, 1, 2].map((i) => <Skeleton key={i} className="aspect-video rounded-xl" />)}</div>;
  const use = (key: string) => run(key, async () => { setData(await api.post<Looks>(`/api/projects/${pid}/look`, { use: key })); onPick?.(key); }, "Look chosen. New videos are drawn this way");
  const copy = () => run("copy", async () => { await api.post(`/api/projects/${pid}/look`, { copy: link.trim() }); setLink(""); reload(); }, "Studying that video now");
  const file = (f?: File) => f && run("file", async () => { const d = new FormData(); d.append("file", f); await api.post(`/api/projects/${pid}/look/file`, d); reload(); }, "Studying that video now");
  const now = data.looks.find((l) => l.key === data.current);
  const working = data.job?.state === "working";
  return (
    <div>
      <ul className="grid grid-cols-2 gap-x-4 gap-y-5 @min-[760px]:grid-cols-3">
        {data.looks.map((l) => {
          const on = data.current === l.key;
          return (
            <li key={l.key} className="group relative">
              <button onClick={() => !on && use(l.key)} disabled={!!busy && busy !== l.key} aria-pressed={on} className="block w-full text-left">
                <span className={clsx("relative block aspect-video overflow-hidden rounded-xl border-2 bg-paper transition-[border-color,transform] duration-200", on ? "border-text" : "border-transparent group-hover:-translate-y-0.5 group-hover:border-line-strong")}>
                  <span className="absolute inset-0 flex items-center justify-center text-paper-faint"><Scribble /></span>
                  <img src={`/api/projects/${pid}/look/${l.key}/picture`} alt={`A scene in the ${l.name} look`} loading="lazy" className="relative h-full w-full object-cover" />
                  {on && <span className="anim-pop absolute bottom-2 right-2 flex h-6 w-6 items-center justify-center rounded-full bg-text text-canvas"><Tick size={13} /></span>}
                  {busy === l.key && <span className="absolute inset-0 flex items-center justify-center bg-black/40 text-white"><Scribble /></span>}</span>
                <span className="mt-2 flex items-baseline gap-2"><span className={clsx("truncate", on ? "font-medium" : "text-muted group-hover:text-text")}>{l.name}</span>{l.copied && <span className="text-small text-faint">copied</span>}{on && <span className="ml-auto text-small text-muted">In use</span>}</span>
              </button>
              {l.copied && <button aria-label={`Remove ${l.name}`} title="Remove" onClick={() => run("rm", async () => setData(await api.post<Looks>(`/api/projects/${pid}/look`, { forget: l.key })), "Removed")}
                className="absolute right-2 top-2 flex h-7 w-7 items-center justify-center rounded-lg bg-black/60 text-white opacity-0 transition-opacity focus-visible:opacity-100 group-hover:opacity-100"><Trash2 size={13} /></button>}
            </li>
          );
        })}
        {working && <li className="anim-fade"><span className="flex aspect-video items-center justify-center rounded-xl border-2 border-dashed border-line-strong text-cue"><Scribble className="!h-5 !w-16" /></span><span className="mt-2 block text-muted">Studying a video</span></li>}
      </ul>
      {now?.notes?.map((n) => <div key={n} className="mt-4"><Note>{n}</Note></div>)}
      <div className="mt-8 rounded-2xl border border-line bg-panel p-5">
        <h3 className="display text-sub">Copy the style of any video</h3>
        <p className="mt-1 max-w-[76ch] text-muted">It takes the colours, the line, the texture, the camera and the pace, and draws your video that way. The result is always a flat drawing, not 3D or anime. Your stickman stays yours and nobody gets a face.</p>
        <form className="mt-4 flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); if (link.trim()) copy(); }}>
          <Input value={link} onChange={(e) => setLink(e.target.value)} placeholder="Paste a link to the video" className="!h-10 min-w-56 flex-1" aria-label="Video whose style to copy" />
          <Button type="submit" variant="primary" className="!h-10" icon={<Wand2 size={15} />} loading={busy === "copy"} disabled={!link.trim() || working}>Copy its style</Button>
          <label className={clsx("inline-flex h-10 cursor-pointer items-center rounded-lg border border-line px-3.5 font-medium transition-colors hover:border-line-strong hover:bg-raised", (working || !!busy) && "pointer-events-none opacity-50")}>{busy === "file" ? "Reading the file" : "Use a video file"}
            <input type="file" accept="video/*" className="sr-only" disabled={!!busy || working} onChange={(e) => { file(e.target.files?.[0]); e.target.value = ""; }} /></label>
        </form>
        {working ? <p className="mt-3 flex items-center gap-2.5 text-small text-muted"><Scribble className="text-cue" /> Studying how that video is drawn. It appears above when it's ready.</p>
          : data.job?.state === "failed" ? <p className="mt-3 text-small text-bad">That style couldn't be copied: {data.job.error}</p> : null}
      </div>
    </div>
  );
}
