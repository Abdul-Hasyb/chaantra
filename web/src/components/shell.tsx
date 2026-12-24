import {
  BarChart3, Bell, CalendarDays, ChevronsLeft, Clapperboard, FileText, Film, Home, LayoutGrid, ListVideo, Map as MapIcon, Moon, Plus, Scissors, Search, Settings, SlidersHorizontal, Sparkles, Sun, UploadCloud,
} from "lucide-react";
import { createContext, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Link, useLocation, useMatch, useNavigate } from "react-router-dom";
import { api, type EventRow, type Project } from "../lib/api";
import { useApi, useLocal } from "../lib/hooks";
import { ago, setZone, cleanTitle } from "../lib/format";
import { projectRoom, SECTIONS, stationAt, type Room } from "../lib/rooms";
import { Glide, useOutside, usePresence, useRow } from "./motion";
import { clsx, IconButton } from "./ui";
import { CommandCenter, useAssistant } from "./assistant";

// ---------------------------------------------------------------- current project
type Ctx = { projects: Project[]; loaded: boolean; current: Project | null; setCurrent: (id: number) => void; reload: () => void };
const ProjectCtx = createContext<Ctx>({ projects: [], loaded: false, current: null, setCurrent: () => {}, reload: () => {} });
export const useProjects = () => useContext(ProjectCtx);

export function ProjectProvider({ children }: { children: ReactNode }) {
  const { data, reload } = useApi<Project[]>("/api/projects", { poll: 12000 });
  const m = useMatch("/p/:pid/*");
  const [last, setLast] = useLocal<number | null>("project", null);
  const fromUrl = m ? Number(m.params.pid) : null;
  useEffect(() => { if (fromUrl) setLast(fromUrl); }, [fromUrl, setLast]);
  useEffect(() => { api.get<{ timezone: string }>("/api/overview").then((o) => setZone(o.timezone)).catch(() => {}); }, []);
  const projects = useMemo(() => data ?? [], [data]);
  const id = fromUrl ?? last;
  const current = projects.find((p) => p.id === id) ?? projects[0] ?? null;
  const v = useMemo(() => ({ projects, loaded: !!data, current, setCurrent: (i: number) => setLast(i), reload }), [projects, data, current, setLast, reload]);
  return <ProjectCtx.Provider value={v}>{children}</ProjectCtx.Provider>;
}

/** The room the open page belongs to: a project, or a group of pages such as Publishing. */
export function useRoom(): Room | null {
  const { pathname } = useLocation();
  const { projects } = useProjects();
  return useMemo(() => {
    const m = pathname.match(/^\/p\/(\d+)/);
    if (m) { const p = projects.find((x) => x.id === Number(m[1])); return p ? projectRoom(p) : null; }
    return SECTIONS.find((s) => stationAt(s, pathname) >= 0) ?? null;
  }, [pathname, projects]);
}

/** A project's mark: its colour, and scissors for clipping or a clapper for videos made from a script. */
export function Tile({ color, story, size = 18 }: { color?: string; story?: boolean; size?: number }) {
  const I = story ? Clapperboard : Scissors;
  return <span className="flex shrink-0 items-center justify-center text-[#17151e]" style={{ background: color, width: size, height: size, borderRadius: size * 0.28 }}><I size={size * 0.6} strokeWidth={2.4} /></span>;
}

// ---------------------------------------------------------------- sidebar
/** Icons keep their place when the sidebar folds; only the words slide away. */
function Side({ to, label, icon, badge, on, open, live }: { to: string; label: string; icon: ReactNode; badge?: number; on: boolean; open: boolean; live?: boolean }) {
  return (
    <Link to={to} title={open ? undefined : label} aria-label={label} aria-current={on ? "page" : undefined}
      className={clsx("group/i relative z-[1] flex h-9 items-center rounded-lg text-[14px] transition-colors", on ? "font-medium text-text" : "text-muted hover:bg-raised/50 hover:text-text")}>
      <span className="flex w-12 shrink-0 items-center justify-center">{icon}{live && <span className="live-dot absolute left-[31px] top-[21px] h-2 w-2 rounded-full bg-cue ring-2 ring-canvas" title="Working on something" />}</span>
      <span className={clsx("min-w-0 flex-1 truncate pr-2 transition-opacity duration-200", !open && "opacity-0")}>{label}</span>
      {badge ? <span title={`${badge} waiting for you`} className={clsx("num shrink-0 font-semibold text-cue transition-all duration-200", open ? "mr-3 text-[12px]" : "absolute right-1 top-0 rounded-full bg-canvas px-1 text-[10px]")}>{badge}</span> : null}
    </Link>
  );
}

export function Sidebar() {
  const [folded, setFolded] = useLocal("sidebar-collapsed", false);
  const [narrow, setNarrow] = useState(() => window.innerWidth < 1160);
  const { projects } = useProjects();
  const { pathname } = useLocation();
  const room = useRoom();
  useEffect(() => {
    const size = () => setNarrow(window.innerWidth < 1160);
    const key = (e: KeyboardEvent) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "b") { e.preventDefault(); setFolded((f) => !f); } };
    window.addEventListener("resize", size); window.addEventListener("keydown", key);
    return () => { window.removeEventListener("resize", size); window.removeEventListener("keydown", key); };
  }, [setFolded]);
  const open = !folded && !narrow;
  const { data: n } = useApi<{ review: number }>("/api/notifications", { poll: 20000 });
  const here = pathname.match(/^\/p\/(\d+)/)?.[1];
  const item = (to: string, label: string, icon: ReactNode, on = pathname === to, badge?: number) => <Side key={to} to={to} label={label} icon={icon} on={on} badge={badge} open={open} />;
  return (
    <aside aria-label="Sidebar" className={clsx("flex h-full shrink-0 flex-col overflow-hidden bg-canvas transition-[width] duration-300 ease-[cubic-bezier(.2,.8,.2,1)]", open ? "w-[232px]" : "w-16")}>
      <Link to="/" className="flex h-16 shrink-0 items-center" aria-label="Chaantra home">
        <span className="flex w-16 shrink-0 justify-center"><img src="/icon.svg" alt="" className="h-7 w-7" /></span>
        <span className={clsx("display text-[19px] transition-opacity duration-200", !open && "opacity-0")}>Chaantra</span>
      </Link>
      <nav className="relative min-h-0 flex-1 overflow-y-auto overflow-x-hidden px-2 pb-3 [scrollbar-width:none]" aria-label="Main">
        <Glide className="rounded-lg bg-raised" />
        <div className="space-y-0.5">
          {item("/", "Home", <Home size={17} />)}
          {item("/calendar", "Calendar", <CalendarDays size={17} />)}
          {item("/videos", "Videos", <ListVideo size={17} />, undefined, n?.review)}
          {item("/uploads", "Publishing", <UploadCloud size={17} />, room?.key === "publishing")}
          {item("/analytics", "Analytics", <BarChart3 size={17} />, room?.key === "analytics")}
        </div>
        <div className="relative z-[1] mb-1 mt-6 flex h-7 items-center">
          <Link to="/projects" tabIndex={open ? 0 : -1} className={clsx("flex-1 truncate pl-3 text-[12px] text-faint transition-opacity duration-200 hover:text-text", !open && "pointer-events-none opacity-0")}>Projects</Link>
          <Link to="/projects/new" aria-label="New project" title="New project" className={clsx("flex h-7 w-7 shrink-0 items-center justify-center rounded-lg text-faint transition-colors hover:bg-raised hover:text-text", open ? "mr-1" : "absolute left-2.5")}><Plus size={15} /></Link>
        </div>
        <div className="space-y-0.5">
          {projects.map((p) => (
            <Side key={p.id} to={`/p/${p.id}`} label={p.name} on={here === String(p.id)} open={open} badge={p.counts.review || undefined} live={p.counts.making + p.counts.sources > 0}
              icon={<Tile color={p.color} story={p.kind === "story"} />} />
          ))}
          {!projects.length && open && <Link to="/projects/new" className="block px-3 py-1.5 text-[13px] text-muted hover:text-text">Create your first project</Link>}
        </div>
      </nav>
      <div className="relative shrink-0 px-2 py-3">
        <Glide className="rounded-lg bg-raised" />
        {item("/settings", "Settings", <Settings size={17} />, room?.key === "settings")}
        {!narrow && (
          <button onClick={() => setFolded(open)} aria-expanded={open} aria-label={open ? "Fold the sidebar" : "Open the sidebar"} title={`${open ? "Fold" : "Open"} the sidebar (Ctrl B)`}
            className="relative z-[1] mt-0.5 flex h-9 w-full items-center rounded-lg text-[14px] text-faint transition-colors hover:bg-raised/50 hover:text-text">
            <span className="flex w-12 shrink-0 justify-center"><ChevronsLeft size={17} className={clsx("transition-transform duration-300", !open && "rotate-180")} /></span>
            <span className={clsx("truncate transition-opacity duration-200", !open && "opacity-0")}>Fold</span>
          </button>
        )}
      </div>
    </aside>
  );
}

// ---------------------------------------------------------------- top bar
/** Where you are and what this place can do. In a project it holds the stations that kind of work needs. */
export function Topbar({ crumbs }: { crumbs: { label: string; to?: string }[] }) {
  const [dark, setDark] = useState(() => document.documentElement.classList.contains("dark"));
  const [search, setSearch] = useState(false);
  const [bell, setBell] = useState(false);
  const { pathname } = useLocation();
  const room = useRoom();
  const inProject = !!room?.color;
  const { data: n } = useApi<Notes>("/api/notifications", { poll: 20000 });
  const [seen, setSeen] = useLocal("bell-seen", 0);
  const newest = Math.max(0, ...(n?.errors ?? []).map((e) => e.id));
  const news = newest > seen || !!(n?.review || n?.scripts || n?.private);  // a problem you have read doesn't keep it lit
  const bellBox = useOutside(bell, () => setBell(false));
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setSearch(true); } };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, []);
  const toggleTheme = () => {
    const d = !dark;
    setDark(d);
    document.documentElement.classList.toggle("dark", d);
    try { localStorage.setItem("theme", d ? "dark" : "light"); } catch { /* ignore */ }
  };
  const at = stationAt(room, pathname);
  const row = useRow<HTMLElement>(`${room?.key} ${at}`);
  return (
    <header className="@container shrink-0 bg-canvas">
      <div className="flex h-16 items-center gap-1 px-6 @max-[800px]:px-3">
        {room ? (
          <Link to={room.to} className={clsx("mr-2 flex max-w-[240px] shrink-[9999] items-center gap-2.5 overflow-hidden", inProject ? "min-w-6" : "min-w-0")} title={room.name}>
            {inProject && <Tile color={room.color} story={room.story} size={24} />}
            <span className="display truncate text-[17px]">{room.name}</span>
          </Link>
        ) : (
          <nav aria-label="Breadcrumb" className="flex min-w-0 flex-1 items-center gap-1.5 text-[14px]">
            {crumbs.map((c, i) => (
              <span key={i} className="flex min-w-0 items-center gap-1.5">
                {i > 0 && <span className="text-faint">/</span>}
                {c.to ? <Link to={c.to} className="truncate text-muted hover:text-text">{c.label}</Link> : <span className="truncate font-medium">{c.label}</span>}
              </span>
            ))}
          </nav>
        )}
        {room && (
          <nav ref={row} aria-label={room.name} className="relative flex min-w-0 flex-auto items-center gap-0.5 overflow-x-auto [scrollbar-width:none]">
            <Glide className="rounded-lg bg-raised" />
            {room.stations.map((s, i) => (
              <Link key={s.to} to={s.to} aria-current={i === at ? "page" : undefined}
                className={clsx("relative z-[1] flex h-9 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg px-3 text-[14px] transition-colors @max-[800px]:px-2", i === at ? "font-medium text-text" : "text-muted hover:text-text")}>
                {s.label}
                {s.live && <span className="live-dot h-1.5 w-1.5 rounded-full bg-cue" title="Working now" />}
                {s.count ? <span className="num text-[12px] font-semibold text-cue" title={`${s.count} waiting for you`}>{s.count}</span> : null}
              </Link>
            ))}
          </nav>
        )}
        <button onClick={() => setSearch(true)} aria-label="Search or ask" className="flex h-9 shrink-0 items-center gap-2 rounded-lg px-2.5 text-muted transition-colors hover:bg-raised hover:text-text @min-[1060px]:w-48 @min-[1060px]:bg-raised/60">
          <Search size={16} /> <span className="flex-1 whitespace-nowrap text-left @max-[1060px]:hidden">Search or ask</span>
          <kbd className="whitespace-nowrap font-sans text-[11px] text-faint @max-[1060px]:hidden">Ctrl K</kbd>
        </button>
        {inProject && <>
          <BarLink to={`${room!.to}/workflow`} label="How this project works, step by step" on={pathname.endsWith("/workflow")}><MapIcon size={16} /></BarLink>
          <BarLink to={`${room!.to}/settings`} label="Project settings" on={pathname.endsWith("/settings")}><SlidersHorizontal size={16} /></BarLink>
        </>}
        <div className="relative shrink-0" ref={bellBox}>
          <IconButton label="Notifications" aria-expanded={bell} onClick={() => { setBell(!bell); if (newest > seen) setSeen(newest); }} className="relative">
            <Bell size={16} />
            {news && <span className="absolute right-1.5 top-1.5 h-2 w-2 rounded-full bg-cue" />}
          </IconButton>
          <Notifications open={bell} n={n} onClose={() => setBell(false)} />
        </div>
        <IconButton label={dark ? "Light mode" : "Dark mode"} onClick={toggleTheme}>{dark ? <Sun size={16} /> : <Moon size={16} />}</IconButton>
      </div>
      <CommandSearch open={search} onClose={() => setSearch(false)} />
    </header>
  );
}

function BarLink({ to, label, on, children }: { to: string; label: string; on: boolean; children: ReactNode }) {
  return <Link to={to} aria-label={label} title={label} aria-current={on ? "page" : undefined}
    className={clsx("inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md transition-colors hover:bg-raised hover:text-text", on ? "bg-raised text-text" : "text-muted")}>{children}</Link>;
}

type Notes = { errors: (EventRow & { text: string; times: number })[]; review: number; scripts: number; private: number };
function Notifications({ open, n, onClose }: { open: boolean; n?: Notes; onClose: () => void }) {
  const { here, leaving } = usePresence(open);
  if (!here) return null;
  const items: { to: string; text: string; tone: string; at?: number }[] = [];
  if (n?.review) items.push({ to: "/videos?group=review", text: `${n.review} ${n.review === 1 ? "video is" : "videos are"} ready for review`, tone: "bg-cue" });
  if (n?.scripts) items.push({ to: "/videos?group=draft", text: `${n.scripts} ${n.scripts === 1 ? "script is" : "scripts are"} waiting for approval`, tone: "bg-cue" });
  if (n?.private) items.push({ to: "/uploads", text: `${n.private} ${n.private === 1 ? "upload is" : "uploads are"} stuck private on YouTube`, tone: "bg-bad" });
  for (const e of n?.errors ?? []) items.push({ to: "/activity", text: `${e.text}${e.times > 1 ? ` (${e.times} times)` : ""}`, tone: "bg-bad", at: e.at });
  return (
    <div role="dialog" aria-label="Notifications" className={clsx("anim-pop absolute right-0 top-11 z-40 w-96 origin-top-right rounded-2xl border border-line-strong bg-panel", leaving && "leaving")} style={{ boxShadow: "var(--shadow)" }}>
      <div className="display px-4 pb-1 pt-3.5 text-[16px]">Notifications</div>
      <div className="max-h-96 overflow-y-auto p-1">
        {items.length === 0 && <div className="px-3 py-8 text-center text-muted">Nothing needs you right now.</div>}
        {items.slice(0, 20).map((it, i) => (
          <Link key={i} to={it.to} onClick={onClose} className="flex gap-2.5 rounded-lg px-3 py-2 transition-colors hover:bg-raised">
            <span className={clsx("mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full", it.tone)} />
            <span className="flex-1">{it.text}{it.at && <span className="block text-[11px] text-faint">{ago(it.at)}</span>}</span>
          </Link>
        ))}
      </div>
    </div>
  );
}

/** Pages found by the words people use for them, not only by their names. */
const PAGES: [string, string, string][] = [
  ["Calendar", "/calendar", "content schedule plan"], ["Uploads", "/uploads", "publishing queue upload"], ["Posting times", "/schedule", "schedule timetable when"],
  ["YouTube channels", "/channels", "connect account google login"], ["Analytics", "/analytics", "views results stats"], ["What it learned", "/performance", "best times learning"],
  ["Activity", "/activity", "log errors history"], ["Style library", "/references", "references samples"], ["General settings", "/settings", "time zone timezone caption font quality made for kids"],
  ["Integrations", "/integrations", "api key claude ollama pexels drive voice"], ["Templates", "/presets", "presets"], ["New project", "/projects/new", "create start"],
];
const IN_PROJECT: [string, string, string][] = [
  ["Project settings", "/settings", "captions subtitles voice layout title description channel permission"], ["Posting times", "/schedule", "schedule timetable per day"], ["Style", "/references", "reference samples look"], ["How it works", "/workflow", "map steps"],
];

function CommandSearch({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { here: shown, leaving } = usePresence(open);
  return shown ? <Finder leaving={leaving} onClose={onClose} /> : null;
}

function Finder({ leaving, onClose }: { leaving: boolean; onClose: () => void }) {
  const [q, setQ] = useState("");
  const [res, setRes] = useState<{ projects: { id: number; name: string; kind?: string }[]; videos: { id: number; title: string; project_id: number; group: string }[] } | null>(null);
  const nav = useNavigate();
  const { projects } = useProjects();
  const { ask } = useAssistant();
  const loc = useLocation();
  const here = projects.find((p) => p.id === Number(loc.pathname.match(/^\/p\/(\d+)/)?.[1])) ?? null;
  const [asking, setAsking] = useState(false);
  const [at, setAt] = useState(0);
  const from = useRef(loc.pathname + loc.search);
  useEffect(() => { if (loc.pathname + loc.search !== from.current) onClose(); }, [loc, onClose]);
  useEffect(() => {
    if (!q.trim()) { setRes(null); return; }
    const t = setTimeout(() => api.get<typeof res>(`/api/search?q=${encodeURIComponent(q)}`).then(setRes).catch(() => {}), 150);
    return () => clearTimeout(t);
  }, [q]);
  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose]);
  const words = q.toLowerCase().trim();
  const exact = ([l, , more]: [string, string, string]) => !!words && `${l} ${more}`.toLowerCase().includes(words);
  const hit = ([l, , more]: [string, string, string]) => !words || l.toLowerCase().includes(words) || (words.length > 2 && more.split(" ").some((m) => m.startsWith(words))) || (words.length > 3 && words.split(/\s+/).filter((w) => w.length > 3).some((w) => `${l} ${more}`.toLowerCase().includes(w)));
  const best = (list: [string, string, string][]) => list.filter(hit).sort((a, b) => Number(exact(b)) - Number(exact(a)));
  const rows: { key: string; icon: ReactNode; text: ReactNode; go: () => void; end?: string }[] = [
    ...(words ? [{ key: "ask", icon: <Sparkles size={15} className="text-cue" />, text: <>Ask Chaantra{here ? ` in ${here.name}` : ""}: {q}</>, go: () => { ask(q.trim(), here?.id ?? null); setAsking(true); } }] : []),
    ...(res?.projects ?? (words ? [] : projects.slice(0, 5))).map((p) => ({ key: `p${p.id}`, icon: <LayoutGrid size={15} className="text-faint" />, text: p.name, go: () => nav(`/p/${p.id}`), end: "Project" })),
    ...(res?.videos ?? []).map((v) => ({ key: `v${v.id}`, icon: <Film size={15} className="text-faint" />, text: cleanTitle(v.title), go: () => nav(`/p/${v.project_id}/editor/${v.id}`), end: "Video" })),
    ...(here && words ? best(IN_PROJECT).map(([l, to]) => ({ key: `h${to}`, icon: <SlidersHorizontal size={15} className="text-faint" />, text: l, go: () => nav(`/p/${here.id}${to}`), end: here.name })) : []),
    ...best(PAGES).map(([l, to]) => ({ key: to, icon: <FileText size={15} className="text-faint" />, text: l, go: () => nav(to), end: "Page" })),
  ];
  const on = Math.min(at, rows.length - 1);
  return (
    <div className={clsx("anim-fade fixed inset-0 z-50 flex items-start justify-center bg-black/55 px-4 pt-[14vh] backdrop-blur-[3px]", leaving && "leaving")} onMouseDown={onClose}>
      {asking ? <div className="anim-pop w-full max-w-2xl" onMouseDown={(e) => e.stopPropagation()}><CommandCenter project={here} ideas={[]} autoFocus /></div> :
      <div role="dialog" aria-label="Search" className="anim-pop w-full max-w-xl overflow-hidden rounded-2xl border border-line-strong bg-panel" style={{ boxShadow: "var(--shadow)" }} onMouseDown={(e) => e.stopPropagation()}>
        <div className="flex items-center gap-3 border-b border-line px-4">
          <Search size={17} className="text-faint" />
          <input autoFocus value={q} onChange={(e) => { setQ(e.target.value); setAt(0); }} placeholder="Search, or type what you want done" aria-label="Search, or type what you want done"
            onKeyDown={(e) => {
              if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); setAt((on + (e.key === "ArrowDown" ? 1 : rows.length - 1)) % Math.max(1, rows.length)); }
              if (e.key === "Enter" && rows[on]) { e.preventDefault(); rows[on].go(); }
            }}
            className="h-14 flex-1 bg-transparent text-[15px] outline-none placeholder:text-faint focus-visible:outline-none" />
        </div>
        <div className="relative max-h-[50vh] overflow-y-auto p-1.5" role="listbox" aria-label="Results">
          <Glide className="rounded-lg bg-raised" />
          {rows.map((r, i) => (
            <button key={r.key} role="option" aria-selected={i === on} onMouseMove={() => i !== at && setAt(i)} onClick={r.go}
              className="relative z-[1] flex h-10 w-full items-center gap-3 rounded-lg px-3 text-left">
              {r.icon}<span className="min-w-0 flex-1 truncate">{r.text}</span><span className="max-w-32 truncate text-[12px] text-faint">{i === on ? "Enter" : r.end}</span>
            </button>
          ))}
        </div>
      </div>}
    </div>
  );
}
