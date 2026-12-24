import { useEffect, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import { usePresence } from "./motion";
import { Button, clsx } from "./ui";

/** A link can point at one setting (?at=Time zone): the page goes there and lights it up for a moment. */
export function useSpot(ready: boolean) {
  const [sp, setSp] = useSearchParams();
  const at = sp.get("at");
  useEffect(() => {
    if (!ready || !at) return;
    const t = setTimeout(() => {
      const el = [...document.querySelectorAll<HTMLElement>("[data-setting]")].find((x) => x.dataset.setting!.toLowerCase() === at.toLowerCase());
      if (el) { el.scrollIntoView({ behavior: "smooth", block: "center" }); el.classList.add("spot"); setTimeout(() => el.classList.remove("spot"), 2600); el.querySelector<HTMLElement>("select,input,textarea,button")?.focus({ preventScroll: true }); }
      setSp((x) => { x.delete("at"); return x; }, { replace: true });
    }, 300);
    return () => clearTimeout(t);
  }, [ready, at]); // eslint-disable-line react-hooks/exhaustive-deps
}

/** Settings read like a page: what it is on the left, the choice on the right. The same everywhere in the app. */
export function Group({ title, text, children, id }: { title: string; text?: ReactNode; children: ReactNode; id?: string }) {
  return (
    <section id={id} className="scroll-mt-6">
      <h2 className="display text-section">{title}</h2>
      {text && <p className="mt-1 max-w-[66ch] text-muted">{text}</p>}
      <div className="mt-4 divide-y divide-line border-y border-line">{children}</div>
    </section>
  );
}

export function Line({ label, hint, children, wide, htmlFor }: { label: string; hint?: ReactNode; children: ReactNode; wide?: boolean; htmlFor?: string }) {
  return (
    <div data-setting={label} className={clsx("grid gap-x-10 gap-y-2.5 py-4", !wide && "@min-[640px]:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]")}>
      <div className="min-w-0 pt-1">
        <label htmlFor={htmlFor} className="font-medium">{label}</label>
        {hint && <p className="mt-0.5 max-w-[56ch] text-small leading-relaxed text-muted">{hint}</p>}
      </div>
      <div className="min-w-0 self-center">{children}</div>
    </div>
  );
}

/** Comes up only when something is different, so you always know whether it's saved. */
export function SaveBar({ show, saving, onSave, onUndo, what = "Changes not saved yet", save = "Save changes" }: { show: boolean; saving?: boolean; onSave: () => void; onUndo?: () => void; what?: string; save?: string }) {
  const { here, leaving } = usePresence(show);
  if (!here) return null;
  return (
    <div data-savebar className="pointer-events-none sticky bottom-5 z-20 mt-8 flex justify-center">
      <div role="status" className={clsx("anim-pop pointer-events-auto flex items-center gap-2 rounded-2xl border border-line-strong bg-panel py-2 pl-5 pr-2", leaving && "leaving")} style={{ boxShadow: "var(--shadow)" }}>
        <span className="mr-3 flex items-center gap-2"><span className="h-1.5 w-1.5 rounded-full bg-cue" />{what}</span>
        {onUndo && <Button variant="ghost" onClick={onUndo}>Undo</Button>}
        <Button variant="primary" loading={saving} onClick={onSave}>{save}</Button>
      </div>
    </div>
  );
}

/** One of a few, each shown for what it is. */
export function Choice<T extends string>({ value, onChange, items, label, className }: { value: T; onChange: (v: T) => void; label: string; className?: string; items: { value: T; title: string; text?: ReactNode; icon?: ReactNode }[] }) {
  return (
    <div role="radiogroup" aria-label={label} className={clsx("grid gap-3", className ?? "@min-[620px]:grid-cols-2")}>
      {items.map((i) => {
        const on = i.value === value;
        return (
          <button key={i.value} type="button" role="radio" aria-checked={on} onClick={() => !on && onChange(i.value)}
            className={clsx("group/ch flex items-start gap-3 rounded-2xl border p-4 text-left transition-colors", on ? "border-text bg-raised/70" : "border-line hover:border-line-strong hover:bg-raised/30")}>
            <span className={clsx("mt-0.5 flex h-[18px] w-[18px] shrink-0 items-center justify-center rounded-full border-2 transition-colors", on ? "border-text" : "border-line-strong group-hover/ch:border-faint")}><span className={clsx("h-2 w-2 rounded-full bg-text transition-transform duration-200", on ? "scale-100" : "scale-0")} /></span>
            <span className="min-w-0"><span className="flex items-center gap-2 font-medium">{i.icon}{i.title}</span>{i.text && <span className="mt-0.5 block text-muted">{i.text}</span>}</span>
          </button>
        );
      })}
    </div>
  );
}
