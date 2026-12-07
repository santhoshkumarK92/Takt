import { useCallback, useEffect, useRef, useState } from "react";

export type User = {
  email: string;
  role: string;
  role_name: string;
  persona: string;
  pages: string[];
  home_page: string;
  can_approve: boolean;
  accent: string;
  actor?: string;
  can_view_as?: boolean;
};

const TOKEN_KEY = "kernel.token";
const USER_KEY = "kernel.user";
const BASE = (import.meta as any).env?.VITE_API_BASE ?? "";

export const session = {
  get token(): string | null {
    try { return localStorage.getItem(TOKEN_KEY); } catch { return null; }
  },
  get user(): User | null {
    try {
      const raw = localStorage.getItem(USER_KEY);
      return raw ? (JSON.parse(raw) as User) : null;
    } catch { return null; }
  },
  save(token: string, user: User) {
    localStorage.setItem(TOKEN_KEY, token);
    localStorage.setItem(USER_KEY, JSON.stringify(user));
  },
  clear() {
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(USER_KEY);
  },
};

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export async function api<T = any>(path: string, init: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  const t = session.token;
  if (t) headers.Authorization = `Bearer ${t}`;
  const res = await fetch(BASE + path, { ...init, headers: { ...headers, ...(init.headers as any) } });
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const j = await res.json();
      msg = j.detail ?? msg;
    } catch { /* ignore */ }
    if (res.status === 401) {
      session.clear();
      window.dispatchEvent(new Event("kernel:logout"));
    }
    throw new ApiError(res.status, typeof msg === "string" ? msg : JSON.stringify(msg));
  }
  return (await res.json()) as T;
}

export const post = <T = any>(path: string, body: unknown) => api<T>(path, { method: "POST", body: JSON.stringify(body) });
export const put = <T = any>(path: string, body: unknown) => api<T>(path, { method: "PUT", body: JSON.stringify(body) });

/** Test seam: pre-seeded payloads (used for server-side render checks). */
const seeded = (): Record<string, any> => ((globalThis as any).__KERNEL_SEED__ ?? {}) as Record<string, any>;

const cache = new Map<string, any>();

export function qs(params: Record<string, string | number | undefined | null>): string {
  const e = Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== "");
  return e.length ? "?" + e.map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(String(v))}`).join("&") : "";
}

export function useApi<T = any>(path: string | null) {
  const initial = path ? (seeded()[path] ?? cache.get(path)) : undefined;
  const [data, setData] = useState<T | undefined>(initial);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState<boolean>(!initial && !!path);
  const seq = useRef(0);

  const load = useCallback(() => {
    if (!path) return;
    const id = ++seq.current;
    setLoading(true);
    setError(null);
    api<T>(path)
      .then((d) => {
        if (id !== seq.current) return;
        cache.set(path, d);
        setData(d);
      })
      .catch((e: Error) => id === seq.current && setError(e.message))
      .finally(() => id === seq.current && setLoading(false));
  }, [path]);

  useEffect(() => {
    if (path && seeded()[path]) return;
    load();
  }, [load, path]);

  return { data, error, loading, reload: load };
}
