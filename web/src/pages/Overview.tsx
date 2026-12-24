import { Link } from "react-router-dom";
import { useCrumbs } from "../App";
import { CommandCenter } from "../components/assistant";
import { ProductionLine, WeekStrip } from "../components/production";
import { Tile } from "../components/shell";
import { ErrorBox, Page, Skeleton, clsx } from "../components/ui";
import { thumbUrl, type Project, type Video } from "../lib/api";
import { useApi } from "../lib/hooks";
import { ago, compact, fmtDateTime } from "../lib/format";
import { TYPE_LABEL } from "./Projects";

type O = {
  projects: Project[]; timezone: string; scheduler: { last_seen: number | null };
  totals: { videos: number; published: number; review: number; scheduled: number; views: number; channels: number };
};

export function Section({ title, to, link, children }: { title: string; to?: string; link?: string; children: React.ReactNode }) {
  return (
    <section>
      <div className="mb-4 flex items-baseline justify-between gap-4">
        <h2 className="display text-section">{title}</h2>
        {to && <Link to={to} className="shrink-0 text-muted underline decoration-transparent underline-offset-4 transition-colors hover:text-text hover:decoration-line-strong">{link}</Link>}
      </div>
      {children}
    </section>
  );
}

/** Suggestions come from what is really waiting, so each one has something to do. */
function ideas(o: O): string[] {
  const t = o.totals, out: string[] = [];
  const failed = o.projects.reduce((n, p) => n + p.counts.failed, 0);
  if (t.review) out.push(`Approve the ${t.review === 1 ? "video" : `${t.review} videos`} ready for review`);
  if (failed) out.push("Why did videos fail?");
  out.push("What's happening right now?");
  if (t.published) out.push("How are my videos doing?");
  if (!o.projects.length) out.unshift("Create a project called My Clips, posting 2 a day");
  return out.slice(0, 4);
}

export default function Overview() {
  useCrumbs([{ label: "Home" }]);
  const { data, error, reload } = useApi<O>("/api/overview", { poll: 15000 });
  const seen = data?.scheduler.last_seen;
  const live = !!seen && Date.now() / 1000 - seen < 40 * 60;
  return (
    <Page className="mx-auto max-w-[1240px] space-y-14 pb-16">
      {error && <ErrorBox error={error} retry={reload} />}
      <div className="mx-auto max-w-[820px] pt-6 @min-[700px]:pt-12">
        <h1 className="display mb-5 text-[34px] leading-[1.05] @min-[700px]:text-hero">What are we making?</h1>
        <CommandCenter big ideas={data ? ideas(data) : []} />
        {data && (
          <p className="mt-3 flex items-center gap-2 px-1 text-[12px] text-muted">
            <span className={clsx("h-1.5 w-1.5 rounded-full", live ? "bg-ok" : "bg-cue")} />
            {live ? `Uploader is running, last check ${ago(seen)}` : seen ? `Uploader is stopped. It last ran ${ago(seen)}; keep Chaantra open so uploads go out` : "Uploader hasn't run yet. Keep Chaantra open so uploads go out"}
          </p>
        )}
      </div>

      {data && data.projects.length > 0 && <>
        <Section title="Where every video is" to="/videos" link="All videos"><ProductionLine /></Section>
        <Section title="Going out this week" to="/calendar" link="Calendar"><WeekStrip /></Section>
      </>}
      {!data ? <Skeleton className="h-40 w-full" /> : data.projects.length > 0 && (
        <Section title="Projects" to="/projects/new" link="New project"><ProjectRows projects={data.projects} /></Section>
      )}
    </Page>
  );
}

/** Every project as a strip of its own film: what it is for, what is waiting, what goes out next. */
export function ProjectRows({ projects }: { projects: Project[] }) {
  const { data } = useApi<Video[]>("/api/videos?limit=400", { poll: 20000 });
  return (
    <ul className="divide-y divide-line border-y border-line">
      {projects.map((p) => {
        const film = (data ?? []).filter((v) => v.project_id === p.id && v.has_thumb).slice(0, p.wide ? 4 : 7), c = p.counts, busy = c.making + c.sources > 0;
        return (
          <li key={p.id}>
            <Link to={`/p/${p.id}`} className="group grid items-center gap-x-8 gap-y-4 py-5 @min-[820px]:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)_190px]">
              <span className="flex min-w-0 items-center gap-4">
                <Tile color={p.color} story={p.kind === "story"} size={44} />
                <span className="min-w-0"><span className="display flex items-center gap-2 text-[20px] leading-tight"><span className="truncate group-hover:underline">{p.name}</span>{busy && <span className="live-dot h-2 w-2 shrink-0 rounded-full bg-cue" title="Working now" />}</span>
                  <span className="mt-0.5 block truncate text-muted">{p.drawn ? "Drawn videos" : TYPE_LABEL[p.project_type] ?? p.project_type}{p.channel_key ? ` for ${p.channel_key}` : ", no channel yet"}</span></span>
              </span>
              <span className="run-off flex h-[72px] gap-1.5 overflow-hidden" aria-hidden>{film.length ? film.map((v, i) => (
                <span key={v.id} className={clsx("h-full shrink-0 overflow-hidden rounded-md bg-raised transition-transform duration-300 ease-[cubic-bezier(.2,.8,.2,1)] group-hover:-translate-y-1", v.wide ? "w-32" : "w-[41px]")} style={{ transitionDelay: `${i * 22}ms` }}><img src={thumbUrl(v.id)} alt="" loading="lazy" className="h-full w-full object-cover" /></span>))
                : <span className="self-center text-muted">No videos yet</span>}</span>
              <span className="min-w-0"><Mix p={p} /><span className="mt-1 block truncate text-small text-muted num">{p.next_post ? `Next ${fmtDateTime(p.next_post)}` : p.views ? `${compact(p.views)} views` : "Nothing planned"}</span></span>
            </Link>
          </li>
        );
      })}
    </ul>
  );
}

/** Shares of a project's videos by where they stand. */
export function Mix({ p }: { p: Project }) {
  const c = p.counts;
  const parts: [string, number, string][] = [["being made", c.making + c.drafts, "bg-text"], ["waiting for you", c.review, "bg-cue"], ["scheduled", c.scheduled + c.approved, "bg-sched"], ["published", c.published, "bg-ok"], ["with a problem", c.failed + c.private, "bg-bad"]];
  const text = parts.filter(([, n]) => n).map(([l, n]) => `${n} ${l}`).join(", ") || "No videos yet";
  return (
    <span className="block" title={text}>
      <span className="flex h-2 gap-0.5 overflow-hidden rounded-full bg-raised">{parts.filter(([, n]) => n).map(([l, n, col]) => <span key={l} className={col} style={{ flexGrow: n, minWidth: 4 }} />)}</span>
      <span className="mt-1.5 line-clamp-2 text-[12px] leading-snug text-muted">{text}</span>
    </span>
  );
}
