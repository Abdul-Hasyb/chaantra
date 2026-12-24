import type { Project } from "./api";

/** A room is a part of the app with its own stations. Clipping, drawn and narrated projects each get the ones their work needs. */
export interface Station { to: string; label: string; match?: string[]; count?: number; live?: boolean }
export interface Room { key: string; name: string; to: string; stations: Station[]; color?: string; story?: boolean }

export const SECTIONS: Room[] = [
  { key: "publishing", name: "Publishing", to: "/uploads", stations: [{ to: "/uploads", label: "Uploads" }, { to: "/schedule", label: "Posting times" }, { to: "/channels", label: "Channels" }] },
  { key: "analytics", name: "Analytics", to: "/analytics", stations: [{ to: "/analytics", label: "Results" }, { to: "/performance", label: "What it learned" }, { to: "/activity", label: "Activity" }] },
  { key: "settings", name: "Settings", to: "/settings", stations: [{ to: "/settings", label: "General", match: ["/billing"] }, { to: "/integrations", label: "Integrations" }, { to: "/presets", label: "Templates" }, { to: "/references", label: "Style library" }] },
];

export function projectRoom(p: Project): Room {
  const at = `/p/${p.id}`, c = p.counts, story = p.kind === "story";
  const drawn = p.project_type === "stickman" || !!p.drawn;
  return {
    key: at, name: p.name, to: at, color: p.color, story,
    stations: [
      { to: at, label: "Overview" },
      story ? { to: `${at}/studio`, label: "Make a video", live: c.making > 0 } : { to: `${at}/generate`, label: "Cut clips", live: c.sources > 0 },
      { to: `${at}/videos`, label: story ? "Videos" : "Clips", match: [`${at}/editor`], count: c.review || undefined },
      { to: `${at}/references`, label: drawn ? "Characters and look" : "Style" },
      { to: `${at}/calendar`, label: "Publishing", match: [`${at}/schedule`] },
      { to: `${at}/analytics`, label: "Results" },
    ],
  };
}

export const stationAt = (r: Room | null, path: string) =>
  r ? r.stations.findIndex((s) => path === s.to || s.match?.some((m) => path === m || path.startsWith(`${m}/`))) : -1;
