export type StepKey = "upload" | "qc" | "deconvolution" | "de" | "why" | "virtual_lab" | "report";
export type StepStatus = "todo" | "running" | "done" | "stale";

export interface Job {
  id: string; kind: string; label: string; status: "queued" | "running" | "done" | "error";
  progress: number; message: string; error: string | null;
}
export interface ProjectMeta {
  id: string; name: string; description: string; species: string; created: number; updated: number;
  steps: Record<StepKey, { status: StepStatus; at?: number; contrast?: string }>;
  settings: { excluded: string[]; design: any; thresholds: { padj: number; lfc: number } };
  jobs?: Job[];
}

async function handle<T>(r: Response): Promise<T> {
  if (!r.ok) {
    let msg = r.statusText;
    try { const j = await r.json(); msg = j.detail || msg; } catch { /* ignore */ }
    throw new Error(msg);
  }
  return r.json();
}

export const api = {
  get: <T = any>(url: string) => fetch(url).then((r) => handle<T>(r)),
  post: <T = any>(url: string, body?: any) =>
    fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body ?? {}) }).then((r) => handle<T>(r)),
  put: <T = any>(url: string, body?: any) =>
    fetch(url, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body ?? {}) }).then((r) => handle<T>(r)),
  patch: <T = any>(url: string, body?: any) =>
    fetch(url, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body ?? {}) }).then((r) => handle<T>(r)),
  del: <T = any>(url: string) => fetch(url, { method: "DELETE" }).then((r) => handle<T>(r)),
  upload: <T = any>(url: string, form: FormData) => fetch(url, { method: "POST", body: form }).then((r) => handle<T>(r)),
};

/** POST and read a server-sent-event stream. */
export async function streamSSE(url: string, body: any, onEvent: (event: string, data: any) => void, signal?: AbortSignal) {
  const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), signal });
  if (!r.ok || !r.body) throw new Error(`Request failed (${r.status})`);
  const reader = r.body.getReader();
  const dec = new TextDecoder();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let i: number;
    while ((i = buf.indexOf("\n\n")) >= 0) {
      const chunk = buf.slice(0, i);
      buf = buf.slice(i + 2);
      let ev = "message";
      let data = "";
      for (const line of chunk.split("\n")) {
        if (line.startsWith("event: ")) ev = line.slice(7);
        else if (line.startsWith("data: ")) data += line.slice(6);
      }
      try { onEvent(ev, data ? JSON.parse(data) : {}); } catch { /* ignore malformed */ }
    }
  }
}

export const fmt = {
  p: (v: number | null | undefined) => (v == null || Number.isNaN(v) ? "–" : v < 1e-3 ? v.toExponential(1) : v.toFixed(3)),
  n: (v: number | null | undefined, d = 0) => (v == null ? "–" : v.toLocaleString(undefined, { maximumFractionDigits: d })),
  fold: (lfc: number) => { const f = Math.pow(2, Math.abs(lfc)); return `${lfc >= 0 ? "↑" : "↓"} ${f.toFixed(f >= 10 ? 0 : 1)}×`; },
  pct: (v: number, d = 0) => `${(v * 100).toFixed(d)}%`,
  M: (v: number) => `${(v / 1e6).toFixed(1)}M`,
};
