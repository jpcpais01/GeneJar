import { Download, FileCode2, FileSpreadsheet, FileText, Printer, RefreshCw, Table2 } from "lucide-react";
import { useRef, useState } from "react";
import { AskButton, Button, Card, CardHeader, Verdict } from "../components/ui";
import { useApp } from "../store";

export function Report() {
  const { project } = useApp();
  const frame = useRef<HTMLIFrameElement>(null);
  const [nonce, setNonce] = useState(0);
  const [loading, setLoading] = useState(true);
  if (!project) return null;
  const base = `/api/projects/${project.id}`;
  const ready = project.steps.de.status === "done" || project.steps.de.status === "stale";
  const src = `${base}/report.html${nonce ? `?rebuild=true&n=${nonce}` : ""}`;

  if (!ready) {
    return <Verdict tone="neutral" title="The report fills in as you go.">Run at least the gene-changes step and the report will be ready to preview and download here.</Verdict>;
  }
  const files = [
    { icon: <FileText className="h-5 w-5" />, title: "Report (HTML)", desc: "One self-contained file. Opens in any browser, prints to PDF.", href: `${base}/report.html?download=true` },
    { icon: <FileSpreadsheet className="h-5 w-5" />, title: "All results (Excel)", desc: "Every comparison, pathways, cell mix and sample verdicts, one sheet each.", href: `${base}/export.xlsx` },
    { icon: <FileCode2 className="h-5 w-5" />, title: "Reproduce in R", desc: "A DESeq2 + clusterProfiler script that redoes the analysis with your exact choices.", href: `${base}/reproduce.R` },
    { icon: <Table2 className="h-5 w-5" />, title: "Clean count table", desc: "Counts after gene-name repair and duplicate merging.", href: `${base}/counts.csv` },
    { icon: <Table2 className="h-5 w-5" />, title: "Sample sheet", desc: "With any label fixes you made in the sample doctor.", href: `${base}/samples.csv` },
  ];
  return (
    <div className="fade-in">
      <Verdict tone="good" title="Your report is ready to share."
        actions={<>
          <Button variant="primary" icon={<Printer className="h-4 w-4" />} onClick={() => frame.current?.contentWindow?.print()}>Print or save as PDF</Button>
          <Button icon={<RefreshCw className="h-4 w-4" />} onClick={() => { setLoading(true); setNonce(Date.now()); }}>Rebuild</Button>
          <AskButton q="Write a short email to the wet-lab team summarizing the key findings and the next experiment, in plain language." label="Draft an email with the sidekick" />
        </>}>
        Written for people who were not in the analysis: what was checked, what was found, how sure we are, and what to try next. Every number links back to the method used.
      </Verdict>
      <div className="mt-6 grid grid-cols-1 xl:grid-cols-[1fr_300px] gap-5">
        <Card className="overflow-hidden">
          <div className="relative">
            {loading && <div className="absolute inset-0 flex items-center justify-center bg-white/70 text-sm text-slate-500">Building the report…</div>}
            <iframe ref={frame} key={src} src={src} onLoad={() => setLoading(false)} title="Report preview" className="h-[78vh] w-full bg-white" />
          </div>
        </Card>
        <div className="space-y-3">
          <Card>
            <CardHeader title="Downloads" />
            <div className="px-3 pb-3 space-y-1">
              {files.map((f) => (
                <a key={f.title} href={f.href} className="group flex items-start gap-3 rounded-xl px-2.5 py-2.5 hover:bg-slate-50">
                  <div className="rounded-lg bg-indigo-50 p-2 text-indigo-600">{f.icon}</div>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-1.5 text-sm font-semibold text-slate-800">{f.title}<Download className="h-3.5 w-3.5 text-slate-300 group-hover:text-indigo-500" /></div>
                    <div className="text-xs text-slate-500 leading-snug">{f.desc}</div>
                  </div>
                </a>
              ))}
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
}
