import { Link2, MoreHorizontal, Plus, RefreshCw, Unplug, Youtube } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { useCrumbs } from "../App";
import { usePresence, useOutside } from "../components/motion";
import { Frame } from "../components/production";
import { Tile, useProjects } from "../components/shell";
import { Button, Empty, ErrorBox, Field, IconButton, Input, Modal, Note, Page, PageHeader, Skeleton, clsx, useAction } from "../components/ui";
import { api, type Channel, type Video } from "../lib/api";
import { useApi } from "../lib/hooks";
import { ago, compact, fmtTime, zoned, zparts } from "../lib/format";

export default function Channels() {
  useCrumbs([{ label: "Publishing", to: "/uploads" }, { label: "Channels" }]);
  const { data, error, reload } = useApi<Channel[]>("/api/channels", { poll: 8000 });
  const { data: integ } = useApi<{ youtube: { client_secret: boolean } }>("/api/integrations");
  const p = zparts(Date.now() / 1000), start = zoned(p.y, p.m, p.d);
  const { data: week } = useApi<Video[]>(`/api/calendar?start=${start}&end=${start + 7 * 86400}`, { poll: 30000 });
  const { run, busy } = useAction();
  const [adding, setAdding] = useState(false);
  const [key, setKey] = useState("");
  const [confirm, setConfirm] = useState<string | null>(null);
  const connect = (k: string) => run(`c${k}`, () => api.post(`/api/channels/${k}/connect`), "Google sign-in opened in your browser. Pick the account and channel, then come back");
  const on = data?.filter((c) => c.connected).length ?? 0;
  return (
    <>
      <PageHeader title={!data ? "Channels" : on ? `${on} channel${on === 1 ? " is" : "s are"} connected` : "Connect your first channel"} description="Any channel on any Google account. Each project posts to one channel, so schedules and uploads never mix."
        actions={<Button variant="primary" icon={<Plus size={15} />} onClick={() => setAdding(true)}>Connect a channel</Button>} />
      <Page className="space-y-6">
        {error && <ErrorBox error={error} retry={reload} />}
        {integ && !integ.youtube.client_secret && <Note tone="bad">The Google sign-in file (secrets/client_secret.json) is missing, so channels can't connect. See README step 3.</Note>}
        {!data ? <div className="space-y-6">{[0, 1].map((i) => <div key={i} className="flex gap-6"><Skeleton className="h-16 w-16 rounded-full" /><div className="flex-1 space-y-2"><Skeleton className="h-6 w-52" /><Skeleton className="h-16 w-full" /></div></div>)}</div>
          : data.length === 0 ? <Empty icon={<Youtube size={28} />} title="No channels yet">Connect a channel to upload to it.</Empty> : (
            <ul className="divide-y divide-line border-y border-line">
              {data.map((c) => <Row key={c.key} c={c} week={(week ?? []).filter((v) => v.channel_key === c.key && v.group !== "published")} busy={busy}
                onConnect={() => connect(c.key)} onRefresh={() => run(`r${c.key}`, async () => { await api.post(`/api/channels/${c.key}/refresh`); reload(); }, "Channel info updated")} onDrop={() => setConfirm(c.key)} />)}
            </ul>
          )}
        <p className="max-w-[78ch] text-small leading-relaxed text-muted">A Gmail must be a test user in your Google Cloud project before its channel can connect. While that project is in “Testing”, logins run out after 7 days. Use Connect again when that happens.</p>
      </Page>
      <Modal open={adding} onClose={() => setAdding(false)} title="Connect a channel"
        footer={<><Button variant="ghost" onClick={() => setAdding(false)}>Cancel</Button>
          <Button variant="primary" disabled={!key.trim()} onClick={() => { connect(key.trim()); setAdding(false); setKey(""); }}>Open Google sign-in</Button></>}>
        <Field label="A short name for it" hint="You pick it in projects, for example history. Your browser opens Google sign-in next.">
          <Input autoFocus value={key} onChange={(e) => setKey(e.target.value.replace(/\s+/g, ""))} placeholder="history" />
        </Field>
      </Modal>
      <Modal open={!!confirm} onClose={() => setConfirm(null)} title="Disconnect this channel?"
        footer={<><Button variant="ghost" onClick={() => setConfirm(null)}>Keep it</Button>
          <Button variant="danger" loading={busy === "d"} onClick={() => run("d", async () => { await api.del(`/api/channels/${confirm}`); setConfirm(null); reload(); }, "Disconnected")}>Disconnect</Button></>}>
        <p className="leading-relaxed">Chaantra will stop uploading to <b>{confirm}</b> and forget its login. Videos already on YouTube stay there. Scheduled ones wait until you connect it again.</p>
      </Modal>
    </>
  );
}

function Row({ c, week, busy, onConnect, onRefresh, onDrop }: { c: Channel; week: Video[]; busy: string | null; onConnect: () => void; onRefresh: () => void; onDrop: () => void }) {
  const { projects } = useProjects();
  const stat = (l: string, v?: number | null) => <div><dd className="display text-section leading-none num">{v == null ? "–" : compact(v)}</dd><dt className="mt-1 text-small text-muted">{l}</dt></div>;
  return (
    <li className="grid gap-x-8 gap-y-5 py-6 @min-[860px]:grid-cols-[minmax(0,1fr)_minmax(0,1.15fr)]">
      <div className="flex min-w-0 gap-5">
        <span className="relative h-16 w-16 shrink-0">
          {c.thumbnail ? <img src={c.thumbnail} alt="" className={clsx("h-16 w-16 rounded-full", !c.connected && "opacity-50 grayscale")} /> : <span className="flex h-16 w-16 items-center justify-center rounded-full bg-raised text-faint"><Youtube size={24} /></span>}
          <span className={clsx("absolute bottom-0 right-0 h-4 w-4 rounded-full border-[3px] border-canvas", c.connected ? "bg-ok" : "bg-faint")} />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex items-start gap-2"><h2 className="display min-w-0 truncate text-[22px] leading-tight">{c.title || c.key}</h2>{c.connected && <Menu busy={busy === `c${c.key}`} onConnect={onConnect} onDrop={onDrop} />}</div>
          <p className="truncate text-muted">{[c.handle, c.title && c.title !== c.key ? `“${c.key}” in projects` : null].filter(Boolean).join(", ") || (c.connected ? "Connected" : "Not connected yet")}</p>
          {c.connected ? <dl className="mt-4 flex gap-9">{stat("subscribers", c.subscribers)}{stat("videos", c.videos)}{stat("views", c.views)}</dl>
            : <div className="mt-4"><Button variant="primary" icon={<Link2 size={14} />} loading={busy === `c${c.key}`} onClick={onConnect}>Connect</Button></div>}
          {c.connected && <button onClick={onRefresh} disabled={busy === `r${c.key}`} className="group mt-3 flex items-center gap-1.5 text-small text-faint hover:text-text"><RefreshCw size={12} className={clsx("transition-transform duration-500 group-hover:rotate-90", busy === `r${c.key}` && "animate-spin")} />{c.refreshed ? `Numbers from ${ago(c.refreshed)}` : "Get its numbers"}</button>}
        </div>
      </div>
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2 text-muted">{c.projects.length ? <>Used by {c.projects.map((q) => { const p = projects.find((x) => x.id === q.id); return <Link key={q.id} to={`/p/${q.id}`} className="flex h-8 items-center gap-2 rounded-lg bg-raised/70 px-2.5 text-text transition-colors hover:bg-raised"><Tile color={p?.color ?? "var(--faint)"} story={p?.kind === "story"} size={16} />{q.name}</Link>; })}</> : "No project posts here yet. Choose this channel in a project's settings."}</div>
        {c.projects.length > 0 && <div className="mt-4">
          <p className="mb-2 text-small text-muted">{week.length ? `${week.length} going out in the next seven days` : "Nothing planned in the next seven days"}</p>
          <div className="run-off flex h-[86px] gap-1.5 overflow-hidden pt-1">{week.slice(0, 12).map((v) => <Frame key={v.id} v={v} className="h-20" label={fmtTime(v.publish_at)} />)}</div>
        </div>}
      </div>
    </li>
  );
}

function Menu({ busy, onConnect, onDrop }: { busy: boolean; onConnect: () => void; onDrop: () => void }) {
  const [open, setOpen] = useState(false);
  const { here, leaving } = usePresence(open);
  const box = useOutside(open, () => setOpen(false));
  const item = "flex h-9 w-full items-center gap-2.5 rounded-lg px-3 text-left transition-colors hover:bg-raised";
  return (
    <div ref={box} className="relative -mt-0.5">
      <IconButton label="More" aria-expanded={open} disabled={busy} onClick={() => setOpen(!open)}><MoreHorizontal size={17} /></IconButton>
      {here && <div role="menu" className={clsx("anim-pop absolute left-0 top-9 z-30 w-52 origin-top-left rounded-xl border border-line-strong bg-panel p-1", leaving && "leaving")} style={{ boxShadow: "var(--shadow)" }}>
        <button role="menuitem" className={item} onClick={() => { setOpen(false); onConnect(); }}><Link2 size={14} className="text-muted" />Connect again</button>
        <button role="menuitem" className={clsx(item, "text-bad")} onClick={() => { setOpen(false); onDrop(); }}><Unplug size={14} />Disconnect</button>
      </div>}
    </div>
  );
}
