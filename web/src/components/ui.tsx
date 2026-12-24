import clsx from "clsx";
import { X, Loader2, Info } from "lucide-react";
import {
  createContext, useCallback, useContext, useEffect, useRef, useState,
  type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes,
} from "react";
import { createPortal } from "react-dom";
import { Glide, Tick, usePresence, useRow } from "./motion";
import type { Group } from "../lib/api";

export { clsx };

// ---------------------------------------------------------------- buttons
type Variant = "primary" | "secondary" | "ghost" | "danger";
export function Button({
  variant = "secondary", size = "md", loading, icon, className, children, ...p
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: "sm" | "md"; loading?: boolean; icon?: ReactNode }) {
  return (
    <button
      {...p}
      disabled={p.disabled || loading}
      className={clsx(
        "inline-flex items-center justify-center gap-1.5 rounded-lg font-medium whitespace-nowrap transition duration-150 select-none",
        "disabled:opacity-50 disabled:pointer-events-none active:scale-[0.97]",
        size === "sm" ? "h-7 px-2.5 text-[12px]" : "h-9 px-3.5 text-[13px]",
        variant === "primary" && "bg-text text-canvas hover:opacity-90",
        variant === "secondary" && "bg-panel border border-line text-text hover:bg-raised hover:border-line-strong",
        variant === "ghost" && "text-muted hover:text-text hover:bg-raised",
        variant === "danger" && "bg-panel border border-line text-bad hover:bg-bad-soft",
        className,
      )}
    >
      {loading ? <Loader2 size={14} className="animate-spin" /> : icon}
      {children}
    </button>
  );
}

export function IconButton({ label, className, children, ...p }: ButtonHTMLAttributes<HTMLButtonElement> & { label: string }) {
  return (
    <button
      {...p}
      aria-label={label}
      title={label}
      className={clsx("inline-flex h-8 w-8 items-center justify-center rounded-md text-muted hover:bg-raised hover:text-text transition-colors", className)}
    >
      {children}
    </button>
  );
}

// ---------------------------------------------------------------- status
export const GROUP_META: Record<Group, { label: string; tone: "cue" | "ok" | "sched" | "bad" | "muted" }> = {
  draft: { label: "Draft", tone: "muted" },
  processing: { label: "Processing", tone: "muted" },
  review: { label: "Ready for review", tone: "cue" },
  failed: { label: "Failed", tone: "bad" },
  approved: { label: "Approved", tone: "sched" },
  scheduled: { label: "Scheduled", tone: "sched" },
  uploaded: { label: "Uploaded", tone: "sched" },
  published: { label: "Published", tone: "ok" },
  private: { label: "Stuck private", tone: "bad" },
  rejected: { label: "Rejected", tone: "muted" },
};

const TONE: Record<string, string> = {
  cue: "text-cue bg-cue-soft", ok: "text-ok bg-ok-soft", sched: "text-sched bg-sched-soft",
  bad: "text-bad bg-bad-soft", muted: "text-muted bg-raised",
};
const DOT: Record<string, string> = { cue: "bg-cue", ok: "bg-ok", sched: "bg-sched", bad: "bg-bad", muted: "bg-faint" };

export function StatusPill({ group, className }: { group: Group; className?: string }) {
  const m = GROUP_META[group] ?? { label: group, tone: "muted" };
  return (
    <span className={clsx("inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full px-2 h-5 text-[11px] font-medium", TONE[m.tone], className)}>
      <span className={clsx("h-1.5 w-1.5 rounded-full", DOT[m.tone], group === "processing" && "animate-pulse")} />
      {m.label}
    </span>
  );
}
export const toneDot = (g: Group) => DOT[GROUP_META[g]?.tone ?? "muted"];
/** Quiet status: a dot and a word, for dense grids and lists. */
export function StatusDot({ group, className }: { group: Group; className?: string }) {
  const m = GROUP_META[group] ?? { label: group, tone: "muted" };
  return (
    <span className={clsx("inline-flex items-center gap-1.5 text-[11px]", m.tone === "cue" ? "text-cue" : "text-muted", className)}>
      <span className={clsx("h-1.5 w-1.5 rounded-full", DOT[m.tone], group === "processing" && "animate-pulse")} />{m.label}
    </span>
  );
}

export function Tag({ children, className }: { children: ReactNode; className?: string }) {
  return <span className={clsx("inline-flex items-center rounded px-1.5 h-5 text-[11px] text-muted bg-raised", className)}>{children}</span>;
}

// ---------------------------------------------------------------- layout
export function PageHeader({ title, description, actions, children }: { title: ReactNode; description?: ReactNode; actions?: ReactNode; children?: ReactNode }) {
  return (
    <div className="px-5 pb-5 pt-6 md:px-10">
      <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
        <div className="min-w-0">
          <h1 className="display text-title leading-[1.1]">{title}</h1>
          {description && <p className="mt-1.5 max-w-[68ch] text-lead text-muted">{description}</p>}
        </div>
        {actions && <div className="flex max-w-full shrink-0 flex-wrap items-center gap-2">{actions}</div>}
      </div>
      {children}
    </div>
  );
}

export function Page({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={clsx("@container px-5 pb-16 pt-2 md:px-10", className)}>{children}</div>;
}

export function Panel({ title, actions, children, className, pad = true }: { title?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string; pad?: boolean }) {
  return (
    <section className={clsx("rounded-2xl border border-line bg-panel", className)}>
      {(title || actions) && (
        <header className="flex items-center justify-between gap-3 px-5 pt-4 pb-1">
          <h2 className="display text-[17px]">{title}</h2>
          <div className="flex items-center gap-1">{actions}</div>
        </header>
      )}
      <div className={pad ? "p-5" : "pt-2"}>{children}</div>
    </section>
  );
}

export function Stat({ label, value, hint }: { label: string; value: ReactNode; hint?: ReactNode }) {
  return (
    <div className="min-w-0">
      <div className="text-[12px] text-muted">{label}</div>
      <div className="mt-0.5 display text-[26px] leading-tight num">{value}</div>
      {hint && <div className="text-[12px] text-faint mt-0.5">{hint}</div>}
    </div>
  );
}

export function Tabs<T extends string>({ value, onChange, items, className, label }: { value: T; onChange: (v: T) => void; items: { value: T; label: ReactNode; count?: number }[]; className?: string; label?: string }) {
  const row = useRow<HTMLDivElement>(value);
  return (
    <div ref={row} role="tablist" aria-label={label} className={clsx("relative inline-flex max-w-full items-center gap-0.5 overflow-x-auto rounded-xl bg-raised/60 p-1 [scrollbar-width:none]", className)}>
      <Glide className="rounded-lg border border-line-strong bg-panel" />
      {items.map((i) => (
        <button key={i.value} type="button" role="tab" aria-selected={value === i.value} onClick={() => onChange(i.value)}
          className={clsx("relative z-[1] flex h-7 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg px-3 text-[13px] font-medium transition-colors", value === i.value ? "text-text" : "text-muted hover:text-text")}>
          {i.label}
          {i.count != null && <span className="num text-[12px] text-faint">{i.count}</span>}
        </button>
      ))}
    </div>
  );
}

export function Empty({ icon, title, children, action }: { icon?: ReactNode; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center text-center py-14 px-6">
      {icon && <div className="mb-3 text-faint">{icon}</div>}
      <div className="display text-[19px]">{title}</div>
      {children && <div className="mt-1 text-muted max-w-[52ch]">{children}</div>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

/** Honest state for features with no engine behind them yet. */
export function Note({ children, tone = "muted" }: { children: ReactNode; tone?: "muted" | "cue" | "bad" }) {
  return (
    <div className={clsx("flex gap-2 rounded-md px-3 py-2 text-[12px]",
      tone === "cue" ? "bg-cue-soft text-cue" : tone === "bad" ? "bg-bad-soft text-bad" : "bg-raised text-muted")}>
      <Info size={14} className="mt-[1px] shrink-0" />
      <div>{children}</div>
    </div>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={clsx("skeleton rounded-md", className)} />;
}

export function ErrorBox({ error, retry }: { error: string; retry?: () => void }) {
  return (
    <div className="rounded-md border border-bad/30 bg-bad-soft px-4 py-3 text-bad flex items-center justify-between gap-4">
      <span>{error}</span>
      {retry && <Button size="sm" onClick={retry}>Try again</Button>}
    </div>
  );
}

// ---------------------------------------------------------------- forms
export function Field({ label, hint, children, className }: { label: string; hint?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <label className={clsx("block", className)}>
      <span className="block text-[12px] font-medium mb-1.5">{label}</span>
      {children}
      {hint && <span className="block mt-1 text-[12px] text-faint">{hint}</span>}
    </label>
  );
}

const width = (c?: string) => (c && /(^|\s)(w-|flex-1)/.test(c) ? "" : "w-full");
const inputCls = "rounded-lg border border-line-strong bg-canvas px-3 text-[13px] transition-colors hover:border-faint text-text placeholder:text-faint focus:border-cue focus:outline-none";
export function Input(p: InputHTMLAttributes<HTMLInputElement>) {
  return <input {...p} className={clsx(inputCls, width(p.className), "h-9", p.className)} />;
}
export function Textarea(p: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea {...p} className={clsx(inputCls, width(p.className), "py-2 leading-relaxed resize-y", p.className)} />;
}
export function Select({ children, ...p }: SelectHTMLAttributes<HTMLSelectElement>) {
  return <select {...p} className={clsx(inputCls, width(p.className), "h-9 pr-7 appearance-none bg-[length:12px] bg-no-repeat bg-[right_8px_center]", p.className)}
    style={{ backgroundImage: "url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%238B93A1' stroke-width='2'%3E%3Cpath d='m6 9 6 6 6-6'/%3E%3C/svg%3E\")" }}>{children}</select>;
}
export function Toggle({ checked, onChange, label, disabled }: { checked: boolean; onChange: (v: boolean) => void; label?: string; disabled?: boolean }) {
  return (
    <button type="button" role="switch" aria-checked={checked} aria-label={label ? undefined : "Switch"} disabled={disabled} onClick={() => onChange(!checked)} className="group/t inline-flex min-h-8 items-center gap-2.5 disabled:opacity-50">
      <span className={clsx("relative h-5 w-9 shrink-0 rounded-full transition-colors duration-200", checked ? "bg-ok" : "bg-line-strong group-hover/t:bg-faint")}>
        <span className={clsx("absolute left-0.5 top-0.5 h-4 w-4 rounded-full bg-canvas transition-transform duration-200 ease-[cubic-bezier(.2,.8,.2,1)]", checked && "translate-x-4")} />
      </span>
      {label && <span className="text-left">{label}</span>}
    </button>
  );
}

// ---------------------------------------------------------------- modal
export function Modal({ open, onClose, title, children, footer, wide }: { open: boolean; onClose: () => void; title: string; children: ReactNode; footer?: ReactNode; wide?: boolean }) {
  const { here, leaving } = usePresence(open);
  const kept = useRef({ title, children, footer });
  if (open) kept.current = { title, children, footer };   // what it showed stays while it leaves
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const back = document.activeElement as HTMLElement | null;
    if (!box.current?.contains(document.activeElement)) box.current?.focus();
    const k = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
      if (e.key !== "Tab" || !box.current) return;
      const f = [...box.current.querySelectorAll<HTMLElement>("a[href],button:not([disabled]),input:not([disabled]),select,textarea,video,[tabindex='0']")];
      if (!f.length) return;
      const first = f[0], last = f[f.length - 1];
      if (e.shiftKey && (document.activeElement === first || document.activeElement === box.current)) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    };
    window.addEventListener("keydown", k);
    return () => { window.removeEventListener("keydown", k); back?.focus?.(); };
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!here) return null;
  const c = kept.current;
  return createPortal(
    <div className={clsx("anim-fade fixed inset-0 z-50 flex items-start justify-center bg-black/55 px-4 pt-[10vh] backdrop-blur-[3px]", leaving && "leaving")} onMouseDown={onClose}>
      <div ref={box} role="dialog" aria-modal aria-label={c.title} tabIndex={-1} onMouseDown={(e) => e.stopPropagation()}
        className={clsx("anim-pop w-full rounded-2xl border border-line-strong bg-panel outline-none focus-visible:outline-none", wide ? "max-w-3xl" : "max-w-lg")} style={{ boxShadow: "var(--shadow)" }}>
        <header className="flex items-center justify-between pl-6 pr-4 pt-4">
          <h2 className="display text-[19px]">{c.title}</h2>
          <IconButton label="Close" onClick={onClose}><X size={16} /></IconButton>
        </header>
        <div className="max-h-[66vh] overflow-y-auto px-6 pb-6 pt-3">{c.children}</div>
        {c.footer && <footer className="flex justify-end gap-2 border-t border-line px-6 py-3.5">{c.footer}</footer>}
      </div>
    </div>,
    document.body,
  );
}

// ---------------------------------------------------------------- toasts
type Toast = { id: number; text: string; tone: "ok" | "bad" | "muted"; undo?: () => void; leaving?: boolean };
type Push = (text: string, tone?: Toast["tone"], undo?: () => void) => void;
const ToastCtx = createContext<Push>(() => {});
export const useToast = () => useContext(ToastCtx);
export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<Toast[]>([]);
  const drop = useCallback((id: number) => {
    setItems((x) => x.map((t) => (t.id === id ? { ...t, leaving: true } : t)));
    setTimeout(() => setItems((x) => x.filter((t) => t.id !== id)), 160);
  }, []);
  const push = useCallback<Push>((text, tone = "ok", undo) => {
    const id = Date.now() + Math.random();
    setItems((x) => [...x.slice(-3), { id, text, tone, undo }]);
    setTimeout(() => drop(id), tone === "bad" ? 7000 : undo ? 6500 : 3500);
  }, [drop]);
  const box = useRef<HTMLDivElement>(null), some = items.length > 0;
  useEffect(() => {  // a message sits right above the save bar, also while the page scrolls under it
    if (!some) return;
    let id = 0;
    const place = () => {
      const bar = document.querySelector("[data-savebar]")?.getBoundingClientRect();
      if (box.current) box.current.style.bottom = `${Math.max(20, bar ? window.innerHeight - bar.top + 10 : 0)}px`;
      id = requestAnimationFrame(place);
    };
    place();
    return () => cancelAnimationFrame(id);
  }, [some]);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div ref={box} aria-live="polite" className="pointer-events-none fixed bottom-5 left-1/2 z-[60] flex -translate-x-1/2 flex-col items-center gap-2">
        {items.map((t) => (
          <div key={t.id} className={clsx("anim-pop pointer-events-auto flex max-w-md items-center gap-3 rounded-xl border border-line-strong bg-panel px-4 py-2.5", t.leaving && "leaving")} style={{ boxShadow: "var(--shadow)" }}>
            <span className={clsx("flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-canvas", t.tone === "ok" ? "bg-ok" : t.tone === "bad" ? "bg-bad" : "bg-faint")}>{t.tone === "bad" ? <X size={12} strokeWidth={3} /> : <Tick />}</span>
            <span className={clsx(t.tone === "bad" && "text-bad")}>{t.text}</span>
            {t.undo && <button onClick={() => { t.undo!(); drop(t.id); }} className="-mr-1 rounded-md px-2 py-0.5 font-medium underline decoration-line-strong underline-offset-4 hover:decoration-text">Undo</button>}
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}

/** Run an API action with a toast for the outcome. */
export function useAction() {
  const toast = useToast();
  const [busy, setBusy] = useState<string | null>(null);
  const run = useCallback(async <T,>(key: string, fn: () => Promise<T>, ok?: string | ((r: T) => string), undo?: () => void): Promise<T | undefined> => {
    setBusy(key);
    try {
      const r = await fn();
      if (ok) toast(typeof ok === "function" ? ok(r) : ok, "ok", undo);
      return r;
    } catch (e) {
      toast((e as Error).message, "bad");
      return undefined;
    } finally {
      setBusy(null);
    }
  }, [toast]);
  return { run, busy };
}
