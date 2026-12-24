import { ImagePlus, FolderOpen, Trash2, X } from "lucide-react";
import { useState } from "react";
import { api, type Project } from "../lib/api";
import { useApi } from "../lib/hooks";
import { Drop, LiveScene } from "./desk";
import { Button, Field, Input, Note, Select, Skeleton, useAction } from "./ui";

export type Pic = { file: string; reaction: string; known: boolean; part?: boolean; left?: boolean; owner: string };
type Files = { main: Pic[]; others: Pic[]; backgrounds: Pic[]; reactions: string[] };
export const picUrl = (pid: number, who: string, file: string) => `/api/projects/${pid}/stickman/picture?who=${who}&file=${encodeURIComponent(file)}`;

function useCast(pid: number) {
  const { data, reload } = useApi<Files>(`/api/projects/${pid}/stickman/files`);
  const { run, busy } = useAction();
  return {
    data, reload, run, busy,
    upload: (who: string, files: File[]) => run(who, async () => {
      const fd = new FormData();
      files.forEach((f) => fd.append("files", f));
      const r = await api.post<{ saved: string[]; skipped: string[] }>(`/api/projects/${pid}/stickman/upload?who=${who}`, fd);
      reload();
      if (r.skipped.length) throw new Error(`Added ${r.saved.length}. Skipped ${r.skipped.length} that weren't pictures it can use (${r.skipped.slice(0, 3).join(", ")}).`);
    }, "Added"),
    remove: (who: string, list: string[]) => run("rm", async () => { for (const f of list) await api.del(`/api/projects/${pid}/stickman/picture?who=${who}&file=${encodeURIComponent(f)}`); reload(); }, "Removed"),
    call: (list: string[], reaction: string) => run("rn", async () => { for (const f of list) await api.post(`/api/projects/${pid}/stickman/rename`, { file: f, reaction }); reload(); }),
  };
}

/** The storyteller: one card for each reaction, on paper, exactly as you drew him. */
export function YourStickman({ p }: { p: Project }) {
  const { data, run, busy, upload, remove, call } = useCast(p.id);
  if (!data) return <div className="grid grid-cols-4 gap-3 @min-[760px]:grid-cols-7">{Array.from({ length: 7 }, (_, i) => <Skeleton key={i} className="h-40 rounded-xl" />)}</div>;
  const parts = data.main.filter((m) => m.part), unknown = data.main.filter((m) => !m.part && !m.known);
  const groups = new Map<string, Pic[]>();
  for (const m of data.main) if (m.known) groups.set(m.reaction, [...(groups.get(m.reaction) ?? []), m]);
  const card = (key: string, list: Pic[], value: string) => (
    <li key={key} className="group relative">
      <div className={`overflow-hidden rounded-xl bg-paper p-2 transition-transform duration-200 group-hover:-translate-y-0.5 ${value ? "" : "ring-2 ring-cue"}`}>
        <img src={picUrl(p.id, "main", (list.find((m) => !m.left) ?? list[0]).file)} alt={value || list[0].file} loading="lazy" className="h-32 w-full object-contain" />
      </div>
      {list.length > 1 && <span className="absolute left-2 top-2 rounded-md bg-black/65 px-1.5 text-micro text-white num">{list.length}</span>}
      <button aria-label={`Remove ${value || list[0].file}`} title="Remove" onClick={() => remove("main", list.map((m) => m.file))} className="absolute right-1.5 top-1.5 flex h-7 w-7 items-center justify-center rounded-lg bg-black/65 text-white opacity-0 transition-opacity focus-visible:opacity-100 group-hover:opacity-100"><Trash2 size={13} /></button>
      <Select value={value} onChange={(e) => e.target.value && call(list.map((m) => m.file), e.target.value)} className="mt-1.5 !h-8 !border-transparent !bg-transparent !px-1.5 text-small hover:!border-line" aria-label="Which reaction this is">
        {!value && <option value="">Which reaction?</option>}{data.reactions.map((x) => <option key={x} value={x}>{x}</option>)}
      </Select>
    </li>
  );
  return (
    <div className="space-y-5">
      {groups.size > 0 && <ul className="grid grid-cols-3 gap-x-3 gap-y-3 @min-[560px]:grid-cols-5 @min-[900px]:grid-cols-7">{[...groups.entries()].map(([r, list]) => card(r, list, r))}</ul>}
      {unknown.length > 0 && <div><Note tone="cue">{unknown.length === 1 ? "This picture's name doesn't say which reaction it is." : `The names of these ${unknown.length} pictures don't say which reaction they are.`} Pick one, or leave them and they're not used.</Note>
        <ul className="mt-3 grid grid-cols-3 gap-3 @min-[560px]:grid-cols-5 @min-[900px]:grid-cols-7">{unknown.map((m) => card(m.file, [m], ""))}</ul></div>}
      <Drop accept=".zip,.png,.webp" multiple busy={busy === "main"} icon={<ImagePlus size={19} />} onFiles={(f) => upload("main", f)}
        label={groups.size ? "Add more reactions" : "Drop your stickman here: a zip, or PNG pictures"} hint="Full-body pictures without a background, one for each reaction, named by it: talking.png, shocked.png, sad.png" />
      <p className="max-w-[78ch] text-small leading-relaxed text-muted">
        {groups.size === 0 ? "Nothing added yet, so a simple drawn stickman stands in. " : ""}
        {groups.size > 0 && !groups.has("talking") && !groups.has("idle") ? "Set one picture to talking or idle: those are used most. " : ""}
        {(groups.get("walking")?.length ?? 0) > 2 ? "Walk frames play as a walk. " : ""}He keeps your drawing exactly and only moves a little. A reaction you don't have uses the closest one.
        {" "}<button onClick={() => run("open", () => api.post(`/api/projects/${p.id}/open-folder?sub=main`))} className="underline decoration-line-strong underline-offset-4 hover:text-text">Open his folder</button></p>
      {parts.length > 0 && <p className="text-small text-muted">{parts.length} body-part pictures (arms, legs, head, scarf) are kept but not used; scenes use the full-body pictures. <button className="underline underline-offset-4 hover:text-text" onClick={() => remove("main", parts.map((m) => m.file))}>Remove them</button></p>}
    </div>
  );
}

function Names({ list, onRemove }: { list: Pic[]; onRemove: (file: string) => void }) {
  if (!list.length) return null;
  return <ul className="mt-3 flex flex-wrap gap-1.5">{list.map((x) => (
    <li key={x.file} className="flex h-7 items-center gap-1 rounded-full bg-raised pl-3 pr-1.5 text-small">{x.file}<button aria-label={`Remove ${x.file}`} onClick={() => onRemove(x.file)} className="rounded-full p-0.5 text-muted hover:text-text"><X size={12} /></button></li>))}</ul>;
}

export function Backgrounds({ p }: { p: Project }) {
  const { data, run, busy, upload, remove } = useCast(p.id);
  return (
    <div>
      <Drop accept=".zip,.png,.jpg,.jpeg,.webp" multiple busy={busy === "backgrounds"} label="Drop pictures or a zip" hint="Named by the place: desert.jpg, battlefield.png, city.png" onFiles={(f) => upload("backgrounds", f)} />
      <Names list={data?.backgrounds ?? []} onRemove={(f) => remove("backgrounds", [f])} />
      <Button size="sm" variant="ghost" className="mt-2 -ml-2" icon={<FolderOpen size={13} />} onClick={() => run("open", () => api.post(`/api/projects/${p.id}/open-folder?sub=backgrounds`))}>Open the folder</Button>
      {(data?.others.length ?? 0) > 0 && <div className="mt-4 border-t border-line pt-4"><p className="text-small text-muted">You added pictures of other people before. They are kept, but not used: everyone else is drawn for you in the look you choose.</p><Names list={data!.others} onRemove={(f) => remove("others", [f])} /></div>}
    </div>
  );
}

/** Type what the voice says and see what would be drawn. Nothing is saved. */
export function TryScene({ p, stamp }: { p: Project; stamp?: string }) {
  const [line, setLine] = useState("The army marched at dawn.");
  const [wish, setWish] = useState("");
  const [shown, setShown] = useState({ line, wish });
  return (
    <div className="grid gap-7 @min-[820px]:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
      <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); setShown({ line, wish }); }}>
        <Field label="What the voice says"><Input value={line} onChange={(e) => setLine(e.target.value)} /></Field>
        <Field label="What you want to see" hint="Optional, in your own words."><Input value={wish} onChange={(e) => setWish(e.target.value)} placeholder="at night, bigger" /></Field>
        <Button type="submit" variant="primary" disabled={!line.trim()}>Draw it</Button>
      </form>
      <LiveScene pid={p.id} text={shown.line} direction={shown.wish} wide={p.wide} stamp={stamp}>“{shown.line}”</LiveScene>
    </div>
  );
}
