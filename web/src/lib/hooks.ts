import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";

/** Load JSON from the API; optional polling keeps long-running work live on screen. */
export function useApi<T>(url: string | null, opts: { poll?: number } = {}) {
  const [data, setData] = useState<T | undefined>(undefined);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(!!url);
  const alive = useRef(true);
  const load = useCallback(async (quiet = false) => {
    if (!url) return;
    if (!quiet) setLoading(true);
    try {
      const d = await api.get<T>(url);
      if (alive.current) { setData(d); setError(null); }
    } catch (e) {
      if (alive.current) setError((e as Error).message);
    } finally {
      if (alive.current) setLoading(false);
    }
  }, [url]);
  useEffect(() => {
    alive.current = true;
    setData(undefined);
    load();
    let t: number | undefined;
    if (opts.poll) t = window.setInterval(() => !document.hidden && load(true), opts.poll);
    return () => { alive.current = false; if (t) clearInterval(t); };
  }, [load, opts.poll]);
  return { data, error, loading, reload: () => load(true), setData };
}

export function useLocal<T>(key: string, initial: T) {
  const [v, setV] = useState<T>(() => {
    try { const s = localStorage.getItem(key); return s ? (JSON.parse(s) as T) : initial; } catch { return initial; }
  });
  useEffect(() => { try { localStorage.setItem(key, JSON.stringify(v)); } catch { /* storage unavailable */ } }, [key, v]);
  return [v, setV] as const;
}
