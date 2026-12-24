import { useEffect, useLayoutEffect, useRef, useState } from "react";
import clsx from "clsx";

const still = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

/** One marker that glides to whichever item is current, so the eye follows it. Its parent must be positioned. */
export function Glide({ className, inset = 0, line }: { className?: string; inset?: number; line?: boolean }) {
  const ref = useRef<HTMLSpanElement>(null);
  useLayoutEffect(() => {
    const me = ref.current!, box = me.parentElement!;
    let placed = false, watched: HTMLElement | null = null;
    const place = () => {
      const on = box.querySelector<HTMLElement>('[aria-current="page"],[aria-selected="true"],[aria-pressed="true"]');
      if (!on) { me.style.opacity = "0"; placed = false; return; }
      let x = 0, y = 0;
      for (let e: HTMLElement | null = on; e && e !== box; e = e.offsetParent as HTMLElement | null) { x += e.offsetLeft; y += e.offsetTop; }
      if (!placed) me.style.transition = "none";
      me.style.transform = `translate(${x + inset}px, ${line ? y + on.offsetHeight - 2 : y}px)`;
      me.style.width = `${on.offsetWidth - inset * 2}px`;
      me.style.height = line ? "2px" : `${on.offsetHeight}px`;
      me.style.opacity = "1";
      if (!placed) { void me.offsetWidth; me.style.transition = ""; placed = true; }
      if (on !== watched) { if (watched) size.unobserve(watched); size.observe(on); watched = on; }
    };
    const size = new ResizeObserver(place);
    size.observe(box);
    const seen = new MutationObserver(place);
    seen.observe(box, { subtree: true, childList: true, attributes: true, attributeFilter: ["aria-current", "aria-selected", "aria-pressed"] });
    place();
    return () => { size.disconnect(); seen.disconnect(); };
  }, [inset, line]);
  return <span ref={ref} aria-hidden className={clsx("glide", className)} />;
}

/** A row that may be wider than its place: it fades where there is more, and the current item stays in view. */
export function useRow<T extends HTMLElement>(at: unknown) {
  const ref = useRef<T>(null);
  useEffect(() => {
    const e = ref.current;
    if (!e) return;
    const show = () => { e.dataset.more = [e.scrollLeft > 4 && "left", e.scrollLeft + e.clientWidth < e.scrollWidth - 4 && "right"].filter(Boolean).join(" "); };
    const on = () => { const c = e.querySelector<HTMLElement>('[aria-current="page"],[aria-selected="true"]'); if (c && e.scrollWidth > e.clientWidth) e.scrollLeft = c.offsetLeft - (e.clientWidth - c.offsetWidth) / 2; show(); };
    on();
    const size = new ResizeObserver(on);
    size.observe(e); e.addEventListener("scroll", show, { passive: true });
    return () => { size.disconnect(); e.removeEventListener("scroll", show); };
  }, [at]);
  return ref;
}

/** Keeps something on screen while it leaves, so closing is as calm as opening. */
export function usePresence(open: boolean, ms = 170) {
  const [here, setHere] = useState(open);
  useEffect(() => {
    if (open) { setHere(true); return; }
    const t = setTimeout(() => setHere(false), still() ? 0 : ms);
    return () => clearTimeout(t);
  }, [open, ms]);
  return { here: open || here, leaving: !open && here };
}

/** Closes a panel when you click anywhere else or press Escape. */
export function useOutside(open: boolean, close: () => void) {
  const ref = useRef<HTMLDivElement>(null);
  const f = useRef(close);
  f.current = close;
  useEffect(() => {
    if (!open) return;
    const down = (e: MouseEvent) => ref.current && !ref.current.contains(e.target as Node) && f.current();
    const key = (e: KeyboardEvent) => e.key === "Escape" && f.current();
    document.addEventListener("mousedown", down);
    window.addEventListener("keydown", key);
    return () => { document.removeEventListener("mousedown", down); window.removeEventListener("keydown", key); };
  }, [open]);
  return ref;
}

// ---- the picture you click grows into the big one, so you never lose your place
let left: { key: string; box: DOMRect; at: number } | null = null;
const fresh = () => !!left && Date.now() - left.at < 1500;
export const leaveFrom = (key: string, el: Element | null | undefined) => { if (el) left = { key, box: el.getBoundingClientRect(), at: Date.now() }; };
export const arriving = () => fresh();
export function useArrive<T extends HTMLElement>(key: string, ready: boolean) {
  const ref = useRef<T>(null);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!ready || !el || !left || !fresh() || left.key !== key) return;
    const a = left.box, b = el.getBoundingClientRect();
    left = null;
    if (!b.width || !b.height || still()) return;
    el.animate([
      { transformOrigin: "0 0", transform: `translate(${a.left - b.left}px, ${a.top - b.top}px) scale(${a.width / b.width}, ${a.height / b.height})` },
      { transformOrigin: "0 0", transform: "none" },
    ], { duration: 340, easing: "cubic-bezier(0.2, 0.8, 0.2, 1)" });
  }, [key, ready]);
  return ref;
}

/** Working: a pencil line that keeps drawing itself. */
export function Scribble({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 40 12" aria-hidden className={clsx("scribble h-3 w-10 shrink-0", className)} fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round">
      <path pathLength={1} d="M1 7C4 2 7 1 9 6s4 6 7 0 5-6 8 0 5 5 7 0 4-4 8-1" />
    </svg>
  );
}
/** Done: a tick that is drawn, not switched on. */
export function Tick({ size = 12 }: { size?: number }) {
  return <svg viewBox="0 0 12 12" width={size} height={size} aria-hidden className="tick" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round"><path pathLength={1} d="M2.2 6.4 4.9 9 9.8 3.4" /></svg>;
}
/** A bar that fills to what is really done. `live` adds a slow light while work is going on. */
export function Bar({ value, live, className, tone = "bg-cue" }: { value: number; live?: boolean; className?: string; tone?: string }) {
  const pct = Math.max(0, Math.min(100, value * 100));
  return (
    <span role="progressbar" aria-valuenow={Math.round(pct)} aria-valuemin={0} aria-valuemax={100} className={clsx("block h-1.5 overflow-hidden rounded-full bg-raised", className)}>
      <span className={clsx("block h-full rounded-full transition-[width] duration-700 ease-out", tone, live && "bar-live")} style={{ width: `${pct}%` }} />
    </span>
  );
}
