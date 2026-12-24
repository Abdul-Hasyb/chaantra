import { Link } from "react-router-dom";
import { Glide } from "./motion";
import { clsx } from "./ui";

/** A project's Publishing has two sides: the calendar, and the times it posts at. */
export function PublishTabs({ pid, at }: { pid: number | string; at: "calendar" | "times" }) {
  return (
    <nav aria-label="Publishing" className="relative inline-flex items-center gap-0.5 rounded-xl bg-raised/60 p-1">
      <Glide className="rounded-lg border border-line-strong bg-panel" />
      {([["calendar", "Calendar", "calendar"], ["times", "Posting times", "schedule"]] as const).map(([k, l, to]) => (
        <Link key={k} to={`/p/${pid}/${to}`} aria-current={at === k ? "page" : undefined} className={clsx("relative z-[1] flex h-7 items-center rounded-lg px-3 font-medium transition-colors", at === k ? "text-text" : "text-muted hover:text-text")}>{l}</Link>
      ))}
    </nav>
  );
}
