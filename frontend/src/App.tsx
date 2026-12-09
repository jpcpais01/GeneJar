import { PlayCircle } from "lucide-react";
import { GenePanel } from "./components/GenePanel";
import { Settings } from "./components/Settings";
import { JobBar, STEPS, Sidebar } from "./components/Sidebar";
import { Sidekick } from "./components/Sidekick";
import { Button } from "./components/ui";
import { CellTypes } from "./steps/CellTypes";
import { DE } from "./steps/DE";
import { Doctor } from "./steps/Doctor";
import { Home } from "./steps/Home";
import { Report } from "./steps/Report";
import { Upload } from "./steps/Upload";
import { VirtualLab } from "./steps/VirtualLab";
import { Why } from "./steps/Why";
import { useApp } from "./store";

const PAGES = { upload: Upload, qc: Doctor, deconvolution: CellTypes, de: DE, why: Why, virtual_lab: VirtualLab, report: Report };

const INTRO: Record<string, string> = {
  upload: "Bring your count table and sample sheet. GeneJar checks them before anything else runs.",
  qc: "A check-up for every sample: quality, mix-ups, contamination and hidden batch effects.",
  deconvolution: "Estimates the cell mix in each sample, so a change in cells isn't mistaken for a change in genes.",
  de: "DESeq2 on every sensible comparison, corrected for what the sample doctor found.",
  why: "Turns gene lists into biology: pathway themes plus short, fact-checked stories.",
  virtual_lab: "Predicts which single-gene experiment would push the disease state back toward healthy.",
  report: "A plain-language summary for the whole lab, plus every file you need to reproduce it.",
};

export function App() {
  const { project, step, runStep, jobs } = useApp();
  if (!project) {
    return <><Home /><Settings /></>;
  }
  const Page = PAGES[step] || Upload;
  const meta = STEPS.find((s) => s.key === step)!;
  const busy = jobs.some((j) => j.status === "running" || j.status === "queued");
  const canRunAll = project.steps.qc.status !== "todo" && Object.entries(project.steps).some(([k, s]) => k !== "upload" && k !== "report" && s.status !== "done");
  return (
    <div className="flex h-full">
      <Sidebar />
      <main className="min-w-0 flex-1 overflow-y-auto scroll-thin">
        <div className="mx-auto max-w-[1280px] px-8 pb-24 pt-7">
          <header className="mb-6 flex items-start justify-between gap-6">
            <div>
              <div className="text-xs font-semibold uppercase tracking-wider text-indigo-600">Step {meta.n} of 7</div>
              <h1 className="mt-1 text-[26px] font-semibold tracking-tight text-slate-900">{meta.label}</h1>
              <p className="mt-1 max-w-2xl text-[14px] text-slate-500">{INTRO[step]}</p>
            </div>
            {canRunAll && !busy && (
              <Button variant="secondary" icon={<PlayCircle className="h-4 w-4" />} onClick={() => runStep("all")} title="Run every remaining step with the current settings">Run all remaining steps</Button>
            )}
          </header>
          <div className="mb-5"><JobBar /></div>
          <Page />
        </div>
      </main>
      <Sidekick />
      <GenePanel />
      <Settings />
    </div>
  );
}
