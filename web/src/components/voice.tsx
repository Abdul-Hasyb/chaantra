import { Play, Square } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api, type StoryCfg } from "../lib/api";
import { useApi } from "../lib/hooks";
import { Choice } from "./form";
import { Scribble } from "./motion";
import { Button, Field, Note, Select, clsx, useAction } from "./ui";

type ToolVoices = { groups: Record<string, string[]>; labels: Record<string, string>; emotions: Record<string, string>; default: string; running: boolean };
type Voices = { voiceover: ToolVoices; edge: Record<string, Record<string, string>> };
export type VoiceCfg = Pick<StoryCfg, "tts" | "voice" | "emotion" | "speed" | "rate" | "language">;

export const DEFAULT_VOICE: VoiceCfg = { tts: "voiceover", voice: "am_michael", emotion: "", speed: 1 };

/** The language a voice speaks, so the writer writes in it. */
export function voiceLanguage(v: VoiceCfg): string {
  if (v.tts === "edge") return v.voice?.startsWith("ur-") ? "Urdu" : v.voice?.startsWith("hi-") ? "Hindi" : "English";
  return v.voice?.startsWith("ur_") ? "Urdu" : "English";
}

const SAMPLE: Record<string, string> = {
  English: "In 1947, a line was drawn across the map in just five weeks. Millions of lives changed overnight.",
  Urdu: "انیس سو سینتالیس میں صرف پانچ ہفتوں میں نقشے پر ایک لکیر کھینچ دی گئی۔",
  Hindi: "उन्नीस सौ सैंतालीस में, सिर्फ पांच हफ्तों में नक्शे पर एक रेखा खींच दी गई।",
};

export function VoicePicker({ value, onChange }: { value: VoiceCfg; onChange: (v: VoiceCfg) => void }) {
  const { data, reload } = useApi<Voices>("/api/tts/voices", { poll: 15000 });
  const [playing, setPlaying] = useState<"idle" | "loading" | "playing">("idle");
  const [err, setErr] = useState<string | null>(null);
  const audio = useRef<HTMLAudioElement | null>(null);
  const tool = value.tts !== "edge";
  const urdu = tool && value.voice?.startsWith("ur_");
  useEffect(() => () => { audio.current?.pause(); }, []);

  const hear = async () => {
    if (playing !== "idle") { audio.current?.pause(); setPlaying("idle"); return; }
    setErr(null); setPlaying("loading");
    try {
      const r = await fetch("/api/tts/preview", {
        method: "POST", headers: { "content-type": "application/json" },
        body: JSON.stringify({ engine: tool ? "voiceover" : "edge", voice: value.voice, emotion: value.emotion,
          speed: value.speed, rate: value.rate, text: SAMPLE[voiceLanguage(value)] }),
      });
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? `Error ${r.status}`);
      const url = URL.createObjectURL(await r.blob());
      audio.current?.pause();
      audio.current = new Audio(url);
      audio.current.onended = () => setPlaying("idle");
      await audio.current.play();
      setPlaying("playing");
      reload();
    } catch (e) { setErr((e as Error).message); setPlaying("idle"); }
  };

  const setEngine = (tts: "voiceover" | "edge") => onChange(tts === "edge"
    ? { ...value, tts, voice: "en-US-AndrewMultilingualNeural", emotion: "" }
    : { ...value, tts, voice: data?.voiceover.default ?? "am_michael" });

  return (
    <div className="space-y-4">
      <Choice label="Where the voice comes from" className="grid-cols-1 sm:grid-cols-2" value={(value.tts ?? "voiceover") as "voiceover" | "edge"} onChange={setEngine} items={[
        { value: "voiceover", title: "My Voiceover Tool", text: "With emotion and Urdu. On this computer, and free for monetised videos in English." }, { value: "edge", title: "Microsoft voices", text: "Natural voices in many languages. Needs internet." }]} />

      <div className="grid sm:grid-cols-[1fr_auto] gap-3 items-end">
        <Field label="Voice">
          <Select value={value.voice ?? ""} onChange={(e) => onChange({ ...value, voice: e.target.value, ...(e.target.value.startsWith("ur_") ? { emotion: "" } : {}) })}>
            {tool
              ? Object.entries(data?.voiceover.groups ?? {}).map(([g, vs]) => (
                <optgroup key={g} label={g}>{vs.map((v) => <option key={v} value={v}>{data?.voiceover.labels[v] ?? v}</option>)}</optgroup>))
              : Object.entries(data?.edge ?? {}).map(([g, vs]) => (
                <optgroup key={g} label={g}>{Object.entries(vs).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</optgroup>))}
          </Select>
        </Field>
        <Button onClick={hear} icon={playing === "loading" ? <Scribble className="!w-7 text-cue" /> : playing === "playing" ? <Square size={12} /> : <Play size={14} />}>
          {playing === "loading" ? "Making it" : playing === "playing" ? "Stop" : "Hear"}
        </Button>
      </div>

      {tool ? (
        <div className="grid sm:grid-cols-2 gap-3">
          <Field label="Emotion" hint={urdu ? "Emotion works with the English voices only." : "Uses Chatterbox. Slower to make, so “None” is quickest."}>
            <Select value={value.emotion ?? ""} disabled={urdu} onChange={(e) => onChange({ ...value, emotion: e.target.value })}>
              <option value="">None</option>
              {Object.entries(data?.voiceover.emotions ?? {}).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </Select>
          </Field>
          <Field label={`Speed, ${Math.round((value.speed ?? 1) * 100)}%`} hint={value.emotion ? "Emotion lines keep their natural pace." : undefined}>
            <input type="range" min={0.8} max={1.3} step={0.05} value={value.speed ?? 1} onChange={(e) => onChange({ ...value, speed: Number(e.target.value) })}
              className="h-8 w-full accent-[var(--text)]" aria-label="Speed" />
          </Field>
        </div>
      ) : (
        <Field label="Speed" hint="Empty matches your sample videos. Example: +10% or -5%.">
          <input value={value.rate ?? ""} onChange={(e) => onChange({ ...value, rate: e.target.value })} placeholder="auto"
            className="h-9 w-32 rounded-lg border border-line-strong bg-canvas px-3" />
        </Field>
      )}

      {tool && data && !data.voiceover.running && (
        <Note>Your Voiceover Tool isn't open. Chaantra starts it by itself when it needs a voice (the first sample takes a minute while the model loads).</Note>
      )}
      {urdu && <Note tone="cue">The Urdu voice may only be used for videos that don't earn money. It's fine for testing.</Note>}
      {err && <Note tone="bad">{err}</Note>}
    </div>
  );
}

/** Your own voice tool, as one of the services. */
export function VoiceoverTool() {
  const { data, reload } = useApi<{ found: boolean; dir: string; python: string | null; running: boolean; emotion: { state?: string; message?: string } | null }>("/api/voiceover/status", { poll: 5000 });
  const [starting, setStarting] = useState(false);
  const { run } = useAction();
  if (!data) return null;
  const state = data.running ? "Running" : !data.found ? "Its folder wasn't found" : !data.python ? "Its environment is missing" : starting ? "Starting" : "Not running. It starts when it's needed";
  return (
    <section data-setting="My Voiceover Tool" className="grid gap-x-10 gap-y-4 border-t border-line py-7 @min-[760px]:grid-cols-[minmax(0,1fr)_minmax(0,1.25fr)]">
      <div><h2 className="display text-sub">My Voiceover Tool</h2>
        <p className={clsx("mt-1 flex items-center gap-2", !data.running && "text-muted")}><span className={clsx("h-2 w-2 rounded-full", data.running ? "bg-ok" : starting ? "live-dot bg-cue" : data.found && data.python ? "bg-faint" : "bg-cue")} />{state}</p>
        <p className="mt-2 max-w-[48ch] text-muted">Your own voices, with emotion and Urdu, made on this computer.</p></div>
      <div className="min-w-0 self-center">
        <p className="break-all text-small text-muted">{data.dir}</p>
        {data.running && data.emotion?.state && <p className="mt-1 text-small text-muted">Emotion engine: {data.emotion.state}{data.emotion.message ? `, ${data.emotion.message}` : ""}</p>}
        {!data.python && data.found && <p className="mt-1 text-small text-muted">Create the “voiceover” conda environment. The tool's README explains it under Setup.</p>}
        {data.found && data.python && !data.running && <Button className="mt-3" loading={starting} onClick={() => run("vo", async () => { setStarting(true); try { await api.post("/api/voiceover/start"); } finally { setTimeout(() => { setStarting(false); reload(); }, 8000); } })}>Start it now</Button>}
      </div>
    </section>
  );
}
