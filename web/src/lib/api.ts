// Typed client for the local Chaantra API (server.py).
export type Group =
  | "draft" | "processing" | "review" | "failed" | "approved" | "scheduled"
  | "uploaded" | "published" | "private" | "rejected";

export interface Check { name: string; ok: boolean; detail: string; hard: boolean }

export interface Video {
  id: number; project_id: number; project_name?: string; project_color?: string; channel_key: string;
  title: string; description: string; status: string; group: Group;
  start: number | null; end: number | null; peak: number | null; duration: number;
  score: number | null; moment_type: string | null; publish_at: number | null; video_id: string | null;
  visibility: "public" | "unlisted" | "private"; tags: string[];
  has_file: boolean; has_thumb: boolean; note: string | null; upload_failed?: boolean; job_id: number | null; source_url: string | null;
  transcript: string | null; views: number | null; likes: number | null; comments: number | null;
  checks: Check[]; script: Script | null; created: number | null; voiceover?: string | null;
  progress?: number | null; progress_note?: string | null; wide?: boolean;
  history?: { hours: number; views: number; likes: number; taken_at: number }[];
  source?: { job_id: number; url: string; title?: string; duration: number | null; available: boolean };
}

export interface Script { title: string; lines: { text: string; visual?: string }[]; description?: string; tags?: string[]; fact_check?: string[]; own?: boolean; drawn?: number }

export interface Counts { review: number; drafts: number; approved: number; scheduled: number; published: number; failed: number; private: number; total: number; making: number; sources: number }

export interface Timetable { enabled: boolean; slots: Record<string, string[]> }

export interface Style {
  n_refs?: number; layout?: string; duration_median?: number; duration_p25?: number; duration_p75?: number;
  peak_position?: number; cuts_per_min?: number; has_captions?: boolean; caption_y?: number | null;
  words_per_sec?: number | null; keywords?: string[]; embedder?: string; punch_zoom?: boolean;
  vertical_share?: number; hook_speech_share?: number | null;
}

/** Settings of a short-form or long-form (narrated) project. */
export interface StoryCfg {
  format?: "vertical" | "horizontal"; genre?: string; minutes?: number; script_mode?: "ai" | "own";
  language?: string; tts?: "voiceover" | "edge"; voice?: string; emotion?: string; speed?: number; rate?: string;
  style_notes?: string; [k: string]: unknown;
}

export interface Project {
  id: number; name: string; kind: "clips" | "story"; project_type: string; description: string; color: string;
  channel_key: string; channel_url: string | null; permission_note: string | null;
  counts: Counts; views: number; next_post: number | null; cover_video: number | null; folder: string; has_style?: boolean; upload_mode?: "ahead" | "live"; drawn?: boolean; wide?: boolean;
  samples_ready?: number; learning?: boolean;
  style?: Style | null; edit?: Record<string, unknown>; story?: StoryCfg;
  timetable?: Timetable | null; title_template?: string; description_template?: string;
  workflow?: { positions?: Record<string, { x: number; y: number }> } | null;
}

export interface Job {
  id: number; project_id: number; url: string; status: string; stage: string | null; error: string | null; why?: string | null;
  created: number; updated: number | null; clips: number;
  info: { title?: string; uploader?: string; duration?: number; is_live?: boolean } | null;
  options: { start?: string | number } | null;
}

export interface Sample { id: number; url: string | null; path: string | null; status: string; error: string | null; title: string | null; has_thumb: number; project_id?: number; project_name?: string }

export interface Channel {
  key: string; connected: boolean; token: boolean; id?: string; title?: string; handle?: string; thumbnail?: string;
  subscribers?: number | null; videos?: number; views?: number; refreshed?: number;
  projects: { id: number; name: string }[];
}

export interface EventRow { id: number; at: number; bot: string; level: string; message: string; job_id: number | null }

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) { super(message); this.status = status; }
}

async function req<T>(method: string, url: string, body?: unknown): Promise<T> {
  const init: RequestInit = { method, headers: {} };
  if (body instanceof FormData) init.body = body;
  else if (body !== undefined) {
    init.body = JSON.stringify(body);
    (init.headers as Record<string, string>)["Content-Type"] = "application/json";
  }
  let r: Response;
  try {
    r = await fetch(url, init);
  } catch {
    throw new ApiError(0, "Chaantra's engine isn't running. Start the app again.");
  }
  if (!r.ok) {
    let msg = r.statusText;
    try { const j = await r.json(); msg = j.detail || j.error || msg; } catch { /* not json */ }
    throw new ApiError(r.status, typeof msg === "string" ? msg : JSON.stringify(msg));
  }
  return (r.status === 204 ? undefined : r.json()) as Promise<T>;
}

export const api = {
  get: <T>(u: string) => req<T>("GET", u),
  post: <T>(u: string, b?: unknown) => req<T>("POST", u, b ?? {}),
  patch: <T>(u: string, b: unknown) => req<T>("PATCH", u, b),
  del: <T>(u: string) => req<T>("DELETE", u),
};

export const thumbUrl = (id: number) => `/api/videos/${id}/thumb`;
export const fileUrl = (id: number) => `/api/videos/${id}/file`;
export const ytUrl = (vid: string) => `https://youtube.com/shorts/${vid}`;
