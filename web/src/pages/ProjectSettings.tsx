import { Download, FolderOpen, Mic } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useCrumbs } from "../App";
import { Group, Line, SaveBar, useSpot } from "../components/form";
import { LoadingPage, ProjectGate, useProject } from "../components/project";
import { useProjects } from "../components/shell";
import { Button, Input, Modal, Page, PageHeader, Select, Textarea, Toggle, useAction } from "../components/ui";
import { DEFAULT_VOICE, VoicePicker, voiceLanguage, type VoiceCfg } from "../components/voice";
import { api, type Channel, type Project } from "../lib/api";
import { useApi } from "../lib/hooks";

export const COLORS = ["#F0A53A", "#6B8EEB", "#3FB884", "#E5534B", "#B57EDC", "#4FB3BF", "#D6C25A"];
export function Colours({ value, onChange }: { value: string; onChange: (c: string) => void }) {
  return <div role="radiogroup" aria-label="Colour" className="flex flex-wrap gap-2">{(COLORS.includes(value) ? COLORS : [value, ...COLORS]).map((c) => (
    <button key={c} type="button" role="radio" aria-checked={value === c} aria-label={`Colour ${c}`} onClick={() => onChange(c)} className="h-8 w-8 rounded-[10px] transition-[box-shadow,transform] duration-200 hover:scale-105" style={{ background: c, boxShadow: value === c ? "0 0 0 2px var(--canvas), 0 0 0 4px var(--text)" : "none" }} />))}</div>;
}

const fromProject = (p: Project) => {
  const st = p.story ?? {}, e = p.edit ?? {};
  return {
    description: p.description, color: p.color, channel_key: p.channel_key ?? "", upload_mode: p.upload_mode ?? "ahead", channel_url: p.channel_url ?? "", permission_note: p.permission_note ?? "",
    title_template: p.title_template ?? "", description_template: p.description_template ?? "",
    layout: String(e.layout ?? "auto"), captions: e.captions !== false, words: String(e.words_per_caption ?? 3), punch: String(e.punch_zoom ?? "auto"), facecam: ((e.facecam_rect as number[] | undefined) ?? []).join(", "),
    effects: String(st.effects ?? "on"), genre: String(st.genre ?? "story"), script_mode: st.script_mode ?? "ai", minutes: String(st.minutes ?? 8), style_notes: String(st.style_notes ?? ""),
    voice: (st.voice ? { tts: st.tts ?? "edge", voice: st.voice, emotion: st.emotion ?? "", speed: st.speed ?? 1, rate: st.rate ?? "" } : DEFAULT_VOICE) as VoiceCfg,
  };
};
type F = ReturnType<typeof fromProject>;

export default function ProjectSettings() {
  const { pid, project: p, error, reload } = useProject();
  const { reload: reloadAll } = useProjects();
  useCrumbs([{ label: "Projects", to: "/projects" }, { label: p?.name ?? "…", to: `/p/${pid}` }, { label: "Settings" }]);
  const { data: chans } = useApi<Channel[]>("/api/channels");
  const [f, setF] = useState<F | null>(null);
  const [link, setLink] = useState<string | null>(null);
  const [voice, setVoice] = useState(false);
  const { run, busy } = useAction();
  useEffect(() => { if (p && !f) setF(fromProject(p)); }, [p, f]);
  useSpot(!!f);
  const old = useMemo(() => (p ? fromProject(p) : null), [p]);
  if (!p || !f || !old) return <ProjectGate error={error}><LoadingPage /></ProjectGate>;
  const up = (x: Partial<F>) => setF({ ...f, ...x });
  const dirty = (Object.keys(f) as (keyof F)[]).filter((k) => JSON.stringify(f[k]) !== JSON.stringify(old[k]));
  const has = (...k: (keyof F)[]) => k.some((x) => dirty.includes(x));
  const clips = p.kind === "clips", long = !!p.wide, drawn = f.genre === "stickman";
  const save = () => run("s", async () => {
    const body: Record<string, unknown> = {};
    for (const k of ["description", "color", "channel_key", "upload_mode", "channel_url", "permission_note", "title_template", "description_template"] as const) if (has(k)) body[k] = f[k];
    if (has("layout", "captions", "words", "punch", "facecam")) {
      const rect = f.facecam.trim() ? f.facecam.split(",").map(Number) : null;
      if (rect && (rect.length !== 4 || rect.some((n) => !Number.isFinite(n)))) throw new Error("The facecam box needs four numbers, for example 0.7, 0.05, 0.28, 0.3");
      body.edit = { ...(p.edit ?? {}), layout: f.layout, captions: f.captions, facecam_rect: rect, ...(has("words") ? { words_per_caption: Number(f.words) } : {}), ...(has("punch") ? { punch_zoom: f.punch } : {}) };
    }
    if (has("genre", "script_mode", "minutes", "style_notes", "voice", "effects")) body.story = { ...(p.story ?? {}), ...f.voice, language: voiceLanguage(f.voice), script_mode: f.script_mode, style_notes: f.style_notes, genre: f.genre, ...(drawn ? { effects: f.effects } : {}), ...(long ? { minutes: Number(f.minutes) } : {}) };
    const now = await api.patch<Project>(`/api/projects/${pid}`, body);
    setF(fromProject(now)); reload(); reloadAll();
  }, "Saved");
  return (
    <>
      <PageHeader title={`${p.name} settings`} description="Only for this project." />
      <Page className="max-w-4xl space-y-14">
        <Group title="Project">
          <Line label="Name" hint="Renaming would move the project's folder, so it stays as it is for now."><p className="font-medium">{p.name}</p></Line>
          <Line label="Description" htmlFor="desc"><Textarea id="desc" rows={2} value={f.description} onChange={(e) => up({ description: e.target.value })} placeholder="What this project makes" /></Line>
          <Line label="Colour" hint="Marks this project in calendars and lists."><Colours value={f.color} onChange={(c) => up({ color: c })} /></Line>
          <Line label="Folder" hint={<span className="break-all">{p.folder}</span>}><Button icon={<FolderOpen size={14} />} onClick={() => run("open", () => api.post(`/api/projects/${pid}/open-folder`))}>Open the folder</Button></Line>
        </Group>

        <Group title="Channel">
          <Line label="Posts to" hint={has("channel_key") ? "Videos that aren't on YouTube yet move to the new channel and get new times." : undefined} htmlFor="ch"><Select id="ch" value={f.channel_key} onChange={(e) => up({ channel_key: e.target.value })}>
            <option value="">No channel yet</option>{f.channel_key && !chans?.some((c) => c.key === f.channel_key) && <option value={f.channel_key}>{f.channel_key}</option>}
            {chans?.map((c) => <option key={c.key} value={c.key}>{c.title ? `${c.title} (${c.key})` : c.key}{c.connected ? "" : ", not connected"}</option>)}</Select>
            <p className="mt-1.5 text-small text-muted"><Link to="/channels" className="underline decoration-line-strong underline-offset-4 hover:text-text">Connect a channel</Link></p></Line>
          <Line label="When videos go up" hint={f.upload_mode === "live" ? "Each video goes up at its time and is public straight away, like uploading it yourself. Chaantra has to be open then; the tray is fine." : "Videos go up to two days early as private, and YouTube makes them public at the set time, even if your PC is off."} htmlFor="um">
            <Select id="um" value={f.upload_mode} onChange={(e) => up({ upload_mode: e.target.value as "ahead" | "live" })}><option value="ahead">Early, public at the time</option><option value="live">At the time, public right away</option></Select></Line>
          <Line label="Channel link" htmlFor="cl"><Input id="cl" value={f.channel_url} onChange={(e) => up({ channel_url: e.target.value })} placeholder="https://www.youtube.com/@yourchannel" /></Line>
          {clips && <Line label="Permission note" hint="How and when the creator agreed to be clipped." htmlFor="pn"><Input id="pn" value={f.permission_note} onChange={(e) => up({ permission_note: e.target.value })} /></Line>}
          <Line label="Bring in videos already on the channel" hint="Adds them as published, with their views and post times, and as style samples."><div className="flex gap-2"><Input value={link ?? f.channel_url} onChange={(e) => setLink(e.target.value)} aria-label="Channel to bring in" placeholder="Not needed if it's connected" className="min-w-0 flex-1" />
            <Button icon={<Download size={14} />} loading={busy === "imp"} onClick={() => run("imp", () => api.post(`/api/projects/${pid}/import-channel`, { channel_url: link ?? f.channel_url }), "Bringing them in. This takes a few minutes")}>Bring in</Button></div></Line>
        </Group>

        {clips ? <>
          <Group title="How clips look">
            <Line label="Layout" htmlFor="ly"><Select id="ly" value={f.layout} onChange={(e) => up({ layout: e.target.value })}><option value="auto">Auto, as learned from your samples</option><option value="blur_fill">Blurred background</option><option value="face_crop">Follows the face</option><option value="split">Facecam on top, gameplay below</option><option value="center_crop">Centre crop</option></Select></Line>
            <Line label="Captions" hint="Word by word, in the font from Settings."><Toggle checked={f.captions} onChange={(v) => up({ captions: v })} label={f.captions ? "On" : "Off"} /></Line>
            <Line label="Words in one caption" htmlFor="wc"><Select id="wc" value={f.words} onChange={(e) => up({ words: e.target.value })} className="w-28">{[1, 2, 3, 4, 5].map((n) => <option key={n}>{n}</option>)}</Select></Line>
            <Line label="Punch zoom on the best moment" htmlFor="pz"><Select id="pz" value={f.punch} onChange={(e) => up({ punch: e.target.value })}><option value="auto">Auto, as learned</option><option value="on">On</option><option value="off">Off</option></Select></Line>
            <Line label="Facecam box" hint="Only for the facecam layout: left, top, width and height as parts of the picture. Empty finds it by itself." htmlFor="fc"><Input id="fc" value={f.facecam} onChange={(e) => up({ facecam: e.target.value })} placeholder="0.7, 0.05, 0.28, 0.3" /></Line>
          </Group>
          <Group title="Titles and descriptions" text={<>Use {"{hook}"} for the best line said in the clip and {"{streamer}"} for the creator. In the description, {"{source_url}"} is the link to the stream.</>}>
            <Line label="Title" htmlFor="tt"><Input id="tt" value={f.title_template} onChange={(e) => up({ title_template: e.target.value })} /></Line>
            <Line label="Description of each clip" htmlFor="dt"><Textarea id="dt" rows={4} value={f.description_template} onChange={(e) => up({ description_template: e.target.value })} /></Line>
          </Group>
        </> : <Group title="How videos are made" text={`${long ? "Wide 16:9 videos, 1920 × 1080" : "Upright 9:16 videos, 1080 × 1920"}${drawn ? ", drawn scene by scene." : ", with real footage."}`}>
          <Line label="Kind of video" hint={drawn ? "Every scene is drawn, with your stickman as the storyteller." : undefined} htmlFor="kv"><Select id="kv" value={f.genre} onChange={(e) => up({ genre: e.target.value })}>{[["stickman", "Drawn, with my stickman"], ["story", "Story, with real footage"], ["documentary", "Documentary, with real footage"], ["educational", "Educational, with real footage"], ["explainer", "Explainer, with real footage"]].map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select></Line>
          <Line label="Scripts" htmlFor="sm"><Select id="sm" value={f.script_mode} onChange={(e) => up({ script_mode: e.target.value as "ai" | "own" })}><option value="own">I write my own</option><option value="ai">Written for me</option></Select></Line>
          {long && <Line label="Length to aim for" hint="For scripts written for you. Your own can be any length." htmlFor="mn"><Select id="mn" value={f.minutes} onChange={(e) => up({ minutes: e.target.value })}>{[...new Set([3, 5, 8, 10, 12, 15, 20, Number(f.minutes)])].sort((a, b) => a - b).map((m) => <option key={m} value={m}>about {m} minutes</option>)}</Select></Line>}
          <Line label="Voice" hint="Used when you don't add your own voiceover."><Button icon={<Mic size={14} />} onClick={() => setVoice(true)}>Hear or change the voice</Button>{has("voice") && <p className="mt-1.5 text-small text-cue">A new voice is chosen. Save to use it.</p>}</Line>
          {drawn && <Line label="Sound effects" hint="Soft, real recordings under the voice. For a video that is already made, tell the chat: mix the sound again." htmlFor="fx"><Select id="fx" value={f.effects} onChange={(e) => up({ effects: e.target.value })}><option value="on">On</option><option value="soft">Extra quiet</option><option value="scenes">On, but silent on the big words</option><option value="off">Off</option></Select></Line>}
          <Line label="Style notes" hint="Tone, pacing, what to avoid. The writer follows these." htmlFor="sn"><Textarea id="sn" rows={3} value={f.style_notes} onChange={(e) => up({ style_notes: e.target.value })} /></Line>
        </Group>}
        <p className="text-small text-muted">A project can't be deleted yet. Its videos and folder stay safe.</p>
        <SaveBar show={dirty.length > 0} saving={busy === "s"} onSave={save} onUndo={() => setF(old)} what={`${dirty.length} change${dirty.length === 1 ? "" : "s"} not saved yet`} save="Save" />
      </Page>
      <Modal open={voice} onClose={() => setVoice(false)} title="The voice of this project" footer={<Button variant="primary" onClick={() => setVoice(false)}>Done</Button>}><VoicePicker value={f.voice} onChange={(v) => up({ voice: v })} /></Modal>
    </>
  );
}
