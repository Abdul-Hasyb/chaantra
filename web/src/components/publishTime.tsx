import { Check, Pencil, X } from "lucide-react";
import { useState } from "react";
import { api, type Video } from "../lib/api";
import { fmtDateTime, zoned, zparts } from "../lib/format";
import { uploading } from "./lanes";
import { IconButton, useAction } from "./ui";

const pad = (n: number) => String(n).padStart(2, "0");
const toInput = (ts: number) => { const p = zparts(ts); return `${p.y}-${pad(p.m)}-${pad(p.d)}T${pad(p.h)}:${pad(p.min)}`; };
const fromInput = (s: string) => { const [d, t] = s.split("T"); const [y, m, dd] = d.split("-").map(Number); const [h, mi] = t.split(":").map(Number); return zoned(y, m, dd, h, mi); };

/** The publish time, with a pencil to set it yourself. Already-uploaded videos are moved on YouTube too. */
export function PublishTime({ v, reload, className }: { v: Video; reload: () => void; className?: string }) {
  const can = ["approved", "scheduled", "uploaded"].includes(v.group) && !uploading(v);
  const [edit, setEdit] = useState<string | null>(null);
  const { run, busy } = useAction();
  if (edit !== null) {
    return (
      <span className={`inline-flex items-center gap-1 ${className ?? ""}`}>
        <input type="datetime-local" value={edit} onChange={(e) => setEdit(e.target.value)} autoFocus
          className="h-8 rounded-lg border border-line-strong bg-canvas px-2 text-[13px] num" aria-label="Publish time" />
        <IconButton label="Save time" disabled={!edit || busy === "t"} onClick={() => run("t", async () => {
          await api.patch(`/api/videos/${v.id}`, { publish_at: fromInput(edit) }); setEdit(null); reload();
        }, v.group === "uploaded" ? "Time changed on YouTube too" : "Time set")}><Check size={14} /></IconButton>
        <IconButton label="Cancel" onClick={() => setEdit(null)}><X size={14} /></IconButton>
      </span>
    );
  }
  return (
    <span className={`group/pt inline-flex items-center gap-1 ${className ?? ""}`}>
      <span className="num">{v.publish_at ? fmtDateTime(v.publish_at) : "Not set"}</span>
      {can && <IconButton label="Change publish time" className="opacity-60 hover:opacity-100"
        onClick={() => setEdit(toInput(v.publish_at ?? Date.now() / 1000 + 3600))}><Pencil size={12} /></IconButton>}
    </span>
  );
}
