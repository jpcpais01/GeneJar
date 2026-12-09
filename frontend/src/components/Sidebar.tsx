import { Check, ChevronLeft, Dna, FileText, FlaskConical, Layers, Lightbulb, Stethoscope, Upload, BarChart3, Settings, Loader2 } from "lucide-react";
import type { StepKey } from "../api";
import { useApp } from "../store";
import { cx } from "./ui";

export const STEPS: { key: StepKey; n: number; label: string; sub: string; icon: any }[] = [
  { key: "upload", n: 1, label: "Upload", sub: "counts + sample sheet", icon: Upload },
  { key: "qc", n: 2, label: "Sample doctor", sub: "qc · swaps · batches", icon: Stethoscope },
  { key: "deconvolution", n: 3, label: "Cell types", sub: "cell mix per sample", icon: Layers },
  { key: "de", n: 4, label: "DESeq2", sub: "differential expression", icon: BarChart3 },
  { key: "why", n: 5, label: "Why", sub: "pathways · stories", icon: Lightbulb },
  { key: "virtual_lab", n: 6, label: "Virtual lab", sub: "ranked experiments", icon: FlaskConical },
  { key: "report", n: 7, label: "Report", sub: "share with the lab", icon: FileText },
];

export function Sidebar() {
  const { project, step, setStep, setProjectId, jobs, setSettingsOpen } = useApp();
  if (!project) return null;
  const done = STEPS.filter((s) => project.steps[s.key]?.status === "done").length;
  return (
    <aside className="flex w-[244px] shrink-0 flex-col bg-[#0b1416] text-slate-300">
      <div className="flex items-center gap-2.5 px-5 pt-5 pb-4">
        <div className="grid h-8 w-8 place-items-center rounded-lg bg-indigo-500/15 text-indigo-300 ring-1 ring-indigo-400/30"><Dna className="h-4.5 w-4.5" /></div>
        <div className="font-mono text-[15px] font-semibold tracking-tight text-white">gene<span className="text-indigo-300">jar</span></div>
      </div>
      <button onClick={() => setProjectId(null)} className="mx-3 mb-2 flex items-center gap-1.5 rounded-md px-2 py-1.5 text-left font-mono text-[11px] text-slate-500 hover:bg-white/5 hover:text-slate-300">
        <ChevronLeft className="h-3.5 w-3.5" /> all studies
      </button>
      <div className="mx-5 mb-4 border-b border-white/10 pb-4">
        <div className="text-[13px] font-semibold leading-snug text-white line-clamp-2">{project.name}</div>
        <div className="mt-1.5 flex items-center gap-2 font-mono text-[10.5px] text-slate-500">
          <span>{project.species === "mouse" ? "mouse" : "human"}</span><span>·</span><span>{project.settings.excluded.length} excluded</span><span>·</span><span className="text-indigo-300">{done}/7</span>
        </div>
      </div>
      <nav className="flex-1 space-y-px px-3">
        {STEPS.map((s) => {
          const st = project.steps[s.key]?.status;
          const running = jobs.some((j) => (j.kind === s.key || (j.kind === "all" && s.key !== "upload" && s.key !== "report")) && (j.status === "running" || j.status === "queued")) && st !== "done";
          const active = step === s.key;
          return (
            <button key={s.key} onClick={() => setStep(s.key)}
              className={cx("group relative flex w-full items-center gap-3 rounded-md px-2.5 py-2 text-left transition-colors", active ? "bg-white/[.07]" : "hover:bg-white/[.04]")}>
              {active && <span className="absolute inset-y-1.5 left-0 w-[2px] rounded bg-indigo-400" />}
              <span className={cx("font-mono text-[11px] tnum", active ? "text-indigo-300" : "text-slate-600")}>{String(s.n).padStart(2, "0")}</span>
              <div className="min-w-0 flex-1">
                <div className={cx("text-[13px] font-medium", active ? "text-white" : "text-slate-300")}>{s.label}</div>
                <div className={cx("truncate font-mono text-[10.5px]", st === "stale" ? "text-amber-400/90" : "text-slate-500")}>{st === "stale" ? "out of date" : s.sub}</div>
              </div>
              <span className="shrink-0">
                {running ? <Loader2 className="h-3.5 w-3.5 animate-spin text-indigo-300" />
                  : st === "done" ? <Check className="h-3.5 w-3.5 text-emerald-400" />
                  : st === "stale" ? <span className="block h-1.5 w-1.5 rounded-full bg-amber-400" />
                  : <span className="block h-1.5 w-1.5 rounded-full bg-slate-700" />}
              </span>
            </button>
          );
        })}
      </nav>
      <div className="border-t border-white/10 p-3">
        <button onClick={() => setSettingsOpen(true)} className="flex w-full items-center gap-2 rounded-md px-2.5 py-2 font-mono text-[12px] text-slate-400 hover:bg-white/5 hover:text-slate-200">
          <Settings className="h-4 w-4" /> settings &amp; ai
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
        <div key={j.id} className="fade-in flex items-center gap-3 rounded-lg border border-indigo-200 bg-indigo-50/70 px-4 py-2.5">
          <Loader2 className="h-4 w-4 animate-spin text-indigo-600" />
          <div className="min-w-0 flex-1">
            <div className="flex justify-between text-[13px]"><span className="font-medium text-indigo-900">{j.label}</span><span className="font-mono text-indigo-700/70 tnum">{Math.round(j.progress * 100)}%</span></div>
            <div className="truncate font-mono text-[11px] text-indigo-700/80">› {j.message}</div>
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
