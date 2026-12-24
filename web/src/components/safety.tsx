import { Home, RefreshCw } from "lucide-react";
import { Component, useEffect, useState, type ErrorInfo, type ReactNode } from "react";
import { api } from "../lib/api";
import { Button, useAction } from "./ui";
import { Scribble } from "./motion";

// What is running, next to what is on the disk. An update changes the disk while the old program is still open.
type Version = { old: boolean; screens: boolean; restart: boolean };
const mine = document.querySelector<HTMLScriptElement>('script[type="module"]')?.src.match(/assets\/index-[\w-]+\.js/)?.[0];

function useVersion(): Version | null {
  const [v, setV] = useState<Version | null>(null);
  useEffect(() => {
    let on = true;
    const look = async () => {
      try {
        const r = await fetch("/api/version", { cache: "no-store" });
        if (r.status === 404) { if (on) setV({ old: true, screens: false, restart: false }); return; }  // from before it could be asked
        if (!r.ok) return;
        const x = await r.json() as { old: boolean; screen: string | null; can_restart: boolean };
        if (on) setV({ old: x.old, screens: !!mine && !!x.screen && x.screen !== mine, restart: x.can_restart });
      } catch { /* it is restarting */ }
    };
    look();
    const t = window.setInterval(look, 30000);
    window.addEventListener("focus", look);
    return () => { on = false; clearInterval(t); window.removeEventListener("focus", look); };
  }, []);
  return v;
}

const REOPEN = "Close this window and open Chaantra again. If this stays, right-click its icon by the clock and choose Quit first.";

function Restart() {
  const { run, busy } = useAction();
  const [going, setGoing] = useState(false);
  if (going) return <span role="status" className="flex items-center gap-2 text-muted"><Scribble className="text-cue" />Restarting. A new window opens in a moment</span>;
  return <Button variant="primary" icon={<RefreshCw size={14} />} loading={busy === "restart"} onClick={() => run("restart", async () => { await api.post("/api/app/restart"); setGoing(true); })}>Restart now</Button>;
}

/** Says that a newer version is waiting. Nothing shows while everything is up to date. */
export function NewVersion() {
  const v = useVersion();
  if (!v || !(v.old || v.screens)) return null;
  return (
    <div role="status" className="anim-fade mx-5 mb-1 mt-1 flex min-h-12 flex-wrap items-center gap-x-4 gap-y-2 rounded-xl bg-cue-soft py-2 pl-4 pr-2 md:mx-10">
      <p className="min-w-0 flex-1"><b className="font-semibold">{v.old && !v.restart ? "The old Chaantra is still running." : "A new version of Chaantra is ready."}</b>{" "}
        {v.old ? v.restart ? "It starts when you restart. Work in the background goes on." : `Some pages won't work until the new one starts. ${REOPEN}` : "This window still shows the old screens."}</p>
      {v.old ? v.restart && <Restart /> : <Button variant="primary" icon={<RefreshCw size={14} />} onClick={() => location.reload()}>Show the new ones</Button>}
    </div>
  );
}

function Failed({ error, again }: { error: Error; again: () => void }) {
  const v = useVersion();
  const moved = /dynamically imported module|importing a module script/i.test(error.message);  // the files changed under an open window
  return (
    <div className="mx-auto max-w-2xl px-5 pb-16 pt-[14vh] md:px-10" role="alert">
      <h1 className="display text-title">This page couldn't be shown</h1>
      <p className="mt-3 max-w-[58ch] text-lead leading-relaxed text-muted">{v?.old
        ? `The old Chaantra is still running, and it doesn't know this page yet. ${v.restart ? "Restart it and the page works." : REOPEN}`
        : "Something went wrong while showing it. Your videos, posting times and settings are safe, and the other pages still work."}</p>
      <div className="mt-6 flex flex-wrap items-center gap-2">
        {v?.old ? v.restart && <Restart /> : <Button variant="primary" icon={<RefreshCw size={14} />} onClick={() => (moved || v?.screens ? location.reload() : again())}>Try again</Button>}
        <Button icon={<Home size={14} />} onClick={() => location.assign("/")}>Go to Home</Button>
      </div>
      <details className="mt-8 text-small text-muted"><summary className="cursor-pointer hover:text-text">Technical details</summary><pre className="mt-2 whitespace-pre-wrap rounded-xl bg-raised p-4 font-mono text-micro">{error.message}</pre></details>
    </div>
  );
}

/** A part that fails is replaced by a message in its own place (or by nothing, when quiet). The rest stays as it is. */
export class Safe extends Component<{ where: string; quiet?: boolean; children: ReactNode }, { error: Error | null }> {
  state: { error: Error | null } = { error: null };
  static getDerivedStateFromError(error: Error) { return { error }; }
  componentDidCatch(error: Error, info: ErrorInfo) { api.post("/api/problem", { where: this.props.where, error: error.message, stack: info.componentStack }).catch(() => {}); }
  componentDidUpdate(was: { where: string }) { if (was.where !== this.props.where && this.state.error) this.setState({ error: null }); }
  render() {
    const { error } = this.state;
    return !error ? this.props.children : this.props.quiet ? null : <Failed error={error} again={() => this.setState({ error: null })} />;
  }
}
