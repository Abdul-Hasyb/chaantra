import { Check, Pencil, Play, Volume2, VolumeX, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api, fileUrl, thumbUrl, type Video } from "../lib/api";
import { cleanTitle, fmtDateTime, timecode } from "../lib/format";
import { leaveFrom } from "./motion";
import { Button, clsx, useToast } from "./ui";

/** The videos waiting for you, as a pile: watch the top one, decide, the next one comes up. */
export function Deck({ videos, reload }: { videos: Video[]; reload: () => void }) {
  const [gone, setGone] = useState<Record<number, "yes" | "no">>({});
  const [flying, setFlying] = useState<{ v: Video; to: "yes" | "no" } | null>(null);
  const [skip, setSkip] = useState(0);
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  const left = useMemo(() => videos.filter((v) => !gone[v.id]), [videos, gone]);
  const pile = left.length ? [...left.slice(skip % left.length), ...left.slice(0, skip % left.length)] : [];
  const top = pile[0];
  const decide = useCallback(async (to: "yes" | "no") => {
    if (!top || busy) return;
    setBusy(true);
    const v = top;
    try {
      const r = await api.patch<Video>(`/api/videos/${v.id}`, { action: to === "yes" ? "approve" : "reject" });
      setFlying({ v, to });
      setGone((g) => ({ ...g, [v.id]: to }));
      setTimeout(() => setFlying(null), 420);
      const back = async () => {
        try { await api.patch(`/api/videos/${v.id}`, { action: "unschedule" }); setGone((g) => { const n = { ...g }; delete n[v.id]; return n; }); reload(); }
        catch (e) { toast((e as Error).message, "bad"); }
      };
      toast(to === "yes" ? (r.publish_at ? `Approved. It goes out ${fmtDateTime(r.publish_at)}` : r.channel_key ? "Approved. It gets a time soon" : "Approved. It waits until this project has a channel") : "Rejected", to === "yes" ? "ok" : "muted", back);
      reload();
    } catch (e) { toast((e as Error).message, "bad"); }
    setBusy(false);
  }, [top, busy, reload, toast]);
  if (!top && !flying) return null;
  const wide = (top ?? flying!.v).wide;
  const shape = wide ? "aspect-video w-full" : "aspect-[9/16] h-full";
  return (
    <section aria-label="Waiting for you" className={clsx("flex", wide ? "flex-col gap-5" : "gap-9 pr-1")}>
      <div className={clsx("relative shrink-0", wide ? "aspect-video w-full" : "aspect-[9/16] h-[392px]")}>
        {pile.slice(1, 3).reverse().map((v, i, a) => {
          const d = a.length - i;
          return <img key={v.id} src={v.has_thumb ? thumbUrl(v.id) : undefined} alt="" className={clsx("absolute inset-0 h-full w-full rounded-2xl bg-raised object-cover brightness-50 transition-transform duration-300 ease-[cubic-bezier(.2,.8,.2,1)]")}
            style={{ transform: `translate(${d * 9}px, ${d * -7}px) rotate(${d * 1.6}deg) scale(${1 - d * 0.02})` }} />;
        })}
        {top && <Clip key={top.id} v={top} className={clsx(shape, "absolute inset-0")} />}
        {flying && <img src={flying.v.has_thumb ? thumbUrl(flying.v.id) : undefined} alt="" className={clsx("pointer-events-none absolute inset-0 z-10 h-full w-full rounded-2xl object-cover", flying.to === "yes" ? "fly-yes" : "fly-no")} />}
      </div>
      {top && (
        <div className="flex min-w-0 flex-1 flex-col">
          <p className="text-small text-cue">{left.length} waiting for you</p>
          <h3 className="display mt-1 text-[19px] leading-snug">{cleanTitle(top.title) || "Untitled"}</h3>
          <p className="mt-1 text-small text-muted num">{timecode(top.duration)} long{top.job_id && top.start != null ? `, from ${timecode(top.start)} in the stream` : ""}</p>
          {top.transcript && <p className="mt-3 line-clamp-6 text-body leading-relaxed text-muted">{top.transcript}</p>}
          {top.checks.some((c) => !c.ok) && <p className="mt-2 text-small text-cue">{top.checks.filter((c) => !c.ok).map((c) => c.detail).slice(0, 2).join(". ")}</p>}
          <div className="mt-auto flex flex-wrap items-center gap-2 pt-4">
            <Button variant="primary" icon={<Check size={15} />} disabled={busy} onClick={() => decide("yes")}>Approve</Button>
            <Button variant="danger" icon={<X size={15} />} disabled={busy} onClick={() => decide("no")}>Reject</Button>
            <span className="flex">
              <Link to={`/p/${top.project_id}/editor/${top.id}`} aria-label="Open in the editor" title="Open in the editor" onClick={(e) => leaveFrom(`v${top.id}`, e.currentTarget.closest("section")?.querySelector("[data-clip]"))}
                className="flex h-9 w-9 items-center justify-center rounded-lg text-muted transition-colors hover:bg-raised hover:text-text"><Pencil size={15} /></Link>
              {left.length > 1 && <button onClick={() => setSkip((s) => s + 1)} className="h-9 rounded-lg px-2.5 text-muted transition-colors hover:bg-raised hover:text-text">Later</button>}
            </span>
          </div>
        </div>
      )}
    </section>
  );
}

/** A video you can watch where it lies. It plays when you press it, with sound. */
export function Clip({ v, className }: { v: Video; className?: string }) {
  const ref = useRef<HTMLVideoElement>(null);
  const [on, setOn] = useState(false);
  const [playing, setPlaying] = useState(false);
  const [mute, setMute] = useState(false);
  const [at, setAt] = useState(0);
  useEffect(() => { if (on) ref.current?.play().catch(() => {}); }, [on]);
  const press = () => { if (!v.has_file) return; if (!on) { setOn(true); return; } const el = ref.current!; if (el.paused) el.play(); else el.pause(); };
  return (
    <div data-clip className={clsx("deck-in group/c overflow-hidden rounded-2xl bg-black", className)}>
      {on ? <video ref={ref} src={fileUrl(v.id)} muted={mute} playsInline className="h-full w-full object-cover" onPlay={() => setPlaying(true)} onPause={() => setPlaying(false)}
        onTimeUpdate={(e) => setAt(e.currentTarget.currentTime / (e.currentTarget.duration || 1))} poster={v.has_thumb ? thumbUrl(v.id) : undefined} />
        : v.has_thumb ? <img src={thumbUrl(v.id)} alt="" className="h-full w-full object-cover" /> : null}
      <button onClick={press} disabled={!v.has_file} aria-label={playing ? "Pause" : "Play"} className="absolute inset-0 flex items-center justify-center">
        {!v.has_file ? <span className="rounded-lg bg-black/70 px-2 py-1 text-small text-white">The file isn't on this computer</span>
          : <span className={clsx("flex h-14 w-14 items-center justify-center rounded-full bg-black/55 text-white backdrop-blur-sm transition duration-200", playing ? "scale-90 opacity-0" : "group-hover/c:scale-105")}><Play size={22} fill="currentColor" className="ml-0.5" /></span>}
      </button>
      {on && <>
        <button onClick={() => setMute(!mute)} aria-label={mute ? "Sound on" : "Sound off"} className="absolute right-2 top-2 flex h-8 w-8 items-center justify-center rounded-lg bg-black/55 text-white opacity-0 transition-opacity focus-visible:opacity-100 group-hover/c:opacity-100">{mute ? <VolumeX size={15} /> : <Volume2 size={15} />}</button>
        <input type="range" min={0} max={1} step={0.001} value={at} aria-label="Position" onChange={(e) => { const el = ref.current!; el.currentTime = Number(e.target.value) * (el.duration || 0); setAt(Number(e.target.value)); }} className="seek absolute inset-x-3 bottom-2.5" />
      </>}
    </div>
  );
}
