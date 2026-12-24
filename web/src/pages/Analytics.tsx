import { List } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useCrumbs } from "../App";
import { Change, EveryVideo, WeekHeat, type Dot } from "../components/charts";
import { leaveFrom } from "../components/motion";
import { useProject } from "../components/project";
import { Tile, useProjects } from "../components/shell";
import { Button, Empty, ErrorBox, Page, PageHeader, Select, Skeleton, Tabs, clsx } from "../components/ui";
import { Thumb } from "../components/video";
import type { Channel } from "../lib/api";
import { useApi } from "../lib/hooks";
import { cleanTitle, compact, fmtDateTime, zone } from "../lib/format";
import { Section } from "./Overview";

type Sum = { videos: number; views: number; likes: number; typical: number | null; day1: number | null; posting_days: number };
type A = {
  videos: number; views: number; same_age_hours: number; period: Sum; before: Sum | null; line: Dot[];
  by_hour: { hour: number; videos: number; views: number }[]; heat: { day: number; hour: number; videos: number; views: number }[];
  projects: ({ id: number; name: string; color: string; kind: string } & Sum)[];
  top: { id: number; title: string; publish_at: number; views: number | null; project_id: number; channel_key: string; has_thumb: number }[];
};
type Days = "7" | "30" | "90" | "180";
const SPAN: Record<Days, string> = { "7": "7 days", "30": "30 days", "90": "90 days", "180": "6 months" };

export default function Analytics() {
  const { pid } = useParams();
  const { project: p } = useProject();
  const { projects } = useProjects();
  const { data: chans } = useApi<Channel[]>("/api/channels");
  const nav = useNavigate();
  const [proj, setProj] = useState(pid ?? "");
  const [chan, setChan] = useState("");
  const [days, setDays] = useState<Days>("30");
  const [asList, setAsList] = useState(false);
  useCrumbs(pid ? [{ label: "Projects", to: "/projects" }, { label: p?.name ?? "…", to: `/p/${pid}` }, { label: "Results" }] : [{ label: "Analytics" }]);
  const q = new URLSearchParams({ days, ...(proj ? { project: proj } : {}), ...(chan ? { channel: chan } : {}) });
  const { data: a, error, reload } = useApi<A>(`/api/analytics?${q}`, { poll: 60000 });
  const s = a?.period, b = a?.before;
  const best = a?.by_hour.filter((h) => h.videos >= 3).sort((x, y) => y.views / y.videos - x.views / x.videos)[0];
  const open = (d: Dot, el: Element | null) => { leaveFrom(`v${d.id}`, el); nav(`/p/${d.project_id}/editor/${d.id}`); };
  return (
    <>
      <PageHeader title={!a ? "Results" : a.videos === 0 ? "No results yet" : s!.videos ? <><span className="num">{s!.views.toLocaleString()}</span> views from {s!.videos} video{s!.videos === 1 ? "" : "s"}</> : `Nothing went out in the last ${SPAN[days]}`}
        description={!a || a.videos === 0 ? "Views and posting of the videos Chaantra uploaded or imported from your channels." : s!.typical != null ? <>From the last {SPAN[days]}. A typical video has <span className="text-text num">{s!.typical.toLocaleString()}</span> views so far.</> : `${a.videos} older videos are still counted below.`}
        actions={<>
          {!pid && <Select value={proj} onChange={(e) => setProj(e.target.value)} className="w-44" aria-label="Project"><option value="">All projects</option>{projects.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</Select>}
          {!pid && (chans?.length ?? 0) > 1 && <Select value={chan} onChange={(e) => setChan(e.target.value)} className="w-44" aria-label="Channel"><option value="">All channels</option>{chans?.map((c) => <option key={c.key} value={c.key}>{c.title || c.key}</option>)}</Select>}
          <Tabs label="How far back" value={days} onChange={setDays} items={(Object.keys(SPAN) as Days[]).map((k) => ({ value: k, label: SPAN[k] }))} />
        </>} />
      <Page className="space-y-14">
        {error && <ErrorBox error={error} retry={reload} />}
        {!a ? <><Skeleton className="h-64 w-full rounded-2xl" /><div className="grid grid-cols-4 gap-6">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-24" />)}</div></>
          : a.videos === 0 ? <Empty title="Nothing to show yet">Once videos are uploaded, or imported from a channel in a project's settings, their views show here.</Empty> : <>
            {a.line.length > 0 && (
              <section>
                <div className="mb-5 flex items-baseline gap-4"><h2 className="display text-section">Every video, in the order it went out</h2>
                  <button onClick={() => setAsList(!asList)} aria-pressed={asList} className="ml-auto flex items-center gap-1.5 text-muted hover:text-text"><List size={14} />{asList ? "Show as a picture" : "Show as a list"}</button></div>
                {asList ? <Table list={a.line} /> : <EveryVideo list={a.line} typical={s!.typical} onOpen={open} />}
              </section>
            )}
            <Compare now={s!} was={b ?? null} span={SPAN[days]} hours={a.same_age_hours} />
            <div className="grid gap-x-14 gap-y-14 @min-[980px]:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)]">
              <Section title="When posting works"><p className="-mt-2 mb-5 text-muted">{best ? <>The highest average is at <span className="text-text num">{String(best.hour).padStart(2, "0")}:00</span>: {Math.round(best.views / best.videos).toLocaleString()} views a video, from {best.videos} videos. </> : <>No hour has three videos yet, so none can be compared. </>}Times are in {zone()}.</p><WeekHeat cells={a.heat} /></Section>
              <Section title="Most watched"><Top list={a.top.slice(0, 7)} /></Section>
            </div>
            {!pid && !proj && a.projects.length > 1 && <Section title="Project next to project"><ByProject list={a.projects} /></Section>}
            <p className="max-w-[80ch] text-small leading-relaxed text-muted">Views come from checks Chaantra makes after each video goes public: at 1 hour, 6 hours, 1 day, 3 days, 7 days, then daily. Older videos have had longer to collect views, so “in the first day” compares every video at the same age. It is worked out from the check closest to that age.</p>
          </>}
      </Page>
    </>
  );
}

/** This period beside the one before it. Two bars for each number, so a change can be seen and not only read. */
function Compare({ now, was, span, hours }: { now: Sum; was: Sum | null; span: string; hours: number }) {
  const rows: [string, number | null, number | null, string][] = [
    ["Videos posted", now.videos, was?.videos ?? null, ""], ["Views", now.views, was?.views ?? null, ""],
    [hours === 24 ? "Typical views in the first day" : `Typical views at ${hours} hours`, now.day1, was?.day1 ?? null, "Not old enough yet"], ["Days with a post", now.posting_days, was?.posting_days ?? null, ""]];
  return (
    <section>
      <h2 className="display text-section">The last {span}{was ? ` and the ${span} before` : ""}</h2>
      {!was && <p className="mt-1 text-muted">Nothing went out in the {span} before, so there is nothing to compare with yet.</p>}
      <dl className="mt-5 grid gap-x-10 gap-y-7 @min-[560px]:grid-cols-2 @min-[960px]:grid-cols-4">
        {rows.map(([l, n, o, none]) => {
          const top = Math.max(n ?? 0, o ?? 0, 1);
          return (
            <div key={l} className="border-t border-line pt-3">
              <dt className="text-muted">{l}</dt>
              <dd className="display mt-1 text-title leading-none num">{n == null ? <span className="text-lead font-normal text-faint">{none}</span> : n >= 100000 ? compact(n) : n.toLocaleString()}</dd>
              {was && n != null && <div className="mt-3 space-y-1" aria-hidden>
                <span className="block h-2 rounded-r-full bg-sched transition-[width] duration-500" style={{ width: `${Math.max(1.5, (n / top) * 100)}%` }} />
                <span className="block h-2 rounded-r-full bg-line-strong transition-[width] duration-500" style={{ width: `${Math.max(1.5, ((o ?? 0) / top) * 100)}%` }} /></div>}
              {was && <p className="mt-2 text-small"><Change now={n} was={o} />{o != null && <span className="block text-faint num">{o.toLocaleString()} before</span>}</p>}
            </div>
          );
        })}
      </dl>
    </section>
  );
}

function Top({ list }: { list: A["top"] }) {
  const max = Math.max(1, list[0]?.views ?? 1);
  return (
    <ol className="space-y-1.5">{list.map((v, i) => (
      <li key={v.id}><Link to={`/p/${v.project_id}/editor/${v.id}`} onClick={(e) => leaveFrom(`v${v.id}`, e.currentTarget.querySelector("[data-pic]"))} className="group flex items-center gap-4 rounded-lg py-1">
        <span className="display w-4 text-right text-sub text-faint num">{i + 1}</span>
        <span data-pic className="block shrink-0"><Thumb v={{ id: v.id, has_thumb: !!v.has_thumb, duration: 0 }} className="h-14 w-8 rounded-md" /></span>
        <span className="min-w-0 flex-1">
          <span className="flex items-baseline gap-3"><span className="min-w-0 flex-1 truncate font-medium group-hover:underline">{cleanTitle(v.title)}</span><span className="font-medium num">{(v.views ?? 0).toLocaleString()}</span></span>
          <span className="mt-1.5 block h-1.5 rounded-full bg-raised"><span className="block h-full rounded-full bg-sched transition-[width] duration-500" style={{ width: `${Math.max(1, ((v.views ?? 0) / max) * 100)}%` }} /></span>
        </span></Link></li>
    ))}</ol>
  );
}

function ByProject({ list }: { list: A["projects"] }) {
  const rows = [...list].sort((a, b) => (b.typical ?? 0) - (a.typical ?? 0)), max = Math.max(1, ...rows.map((r) => r.typical ?? 0));
  return (
    <ul className="space-y-4">{rows.map((r) => (
      <li key={r.id}><Link to={`/p/${r.id}/analytics`} className="group grid items-center gap-x-6 gap-y-1.5 @min-[700px]:grid-cols-[220px_minmax(0,1fr)_230px]">
        <span className="flex min-w-0 items-center gap-2.5"><Tile color={r.color} story={r.kind === "story"} size={22} /><span className="truncate font-medium group-hover:underline">{r.name}</span></span>
        <span className="block h-5 rounded-md bg-raised/60"><span className="block h-full rounded-md bg-sched transition-[width] duration-500" style={{ width: `${Math.max(1, ((r.typical ?? 0) / max) * 100)}%` }} /></span>
        <span className="text-muted num"><span className="font-medium text-text">{(r.typical ?? 0).toLocaleString()}</span> typical, {r.videos} video{r.videos === 1 ? "" : "s"}, {compact(r.views)} views</span></Link></li>
    ))}</ul>
  );
}

function Table({ list }: { list: Dot[] }) {
  const [all, setAll] = useState(false);
  const rows = [...list].reverse();
  return (
    <div>
      <table className="w-full">
        <thead className="text-left text-small text-muted"><tr className="border-b border-line"><th className="h-9 font-normal">Video</th><th className="font-normal">Went out</th><th className="text-right font-normal">In the first day</th><th className="text-right font-normal">Views so far</th></tr></thead>
        <tbody>{(all ? rows : rows.slice(0, 15)).map((v) => (
          <tr key={v.id} className="border-b border-line"><td className="py-2 pr-4"><Link to={`/p/${v.project_id}/editor/${v.id}`} className={clsx("line-clamp-1 font-medium hover:underline")}>{cleanTitle(v.title)}</Link></td>
            <td className="whitespace-nowrap text-muted num">{fmtDateTime(v.publish_at)}</td><td className="text-right text-muted num">{v.day1 == null ? "too new" : `about ${Math.round(v.day1).toLocaleString()}`}</td><td className="text-right num">{v.views.toLocaleString()}</td></tr>))}</tbody>
      </table>
      {rows.length > 15 && <Button variant="ghost" className="mt-2" onClick={() => setAll(!all)}>{all ? "Show fewer" : `Show all ${rows.length}`}</Button>}
    </div>
  );
}
