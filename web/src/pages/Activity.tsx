import { Bot, CalendarClock, CircleAlert, Clapperboard, Download, Ear, Eye, GraduationCap, PenLine, Scissors, Search, UploadCloud, type LucideIcon } from "lucide-react";
import { useMemo, useState } from "react";
import { useCrumbs } from "../App";
import { Empty, Input, Page, PageHeader, Skeleton, Tabs, clsx } from "../components/ui";
import type { EventRow } from "../lib/api";
import { useApi } from "../lib/hooks";
import { dayKey, fmtDateTime, fmtTime } from "../lib/format";

const ICON: [RegExp, LucideIcon][] = [[/upload|publish|scheduler/i, UploadCloud], [/scout|download/i, Download], [/analyst|style|learn/i, GraduationCap], [/hunt|match/i, Search], [/transcri|listen|voice/i, Ear],
  [/edit/i, Scissors], [/check|critic|review/i, Eye], [/draw|director|studio|assembl|story/i, Clapperboard], [/writer|script/i, PenLine], [/calendar|time/i, CalendarClock]];

export default function ActivityPage() {
  useCrumbs([{ label: "Analytics", to: "/analytics" }, { label: "Activity" }]);
  const [f, setF] = useState<"all" | "error">("all");
  const [q, setQ] = useState("");
  const { data } = useApi<EventRow[]>(`/api/activity?limit=500${f === "error" ? "&level=error" : ""}`, { poll: 4000 });
  const days = useMemo(() => {
    const out: { key: string; at: number; rows: (EventRow & { times: number })[] }[] = [];
    for (const e of (data ?? []).filter((x) => !q || `${x.bot} ${x.message}`.toLowerCase().includes(q.toLowerCase()))) {
      const k = dayKey(e.at);
      let d = out.find((x) => x.key === k);
      if (!d) out.push(d = { key: k, at: e.at, rows: [] });
      const last = d.rows[d.rows.length - 1];
      if (last && last.bot === e.bot && last.message === e.message) last.times += 1; else d.rows.push({ ...e, times: 1 }); // the same line again: count it
    }
    return out;
  }, [data, q]);
  const today = dayKey(Date.now() / 1000);
  return (
    <>
      <PageHeader title="What Chaantra has been doing" description="Every step it took, newest first." actions={<><Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find a word" aria-label="Find a word" className="w-48" />
        <Tabs label="Show" value={f} onChange={setF} items={[{ value: "all", label: "Everything" }, { value: "error", label: "Problems" }]} /></>} />
      <Page className="max-w-4xl space-y-10">
        {!data ? <div className="space-y-4">{[0, 1, 2, 3, 4].map((i) => <div key={i} className="flex gap-4"><Skeleton className="h-8 w-8 rounded-full" /><Skeleton className="h-8 flex-1" /></div>)}</div>
          : days.length === 0 ? <Empty title={q ? "Nothing with that word" : f === "error" ? "No problems" : "Nothing has happened yet"}>{q ? "Try another word." : f === "error" ? "Nothing went wrong." : "What the app does shows up here."}</Empty>
            : days.map((d) => (
              <section key={d.key}>
                <h2 className="display mb-3 text-sub">{d.key === today ? "Today" : fmtDateTime(d.at).split(",")[0]}</h2>
                <ol className="relative">
                  <span aria-hidden className="absolute bottom-3 left-[15px] top-3 w-px bg-line" />
                  {d.rows.map((e) => {
                    const bad = e.level === "error", I = bad ? CircleAlert : ICON.find(([r]) => r.test(e.bot))?.[1] ?? Bot;
                    return (
                      <li key={e.id} className="relative flex gap-4 py-1.5">
                        <span className={clsx("z-[1] flex h-8 w-8 shrink-0 items-center justify-center rounded-full border-4 border-canvas", bad ? "bg-bad text-canvas" : "bg-raised text-muted")}><I size={13} /></span>
                        <span className="min-w-0 flex-1 pt-1"><span className="font-medium">{e.bot}</span> <span className={clsx("break-words", bad ? "text-bad" : "text-muted")}>{e.message.length > 600 ? `${e.message.slice(0, 600)}…` : e.message}</span>{e.times > 1 && <span className="ml-1.5 text-small text-faint num">{e.times} times</span>}</span>
                        <time className="shrink-0 pt-1.5 text-small text-faint num">{fmtTime(e.at)}</time>
                      </li>
                    );
                  })}
                </ol>
              </section>
            ))}
      </Page>
    </>
  );
}
