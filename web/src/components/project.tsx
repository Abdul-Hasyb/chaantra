import { useParams } from "react-router-dom";
import type { Project } from "../lib/api";
import { useApi } from "../lib/hooks";
import { ErrorBox, Skeleton } from "./ui";

/** Loads the project in the URL. */
export function useProject() {
  const { pid } = useParams();
  const r = useApi<Project>(pid ? `/api/projects/${pid}` : null, { poll: 15000 });
  return { pid: Number(pid), project: r.data, error: r.error, reload: r.reload };
}

export function ProjectGate({ error, children }: { error: string | null; children: React.ReactNode }) {
  if (error) return <div className="p-8"><ErrorBox error={error} /></div>;
  return <>{children}</>;
}

export function LoadingPage() {
  return <div className="p-8 space-y-4"><Skeleton className="h-7 w-72" /><Skeleton className="h-4 w-96" /><Skeleton className="h-64 w-full" /></div>;
}

export function ProjectBadge({ p }: { p: Pick<Project, "name" | "color"> }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <span className="h-2.5 w-2.5 rounded-[3px]" style={{ background: p.color }} />
      {p.name}
    </span>
  );
}
