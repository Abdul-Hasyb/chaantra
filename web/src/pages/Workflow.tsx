import {
  addEdge, Background, Controls, Handle, MarkerType, Position, ReactFlow, useEdgesState, useNodesState,
  type Connection, type Edge, type Node, type NodeProps,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { CalendarClock, Clapperboard, Download, Ear, Eye, GraduationCap, Images, Lightbulb, Link2, Mic, PenLine, Scissors, Search, ThumbsUp, UploadCloud, X, type LucideIcon } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useCrumbs } from "../App";
import { LoadingPage, useProject } from "../components/project";
import { Button, IconButton, Note, clsx, useToast } from "../components/ui";
import { api, type Job, type Project } from "../lib/api";
import { useApi } from "../lib/hooks";

type Stage = { id: string; name: string; text: string; count?: number; state: "idle" | "active" | "waiting" | "done" | "off"; to?: string; action?: string };
type NodeData = Stage & Record<string, unknown>;

function stages(p: Project, jobs: Job[]): { list: Stage[]; edges: [string, string][]; loops: [string, string][] } {
  const base = `/p/${p.id}`;
  const running = jobs.find((j) => j.status === "running");
  const st = (running?.stage || "").split(" ")[0];
  const act = (k: string) => (st === k ? "active" : "idle") as Stage["state"];
  const c = p.counts;
  const drawn = p.story?.genre === "stickman";
  const goes: Stage[] = [
    { id: "schedule", name: "Posting time", text: p.timetable?.enabled ? "On your weekly timetable." : "At the best times it has learned.", count: c.scheduled + c.approved, state: c.scheduled ? "active" : "idle", to: `${base}/schedule` },
    { id: "upload", name: "YouTube", text: p.channel_key ? `Goes to ${p.channel_key} with its public time already set.` : "No channel chosen yet, so nothing is uploaded.", count: c.published, state: !p.channel_key ? "off" : c.published ? "done" : "idle", to: p.channel_key ? "/uploads" : `${base}/settings?at=Posts to`, action: p.channel_key ? "Open" : "Choose a channel" },
    { id: "learn", name: "Learn", text: p.kind === "story" ? "Views decide better times and how many videos a day." : "Views decide better times and which moments to clip.", state: "idle", to: "/performance" },
  ];
  if (p.kind === "story") {
    const list: Stage[] = [
      { id: "idea", name: "Start", text: "Your own script or voiceover, or just a topic.", state: "idle", to: `${base}/studio`, action: "Make a video" },
      { id: "script", name: "Script", text: "Yours word for word, or written for you to approve.", count: c.drafts, state: c.drafts ? "waiting" : "idle", to: `${base}/studio`, action: "Read the scripts" },
      { id: "voice", name: "Voice", text: "Your recording, or a voice made for you. It finds when each word is said.", state: "idle", to: `${base}/studio` },
      drawn ? { id: "footage", name: "Plan the scenes", text: "Every line gets its own picture, and your stickman shows up only where he helps.", state: "idle", to: `${base}/references` }
        : { id: "footage", name: "Find footage", text: "Your own clips first, then free stock footage.", state: "idle", to: `${base}/studio` },
      { id: "assemble", name: drawn ? "Draw and animate" : "Edit", text: drawn ? "Scenes, quiet sounds and captions, put together." : "Cut to the voice, with captions, and music if you added some.", state: c.making ? "active" : "idle", count: c.making || undefined },
      { id: "checks", name: "Check", text: drawn ? "It watches the video again and fixes what isn't right." : "Sharpness, loudness, silence and black pictures.", count: c.failed, state: c.failed ? "waiting" : "idle", to: `${base}/videos?group=failed` },
      { id: "review", name: "Your review", text: "Nothing goes out before you approve it.", count: c.review, state: c.review ? "waiting" : "idle", to: `${base}/videos?group=review`, action: "Review" },
      ...goes];
    return { list, edges: [["idea", "script"], ["script", "voice"], ["voice", "footage"], ["footage", "assemble"], ["assemble", "checks"], ["checks", "review"], ["review", "schedule"], ["schedule", "upload"], ["upload", "learn"]], loops: [["learn", "schedule"]] };
  }
  const list: Stage[] = [
    { id: "source", name: "Stream", text: "A link to a stream or video, or a file.", count: jobs.length, state: "idle", to: `${base}/generate`, action: "Add a stream" },
    { id: "download", name: "Download", text: "The video in 1080p, and the chat replay when there is one.", state: act("download") },
    { id: "analysis", name: "Listen", text: "Every word with its time. It also finds the Shorts you already posted from this stream.", state: st === "transcribe" || st === "match" ? "active" : "idle" },
    { id: "highlights", name: "Find the moments", text: "Loud moments, excited words, a busy chat, and what your samples are like.", state: act("hunt") },
    { id: "clips", name: "Cut", text: "From one whole sentence to another, upright, with captions.", state: act("edit") },
    { id: "checks", name: "Check", text: "Sharpness, sound, silence, doubles and clean edges.", count: c.failed, state: c.failed ? "waiting" : "idle", to: `${base}/videos?group=failed` },
    { id: "review", name: "Your review", text: "You approve, edit or reject each clip.", count: c.review, state: c.review ? "waiting" : "idle", to: `${base}/videos?group=review`, action: "Review clips" },
    ...goes,
  ];
  return { list, edges: [["source", "download"], ["download", "analysis"], ["analysis", "highlights"], ["highlights", "clips"], ["clips", "checks"], ["checks", "review"], ["review", "schedule"], ["schedule", "upload"], ["upload", "learn"]], loops: [["learn", "highlights"], ["learn", "schedule"]] };
}

const ICON: Record<string, LucideIcon> = { source: Link2, download: Download, analysis: Ear, highlights: Search, clips: Scissors, idea: Lightbulb, script: PenLine, voice: Mic, footage: Images, assemble: Clapperboard, checks: Eye, review: ThumbsUp, schedule: CalendarClock, upload: UploadCloud, learn: GraduationCap };

function StageNode({ data, selected }: NodeProps<Node<NodeData>>) {
  const I = ICON[data.id] ?? Clapperboard, you = data.state === "waiting", on = data.state === "active", back = !!data.back;
  const dot = "!h-2 !w-2 !border-line-strong !bg-panel";
  return (
    <div className={clsx("h-[136px] w-[250px] rounded-2xl border bg-panel p-4 transition-colors", selected ? "border-text" : you ? "border-cue/70" : "border-line hover:border-line-strong", data.state === "off" && "border-dashed")}
      style={{ boxShadow: selected ? "var(--shadow)" : undefined }}>
      <Handle type="target" position={back ? Position.Right : Position.Left} className={dot} />
      <div className="flex items-center gap-3">
        <span className={clsx("flex h-9 w-9 shrink-0 items-center justify-center rounded-xl", you ? "bg-cue text-canvas" : on ? "bg-sched text-canvas" : data.state === "done" ? "bg-ok text-canvas" : "bg-raised text-muted")}><I size={17} /></span>
        <span className="display min-w-0 flex-1 truncate text-[17px]">{data.name}</span>
        {data.count ? <span className={clsx("display text-[20px] num", you ? "text-cue" : "text-text")}>{data.count}</span> : on ? <span className="live-dot h-2 w-2 rounded-full bg-cue" title="Working now" /> : null}
      </div>
      <div className="mt-2.5 text-[13px] leading-snug text-muted">{data.text}</div>
      <Handle type="source" position={back ? Position.Left : Position.Right} className={dot} />
    </div>
  );
}
const nodeTypes = { stage: StageNode };

export default function WorkflowPage() {
  const { pid, project: p } = useProject();
  useCrumbs([{ label: "Projects", to: "/projects" }, { label: p?.name ?? "…", to: `/p/${pid}` }, { label: "Workflow" }]);
  const { data: jobs } = useApi<Job[]>(`/api/projects/${pid}/jobs`, { poll: 6000 });
  if (!p || !jobs) return <LoadingPage />;
  return (
    <div className="flex h-[calc(100vh-64px)] flex-col">
      <Canvas p={p} jobs={jobs} />
    </div>
  );
}

function Canvas({ p, jobs }: { p: Project; jobs: Job[] }) {
  const toast = useToast();
  const def = useMemo(() => stages(p, jobs), [p, jobs]);
  const saved = p.workflow?.positions ?? {};
  const savedExtra = (p.workflow as { extra_edges?: [string, string][] } | null)?.extra_edges ?? [];
  const own = Object.keys(saved).length > 0; // arranged by hand before: every step stays where it was put
  const place = (s: Stage, i: number) => { const row = Math.floor(i / 4), back = !own && row % 2 === 1; return { back, position: saved[s.id] ?? { x: (back ? 3 - (i % 4) : i % 4) * 312, y: row * 196 } }; };
  const build = useCallback((): Node<NodeData>[] => def.list.map((s, i) => { const at = place(s, i); return { id: s.id, type: "stage", data: { ...s, back: at.back } as NodeData, position: at.position }; }), [def]); // eslint-disable-line react-hooks/exhaustive-deps
  const [nodes, setNodes, onNodesChange] = useNodesState<Node<NodeData>>(build());
  const baseEdges: Edge[] = [
    ...def.edges.map(([a, b]) => ({ id: `${a}-${b}`, source: a, target: b, type: "smoothstep", pathOptions: { borderRadius: 12 }, animated: !!def.list.find((s) => s.id === a && s.state === "active"),
      markerEnd: { type: MarkerType.ArrowClosed, width: 14, height: 14 }, style: { strokeWidth: 1.5 } })),
    ...def.loops.map(([a, b]) => ({ id: `loop-${a}-${b}`, source: a, target: b, type: "smoothstep", style: { strokeDasharray: "4 4", strokeWidth: 1.2 }, label: "learns from views", labelStyle: { fontSize: 12, fill: "var(--muted)" }, labelBgStyle: { fill: "var(--canvas)" } })),
    ...savedExtra.map(([a, b]) => ({ id: `x-${a}-${b}`, source: a, target: b, style: { strokeDasharray: "2 6", stroke: "var(--faint)" }, data: { custom: true } })),
  ];
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>(baseEdges);
  const [sel, setSel] = useState<string | null>(null);
  useEffect(() => { setNodes((ns) => ns.map((n) => ({ ...n, data: { ...n.data, ...def.list.find((s) => s.id === n.id) } as NodeData }))); }, [def, setNodes]);
  const timer = useRef<number>(0);
  const persist = (ns: Node[], es: Edge[]) => {
    clearTimeout(timer.current);
    timer.current = window.setTimeout(() => {
      const positions = Object.fromEntries(ns.map((n) => [n.id, { x: Math.round(n.position.x), y: Math.round(n.position.y) }]));
      const extra_edges = es.filter((e) => e.data?.custom).map((e) => [e.source, e.target]);
      api.patch(`/api/projects/${p.id}`, { workflow: { positions, extra_edges } }).catch(() => {});
    }, 600);
  };
  const onConnect = (c: Connection) => {
    setEdges((es) => { const n = addEdge({ ...c, id: `x-${c.source}-${c.target}`, style: { strokeDasharray: "2 6", stroke: "var(--faint)" }, data: { custom: true } }, es); persist(nodes, n); return n; });
    toast("Drawn. Your own lines are only a note; the work always runs in its fixed order.", "muted");
  };
  const stage = def.list.find((s) => s.id === sel);
  return (
    <div className="relative min-h-0 flex-1">
      <ReactFlow nodes={nodes} edges={edges} nodeTypes={nodeTypes} fitView fitViewOptions={{ padding: 0.12, maxZoom: 1.1 }} minZoom={0.3} maxZoom={1.6}
        onNodesChange={(ch) => { onNodesChange(ch); if (ch.some((c) => c.type === "position" && !c.dragging)) persist(nodes, edges); }}
        onEdgesChange={(ch) => { onEdgesChange(ch); }} onConnect={onConnect}
        onEdgesDelete={(del) => { const left = edges.filter((e) => !del.some((d) => d.id === e.id)); persist(nodes, left); }}
        onNodeDragStop={(_, __, ns) => persist(nodes.map((n) => ns.find((x) => x.id === n.id) ?? n), edges)}
        onNodeClick={(_, n) => setSel(n.id)} onPaneClick={() => setSel(null)} proOptions={{ hideAttribution: true }}
        deleteKeyCode={["Backspace", "Delete"]} isValidConnection={(c) => c.source !== c.target}>
        <Background gap={20} size={1} color="var(--line)" />
        <Controls showInteractive={false} />
      </ReactFlow>
      <div className="pointer-events-none absolute left-4 top-4 max-w-md">
        <div className="pointer-events-auto"><Note>How this project works, live. Drag the steps to arrange them; it stays that way. Dashed lines are what it learns from.</Note></div>
      </div>
      {stage && (
        <aside className="anim-pop absolute right-4 top-4 w-72 rounded-2xl border border-line bg-panel p-4" style={{ boxShadow: "var(--shadow)" }}>
          <div className="flex items-start justify-between gap-2">
            <h3 className="display text-sub">{stage.name}</h3>
            <IconButton label="Close" onClick={() => setSel(null)} className="-mr-2 -mt-1"><X size={14} /></IconButton>
          </div>
          <p className="mt-1 text-muted">{stage.text}</p>
          <dl className="mt-3 grid grid-cols-2 gap-y-1 text-small">
            <dt className="text-muted">Status</dt><dd>{{ idle: "Ready", active: "Working now", waiting: stage.id === "checks" ? "Something needs a look" : "Waiting for you", done: "Done", off: "Not set up yet" }[stage.state]}</dd>
            {stage.count != null && <><dt className="text-muted">{stage.id === "source" ? "Streams" : "Videos"}</dt><dd className="num">{stage.count}</dd></>}
          </dl>
          {stage.to && <Link to={stage.to}><Button size="sm" variant="primary" className="mt-4">{stage.action ?? "Open"}</Button></Link>}
        </aside>
      )}
    </div>
  );
}
