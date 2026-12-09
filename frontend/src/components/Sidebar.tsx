import { Check, ChevronLeft, Dna, FileText, FlaskConical, Layers, Lightbulb, Stethoscope, Upload, BarChart3, Settings, Loader2 } from "lucide-react";
import type { StepKey } from "../api";
import { useApp } from "../store";
import { cx } from "./ui";

export const STEPS: { key: StepKey; n: number; label: string; sub: string; icon: any }[] = [
  { key: "upload", n: 1, label: "Upload", sub: "Counts + sample sheet", icon: Upload },
  { key: "qc", n: 2, label: "Sample doctor", sub: "Quality, swaps, batches", icon: Stethoscope },
  { key: "deconvolution", n: 3, label: "Cell types", sub: "What's in each sample", icon: Layers },
  { key: "de", n: 4, label: "DESeq2", sub: "What changed", icon: BarChart3 },
  { key: "why", n: 5, label: "Why", sub: "Pathways and stories", icon: Lightbulb },
  { key: "virtual_lab", n: 6, label: "Virtual lab", sub: "Experiments to try", icon: FlaskConical },
  { key: "report", n: 7, label: "Report", sub: "Share with the lab", icon: FileText },
];

export function Sidebar() {
  const { project, step, setStep, setProjectId, jobs, setSettingsOpen } = useApp();
  if (!project) return null;
  return (
    <aside className="flex w-[248px] shrink-0 flex-col border-r border-slate-200/80 bg-white">
      <div className="flex items-center gap-2.5 px-5 pt-5 pb-4">
        <div className="grid h-8 w-8 place-items-center rounded-xl bg-indigo-600 text-white shadow-sm shadow-indigo-600/30"><Dna className="h-4.5 w-4.5" /></div>
        <div className="font-semibold tracking-tight text-[16px]">GeneJar</div>
      </div>
      <button onClick={() => setProjectId(null)} className="mx-3 mb-3 flex items-center gap-1.5 rounded-lg px-2 py-1.5 text-left text-xs text-slate-500 hover:bg-slate-50">
        <ChevronLeft className="h-3.5 w-3.5" /> All studies
      </button>
      <div className="mx-5 mb-4">
        <div className="text-[13px] font-semibold leading-snug text-slate-900 line-clamp-2">{project.name}</div>
        <div className="mt-0.5 text-[11px] text-slate-400">{project.species === "mouse" ? "Mouse" : "Human"} · {project.settings.excluded.length} excluded</div>
      </div>
      <nav className="flex-1 space-y-0.5 px-3">
        {STEPS.map((s) => {
          const st = project.steps[s.key]?.status;
          const running = jobs.some((j) => (j.kind === s.key || (j.kind === "all" && s.key !== "upload" && s.key !== "report")) && (j.status === "running" || j.status === "queued")) && st !== "done";
          const active = step === s.key;
          const Icon = s.icon;
          return (
            <button key={s.key} onClick={() => setStep(s.key)}
              className={cx("group flex w-full items-center gap-3 rounded-xl px-2.5 py-2 text-left transition-colors", active ? "bg-indigo-50" : "hover:bg-slate-50")}>
              <div className={cx("grid h-8 w-8 shrink-0 place-items-center rounded-lg border text-xs font-semibold transition-colors",
                st === "done" ? "border-emerald-200 bg-emerald-50 text-emerald-600" : st === "stale" ? "border-amber-200 bg-amber-50 text-amber-600" :
                  active ? "border-indigo-200 bg-white text-indigo-600" : "border-slate-200 bg-white text-slate-400")}>
                {running ? <Loader2 className="h-4 w-4 animate-spin" /> : st === "done" ? <Check className="h-4 w-4" /> : <Icon className="h-4 w-4" />}
              </div>
              <div className="min-w-0">
                <div className={cx("text-[13px] font-medium", active ? "text-indigo-900" : "text-slate-700")}>
                  <span className="text-slate-400 mr-1">{s.n}</span>{s.label}
                </div>
                <div className="truncate text-[11px] text-slate-400">{st === "stale" ? "Out of date: re-run" : s.sub}</div>
              </div>
            </button>
          );
        })}
      </nav>
      <div className="border-t border-slate-100 p-3">
        <button onClick={() => setSettingsOpen(true)} className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-[13px] text-slate-600 hover:bg-slate-50">
          <Settings className="h-4 w-4" /> Settings & AI
        </button>
      </div>
    </aside>
  );
}

export function JobBar() {
  const { jobs } = useApp();
  const active = jobs.filter((j) => j.status === "running" || j.status === "queued");
  const failed = jobs[0]?.status === "error" ? [jobs[0]] : [];
  if (!active.length && !failed.length) return null;
  return (
    <div className="space-y-2">
      {active.map((j) => (
        <div key={j.id} className="fade-in flex items-center gap-3 rounded-xl border border-indigo-100 bg-indigo-50/70 px-4 py-2.5">
          <Loader2 className="h-4 w-4 animate-spin text-indigo-600" />
          <div className="min-w-0 flex-1">
            <div className="flex justify-between text-[13px]"><span className="font-medium text-indigo-900">{j.label}</span><span className="text-indigo-700/70">{Math.round(j.progress * 100)}%</span></div>
            <div className="truncate text-xs text-indigo-700/80">{j.message}</div>
            <div className="mt-1.5 h-1 overflow-hidden rounded-full bg-indigo-100"><div className="h-full rounded-full bg-indigo-500 transition-all duration-700" style={{ width: `${Math.max(4, j.progress * 100)}%` }} /></div>
          </div>
        </div>
      ))}
      {!active.length && failed.map((j) => (
        <div key={j.id} className="rounded-xl border border-red-200 bg-red-50 px-4 py-2.5 text-[13px] text-red-800"><b>{j.label} failed:</b> {j.error}</div>
      ))}
    </div>
  );
}
