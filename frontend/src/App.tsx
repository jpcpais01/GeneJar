import { PlayCircle } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { GenePanel } from "./components/GenePanel";
import { Settings } from "./components/Settings";
import { JobBar, STEPS, Sidebar } from "./components/Sidebar";
import { Sidekick } from "./components/Sidekick";
import { Button, cx } from "./components/ui";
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

/** Sticky "on this page" bar built from the page's <Section>s, with the current one highlighted. */
function PageNav({ root, deps }: { root: React.RefObject<HTMLElement | null>; deps: any[] }) {
  const [items, setItems] = useState<{ id: string; title: string }[]>([]);
  const [active, setActive] = useState<string | null>(null);
  useEffect(() => {
    const el = root.current;
    if (!el) return;
    const collect = () => {
      const secs = Array.from(el.querySelectorAll<HTMLElement>("section[data-nav]"));
      setItems((prev) => {
        const next = secs.map((x) => ({ id: x.id, title: x.dataset.nav || "" }));
        return JSON.stringify(prev) === JSON.stringify(next) ? prev : next;
      });
    };
    collect();
    const mo = new MutationObserver(collect);
    mo.observe(el, { childList: true, subtree: true });
    const onScroll = () => {
      const secs = Array.from(el.querySelectorAll<HTMLElement>("section[data-nav]"));
      let cur: string | null = null;
      for (const x of secs) if (x.getBoundingClientRect().top < 160) cur = x.id;
      setActive(cur);
    };
    el.addEventListener("scroll", onScroll, { passive: true });
    return () => { mo.disconnect(); el.removeEventListener("scroll", onScroll); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  if (items.length < 2) return null;
  return (
    <div className="flex items-center gap-1 overflow-x-auto scroll-thin">
      <button onClick={() => root.current?.scrollTo({ top: 0, behavior: "smooth" })}
        className={cx("shrink-0 rounded-md px-2 py-1 font-mono text-[11px]", !active ? "bg-slate-900 text-white" : "text-slate-500 hover:bg-slate-100")}>summary</button>
      {items.map((it) => (
        <button key={it.id} onClick={() => document.getElementById(it.id)?.scrollIntoView({ behavior: "smooth" })}
          className={cx("shrink-0 rounded-md px-2 py-1 font-mono text-[11px] lowercase", active === it.id ? "bg-slate-900 text-white" : "text-slate-500 hover:bg-slate-100")}>{it.title}</button>
      ))}
    </div>
  );
}

export function App() {
  const { project, step, runStep, jobs } = useApp();
  const mainRef = useRef<HTMLElement>(null);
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
      <main ref={mainRef} className="canvas min-w-0 flex-1 overflow-y-auto scroll-thin">
        <header className="sticky top-0 z-20 border-b border-slate-200/80 bg-white/85 backdrop-blur">
          <div className="mx-auto flex max-w-[1280px] items-center justify-between gap-6 px-8 pt-5 pb-3">
            <div className="min-w-0">
              <div className="font-mono text-[11px] text-slate-400"><span className="text-indigo-600">{String(meta.n).padStart(2, "0")}</span> / 07 · {project.name}</div>
              <h1 className="mt-0.5 text-[22px] font-semibold tracking-tight text-slate-900">{meta.label}</h1>
            </div>
            {canRunAll && !busy && (
              <Button variant="secondary" size="sm" icon={<PlayCircle className="h-4 w-4" />} onClick={() => runStep("all")} title="Run every remaining step with the current settings">Run remaining steps</Button>
            )}
          </div>
          <div className="mx-auto max-w-[1280px] px-8 pb-2"><PageNav root={mainRef} deps={[step, project.id]} /></div>
        </header>
        <div className="mx-auto max-w-[1280px] px-8 pb-24 pt-6">
          <p className="mb-5 max-w-3xl text-[14px] text-slate-500">{INTRO[step]}</p>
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
