import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, type Job, type ProjectMeta, type StepKey } from "./api";

export interface Highlight { kind: string; ids: string[]; note?: string; ts: number }

interface Ctx {
  project: ProjectMeta | null;
  setProjectId: (id: string | null) => void;
  step: StepKey;
  setStep: (s: StepKey) => void;
  contrast: string | null;
  setContrast: (c: string | null) => void;
  jobs: Job[];
  refreshKey: number;
  refresh: () => void;
  runStep: (step: string, body?: any) => Promise<void>;
  highlight: Highlight | null;
  setHighlight: (h: Highlight | null) => void;
  isHl: (kind: string, id: string) => boolean;
  gene: string | null;
  openGene: (g: string | null) => void;
  askSidekick: (q: string) => void;
  sidekickPrompt: { text: string; ts: number } | null;
  sidekickOpen: boolean;
  setSidekickOpen: (b: boolean) => void;
  settingsOpen: boolean;
  setSettingsOpen: (b: boolean) => void;
}

const C = createContext<Ctx>(null as any);
export const useApp = () => useContext(C);

export function AppProvider({ children }: { children: ReactNode }) {
  const [pid, setPid] = useState<string | null>(() => new URLSearchParams(location.search).get("p"));
  const [project, setProject] = useState<ProjectMeta | null>(null);
  const [step, setStepState] = useState<StepKey>((new URLSearchParams(location.search).get("s") as StepKey) || "upload");
  const [contrast, setContrast] = useState<string | null>(null);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [refreshKey, setRefreshKey] = useState(0);
  const [highlight, setHighlightState] = useState<Highlight | null>(null);
  const [gene, setGene] = useState<string | null>(null);
  const [sidekickPrompt, setPrompt] = useState<{ text: string; ts: number } | null>(null);
  const [sidekickOpen, setSidekickOpen] = useState(true);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const prevRunning = useRef(0);
  const hlTimer = useRef<number | undefined>(undefined);

  const refresh = useCallback(() => setRefreshKey((k) => k + 1), []);

  const setProjectId = useCallback((id: string | null) => {
    setPid(id);
    setProject(null);
    setContrast(null);
    const u = new URL(location.href);
    if (id) u.searchParams.set("p", id); else { u.searchParams.delete("p"); u.searchParams.delete("s"); }
    history.replaceState(null, "", u);
  }, []);

  const setStep = useCallback((s: StepKey) => {
    setStepState(s);
    const u = new URL(location.href);
    u.searchParams.set("s", s);
    history.replaceState(null, "", u);
  }, []);

  // poll the project + jobs
  useEffect(() => {
    if (!pid) return;
    let alive = true;
    const tick = async () => {
      try {
        const p = await api.get<ProjectMeta>(`/api/projects/${pid}`);
        if (!alive) return;
        setProject(p);
        setJobs(p.jobs || []);
        const running = (p.jobs || []).filter((j) => j.status === "running" || j.status === "queued").length;
        if (prevRunning.current > 0 && running < prevRunning.current) setRefreshKey((k) => k + 1);
        prevRunning.current = running;
      } catch {
        if (alive) setProjectId(null);
      }
    };
    tick();
    const t = window.setInterval(tick, 1200);
    return () => { alive = false; clearInterval(t); };
  }, [pid, refreshKey, setProjectId]);

  const runStep = useCallback(async (s: string, body?: any) => {
    if (!pid) return;
    await api.post(`/api/projects/${pid}/run/${s}`, body || {});
    prevRunning.current += 1;
    refresh();
  }, [pid, refresh]);

  const setHighlight = useCallback((h: Highlight | null) => {
    setHighlightState(h);
    window.clearTimeout(hlTimer.current);
    if (h) hlTimer.current = window.setTimeout(() => setHighlightState(null), 15000);
  }, []);

  const isHl = useCallback((kind: string, id: string) => !!highlight && highlight.kind === kind && highlight.ids.includes(id), [highlight]);

  const askSidekick = useCallback((q: string) => { setSidekickOpen(true); setPrompt({ text: q, ts: Date.now() }); }, []);

  const value = useMemo<Ctx>(() => ({
    project, setProjectId, step, setStep, contrast, setContrast, jobs, refreshKey, refresh, runStep,
    highlight, setHighlight, isHl, gene, openGene: setGene, askSidekick, sidekickPrompt, sidekickOpen, setSidekickOpen,
    settingsOpen, setSettingsOpen,
  }), [project, setProjectId, step, setStep, contrast, jobs, refreshKey, refresh, runStep, highlight, setHighlight, isHl, gene,
    askSidekick, sidekickPrompt, sidekickOpen, settingsOpen]);

  return <C.Provider value={value}>{children}</C.Provider>;
}

/** Load a JSON resource for the current project; reloads on refresh. */
export function useResource<T = any>(path: string | null, deps: any[] = []) {
  const { project, refreshKey } = useApp();
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const pid = project?.id;
  useEffect(() => {
    if (!pid || !path) return;
    let alive = true;
    setLoading(true);
    api.get<T>(`/api/projects/${pid}${path}`)
      .then((d) => { if (alive) { setData(d); setError(null); } })
      .catch((e) => { if (alive) { setError(e.message); setData(null); } })
      .finally(() => alive && setLoading(false));
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pid, path, refreshKey, ...deps]);
  return { data, error, loading, setData };
}
