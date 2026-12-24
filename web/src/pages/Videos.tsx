import { Check, FolderInput, LayoutGrid, Rows3, Search, Trash2, X } from "lucide-react";
import { useMemo, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { useCrumbs } from "../App";
import { leaveFrom, usePresence } from "../components/motion";
import { useProject } from "../components/project";
import { Button, Empty, ErrorBox, Field, IconButton, Input, Modal, Page, PageHeader, Skeleton, StatusPill, Tabs, Toggle, clsx, useAction } from "../components/ui";
import { CARD_GRID, Thumb, VideoCard } from "../components/video";
import { api, type Video } from "../lib/api";
import { useApi, useLocal } from "../lib/hooks";
import { compact, fmtDateTime, cleanTitle } from "../lib/format";

const FILTERS = [
  ["all", "All", null], ["review", "Ready for review", "review"], ["processing", "Being made", "processing"], ["draft", "Scripts", "draft"], ["approved", "Scheduled", "approved,scheduled,uploaded"],
  ["published", "Published", "published"], ["failed", "With a problem", "failed,private"], ["rejected", "Rejected", "rejected"],
] as const;
const SAY: Record<string, string> = { review: "ready for review", processing: "being made", draft: "waiting as scripts", approved: "scheduled", published: "published", failed: "with a problem", rejected: "rejected" };

export default function Videos() {
  const { pid } = useParams();
  const { project: p } = useProject();
  const [sp, setSp] = useSearchParams();
  const f = (sp.get("group") as typeof FILTERS[number][0]) || "all";
  const [q, setQ] = useState("");
  const [view, setView] = useLocal<"grid" | "table">("videos-view", "grid");
  const [sel, setSel] = useState<Set<number>>(new Set());
  const [adding, setAdding] = useState(false);
  const { run, busy } = useAction();
  const word = p && p.kind !== "story" ? "clip" : "video";
  useCrumbs(pid ? [{ label: "Projects", to: "/projects" }, { label: p?.name ?? "…", to: `/p/${pid}` }, { label: word === "clip" ? "Clips" : "Videos" }] : [{ label: "Videos" }]);
  const { data, error, reload } = useApi<Video[]>(`/api/videos?limit=1000${pid ? `&project=${pid}` : ""}`, { poll: 8000 });
  const counts = useMemo(() => {
    const c: Record<string, number> = {};
    for (const [k, , g] of FILTERS) c[k] = (data ?? []).filter((v) => !g || g.split(",").includes(v.group)).length;
    return c;
  }, [data]);
  const groups = FILTERS.find((x) => x[0] === f)?.[2] ?? (f === "all" ? undefined : f); // a link can also ask for several groups at once
  const list = (data ?? []).filter((v) => (!groups || groups.split(",").includes(v.group)) && (!q || v.title.toLowerCase().includes(q.toLowerCase())));
  const [shown, setShown] = useState(120);
  const toggle = (id: number) => setSel((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const bulk = (action: string, msg: string) => run(action, async () => {
    const r = await api.post<{ done: number; skipped: number }>("/api/videos/bulk", { ids: [...sel], action });
    setSel(new Set()); reload();
    if (action === "delete" && !r.done && r.skipped === undefined) throw new Error("Nothing was deleted. Chaantra is still running the old version: quit it from the tray icon and open it again.");
    if (action === "delete" && r.skipped) throw new Error(`${r.skipped} not deleted. They're on YouTube or being made right now.`);
  }, msg);
  const editorLink = (v: Video) => `/p/${v.project_id}/editor/${v.id}`;
  const n = f === "all" ? counts.all ?? 0 : list.length;
  return (
    <>
      <PageHeader title={!data ? (word === "clip" ? "Clips" : "Videos") : f === "all" ? `${n} ${word}${n === 1 ? "" : "s"}` : `${list.length} ${word}${list.length === 1 ? "" : "s"} ${SAY[f] ?? "in this group"}`}
        description={pid ? undefined : "From every project."}
        actions={<>
          <div className="relative"><Search size={14} className="absolute left-3 top-[11px] text-faint" /><Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find by title" aria-label="Find by title" className="w-52 pl-8" /></div>
          <div role="group" aria-label="View" className="flex rounded-xl bg-raised/60 p-1">{([["grid", "Pictures", <LayoutGrid size={14} />], ["table", "List", <Rows3 size={14} />]] as const).map(([k, l, i]) => (
            <button key={k} aria-label={l} title={l} aria-pressed={view === k} onClick={() => setView(k)} className={clsx("flex h-7 w-8 items-center justify-center rounded-lg transition-colors", view === k ? "border border-line-strong bg-panel" : "text-muted hover:text-text")}>{i}</button>))}</div>
          {pid && <Button icon={<FolderInput size={14} />} onClick={() => setAdding(true)}>Add finished videos</Button>}
        </>} />
      <Page>
        {error && <ErrorBox error={error} retry={reload} />}
        <Tabs label="Which videos" className="mb-7" value={f} onChange={(v) => { setSp(v === "all" ? {} : { group: v }); setSel(new Set()); setShown(120); }}
          items={FILTERS.filter(([k]) => k === f || ["all", "review", "approved", "published"].includes(k) || counts[k] > 0).map(([k, l]) => ({ value: k, label: l, count: data ? counts[k] : undefined }))} />
        {!data ? <div className={CARD_GRID}>{Array.from({ length: 14 }, (_, i) => <div key={i}><Skeleton className="aspect-[9/16] rounded-xl" /><Skeleton className="mt-2 h-3 w-4/5" /><Skeleton className="mt-1.5 h-3 w-1/2" /></div>)}</div>
          : list.length === 0 ? <Empty title={q ? "No video is called that" : f === "review" ? "Nothing to review" : f === "all" ? `No ${word}s yet` : "None right now"}>{q ? "Try another word." : f === "all" ? "Cut clips or make a video in a project and it shows up here." : "Videos move here by themselves as they go along."}</Empty>
            : <div key={f} className="anim-fade">{view === "grid" ? (
              <div className={CARD_GRID}>{list.slice(0, shown).map((v) => <VideoCard key={v.id} v={v} to={editorLink(v)} selected={sel.has(v.id)} onSelect={() => toggle(v.id)} />)}</div>
            ) : (
              <table className="w-full">
                <thead className="text-left text-small text-muted"><tr className="border-b border-line">
                  <th className="h-9 w-10"><input type="checkbox" aria-label="Select all" checked={sel.size === list.length} onChange={() => setSel(sel.size === list.length ? new Set() : new Set(list.map((v) => v.id)))} className="accent-[var(--text)]" /></th>
                  <th className="font-normal">Title</th>{!pid && <th className="font-normal @max-[900px]:hidden">Project</th>}<th className="font-normal">Status</th><th className="font-normal">Goes public</th><th className="text-right font-normal">Views</th>
                </tr></thead>
                <tbody>{list.slice(0, shown).map((v) => (
                  <tr key={v.id} className={clsx("border-b border-line transition-colors", sel.has(v.id) ? "bg-raised" : "hover:bg-raised/40")}>
                    <td><input type="checkbox" aria-label={`Select ${cleanTitle(v.title)}`} checked={sel.has(v.id)} onChange={() => toggle(v.id)} className="accent-[var(--text)]" /></td>
                    <td className="py-2 pr-4"><Link to={editorLink(v)} onClick={(e) => leaveFrom(`v${v.id}`, e.currentTarget.querySelector("[data-pic]"))} className="flex items-center gap-3.5 hover:underline"><span data-pic className="shrink-0"><Thumb v={{ ...v, duration: 0 }} className={clsx("rounded-md", v.wide ? "h-9 w-16" : "h-14 w-8")} /></span><span className="line-clamp-2 font-medium">{cleanTitle(v.title) || "Untitled"}</span></Link></td>
                    {!pid && <td className="pr-4 text-muted @max-[900px]:hidden">{v.project_name}</td>}
                    <td className="pr-4"><StatusPill group={v.group} /></td><td className="whitespace-nowrap pr-4 text-muted num">{v.publish_at ? fmtDateTime(v.publish_at) : ""}</td><td className="text-right num">{v.views == null ? "" : compact(v.views)}</td>
                  </tr>
                ))}</tbody>
              </table>
            )}
            {list.length > shown && <div className="mt-8 text-center"><Button onClick={() => setShown(shown + 200)}>Show {Math.min(200, list.length - shown)} more</Button></div>}</div>}
        <Chosen n={sel.size} busy={busy} onApprove={() => bulk("approve", "Approved and scheduled")} onReject={() => bulk("reject", "Rejected")} onDelete={() => bulk("delete", "Deleted")} onClear={() => setSel(new Set())} />
      </Page>
      {pid && <AddFinished open={adding} onClose={() => setAdding(false)} pid={Number(pid)} />}
    </>
  );
}

/** What to do with the videos you ticked. */
function Chosen({ n, busy, onApprove, onReject, onDelete, onClear }: { n: number; busy: string | null; onApprove: () => void; onReject: () => void; onDelete: () => void; onClear: () => void }) {
  const { here, leaving } = usePresence(n > 0);
  const [sure, setSure] = useState(false);
  const [last, setLast] = useState(n);
  if (n > 0 && n !== last) setLast(n);
  if (n === 0 && sure) setSure(false);
  if (!here) return null;
  return (
    <div data-savebar className="pointer-events-none sticky bottom-5 z-20 mt-8 flex justify-center">
      <div role="status" className={clsx("anim-pop pointer-events-auto flex flex-wrap items-center gap-2 rounded-2xl border border-line-strong bg-panel py-2 pl-5 pr-2", leaving && "leaving")} style={{ boxShadow: "var(--shadow)" }}>
        <span className="mr-2 font-medium num">{sure ? `Delete ${last === 1 ? "it" : `these ${last}`} for good?` : `${last} chosen`}</span>
        {sure ? <><Button variant="ghost" onClick={() => setSure(false)}>Keep</Button><Button variant="danger" icon={<Trash2 size={14} />} loading={busy === "delete"} onClick={onDelete}>Delete</Button></>
          : <><Button variant="primary" icon={<Check size={14} />} loading={busy === "approve"} onClick={onApprove}>Approve</Button><Button variant="danger" loading={busy === "reject"} onClick={onReject}>Reject</Button><Button variant="danger" icon={<Trash2 size={14} />} onClick={() => setSure(true)}>Delete</Button>
            <IconButton label="Clear" onClick={onClear}><X size={16} /></IconButton></>}
      </div>
    </div>
  );
}

function AddFinished({ open, onClose, pid }: { open: boolean; onClose: () => void; pid: number }) {
  const [folder, setFolder] = useState("");
  const [from, setFrom] = useState("");
  const [inc, setInc] = useState(false);
  const { run, busy } = useAction();
  return (
    <Modal open={open} onClose={onClose} title="Add finished videos"
      footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button>
        <Button variant="primary" disabled={!folder.trim()} loading={busy === "add"} onClick={() => run("add", async () => {
          await api.post(`/api/projects/${pid}/add-finished`, { folder, start_from: from || undefined, include_posted: inc }); onClose();
        }, "Adding them. They show up under Ready for review")}>Add videos</Button></>}>
      <div className="space-y-4">
        <p className="text-muted">Shorts you edited yourself. If the folder has a titles file (=== h06c === / TITLE: / DESCRIPTION:), titles come from it. Upload order follows the file names.</p>
        <Field label="Folder on this computer"><Input value={folder} onChange={(e) => setFolder(e.target.value)} placeholder="C:\Users\you\Downloads\shorts" className="font-mono text-[12px]" /></Field>
        <Field label="Start from file" hint="Optional, for example h06c. Files before it are skipped."><Input value={from} onChange={(e) => setFrom(e.target.value)} className="w-40 font-mono" /></Field>
        <Toggle checked={inc} onChange={setInc} label="Also add ones already on the channel" />
      </div>
    </Modal>
  );
}
