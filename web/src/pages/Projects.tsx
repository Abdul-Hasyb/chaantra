import { Plus } from "lucide-react";
import { Link } from "react-router-dom";
import { useCrumbs } from "../App";
import { Button, Empty, ErrorBox, Page, PageHeader, Skeleton } from "../components/ui";
import type { Project } from "../lib/api";
import { useApi } from "../lib/hooks";
import { ProjectRows, Section } from "./Overview";

export const TYPE_LABEL: Record<string, string> = {
  clips: "Clipping", short: "Short videos", long: "Long videos", shorts: "Clipping", story: "Short videos", documentary: "Documentary", educational: "Educational",
  stickman: "Drawn videos", longform: "Long videos", custom: "Custom",
};

export default function Projects() {
  useCrumbs([{ label: "Projects" }]);
  const { data, error, reload } = useApi<Project[]>("/api/projects", { poll: 15000 });
  return (
    <>
      <PageHeader title={data?.length ? `${data.length} project${data.length === 1 ? "" : "s"}` : "Projects"} description="Each one keeps its own sources, style, videos, channel and posting times."
        actions={<Link to="/projects/new"><Button variant="primary" icon={<Plus size={15} />}>New project</Button></Link>} />
      <Page className="space-y-14">
        {error && <ErrorBox error={error} retry={reload} />}
        {!data ? <div className="space-y-4">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-28 w-full rounded-2xl" />)}</div>
          : data.length === 0 ? <Empty title="Start your first project" action={<Link to="/projects/new"><Button variant="primary">Create a project</Button></Link>}>For example “GTA 6 Clips” posting Shorts to one channel, or “Islamic History” making drawn videos for another.</Empty>
            : ([["clips", "Clipping streams"], ["story", "Videos from a script"]] as const).map(([k, title]) => {
              const list = data.filter((p) => (p.kind === "story") === (k === "story"));
              return list.length ? <Section key={k} title={title}><ProjectRows projects={list} /></Section> : null;
            })}
      </Page>
    </>
  );
}
