import { ExternalLink } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { useCrumbs } from "../App";
import { Choice, useSpot } from "../components/form";
import { Bar, Scribble } from "../components/motion";
import { Button, Field, Input, Page, PageHeader, Select, Skeleton, Toggle, clsx, useAction } from "../components/ui";
import { VoiceoverTool } from "../components/voice";
import { api } from "../lib/api";
import { useApi } from "../lib/hooks";

type I = {
  youtube: { client_secret: boolean; channels: number }; drive: { connected: boolean; enabled: boolean };
  pexels: boolean; writer: { llm: string; ready: boolean; missing: string; eyes: boolean }; ffmpeg: boolean; gpu: string | null;
};

/** One service: what it gives you, whether it works, and the way to set it up. */
export function Service({ name, what, state, ok, children }: { name: string; what?: ReactNode; state: string; ok: boolean | null; children?: ReactNode }) {
  return (
    <section data-setting={name} className="grid gap-x-10 gap-y-4 border-t border-line py-7 @min-[760px]:grid-cols-[minmax(0,1fr)_minmax(0,1.25fr)]">
      <div>
        <h2 className="display text-sub">{name}</h2>
        <p className={clsx("mt-1 flex items-center gap-2", ok ? "text-text" : "text-muted")}><span className={clsx("h-2 w-2 rounded-full", ok ? "bg-ok" : ok === false ? "bg-cue" : "bg-faint")} />{state}</p>
        {what && <p className="mt-2 max-w-[48ch] text-muted">{what}</p>}
      </div>
      <div className="min-w-0 self-center">{children}</div>
    </section>
  );
}

type Free = { ready: boolean; needs: "" | "app" | "model"; model: string; download: { state?: string; share?: number; error?: string } };
const MODELS = [["qwen2.5:3b", "Quick, for a small graphics card (2 GB)"], ["qwen2.5:7b", "Better answers, slower (5 GB)"]];

/** Setting up the free local AI without typing commands. */
function FreeAi({ model, onReady }: { model: string; onReady: () => void }) {
  const { data: f, reload } = useApi<Free>("/api/integrations/ollama", { poll: 2000 });
  const { run, busy } = useAction();
  const pick = (m: string) => run("m", async () => { await api.patch("/api/settings", { "story.ollama_model": m }); reload(); onReady(); });
  const share = f?.download.share ?? 0;
  return (
    <div className="space-y-4">
      <p className="text-muted">Free and private: it runs on this computer, talks in the chat and writes scripts. It is simpler than Claude, and the built-in director still stages the scenes.</p>
      <Field label="Size"><Select value={f?.model ?? model} onChange={(e) => pick(e.target.value)}>
        {[...MODELS, ...(MODELS.some(([m]) => m === (f?.model ?? model)) ? [] : [[f?.model ?? model, f?.model ?? model]])].map(([m, l]) => <option key={m} value={m}>{l}</option>)}</Select></Field>
      {f?.needs === "app" && <div className="flex items-center justify-between gap-3 rounded-xl bg-raised p-4"><span>First install Ollama, the free program that runs it. It starts by itself.</span>
        <a href="https://ollama.com/download" target="_blank" rel="noreferrer" className="shrink-0"><Button icon={<ExternalLink size={13} />}>Get Ollama</Button></a></div>}
      {f?.needs === "model" && (f.download.state === "working"
        ? <div className="rounded-xl bg-raised p-4"><div className="flex justify-between"><span className="flex items-center gap-2.5"><Scribble className="text-cue" />Downloading the AI</span><span className="num text-muted">{Math.round(share * 100)}%</span></div><Bar value={share} live className="mt-3 !bg-line" /></div>
        : <div className="flex items-center justify-between gap-3 rounded-xl bg-raised p-4"><span>{f.download.state === "failed" ? `The download stopped: ${f.download.error}` : "Ollama is running. Now download the AI itself."}</span>
          <Button className="shrink-0" loading={busy === "d"} onClick={() => run("d", async () => { await api.post("/api/integrations/ollama/download"); reload(); })}>{f.download.state === "failed" ? "Try again" : "Download"}</Button></div>)}
      {f?.ready && <p className="text-ok">Ready. Press Save and test.</p>}
    </div>
  );
}

export default function Integrations() {
  useCrumbs([{ label: "Settings", to: "/settings" }, { label: "Integrations" }]);
  const { data: i, reload } = useApi<I>("/api/integrations", { poll: 10000 });
  const { data: s, reload: rs } = useApi<Record<string, unknown>>("/api/settings");
  const [pex, setPex] = useState("");
  const [ak, setAk] = useState("");
  const [llm, setLlm] = useState<string | null>(null);
  const { run, busy } = useAction();
  useSpot(!!i && !!s);
  const which = llm ?? String(s?.["story.llm"] ?? "anthropic");
  const n = i ? [i.youtube.client_secret && i.youtube.channels > 0, i.drive.connected, i.pexels, i.writer.ready].filter(Boolean).length : 0;
  return (
    <>
      <PageHeader title="Integrations" description={i ? `${n} of 4 services connected. Keys stay on this computer and are never shown again after you save them.` : "Services Chaantra connects to."} />
      <Page className="max-w-5xl">
        {!i || !s ? <div className="space-y-6">{[0, 1, 2, 3].map((k) => <Skeleton key={k} className="h-24 w-full" />)}</div> : <div className="border-b border-line">
          <Service name="AI" ok={i.writer.ready ? true : null} state={i.writer.ready ? `${i.writer.llm === "anthropic" ? "Claude" : "Ollama"} is set up` : i.writer.missing || "Not set up"} what="Lets you talk freely in the chat and have scripts written for you. Without one, Chaantra still plans, draws and checks videos with its built-in director.">
            <Choice label="Which AI" value={which} onChange={setLlm} className="@min-[1000px]:grid-cols-2" items={[{ value: "anthropic", title: "Claude", text: "Best. Also designs scenes and looks at the drawings. Paid by use." }, { value: "ollama", title: "Ollama", text: "Free, on this computer." }]} />
            <div className="mt-4">{which === "ollama" ? <FreeAi model={String(s["story.ollama_model"] ?? "")} onReady={reload} />
              : <Field label="Anthropic API key" hint={<>Make a key at <a href="https://platform.claude.com/keys/api-keys" target="_blank" rel="noreferrer" className="underline underline-offset-4 hover:text-text">platform.claude.com/keys/api-keys</a>, for one workspace (Default is fine). It is paid by use, separately from a Claude subscription.</>}><Input type="password" value={ak} onChange={(e) => setAk(e.target.value)} placeholder={i.writer.ready && i.writer.llm === "anthropic" ? "Saved. Type a new one to replace it" : ""} autoComplete="off" /></Field>}</div>
            <div className="mt-4 flex gap-2">
              <Button variant="primary" loading={busy === "w"} onClick={() => run("w", async () => { await api.patch("/api/settings", { "story.llm": which, ...(ak ? { "story.anthropic_api_key": ak } : {}) }); setAk(""); reload(); rs(); await api.post("/api/integrations/test-ai"); }, "Saved, and the AI answered")}>Save and test</Button>
              {i.writer.ready && <Button variant="ghost" loading={busy === "t"} onClick={() => run("t", () => api.post("/api/integrations/test-ai"), "The AI answered")}>Test it</Button>}
            </div>
          </Service>
          <Service name="YouTube" ok={i.youtube.client_secret && i.youtube.channels > 0} state={!i.youtube.client_secret ? "The sign-in file is missing" : `${i.youtube.channels} channel${i.youtube.channels === 1 ? "" : "s"} connected`} what="Where your videos go, and where views come from.">
            <Link to="/channels"><Button>{i.youtube.channels ? "Manage channels" : "Connect a channel"}</Button></Link></Service>
          <Service name="Google Drive" ok={i.drive.connected ? true : null} state={i.drive.connected ? (i.drive.enabled ? "Copying your project folders" : "Connected, copying is off") : "Not connected"} what="A safe copy of your samples and finished videos.">
            <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
              {i.drive.connected && <Toggle checked={i.drive.enabled} onChange={(v) => run("de", async () => { await api.patch("/api/settings", { "drive.enabled": v }); reload(); }, v ? "Copying is on" : "Copying is off")} label="Copy samples and finished videos" />}
              <Button variant={i.drive.connected ? "ghost" : "secondary"} loading={busy === "dc"} onClick={() => run("dc", () => api.post("/api/drive/connect"), "Google sign-in opened in your browser")}>{i.drive.connected ? "Connect again" : "Connect"}</Button>
              {i.drive.connected && <Button variant="ghost" loading={busy === "ds"} onClick={() => run("ds", () => api.post("/api/drive/sync"), "Copying new files now")}>Copy now</Button>}
            </div></Service>
          <Service name="Pexels" ok={i.pexels ? true : null} state={i.pexels ? "The key is saved" : "No key yet"} what="Free stock footage for videos made with real clips.">
            <form className="flex items-end gap-2" onSubmit={(e) => { e.preventDefault(); run("px", async () => { await api.patch("/api/settings", { "story.pexels_api_key": pex }); setPex(""); reload(); }, "Pexels key saved"); }}>
              <Field label="API key" hint={<>Free at <a href="https://www.pexels.com/api/" target="_blank" rel="noreferrer" className="underline underline-offset-4 hover:text-text">pexels.com/api</a></>} className="flex-1"><Input type="password" value={pex} onChange={(e) => setPex(e.target.value)} placeholder={i.pexels ? "Saved. Type a new one to replace it" : ""} autoComplete="off" /></Field>
              <Button type="submit" className="mb-[22px]" disabled={!pex} loading={busy === "px"}>Save</Button></form></Service>
          <VoiceoverTool />
          <Service name="This computer" ok={i.ffmpeg} state={i.ffmpeg ? "Ready to make videos" : "FFmpeg is missing. Run setup.bat"}>
            <dl className="space-y-1.5">{[["FFmpeg, which makes the videos", i.ffmpeg ? "Installed" : "Missing"], ["Graphics card, which makes listening faster", i.gpu ?? "Not found, so the processor is used"]].map(([k, v]) => <div key={k} className="flex flex-wrap justify-between gap-x-6"><dt className="text-muted">{k}</dt><dd>{v}</dd></div>)}</dl></Service>
        </div>}
      </Page>
    </>
  );
}
