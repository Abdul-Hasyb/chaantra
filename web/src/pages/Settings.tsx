import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useCrumbs } from "../App";
import { Group, Line, SaveBar, useSpot } from "../components/form";
import { ErrorBox, Input, Page, PageHeader, Select, Skeleton, Toggle, useAction } from "../components/ui";
import { api } from "../lib/api";
import { useApi } from "../lib/hooks";
import { setZone } from "../lib/format";

const ZONES = ["Asia/Karachi", "Asia/Kolkata", "Asia/Dubai", "Europe/London", "America/New_York", "America/Los_Angeles", "UTC"];
type S = Record<string, unknown>;

export default function SettingsPage() {
  useCrumbs([{ label: "Settings", to: "/settings" }, { label: "General" }]);
  const { data, error, reload } = useApi<S>("/api/settings");
  const [s, setS] = useState<S>({});
  useEffect(() => { if (data) setS(data); }, [data]);
  const { run, busy } = useAction();
  useSpot(!!data && Object.keys(s).length > 0);
  const changed = useMemo(() => Object.keys(s).filter((k) => !k.includes("api_key") && String(s[k] ?? "") !== String(data?.[k] ?? "")), [s, data]);
  const set = (k: string) => (v: unknown) => setS((x) => ({ ...x, [k]: v }));
  const save = () => run("save", async () => {
    await api.patch("/api/settings", Object.fromEntries(changed.map((k) => [k, s[k]])));
    if (changed.includes("learner.timezone")) setZone(String(s["learner.timezone"]));
    reload();
  }, changed.includes("paths.projects") ? "Saved. Restart Chaantra so it uses the new folder" : "Saved");
  const num = (k: string, min: number, max?: number, step = 1) => <Input id={k} type="number" min={min} max={max} step={step} value={String(s[k] ?? "")} onChange={(e) => set(k)(e.target.value)} className="w-28" />;
  const zone = String(s["learner.timezone"] ?? "");
  return (
    <>
      <PageHeader title="Settings" description="How Chaantra works on this computer. Each project also has its own settings, next to its name." />
      <Page className="max-w-4xl space-y-14">
        {error && <ErrorBox error={error} retry={reload} />}
        {!data || !Object.keys(s).length ? <div className="space-y-5">{[0, 1, 2, 3, 4].map((i) => <Skeleton key={i} className="h-14 w-full" />)}</div> : <>
          <Group title="Time and posting">
            <Line label="Time zone" hint="Every time in Chaantra is shown and planned in this zone." htmlFor="zone"><Select id="zone" value={zone} onChange={(e) => set("learner.timezone")(e.target.value)}>{[...new Set([zone, ...ZONES])].filter(Boolean).map((z) => <option key={z}>{z}</option>)}</Select></Line>
            <Line label="Most posts a day on one channel" hint="When Chaantra picks the times, it never posts more than this." htmlFor="learner.max_per_day">{num("learner.max_per_day", 1, 10)}</Line>
            <Line label="Hours between two posts" hint="On the same channel." htmlFor="learner.min_gap_hours">{num("learner.min_gap_hours", 0.5, undefined, 0.5)}</Line>
            <Line label="Uploads a day, all channels" hint="YouTube's own limit is about 100." htmlFor="youtube.uploads_per_day">{num("youtube.uploads_per_day", 1)}</Line>
            <Line label="Hours to upload ahead" hint="Videos go up this early with their time set, so they are public on time even if your PC is off then." htmlFor="schedule.upload_ahead_hours">{num("schedule.upload_ahead_hours", 1)}</Line>
          </Group>
          <Group title="On YouTube">
            <Line label="Category" htmlFor="cat"><Select id="cat" value={String(s["youtube.category_id"])} onChange={(e) => set("youtube.category_id")(e.target.value)}>
              <option value="20">Gaming</option><option value="24">Entertainment</option><option value="27">Education</option><option value="22">People and blogs</option><option value="23">Comedy</option></Select></Line>
            <Line label="Made for kids" hint="Off means “No, it's not made for kids”: normal comments, recommendations and ads. Leave it off for stream clips."><Toggle checked={!!s["youtube.made_for_kids"]} onChange={set("youtube.made_for_kids")} label={s["youtube.made_for_kids"] ? "Marked as made for kids" : "Not made for kids"} /></Line>
          </Group>
          <Group title="How videos look">
            <Line label="Caption font" hint="Any font on this computer, or a .ttf file in assets/fonts. It counts for new videos in every project." htmlFor="font"><Input id="font" value={String(s["edit.caption_font"] ?? "")} onChange={(e) => set("edit.caption_font")(e.target.value)} /></Line>
            <Line label="Picture quality" hint="Sharper means bigger files." htmlFor="crf"><Select id="crf" value={String(s["edit.crf"] ?? 18)} onChange={(e) => set("edit.crf")(e.target.value)}>
              {[["16", "Sharpest"], ["18", "Very sharp"], ["20", "Sharp"], ["23", "Smaller files"]].concat(["16", "18", "20", "23"].includes(String(s["edit.crf"] ?? 18)) ? [] : [[String(s["edit.crf"]), `Your own value (${s["edit.crf"]})`]]).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Select></Line>
            <Line label="Captions, layout and voice" hint="These belong to each project, so every channel can look different."><p className="text-muted">Open a project and press the settings button beside its stations, or use <Link to="/presets" className="underline decoration-line-strong underline-offset-4 hover:text-text">Templates</Link> to copy a look from one project to another.</p></Line>
          </Group>
          <Group title="Working on your videos">
            <Line label="Precision" hint="Max listens and looks most carefully. Balanced is about three times faster." htmlFor="prec"><Select id="prec" value={String(s.precision)} onChange={(e) => set("precision")(e.target.value)}><option value="max">Max</option><option value="balanced">Balanced</option></Select></Line>
            <Line label="Browser for YouTube downloads" hint="Use this if YouTube asks to confirm you're not a bot. Firefox works on Windows; Chrome's cookies can't be read." htmlFor="ck"><Select id="ck" value={String(s["cookies.from_browser"] ?? "")} onChange={(e) => set("cookies.from_browser")(e.target.value)}><option value="">None</option><option value="firefox">Firefox</option><option value="edge">Edge</option></Select></Line>
            <Line label="Projects folder" hint="Where new projects are created. Restart Chaantra after changing it." htmlFor="pf"><Input id="pf" value={String(s["paths.projects"] ?? "")} onChange={(e) => set("paths.projects")(e.target.value)} /></Line>
          </Group>
          <p className="text-small text-muted">Everything stays on this computer. What you change here is kept in ui_settings.yaml, next to config.yaml. This copy of Chaantra has no plan and no limits; <Link to="/billing" className="underline decoration-line-strong underline-offset-4 hover:text-text">what can cost money</Link> are only the services you connect.</p>
          <SaveBar show={changed.length > 0} saving={busy === "save"} onSave={save} onUndo={() => setS(data)} what={`${changed.length} change${changed.length === 1 ? "" : "s"} not saved yet`} save="Save" />
        </>}
      </Page>
    </>
  );
}
