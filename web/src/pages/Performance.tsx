import { useEffect, useState } from "react";
import { useCrumbs } from "../App";
import { bestArm, BestTimes, inTheFirst, type Arms } from "../components/timetable";
import { Empty, Page, PageHeader, Skeleton, Tabs, clsx } from "../components/ui";
import type { Channel } from "../lib/api";
import { useApi } from "../lib/hooks";
import { compact } from "../lib/format";
import { Section } from "./Overview";

type Who = { who: "you" | "chaantra"; videos: number; waiting: number; median_views: number | null; mean_views: number | null };
type S = { by_uploader?: Who[]; reward_hours?: number; videos_scored: number; typical?: number | null; slots: Arms; moment_types: Arms; lengths: Arms; posts_per_day: Arms };

export default function Performance() {
  useCrumbs([{ label: "Analytics", to: "/analytics" }, { label: "What it learned" }]);
  const { data: chans } = useApi<Channel[]>("/api/channels");
  const [ch, setCh] = useState("");
  useEffect(() => { if (!ch && chans?.length) setCh((chans.find((c) => c.connected && c.projects.length) ?? chans.find((c) => c.projects.length) ?? chans[0]).key); }, [chans, ch]);
  const { data: s } = useApi<S>(ch ? `/api/learning/${ch}` : null);
  const hours = s?.reward_hours ?? 24;
  const best = bestArm(s?.slots, s?.typical), moment = bestArm(s?.moment_types, s?.typical), n = (x: number) => Math.round(x).toLocaleString();
  return (
    <>
      <PageHeader title="What it learned from your results" description="Chaantra uses this to pick posting times, how many posts a day, and which moments to clip."
        actions={(chans?.length ?? 0) > 1 && ch ? <Tabs label="Channel" value={ch} onChange={setCh} items={chans!.map((c) => ({ value: c.key, label: c.title || c.key }))} /> : undefined} />
      <Page className="space-y-14">
        {chans && !chans.length ? <Empty title="No channels yet">Connect a channel and its videos teach Chaantra what works.</Empty>
          : !s ? <><Skeleton className="h-20 w-full max-w-2xl" /><Skeleton className="h-52 w-full rounded-2xl" /></>
            : s.videos_scored === 0 ? <Empty title="Nothing learned yet">This channel needs videos that have been public for at least half a day.</Empty> : <>
              <p className="max-w-[64ch] text-[19px] leading-relaxed">
                {best ? <>Best so far: {best.when}. A typical video there got <b className="font-semibold">{n(best.views)} views</b> {inTheFirst(hours)}; your usual one gets {n(s.typical ?? 0)}. </> : "No posting hour stands out yet. "}
                {moment ? <>Of the moments, “{moment.name}” does best, with <b className="font-semibold">{n(moment.views)} views</b>. </> : null}
                <span className="text-muted">This comes from {s.videos_scored} videos. Few videos means a rough guess, so it keeps testing.</span></p>
              {Object.values(s.slots).some((a) => a.n > 0) && <Section title="Hours of the day"><p className="-mt-2 mb-5 text-muted">The views a typical video got {inTheFirst(hours)}, by the hour it went out. Faint bars come from one or two videos, dashed boxes haven't been tried.</p><BestTimes arms={s.slots} /></Section>}
              <div className="grid gap-x-14 gap-y-12 @min-[860px]:grid-cols-2">
                {([["Posts in a day", s.posts_per_day, (k: string) => `${k} a day`, "day", "The views all of a day's videos got together."], ["Kinds of moments", s.moment_types, (k: string) => k.replace("_", " "), "video", "The views a typical video of each kind got."], ["Lengths", s.lengths, length, "video", "The views a typical video of each length got."]] as const)
                  .filter(([, o]) => Object.values(o ?? {}).some((a) => a.n > 0)).map(([t, o, f, unit, what]) => <Section key={t} title={t}><p className="-mt-2 mb-4 text-muted">{what}</p><Typical arms={o} name={f} unit={unit} /></Section>)}
                {s.by_uploader?.some((w) => w.videos) && <Section title="Your uploads and Chaantra's"><Uploaders list={s.by_uploader} hours={hours} /></Section>}
              </div>
            </>}
      </Page>
    </>
  );
}

const length = (k: string) => (k.startsWith("short") ? "Under 20 s" : k.startsWith("medium") ? "20 to 40 s" : k.startsWith("long") ? "Over 40 s" : k);

/** What each choice really got, longest bar first. */
function Typical({ arms, name, unit }: { arms: Arms; name: (k: string) => string; unit: string }) {
  const rows = Object.entries(arms).filter(([, a]) => a.n > 0).map(([k, a]) => ({ k, n: a.n, views: Math.round(a.typical ?? 0) })).sort((a, b) => b.views - a.views);
  const max = Math.max(1, ...rows.map((r) => r.views));
  return (
    <ul className="space-y-2.5">{rows.map((r) => (
      <li key={r.k} className="grid grid-cols-[104px_minmax(0,1fr)_132px] items-center gap-3">
        <span className="truncate first-letter:uppercase">{name(r.k)}</span>
        <span className="h-5 rounded-md bg-raised/50"><span className="block h-full rounded-md bg-sched transition-[width] duration-500" style={{ width: `${Math.max(1, (r.views / max) * 100)}%`, opacity: r.n < 3 ? 0.5 : 1 }} /></span>
        <span className="num">{r.views.toLocaleString()} <span className="text-small text-faint">from {r.n} {unit}{r.n === 1 ? "" : "s"}</span></span>
      </li>))}</ul>
  );
}

function Uploaders({ list, hours }: { list: Who[]; hours: number }) {
  const max = Math.max(1, ...list.map((w) => w.median_views ?? 0));
  return (
    <div>
      <ul className="space-y-4">{list.map((w) => (
        <li key={w.who}><div className="flex items-baseline gap-3"><span className="font-medium">{w.who === "you" ? "You, by hand" : "Chaantra"}</span><span className="text-small text-muted num">{w.videos} video{w.videos === 1 ? "" : "s"}{w.waiting ? `, ${w.waiting} still too new` : ""}</span>
          <span className="ml-auto num">{w.median_views == null ? <span className="text-faint">nothing to compare yet</span> : `${compact(Math.round(w.median_views))} typical`}</span></div>
          <div className="mt-1.5 h-2.5 rounded-full bg-raised/60"><div className={clsx("h-full rounded-full transition-[width] duration-500", w.who === "you" ? "bg-line-strong" : "bg-sched")} style={{ width: `${((w.median_views ?? 0) / max) * 100}%` }} /></div></li>))}</ul>
      <p className="mt-4 text-small leading-relaxed text-muted">Views at {hours} hours old, so new and old videos are compared fairly. Single videos swing a lot, so trust this after 10 or more each.</p>
    </div>
  );
}
