import { FolderOpen } from "lucide-react";
import { Link } from "react-router-dom";
import { useCrumbs } from "../App";
import { CommandCenter } from "../components/assistant";
import { Clip, Deck } from "../components/deck";
import { leaveFrom, Scribble } from "../components/motion";
import { Problems, SourceTapes, WeekStrip } from "../components/production";
import { ProjectGate, useProject } from "../components/project";
import { StageTrack } from "../components/stages";
import { Button, Page, Skeleton, clsx, useAction } from "../components/ui";
import { Thumb } from "../components/video";
import { api, type Job, type Project, type Video } from "../lib/api";
import { useApi } from "../lib/hooks";
import { cleanTitle, compact, fmtDateTime } from "../lib/format";
import { Section } from "./Overview";
import { TYPE_LABEL } from "./Projects";

function ideas(p: Project): string[] {
  const c = p.counts, out: string[] = [];
  if (c.failed) out.push("Why did videos fail?");
  if (c.approved && p.channel_key) out.push("Plan the schedule");
  out.push("What's happening in this project?");
  if (!p.timetable?.enabled) out.push("Post 2 videos a day");
  if (p.kind === "clips" || !p.drawn) out.push(p.style?.n_refs ? "Learn the style again" : p.samples_ready ? "Learn the style" : "Add style videos");
  return out.slice(0, 3);
}

/** What this project needs from you now, in one sentence made from its real state. */
function headline(p: Project, videos: Video[], jobs: Job[]): string {
  const c = p.counts, story = p.kind === "story", thing = story ? "video" : "clip", many = (n: number) => `${n} ${thing}${n === 1 ? "" : "s"}`;
  const making = videos.find((v) => v.group === "processing" && v.progress != null);
  const job = jobs.find((j) => j.status === "running" || j.status === "queued");
  if (c.review) return `${many(c.review)} ${c.review === 1 ? "is" : "are"} waiting for you`;
  if (videos.some((v) => v.status === "script")) return `${c.drafts === 1 ? "A script is" : `${c.drafts} scripts are`} waiting for you to read`;
  if (making) return `Making “${cleanTitle(making.title) || "your video"}”`;
  if (job) return `Looking for moments in ${job.info?.title ? `“${job.info.title}”` : "your stream"}`;
  if (p.next_post) return `Next ${thing} goes out ${fmtDateTime(p.next_post)}`;
  return story ? "Bring a script or a voiceover" : "Paste a stream to start cutting";
}

export default function ProjectHome() {
  const { pid, project: p, error, reload } = useProject();
  const { run } = useAction();
  useCrumbs([{ label: "Projects", to: "/projects" }, { label: p?.name ?? "Project" }]);
  const { data: videos, reload: again } = useApi<Video[]>(`/api/videos?project=${pid}&limit=500`, { poll: 6000 });
  const { data: jobs } = useApi<Job[]>(p && p.kind !== "story" ? `/api/projects/${pid}/jobs` : null, { poll: 6000 });
  if (!p || !videos) return <ProjectGate error={error}><Shape /></ProjectGate>;
  const story = p.kind === "story";
  const review = videos.filter((v) => v.group === "review");
  const work = videos.filter((v) => ["draft", "processing", "failed", "approved"].includes(v.group) || (story && v.group === "review")).sort((a, b) => Number(b.group === "processing") - Number(a.group === "processing") || b.id - a.id);
  const star = videos.filter((v) => (v.script?.drawn ?? 0) > 0).sort((a, b) => Number(b.group === "processing") - Number(a.group === "processing") || Number(b.group === "review") - Number(a.group === "review") || b.id - a.id)[0];
  const next = videos.filter((v) => ["scheduled", "uploaded"].includes(v.group) && (v.publish_at ?? 0) > Date.now() / 1000).sort((a, b) => a.publish_at! - b.publish_at!)[0];
  const refresh = () => { again(); reload(); };
  return (
    <Page className="mx-auto max-w-[1240px] space-y-14 pt-8">
      <div className="grid items-start gap-x-12 gap-y-9 @min-[960px]:grid-cols-[minmax(0,1fr)_minmax(0,460px)]">
        <div>
          <h1 className="display text-title leading-[1.12] @min-[700px]:text-[36px]">{headline(p, videos, jobs ?? [])}</h1>
          <p className="mt-2 max-w-[60ch] text-lead text-muted">{p.description || `${TYPE_LABEL[p.project_type] ?? p.project_type}${p.channel_key ? ` for ${p.channel_key}` : ". No channel yet, so nothing is posted"}`}
            {" "}<button onClick={() => run("f", () => api.post(`/api/projects/${p.id}/open-folder`))} className="ml-1 inline-flex items-center gap-1.5 align-baseline text-body underline decoration-line-strong underline-offset-4 hover:text-text"><FolderOpen size={13} className="self-center" />Open its folder</button></p>
          <div className="mt-6"><CommandCenter project={p} ideas={ideas(p)} placeholder={story ? "Say what to do, or ask about a video" : "Paste a stream link, or say what to do"} /></div>
          <Counts p={p} />
        </div>
        {review.length > 0 ? <Deck videos={review} reload={refresh} />
          : story && star ? <Now v={star} /> : next ? <NextOut v={next} /> : null}
      </div>

      {story ? <>
        {work.length > 0 && <Section title="On the desk" to={`/p/${p.id}/studio`} link="Make a video"><Desk videos={work.slice(0, 6)} /></Section>}
        {star && <Section title={`“${cleanTitle(star.title)}” in pictures`} to={`/p/${p.id}/editor/${star.id}`} link={`All ${star.script!.drawn} scenes`}><Wall v={star} /></Section>}
        {!work.length && !star && <Start p={p} />}
      </> : <Section title="Streams, and what was cut from them" to={`/p/${p.id}/generate`} link="Add a stream"><SourceTapes project={p.id} clips={videos} /></Section>}

      {(p.next_post || p.channel_key) && <Section title="Going out this week" to={`/p/${p.id}/calendar`} link="Calendar"><WeekStrip project={p.id} /></Section>}
      <Facts p={p} story={story} />
    </Page>
  );
}

/** Where everything stands, each number a way in. */
function Counts({ p }: { p: Project }) {
  const c = p.counts, at = `/p/${p.id}/videos?group=`, story = p.kind === "story";
  const list: [string, number, string, string][] = [
    story ? ["Being made", c.making + c.drafts, `/p/${p.id}/studio`, "bg-text"] : ["Being cut", c.making + c.sources, `/p/${p.id}/generate`, "bg-text"],
    ["Waiting for you", c.review, `${at}review`, "bg-cue"], ["Scheduled", c.scheduled + c.approved, `${at}approved`, "bg-sched"], ["On YouTube", c.published, `${at}published`, "bg-ok"]];
  return (
    <><ul className="mt-9 grid grid-cols-2 gap-x-5 gap-y-5 @min-[560px]:grid-cols-4">
      {list.map(([l, n, to, col]) => (
        <li key={l}><Link to={to} className="group block border-t border-line pt-3 transition-colors hover:border-line-strong">
          <span className={clsx("display block text-[27px] leading-none num", n ? (l === "Waiting for you" ? "text-cue" : "text-text") : "text-faint")}>{n}</span>
          <span className="mt-1.5 flex items-center gap-1.5 text-small text-muted group-hover:text-text"><span className={clsx("h-1.5 w-1.5 rounded-full", n ? col : "bg-line-strong")} />{l}</span></Link></li>
      ))}
    </ul>{c.failed + c.private > 0 && <Problems n={c.failed + c.private} to={`${at}failed`} word={story ? "video" : "clip"} />}</>
  );
}

const Shape = () => (
  <Page className="mx-auto max-w-[1240px] space-y-14 pt-8">
    <div className="grid gap-12 @min-[960px]:grid-cols-[minmax(0,1fr)_460px]"><div><Skeleton className="h-10 w-3/4" /><Skeleton className="mt-3 h-4 w-1/2" /><Skeleton className="mt-6 h-28 w-full rounded-2xl" /></div><Skeleton className="h-[392px] w-[220px] rounded-2xl" /></div>
    <Skeleton className="h-40 w-full rounded-2xl" />
  </Page>
);

/** The film that is being worked on, ready to watch. */
function Now({ v }: { v: Video }) {
  return (
    <section aria-label={cleanTitle(v.title)}>
      {v.group === "processing"
        ? <Link to={`/p/${v.project_id}/editor/${v.id}`} className="relative block overflow-hidden rounded-2xl bg-raised"><Thumb v={{ ...v, duration: 0 }} className={clsx(v.wide ? "aspect-video" : "mx-auto aspect-[9/16] h-[360px]", "opacity-60")} />
            <span className="absolute inset-0 flex flex-col items-center justify-center gap-2"><Scribble className="!h-5 !w-16 text-cue" /><span className="display text-[34px] num">{Math.round((v.progress ?? 0) * 100)}%</span></span></Link>
        : <Clip v={v} className={clsx("relative", v.wide ? "aspect-video w-full" : "aspect-[9/16] h-[392px]")} />}
      <Link to={`/p/${v.project_id}/editor/${v.id}`} className="display mt-3 block truncate text-sub hover:underline">{cleanTitle(v.title)}</Link>
      <StageTrack v={v} className="mt-3" />
    </section>
  );
}

function NextOut({ v }: { v: Video }) {
  return (
    <section aria-label="Next out" className={clsx("flex gap-5", v.wide && "flex-col")}>
      <Clip v={v} className={clsx("relative shrink-0", v.wide ? "aspect-video w-full" : "aspect-[9/16] h-[340px]")} />
      <div className="min-w-0 pt-1"><p className="text-small text-muted">Next out, {fmtDateTime(v.publish_at)}</p>
        <Link to={`/p/${v.project_id}/editor/${v.id}`} className="display mt-1 block text-[19px] leading-snug hover:underline">{cleanTitle(v.title)}</Link>
        {v.transcript && !v.wide && <p className="mt-3 line-clamp-6 leading-relaxed text-muted">{v.transcript}</p>}</div>
    </section>
  );
}

/** Every video that still needs work, with the stage it is really in. */
function Desk({ videos }: { videos: Video[] }) {
  return (
    <ul className="divide-y divide-line border-y border-line">
      {videos.map((v) => {
        const words = v.script?.lines?.reduce((n, l) => n + l.text.split(/\s+/).filter(Boolean).length, 0) ?? 0;
        const to = v.status === "script" ? `/p/${v.project_id}/studio?open=${v.id}` : v.group === "draft" ? `/p/${v.project_id}/studio` : `/p/${v.project_id}/editor/${v.id}`;
        return (
          <li key={v.id}>
            <Link to={to} onClick={(e) => leaveFrom(`v${v.id}`, e.currentTarget.querySelector("[data-pic]"))} className="group grid items-center gap-x-6 gap-y-3 py-4 @min-[760px]:grid-cols-[132px_minmax(0,1fr)_minmax(0,1.5fr)]">
              <span data-pic className={clsx("block overflow-hidden rounded-lg bg-raised", v.wide ? "aspect-video w-[132px]" : "aspect-[9/16] h-[88px]")}>
                {v.has_thumb ? <Thumb v={{ ...v, duration: 0 }} className="h-full w-full transition-transform duration-300 group-hover:scale-[1.03]" />
                  : <span className="flex h-full flex-col justify-center gap-1.5 px-4" aria-hidden>{[80, 100, 64].map((w) => <span key={w} className="h-[3px] rounded-full bg-line-strong" style={{ width: `${w}%` }} />)}</span>}
              </span>
              <span className="min-w-0">
                <span className="display block truncate text-sub group-hover:underline">{cleanTitle(v.title) || v.script?.title || "Untitled"}</span>
                <span className="block truncate text-small text-muted num">{[words > 1 && `${words.toLocaleString()} words`, v.voiceover && "your voice", v.script?.drawn && `${v.script.drawn} scenes`].filter(Boolean).join(", ")}</span>
              </span>
              <StageTrack v={v} />
            </Link>
          </li>
        );
      })}
    </ul>
  );
}

/** Twelve moments spread over the whole film. Press one to open it there. */
function Wall({ v }: { v: Video }) {
  const { data } = useApi<{ scenes: { i: number; text: string; key: string }[] }>(`/api/videos/${v.id}/scenes`);
  const n = v.wide ? 12 : 10;
  if (!data) return <div className={clsx("grid gap-2", v.wide ? "grid-cols-3 @min-[760px]:grid-cols-6" : "grid-cols-5 @min-[760px]:grid-cols-10")}>{Array.from({ length: n }, (_, i) => <Skeleton key={i} className={v.wide ? "aspect-video" : "aspect-[9/16]"} />)}</div>;
  const all = data.scenes, pick = all.length <= n ? all : Array.from({ length: n }, (_, k) => all[Math.round((k * (all.length - 1)) / (n - 1))]);
  return (
    <ol className={clsx("grid gap-2", v.wide ? "grid-cols-3 @min-[760px]:grid-cols-6" : "grid-cols-5 @min-[760px]:grid-cols-10")}>
      {pick.map((s) => (
        <li key={s.i}><Link to={`/p/${v.project_id}/editor/${v.id}?scene=${s.i + 1}`} title={s.text} className={clsx("frame relative block overflow-hidden rounded-lg bg-raised", v.wide ? "aspect-video" : "aspect-[9/16]")}>
          <img src={`/api/videos/${v.id}/scenes/${s.i}/still?k=${s.key}`} alt={s.text} loading="lazy" className="h-full w-full object-cover" />
          <span className="absolute left-1.5 top-1.5 rounded bg-black/70 px-1 text-micro font-medium text-white num">{s.i + 1}</span></Link></li>
      ))}
    </ol>
  );
}

function Start({ p }: { p: Project }) {
  return (
    <section className="grid gap-6 rounded-2xl border border-line bg-panel p-8 @min-[760px]:grid-cols-[1fr_auto] @min-[760px]:items-center">
      <div><h2 className="display text-section">Start with your words</h2>
        <p className="mt-1.5 max-w-[60ch] text-muted">{p.drawn ? "Paste a script or drop in your voiceover. Chaantra plans every scene, draws it, adds captions and quiet sounds, watches the result and fixes what isn't right." : "Paste a script or drop in your voiceover, or have scripts written for you. Chaantra finds the footage, adds captions and checks the finished video."}</p></div>
      <Link to={`/p/${p.id}/studio`}><Button variant="primary">Make a video</Button></Link>
    </section>
  );
}

function Facts({ p, story }: { p: Project; story: boolean }) {
  const s = p.style;
  const item = (k: string, v: React.ReactNode, to: string, link: string) => (
    <div className="border-t border-line pt-3">
      <dt className="flex justify-between text-small text-muted">{k}<Link to={to} className="underline decoration-line-strong underline-offset-4 hover:text-text">{link}</Link></dt>
      <dd className="mt-1 text-lead leading-relaxed">{v}</dd>
    </div>
  );
  return (
    <dl className="grid gap-8 @min-[760px]:grid-cols-3">
      {item("Channel", p.channel_key ? <>{p.channel_key}<span className="block text-muted">{compact(p.views)} views on {p.counts.published} published</span></> : "None yet. Finished videos wait here until you choose one.", `/p/${p.id}/settings`, "Change")}
      {item("Posting times", p.timetable?.enabled ? "On your weekly timetable" : "At the best times it has learned", `/p/${p.id}/schedule`, "Edit")}
      {item(p.drawn ? "Look" : "Style", p.drawn ? "Drawn by hand, scene by scene, with your stickman as the storyteller" : s?.n_refs ? `Learned from ${s.n_refs} samples: about ${Math.round(s.duration_median ?? 0)} s, ${s.has_captions ? "with" : "without"} captions` : story ? "No samples added. It uses the look you chose when making a video." : "Not learned yet. Add sample videos so clips match the look you want.", `/p/${p.id}/references`, p.drawn ? "Characters and look" : "Samples")}
    </dl>
  );
}
