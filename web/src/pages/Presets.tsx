import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useCrumbs } from "../App";
import { SaveBar } from "../components/form";
import { Tile, useProjects } from "../components/shell";
import { Button, Empty, Field, Input, Page, PageHeader, Select, Skeleton, Textarea, useAction } from "../components/ui";
import { api, type Project } from "../lib/api";
import { useApi } from "../lib/hooks";

const LAYOUT: Record<string, string> = { auto: "Auto, as learned", blur_fill: "Blurred background", face_crop: "Follows the face", split: "Facecam on top", center_crop: "Centre crop" };

export default function Presets() {
  useCrumbs([{ label: "Settings", to: "/settings" }, { label: "Templates" }]);
  const { projects, loaded, reload } = useProjects();
  const clips = projects.filter((p) => p.kind !== "story");
  return (
    <>
      <PageHeader title="Templates" description={<>The look and the text each clipping project puts on its clips. Copy one to another project to share it. The caption font is in <Link to="/settings?at=Caption font" className="underline decoration-line-strong underline-offset-4 hover:text-text">Settings</Link>.</>} />
      <Page>
        {!loaded ? <Skeleton className="h-60 w-full rounded-2xl" /> : clips.length === 0 ? <Empty title="No clipping projects yet">Templates are for clips cut from streams. Drawn and narrated videos have their look in the project itself.</Empty>
          : <ul className="divide-y divide-line border-y border-line">{clips.map((p) => <One key={p.id} p={p} all={clips} onChange={reload} />)}</ul>}
      </Page>
    </>
  );
}

function One({ p, all, onChange }: { p: Project; all: Project[]; onChange: () => void }) {
  const { data: full, reload } = useApi<Project>(`/api/projects/${p.id}`);
  const [title, setTitle] = useState("");
  const [desc, setDesc] = useState("");
  const [to, setTo] = useState("");
  const { run, busy } = useAction();
  useEffect(() => { if (full) { setTitle(full.title_template ?? ""); setDesc(full.description_template ?? ""); } }, [full]);
  if (!full) return <li className="py-6"><Skeleton className="h-32 w-full" /></li>;
  const e = full.edit ?? {}, dirty = title !== (full.title_template ?? "") || desc !== (full.description_template ?? "");
  const facts: [string, string][] = [["Layout", LAYOUT[String(e.layout ?? "auto")] ?? String(e.layout)], ["Captions", e.captions === false ? "Off" : `Word by word, ${String(e.words_per_caption ?? 3)} at a time`], ["Caption height", e.caption_y ? `${Math.round(Number(e.caption_y) * 100)}% down` : "As learned"], ["Punch zoom", { auto: "As learned", on: "On", off: "Off" }[String(e.punch_zoom ?? "auto")] ?? "As learned"]];
  return (
    <li className="py-7">
      <div className="grid gap-x-12 gap-y-6 @min-[860px]:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)]">
        <div>
          <Link to={`/p/${p.id}/settings`} className="flex items-center gap-2.5 hover:underline"><Tile color={p.color} size={22} /><span className="display truncate text-sub">{p.name}</span></Link>
          <dl className="mt-4 space-y-1.5">{facts.map(([k, v]) => <div key={k} className="flex gap-3"><dt className="w-28 shrink-0 text-muted">{k}</dt><dd>{v}</dd></div>)}</dl>
          {all.length > 1 && <div className="mt-4 flex gap-2"><Select value={to} onChange={(ev) => setTo(ev.target.value)} className="min-w-0 flex-1" aria-label={`Copy ${p.name}'s look to`}><option value="">Copy this look to</option>{all.filter((x) => x.id !== p.id).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</Select>
            <Button disabled={!to} loading={busy === "cp"} onClick={() => run("cp", async () => { await api.patch(`/api/projects/${to}`, { edit: e }); setTo(""); onChange(); }, `${all.find((x) => String(x.id) === to)?.name ?? "The project"} has this look now`)}>Copy</Button></div>}
        </div>
        <div className="space-y-4">
          <Field label="Title of each clip" hint="{hook} is the best line said in the clip, {streamer} the creator."><Input value={title} onChange={(ev) => setTitle(ev.target.value)} /></Field>
          <Field label="Description of each clip" hint="{hook}, {streamer} and {source_url}, the link to the stream."><Textarea rows={4} value={desc} onChange={(ev) => setDesc(ev.target.value)} /></Field>
          <SaveBar show={dirty} saving={busy === "t"} what={`${p.name}'s text has changed`} save="Save" onUndo={() => { setTitle(full.title_template ?? ""); setDesc(full.description_template ?? ""); }}
            onSave={() => run("t", async () => { await api.patch(`/api/projects/${p.id}`, { title_template: title, description_template: desc }); reload(); }, "Saved")} />
        </div>
      </div>
    </li>
  );
}
