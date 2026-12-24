import { CalendarClock, Wand2 } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useCrumbs } from "../App";
import { Choice, SaveBar } from "../components/form";
import { LoadingPage, ProjectGate, useProject } from "../components/project";
import { PublishTabs } from "../components/publishTabs";
import { Tile, useProjects } from "../components/shell";
import { bestArm, BestTimes, EMPTY_TT, inTheFirst, perWeek, TimetableEditor, WeekRails, type Arms } from "../components/timetable";
import { Button, Empty, Page, PageHeader, Skeleton, useAction } from "../components/ui";
import { api, type Project, type Timetable, type Video } from "../lib/api";
import { useApi } from "../lib/hooks";
import { fmtDateTime, zone, zoned, zparts } from "../lib/format";
import { Section } from "./Overview";

export default function Schedule() {
  const { pid } = useParams();
  return pid ? <ProjectSchedule /> : <AllSchedules />;
}

/** From this morning on, for seven days. */
function useWeek(project?: number) {
  const p = zparts(Date.now() / 1000), start = zoned(p.y, p.m, p.d);
  return useApi<Video[]>(`/api/calendar?start=${start}&end=${start + 7 * 86400}${project ? `&project=${project}` : ""}`, { poll: 20000 });
}
const rate = (tt?: Timetable | null) => { const n = perWeek(tt); return n % 7 === 0 && n ? `${n / 7} a day` : `${n} a week`; };

function AllSchedules() {
  useCrumbs([{ label: "Publishing", to: "/uploads" }, { label: "Posting times" }]);
  const { projects, loaded } = useProjects();
  const { data } = useWeek();
  return (
    <>
      <PageHeader title="When each project posts" description={<>The next seven days. Times are in {zone()}; <Link to="/settings" className="underline decoration-line-strong underline-offset-4 hover:text-text">change that in Settings</Link>.</>}>
        <ul className="mt-4 flex flex-wrap gap-x-5 gap-y-1 text-small text-muted">
          {[["h-3 w-5 rounded-[4px] bg-sched", "A video goes out"], ["h-[5px] w-5 rounded-full border border-sched", "One of your times, still free"], ["h-3 w-5 rounded-[4px] bg-sched/30", "Hours it favours right now"]].map(([c, l]) => <li key={l} className="flex items-center gap-2"><span className={c} />{l}</li>)}
        </ul>
      </PageHeader>
      <Page>
        {!loaded ? <div className="space-y-8">{[0, 1].map((i) => <Skeleton key={i} className="h-44 w-full rounded-2xl" />)}</div>
          : projects.length === 0 ? <Empty title="No projects yet" action={<Link to="/projects/new"><Button variant="primary">Create a project</Button></Link>}>A project's posting times show here.</Empty>
            : <ul className="divide-y divide-line border-y border-line">{projects.map((p) => <OneWeek key={p.id} p={p} videos={(data ?? []).filter((v) => v.project_id === p.id)} />)}</ul>}
      </Page>
    </>
  );
}

function OneWeek({ p, videos }: { p: Project; videos: Video[] }) {
  const own = !!p.timetable?.enabled;
  const { data: l } = useApi<{ slots: Arms }>(!own && p.channel_key ? `/api/learning/${p.channel_key}` : null);
  return (
    <li>
      <Link to={`/p/${p.id}/schedule`} className="group grid gap-x-10 gap-y-4 py-6 @min-[820px]:grid-cols-[240px_minmax(0,1fr)]">
        <span className="min-w-0">
          <span className="flex items-center gap-2.5"><Tile color={p.color} story={p.kind === "story"} size={22} /><span className="display truncate text-sub group-hover:underline">{p.name}</span></span>
          <span className="mt-2 block">{own ? `${rate(p.timetable)}, at your times` : p.channel_key ? "At the best times it has learned" : "No channel yet"}</span>
          <span className="mt-0.5 block text-muted">{p.channel_key ? `On ${p.channel_key}` : "Finished videos wait until you choose one"}</span>
          {p.next_post && <span className="mt-0.5 block text-muted">Next {fmtDateTime(p.next_post)}</span>}
        </span>
        <WeekRails videos={videos} slots={own ? p.timetable!.slots : undefined} arms={own ? undefined : l?.slots} />
      </Link>
    </li>
  );
}

function ProjectSchedule() {
  const { pid, project: p, error, reload } = useProject();
  useCrumbs([{ label: "Projects", to: "/projects" }, { label: p?.name ?? "…", to: `/p/${pid}` }, { label: "Posting times" }]);
  const [tt, setTt] = useState<Timetable | null>(null);
  const { run, busy } = useAction();
  const { data: week } = useWeek(pid);
  const { data: preview, reload: rp } = useApi<{ publish_at: number; slot: string }[]>(`/api/schedule/preview?project=${pid}&n=8`);
  const { data: l } = useApi<{ slots: Arms; videos_scored: number; typical?: number | null; reward_hours?: number }>(p?.channel_key ? `/api/learning/${p.channel_key}` : null);
  useEffect(() => { if (p && !tt) setTt(p.timetable ?? EMPTY_TT); }, [p, tt]);
  const saved = p?.timetable ?? EMPTY_TT;
  const dirty = useMemo(() => !!tt && JSON.stringify(tt.slots) !== JSON.stringify(saved.slots), [tt, saved]);
  if (!p || !tt) return <ProjectGate error={error}><LoadingPage /></ProjectGate>;
  const save = (next: Timetable, said = "Posting times saved") => run("save", async () => { await api.patch(`/api/projects/${pid}`, { timetable: next }); setTt(next); reload(); rp(); }, said);
  const best = bestArm(l?.slots, l?.typical), tried = Object.values(l?.slots ?? {}).some((a) => a.n > 0);
  return (
    <>
      <PageHeader title={tt.enabled ? (perWeek(tt) ? `Posting ${rate(tt)}` : "No times yet") : "Chaantra finds the best times"}
        description={`${p.channel_key ? `On ${p.channel_key}. ` : "This project has no channel yet, so nothing is posted. "}Times are in ${zone()}.`}
        actions={<><PublishTabs pid={pid} at="times" /><Button icon={<CalendarClock size={15} />} loading={busy === "plan"} onClick={() => run("plan", async () => { const r = await api.post<{ planned: number }>("/api/schedule/plan"); rp(); return r; }, (r) => (r.planned ? `${r.planned} got a time` : "No approved videos were waiting for a time"))}>Plan approved videos</Button></>} />
      <Page className="space-y-12">
        <Choice label="Who picks the times" value={tt.enabled ? "own" : "learn"} onChange={(v) => save({ ...tt, enabled: v === "own" }, v === "own" ? "Your own times are used now" : "Chaantra picks the times now")} items={[
          { value: "learn", title: "Learn the best times", icon: <Wand2 size={15} />, text: "It tries different hours and numbers of posts on this channel, and keeps what gets views." },
          { value: "own", title: "My weekly times", icon: <CalendarClock size={15} />, text: "You decide. Approved videos fill your times in order." }]} />
        <Section title="The next seven days" to={`/p/${pid}/calendar`} link="Calendar">{week ? <WeekRails videos={week} slots={tt.enabled ? tt.slots : undefined} arms={tt.enabled ? undefined : l?.slots} height={150} /> : <Skeleton className="h-44 w-full rounded-2xl" />}</Section>
        {tt.enabled ? <Section title="Your week"><TimetableEditor value={tt} onChange={setTt} /></Section>
          : l && <Section title="What it has learned so far" to="/performance" link="Everything it learned">
            {!tried ? <p className="max-w-[70ch] text-lead text-muted">{l.videos_scored === 0 ? "Nothing yet. It needs videos that have been public for at least half a day." : "It hasn't compared hours on this channel yet. It starts in the evening and then tries other hours, a few videos at each."}</p> : <>
              <p className="mb-5 max-w-[70ch] text-lead text-muted">{best ? <>Best so far: {best.when}. A typical video there got <span className="text-text">{Math.round(best.views).toLocaleString()} views</span> {inTheFirst(l.reward_hours)}; your usual one gets {Math.round(l.typical ?? 0).toLocaleString()}. </> : "No hour stands out yet. "}This is from {l.videos_scored} videos, so it's still a rough guess.</p>
              <BestTimes arms={l.slots} /></>}
          </Section>}
        <Section title="Next free times">
          {!preview?.length ? <p className="text-muted">{tt.enabled ? "Add times to your week first." : "No free times found."}</p>
            : <ol className="flex flex-wrap gap-2">{preview.map((s) => <li key={s.publish_at} className="rounded-lg border border-line px-3 py-1.5 num">{fmtDateTime(s.publish_at)}</li>)}</ol>}
        </Section>
        <SaveBar show={dirty} saving={busy === "save"} onSave={() => save(tt)} onUndo={() => setTt(p.timetable ?? EMPTY_TT)} what="Your week has changed" save="Save times" />
      </Page>
    </>
  );
}
