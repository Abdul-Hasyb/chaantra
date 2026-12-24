import type { Video } from "../lib/api";
import { fmtDateTime } from "../lib/format";
import { Bar, Tick } from "./motion";
import { clsx } from "./ui";

export type State = "done" | "now" | "you" | "bad" | "next";
export interface Stage { label: string; state: State; note?: string }

/** Where a video made from a script really is. Read from its status and from what the maker reports while it works. */
export function stagesOf(v: Video): Stage[] {
  const drawn = !!v.script?.drawn || v.wide;
  const g = v.group, note = v.progress_note ?? "", pct = `${Math.round((v.progress ?? 0) * 100)}%`;
  const names = ["Script", "Voice", drawn ? "Scenes" : "Footage", drawn ? "Drawing" : "Edit", "Check", "Schedule", "YouTube"];
  const at = g === "draft" ? (v.status === "script" ? 0 : 1)
    : g === "processing" ? (v.status === "waiting" || /listen|voice|ready/i.test(note) ? 1 : /plan/i.test(note) ? 2 : /watch|check/i.test(note) ? 4 : /draw|put/i.test(note) ? 3 : 2)
      : g === "review" || g === "failed" || g === "rejected" ? 4 : g === "approved" || g === "scheduled" ? 5 : 6;
  return names.map((label, i) => {
    if (i < at) return { label, state: "done" };
    if (i > at) return { label, state: "next" };
    if (g === "draft") return v.status === "script" ? { label, state: "you", note: "Read and approve it" } : { label, state: v.note ? "you" : "next", note: v.note ?? "Ready to be made" };
    if (g === "processing") return { label, state: "now", note: v.status === "waiting" ? "Waiting for its turn" : `${pct} ${note.toLowerCase()}`.trim() };
    if (g === "review") return { label, state: "you", note: "Watch and approve it" };
    if (g === "failed") return { label, state: "bad", note: v.checks.find((c) => !c.ok && c.hard)?.detail ?? v.note ?? "It didn't pass" };
    if (g === "rejected") return { label, state: "bad", note: "Rejected" };
    if (g === "approved") return { label, state: "now", note: "Waiting for a time" };
    if (g === "scheduled") return { label, state: "now", note: fmtDateTime(v.publish_at) };
    if (g === "uploaded") return { label, state: "now", note: `Public ${fmtDateTime(v.publish_at)}` };
    if (g === "private") return { label, state: "bad", note: "Stuck private" };
    return { label, state: "done", note: fmtDateTime(v.publish_at) };
  });
}

/** The stages as one line that fills up. Only the stage it is in says more. */
export function StageTrack({ v, className }: { v: Video; className?: string }) {
  const list = stagesOf(v), cur = list.findIndex((s) => s.state !== "done" && s.state !== "next");
  const here = cur < 0 ? list.findIndex((s) => s.note) : cur;
  return (
    <div className={className}>
      <ol className="flex" aria-label="Stages">
        {list.map((s, i) => (
          <li key={s.label} aria-current={i === here ? "step" : undefined} className="relative min-w-0 flex-1 pr-1">
            <span className="flex items-center">
              <span className={clsx("relative z-[1] flex h-4 w-4 shrink-0 items-center justify-center rounded-full transition-colors duration-300",
                s.state === "done" ? "bg-text text-canvas" : s.state === "now" ? "bg-sched text-canvas" : s.state === "you" ? "bg-cue" : s.state === "bad" ? "bg-bad" : "border border-line-strong bg-canvas")}>
                {s.state === "done" ? <Tick size={10} /> : s.state === "now" ? <span className="live-dot h-1.5 w-1.5 rounded-full bg-canvas" /> : null}
              </span>
              {i < list.length - 1 && <span className={clsx("ml-1 h-[2px] flex-1 rounded-full", list[i + 1].state === "next" ? "bg-line-strong" : "bg-text")} />}
            </span>
            <span className={clsx("mt-1 block truncate text-small", i === here ? "font-medium text-text" : s.state === "next" ? "text-faint" : "text-muted")}>{s.label}</span>
          </li>
        ))}
      </ol>
      {here >= 0 && list[here].note && <p className={clsx("mt-1 text-small", list[here].state === "you" ? "text-cue" : list[here].state === "bad" ? "text-bad" : "text-muted")}>{list[here].note}</p>}
      {v.group === "processing" && v.progress != null && <Bar value={v.progress} live className="mt-2" />}
    </div>
  );
}
