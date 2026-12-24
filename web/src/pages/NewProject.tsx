import { ChevronDown, Mic } from "lucide-react";
import { useMemo, useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { useCrumbs } from "../App";
import { Choice, Group, Line } from "../components/form";
import { Tile, useProjects } from "../components/shell";
import { EMPTY_TT, perWeek, TimetableEditor } from "../components/timetable";
import { Button, Input, Modal, Page, Select, Textarea, Toggle, clsx, useAction } from "../components/ui";
import { DEFAULT_VOICE, VoicePicker, voiceLanguage, type VoiceCfg } from "../components/voice";
import { api, type Channel, type Project } from "../lib/api";
import { useApi } from "../lib/hooks";
import { projectRoom } from "../lib/rooms";
import { Colours, COLORS } from "./ProjectSettings";

type Purpose = "clips" | "drawn" | "footage";
const PURPOSES: { id: Purpose; title: string; text: string; art: ReactNode; example: string }[] = [
  { id: "clips", title: "Clips from streams", text: "Finds the best moments of long streams and cuts them into Shorts.", art: <ClipsArt />, example: "GTA 6 Clips" },
  { id: "drawn", title: "Drawn videos", text: "Your script and voice, drawn by hand scene by scene, told by your stickman.", art: <DrawnArt />, example: "Islamic History" },
  { id: "footage", title: "Videos with real footage", text: "Your script and voice over real clips, with captions.", art: <FootageArt />, example: "Strange Borders" },
];

/** A stream as a strip of tape, and one moment lifted out of it. */
function ClipsArt() {
  return (
    <svg viewBox="0 0 240 130" className="h-full w-full" fill="none" aria-hidden>
      <rect x="18" y="92" width="204" height="20" rx="4" className="fill-line-strong" />
      {[40, 72, 128, 176, 202].map((x, i) => <rect key={x} x={x} y="92" width={i === 2 ? 20 : 5} height="20" className={i === 2 ? "fill-cue" : "fill-faint"} />)}
      <path d="M138 90V80" className="stroke-cue" strokeWidth="2" strokeDasharray="3 3" />
      <g className="art-lift"><rect x="117" y="14" width="38" height="66" rx="6" className="fill-text" /><circle cx="136" cy="38" r="9" className="fill-line-strong" /><path d="M121 62c2-9 28-9 30 0v13h-30z" className="fill-line-strong" /><rect x="123" y="66" width="26" height="5" rx="2" className="fill-cue" /></g>
    </svg>
  );
}
/** Paper, a storyteller without a face, a flag and a hill. */
function DrawnArt() {
  return (
    <svg viewBox="0 0 240 130" className="h-full w-full" fill="none" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <rect x="22" y="10" width="196" height="110" rx="6" className="fill-paper" />
      <g className="stroke-paper-ink" strokeWidth="2.4"><path d="M30 98c40-9 70 4 104-2s52-3 78 1" /><circle cx="84" cy="44" r="11" className="fill-[#f6f3ea]" /><path d="M84 55v28M84 83l-8 16M84 83l8 16M84 63l-13 9M84 62l26-7" /><path d="M76 58c5 3 12 3 16-1l3 9" stroke="#c78a1e" strokeWidth="4" /></g>
      <g className="art-wave"><path d="M160 99V34" className="stroke-paper-ink" strokeWidth="2.4" /><path d="M160 36c12-6 20 5 34-1v20c-14 6-22-5-34 1z" fill="#6f93b5" className="stroke-paper-ink" strokeWidth="2" /></g>
    </svg>
  );
}
/** Three real shots, one after the other. */
function FootageArt() {
  return (
    <svg viewBox="0 0 240 130" className="h-full w-full" fill="none" aria-hidden>
      <g className="art-slide"><rect x="24" y="30" width="112" height="66" rx="6" className="fill-line" /><rect x="62" y="24" width="122" height="74" rx="6" className="fill-line-strong" /><rect x="96" y="17" width="126" height="82" rx="7" className="fill-text" /><path d="M96 78l28-26 20 17 22-25 56 42v7a6 6 0 0 1-6 6H103a7 7 0 0 1-7-7z" className="fill-line-strong" /><circle cx="196" cy="38" r="8" className="fill-cue" /></g>
      <rect x="132" y="106" width="54" height="6" rx="3" className="fill-faint" />
    </svg>
  );
}

export default function NewProject() {
  useCrumbs([{ label: "Projects", to: "/projects" }, { label: "New project" }]);
  const nav = useNavigate();
  const { reload, projects } = useProjects();
  const { data: channels } = useApi<Channel[]>("/api/channels");
  const { run, busy } = useAction();
  const [kind, setKind] = useState<Purpose | null>(null);
  const [voice, setVoice] = useState(false);
  const [more, setMore] = useState(false);
  const [f, setF] = useState(() => ({
    name: "", description: "", color: COLORS[projects.length % COLORS.length], long: true, channel_key: "none", newKey: "", channel_url: "", import_channel: true, permission_note: "",
    layout: "auto", captions: true, genre: "story", script_mode: "own" as "ai" | "own", minutes: 8, voice: DEFAULT_VOICE as VoiceCfg, style_notes: "", useTimetable: false, timetable: EMPTY_TT,
  }));
  const up = (p: Partial<typeof f>) => setF((x) => ({ ...x, ...p }));
  const clips = kind === "clips", type = clips ? "clips" : f.long ? "long" : "short";
  const channel = f.channel_key === "__new" ? f.newKey.trim() : f.channel_key === "none" ? "" : f.channel_key;
  const taken = projects.some((p) => p.name.toLowerCase() === f.name.trim().toLowerCase());
  const missing = !kind ? "Choose what you want to make" : !f.name.trim() ? "Give it a name" : taken ? "You already have a project with that name" : f.channel_key === "__new" && !channel ? "Give the new channel a short name" : f.useTimetable && !perWeek(f.timetable) ? "Add at least one posting time" : null;
  const room = useMemo(() => (kind ? projectRoom({ id: 0, name: f.name.trim() || PURPOSES.find((p) => p.id === kind)!.example, kind: clips ? "clips" : "story", project_type: type, color: f.color, drawn: kind === "drawn",
    counts: { making: 0, sources: 0, review: 0 } } as unknown as Project) : null), [kind, f.name, f.color, clips, type]);

  const create = () => run("create", async () => {
    const p = await api.post<Project>("/api/projects", {
      name: f.name.trim(), description: f.description, color: f.color, project_type: type,
      channel_key: channel, channel_url: channel ? f.channel_url : "", import_channel: !!channel && f.import_channel, permission_note: f.permission_note,
      edit: clips ? { layout: f.layout, captions: f.captions } : {},
      story: clips ? undefined : { ...f.voice, language: voiceLanguage(f.voice), genre: kind === "drawn" ? "stickman" : f.genre, script_mode: f.script_mode, style_notes: f.style_notes, ...(f.long ? { minutes: f.minutes } : {}) },
      timetable: f.useTimetable ? { ...f.timetable, enabled: true } : null,
    });
    reload();
    nav(`/p/${p.id}`);
    return p;
  }, `${f.name.trim()} is ready`);

  return (
    <Page className="mx-auto max-w-5xl pt-8">
      <h1 className="display text-title @min-[700px]:text-[38px]">What do you want to make?</h1>
      <div role="radiogroup" aria-label="What this project makes" className="mt-7 grid gap-4 @min-[720px]:grid-cols-3">
        {PURPOSES.map((p) => {
          const on = kind === p.id;
          return (
            <button key={p.id} type="button" role="radio" aria-checked={on} onClick={() => setKind(p.id)}
              className={clsx("art group overflow-hidden rounded-2xl border text-left transition-[border-color,background-color,opacity] duration-200 @max-[720px]:grid @max-[720px]:grid-cols-[200px_minmax(0,1fr)] @max-[720px]:items-center", on ? "border-text bg-raised/70" : "border-line bg-panel hover:border-line-strong", kind && !on && "opacity-60 hover:opacity-100")}>
              <span className="block aspect-[240/130] px-4 pt-4">{p.art}</span>
              <span className="block px-5 pb-5 pt-3"><span className="display block text-[19px]">{p.title}</span><span className="mt-1 block text-muted">{p.text}</span></span>
            </button>
          );
        })}
      </div>

      <div className="unfold" data-open={!!kind}><div>{kind && <div className="space-y-12 pb-4 pt-12">
        <div className="grid items-end gap-x-10 gap-y-6 @min-[820px]:grid-cols-[minmax(0,1fr)_auto]">
          <label className="block"><span className="text-muted">Call it</span>
            <input autoFocus value={f.name} onChange={(e) => up({ name: e.target.value })} placeholder={PURPOSES.find((p) => p.id === kind)!.example} aria-label="Project name" className="display mt-1 w-full border-b-2 border-line-strong bg-transparent pb-2 text-[34px] leading-tight outline-none transition-colors placeholder:text-faint/60 focus:border-text focus-visible:outline-none" /></label>
          <Colours value={f.color} onChange={(c) => up({ color: c })} />
        </div>
        {room && <figure key={kind} className="anim-fade" aria-label="Its workspace">
          <div className="flex flex-wrap items-center gap-1 rounded-2xl border border-line bg-panel px-4 py-3"><Tile color={f.color} story={!clips} size={24} /><span className="display ml-1.5 mr-3 max-w-52 truncate text-sub">{room.name}</span>{room.stations.map((s, i) => <span key={s.label} className={clsx("flex h-8 items-center rounded-lg px-3", i === 0 ? "bg-raised font-medium" : "text-muted")}>{s.label}</span>)}</div>
          <figcaption className="mt-2 text-small text-muted">Its workspace has only what this kind of work needs.</figcaption></figure>}

        {!clips && <Group title="The videos">
          <Line label="Shape"><Choice label="Shape" className="grid-cols-2" value={f.long ? "long" : "short"} onChange={(v) => up({ long: v === "long" })} items={[{ value: "long", title: "Long", text: "Wide, 16:9" }, { value: "short", title: "Short", text: "Upright, 9:16" }]} /></Line>
          <Line label="Scripts"><Choice label="Scripts" className="grid-cols-2" value={f.script_mode} onChange={(v) => up({ script_mode: v })} items={[{ value: "own", title: "I write them", text: "Paste a script or a voiceover" }, { value: "ai", title: "Write them for me", text: "You approve every one" }]} /></Line>
          {kind === "footage" && <Line label="Kind" htmlFor="genre"><Select id="genre" value={f.genre} onChange={(e) => up({ genre: e.target.value })}>{[["story", "Story"], ["documentary", "Documentary"], ["educational", "Educational"], ["explainer", "Explainer"]].map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select></Line>}
        </Group>}

        <Group title="Where it posts" text="You can leave this for later. Nothing is scheduled or uploaded until a project has a channel.">
          <Line label="YouTube channel" hint="Each project posts to one channel." htmlFor="chan"><Select id="chan" value={f.channel_key} onChange={(e) => up({ channel_key: e.target.value })}>
            <option value="none">No channel yet</option>{channels?.map((c) => <option key={c.key} value={c.key}>{c.title ? `${c.title} (${c.key})` : c.key}{c.connected ? "" : ", not connected"}</option>)}<option value="__new">A new channel</option></Select>
            {f.channel_key === "__new" && <div className="anim-fade mt-3"><Input autoFocus value={f.newKey} onChange={(e) => up({ newKey: e.target.value.replace(/\s+/g, "") })} placeholder="A short name, like history" aria-label="Short name for the new channel" /><p className="mt-1.5 text-small text-muted">You connect it afterwards under Publishing, Channels.</p></div>}</Line>
          {channel && <Line label="Videos already on that channel" hint="Brings them in with their views and post times, so Chaantra can learn from them."><Toggle checked={f.import_channel} onChange={(v) => up({ import_channel: v })} label={f.import_channel ? "Bring them in" : "Leave them"} />
            {f.import_channel && <Input value={f.channel_url} onChange={(e) => up({ channel_url: e.target.value })} placeholder="Channel link, if it isn't connected" aria-label="Channel link" className="mt-2" />}</Line>}
          <Line label="Posting times" hint={f.useTimetable ? undefined : "It tries different times on this channel and keeps what gets views."}><Choice label="Posting times" className="grid-cols-2" value={f.useTimetable ? "own" : "learn"} onChange={(v) => up({ useTimetable: v === "own" })} items={[{ value: "learn", title: "Learn the best" }, { value: "own", title: "I set them" }]} /></Line>
        </Group>
        {f.useTimetable && <div className="anim-fade !mt-6"><TimetableEditor value={f.timetable} onChange={(t) => up({ timetable: t })} /></div>}

        <div>
          <button type="button" onClick={() => setMore(!more)} aria-expanded={more} className="flex items-center gap-2 text-muted hover:text-text"><ChevronDown size={16} className={clsx("transition-transform", more && "rotate-180")} />{clips ? "Look of the clips, permission and notes" : "Voice, length and notes"}</button>
          <div className="unfold" data-open={more}><div><div className="pt-4"><div className="divide-y divide-line border-y border-line">
            {clips ? <>
              <Line label="Layout" hint="Auto copies the layout of your sample Shorts." htmlFor="lay"><Select id="lay" value={f.layout} onChange={(e) => up({ layout: e.target.value })}><option value="auto">Auto, learned from samples</option><option value="blur_fill">Blurred background</option><option value="face_crop">Follows the face</option><option value="split">Facecam on top, gameplay below</option><option value="center_crop">Centre crop</option></Select></Line>
              <Line label="Word-by-word captions"><Toggle checked={f.captions} onChange={(v) => up({ captions: v })} label={f.captions ? "On" : "Off"} /></Line>
              <Line label="Permission note" hint="How and when the creator agreed to be clipped." htmlFor="perm"><Input id="perm" value={f.permission_note} onChange={(e) => up({ permission_note: e.target.value })} /></Line>
            </> : <>
              <Line label="Voice" hint="Used when you don't add your own voiceover."><Button type="button" icon={<Mic size={14} />} onClick={() => setVoice(true)}>Hear or change the voice</Button></Line>
              {f.long && <Line label="Length to aim for" hint="For scripts written for you. Your own can be any length." htmlFor="len"><Select id="len" value={f.minutes} onChange={(e) => up({ minutes: Number(e.target.value) })}>{[3, 5, 8, 10, 12, 15, 20].map((m) => <option key={m} value={m}>about {m} minutes</option>)}</Select></Line>}
              <Line label="Style notes" hint="Tone, pacing, what to avoid. The writer follows these." htmlFor="notes"><Textarea id="notes" rows={3} value={f.style_notes} onChange={(e) => up({ style_notes: e.target.value })} /></Line>
            </>}
            <Line label="Description" hint="Optional. What this project makes." htmlFor="descr"><Textarea id="descr" rows={2} value={f.description} onChange={(e) => up({ description: e.target.value })} /></Line>
          </div></div></div></div>
        </div>
      </div>}</div></div>

      {kind && <div data-savebar className="anim-pop sticky bottom-5 z-20 mt-6 flex justify-center">
        <div className="flex w-full max-w-2xl items-center gap-3 rounded-2xl border border-line-strong bg-panel py-2.5 pl-6 pr-2.5" style={{ boxShadow: "var(--shadow)" }}>
          <span className={clsx("mr-auto", missing ? "text-muted" : "text-text")}>{missing ?? (clips ? "Next, paste a stream or add style samples" : "Next, bring your script or voiceover")}</span>
          <Button variant="ghost" onClick={() => nav("/projects")}>Cancel</Button>
          <Button variant="primary" className="!h-11 !px-5 !text-[14px]" disabled={!!missing} loading={busy === "create"} onClick={create}>Create project</Button></div></div>}
      <Modal open={voice} onClose={() => setVoice(false)} title="The voice of this project" footer={<Button variant="primary" onClick={() => setVoice(false)}>Done</Button>}><VoicePicker value={f.voice} onChange={(v) => up({ voice: v })} /></Modal>
    </Page>
  );
}
