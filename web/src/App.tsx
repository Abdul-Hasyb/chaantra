import { createContext, lazy, Suspense, useContext, useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { BrowserRouter, Route, Routes, useLocation } from "react-router-dom";
import { AssistantProvider } from "./components/assistant";
import { ChatDock } from "./components/chat";
import { arriving } from "./components/motion";
import { NewVersion, Safe } from "./components/safety";
import { ProjectProvider, Sidebar, Topbar, useProjects, useRoom } from "./components/shell";
import { Skeleton, ToastProvider } from "./components/ui";
import { stationAt } from "./lib/rooms";

const Overview = lazy(() => import("./pages/Overview"));
const Projects = lazy(() => import("./pages/Projects"));
const NewProject = lazy(() => import("./pages/NewProject"));
const ProjectHome = lazy(() => import("./pages/ProjectHome"));
const ClipGenerator = lazy(() => import("./pages/ClipGenerator"));
const Studio = lazy(() => import("./pages/Studio"));
const Editor = lazy(() => import("./pages/Editor"));
const Videos = lazy(() => import("./pages/Videos"));
const CalendarPage = lazy(() => import("./pages/Calendar"));
const References = lazy(() => import("./pages/References"));
const Presets = lazy(() => import("./pages/Presets"));
const Uploads = lazy(() => import("./pages/Uploads"));
const Schedule = lazy(() => import("./pages/Schedule"));
const Channels = lazy(() => import("./pages/Channels"));
const Analytics = lazy(() => import("./pages/Analytics"));
const Performance = lazy(() => import("./pages/Performance"));
const ActivityPage = lazy(() => import("./pages/Activity"));
const SettingsPage = lazy(() => import("./pages/Settings"));
const Integrations = lazy(() => import("./pages/Integrations"));
const Billing = lazy(() => import("./pages/Billing"));
const WorkflowPage = lazy(() => import("./pages/Workflow"));
const ProjectSettings = lazy(() => import("./pages/ProjectSettings"));

type Crumb = { label: string; to?: string };
const CrumbCtx = createContext<(c: Crumb[]) => void>(() => {});
/** Pages declare where they are; the top bar shows it. */
export function useCrumbs(c: Crumb[]) {
  const set = useContext(CrumbCtx);
  const key = JSON.stringify(c);
  useEffect(() => { set(c); document.title = `${c[c.length - 1]?.label ?? "Chaantra"} - Chaantra`; }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
}

/** Moving between stations slides the way you went; anything else rises a little; a picture on its way in is left alone. */
function Moving({ children }: { children: ReactNode }) {
  const { pathname } = useLocation();
  const room = useRoom();
  const key = pathname.split("/").slice(0, 4).join("/");
  const was = useRef({ key, room: room?.key, at: stationAt(room, pathname), style: {} as CSSProperties, still: false });
  if (was.current.key !== key) {
    const at = stationAt(room, pathname), side = room && room.key === was.current.room && at >= 0 && was.current.at >= 0 ? Math.sign(at - was.current.at) : 0;
    was.current = { key, room: room?.key, at, style: { "--dx": `${side * 26}px`, "--dy": side ? "0px" : "8px" } as CSSProperties, still: arriving() };
  } else { was.current.room = room?.key; was.current.at = stationAt(room, pathname); }
  const box = useRef<HTMLElement>(null);
  useLayoutEffect(() => { box.current?.scrollTo({ top: 0 }); }, [key]);
  return (
    <main ref={box} className="relative min-h-0 flex-1 overflow-y-auto overflow-x-hidden">
      <div key={key} className={was.current.still ? "min-h-full" : "page-in min-h-full"} style={was.current.style}>
        <Safe where={pathname}><Suspense fallback={<PageShape />}>{children}</Suspense></Safe>
      </div>
    </main>
  );
}

/** The outline of a page while it opens. */
const PageShape = () => <div className="space-y-6 px-5 pt-6 md:px-10"><Skeleton className="h-9 w-72" /><Skeleton className="h-4 w-96 max-w-full" /><Skeleton className="h-64 w-full rounded-2xl" /></div>;

function Layout({ children }: { children: ReactNode }) {
  const [crumbs, setCrumbs] = useState<Crumb[]>([{ label: "Home" }]);
  const { reload } = useProjects();
  return (
    <CrumbCtx.Provider value={setCrumbs}>
      <AssistantProvider onChange={reload}>
      <div className="flex h-full">
        <Sidebar />
        <div className="flex min-w-0 flex-1 flex-col">
          <Topbar crumbs={crumbs} />
          <NewVersion />
          <Moving>{children}</Moving>
        </div>
        <Safe where="chat" quiet><ChatDock /></Safe>
      </div>
      </AssistantProvider>
    </CrumbCtx.Provider>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <ToastProvider>
        <ProjectProvider>
          <Layout>
            <Routes>
              <Route path="/" element={<Overview />} />
              <Route path="/projects" element={<Projects />} />
              <Route path="/projects/new" element={<NewProject />} />
              <Route path="/videos" element={<Videos />} />
              <Route path="/calendar" element={<CalendarPage />} />
              <Route path="/references" element={<References />} />
              <Route path="/presets" element={<Presets />} />
              <Route path="/uploads" element={<Uploads />} />
              <Route path="/schedule" element={<Schedule />} />
              <Route path="/channels" element={<Channels />} />
              <Route path="/analytics" element={<Analytics />} />
              <Route path="/performance" element={<Performance />} />
              <Route path="/activity" element={<ActivityPage />} />
              <Route path="/settings" element={<SettingsPage />} />
              <Route path="/integrations" element={<Integrations />} />
              <Route path="/billing" element={<Billing />} />
              <Route path="/p/:pid" element={<ProjectHome />} />
              <Route path="/p/:pid/generate" element={<ClipGenerator />} />
              <Route path="/p/:pid/studio" element={<Studio />} />
              <Route path="/p/:pid/editor" element={<Editor />} />
              <Route path="/p/:pid/editor/:vid" element={<Editor />} />
              <Route path="/p/:pid/videos" element={<Videos />} />
              <Route path="/p/:pid/references" element={<References />} />
              <Route path="/p/:pid/schedule" element={<Schedule />} />
              <Route path="/p/:pid/calendar" element={<CalendarPage />} />
              <Route path="/p/:pid/workflow" element={<WorkflowPage />} />
              <Route path="/p/:pid/analytics" element={<Analytics />} />
              <Route path="/p/:pid/settings" element={<ProjectSettings />} />
              <Route path="*" element={<div className="p-8 text-muted">This page doesn't exist.</div>} />
            </Routes>
          </Layout>
        </ProjectProvider>
      </ToastProvider>
    </BrowserRouter>
  );
}
