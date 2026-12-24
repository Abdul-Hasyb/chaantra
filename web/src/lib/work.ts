import { useSyncExternalStore } from "react";

/** What you are looking at right now, so the chat knows which video and scene you mean. */
type Work = { video: number | null; scene: number | null; chat: boolean; asked: { text: string; at: number } | null };
let state: Work = { video: null, scene: null, chat: false, asked: null };
const subs = new Set<() => void>();
export const setWork = (w: Partial<Work>) => { state = { ...state, ...w }; subs.forEach((f) => f()); };
export const useWork = () => useSyncExternalStore((f) => { subs.add(f); return () => { subs.delete(f); }; }, () => state);
/** Say something in the chat from anywhere (it opens by itself). */
export const tellChat = (text: string) => setWork({ asked: { text, at: Date.now() } });
export const changed = (what: "scenes" | "look") => window.dispatchEvent(new CustomEvent(`chaantra:${what}`));
export const onChanged = (what: "scenes" | "look", f: () => void) => { window.addEventListener(`chaantra:${what}`, f); return () => window.removeEventListener(`chaantra:${what}`, f); };
