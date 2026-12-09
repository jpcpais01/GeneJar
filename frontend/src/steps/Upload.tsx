import { AlertTriangle, ArrowRight, CheckCircle2, ChevronDown, FileSpreadsheet, Info, UploadCloud, Wrench, XCircle } from "lucide-react";
import { useState } from "react";
import { api, fmt } from "../api";
import { Button, Card, CardHeader, Pill, Section, Spinner, Stat, Verdict, cx, AskButton } from "../components/ui";
import { useApp, useResource } from "../store";

const ROLES = [
  ["biological", "Biology (groups to compare)"], ["pairing", "Donor / patient (pairs)"], ["technical", "Processing (batch, date, operator)"],
  ["sex", "Sex"], ["covariate", "Numeric covariate"], ["other", "Other / ignore"], ["id", "ID"], ["constant", "Same for all"],
];

function DropZone({ label, file, setFile, hint }: { label: string; file: File | null; setFile: (f: File) => void; hint: string }) {
  const [over, setOver] = useState(false);
  return (
    <label onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
      onDrop={(e) => { e.preventDefault(); setOver(false); if (e.dataTransfer.files[0]) setFile(e.dataTransfer.files[0]); }}
      className={cx("flex cursor-pointer flex-col items-center justify-center rounded-2xl border-2 border-dashed px-6 py-10 text-center transition-colors",
        over ? "border-indigo-400 bg-indigo-50" : file ? "border-emerald-300 bg-emerald-50/50" : "border-slate-200 hover:border-indigo-300 hover:bg-slate-50")}>
      <input type="file" className="hidden" accept=".csv,.tsv,.txt,.gz,.xlsx,.xls" onChange={(e) => e.target.files?.[0] && setFile(e.target.files[0])} />
      {file ? <FileSpreadsheet className="h-8 w-8 text-emerald-600" /> : <UploadCloud className="h-8 w-8 text-slate-400" />}
      <div className="mt-3 font-semibold">{file ? file.name : label}</div>
      <div className="mt-1 text-[13px] text-slate-500">{file ? `${(file.size / 1e6).toFixed(1)} MB` : hint}</div>
    </label>
  );
}

const SEV = {
  error: { icon: XCircle, color: "text-red-600", bg: "bg-red-50", label: "Needs attention" },
  warning: { icon: AlertTriangle, color: "text-amber-600", bg: "bg-amber-50", label: "Worth knowing" },
  fixed: { icon: Wrench, color: "text-emerald-600", bg: "bg-emerald-50", label: "Repaired automatically" },
  info: { icon: Info, color: "text-slate-500", bg: "bg-slate-50", label: "For information" },
} as const;

export function Upload() {
  const { project, refresh, setStep } = useApp();
  const { data, loading } = useResource<any>(project?.steps.upload.status === "done" ? "/upload" : null);
  const [counts, setCounts] = useState<File | null>(null);
  const [samples, setSamples] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [replace, setReplace] = useState(false);

  const submit = async () => {
    if (!counts || !samples || !project) return;
    setBusy(true); setErr(null);
    const f = new FormData(); f.append("counts", counts); f.append("samples", samples);
    try { await api.upload(`/api/projects/${project.id}/upload`, f); setReplace(false); refresh(); }
    catch (e: any) { setErr(e.message); }
    setBusy(false);
  };
  const setRole = async (name: string, role: string) => {
    await api.put(`/api/projects/${project!.id}/columns`, { roles: { [name]: role } }); refresh();
  };
  const setRef = async (name: string, ref: string) => {
    await api.put(`/api/projects/${project!.id}/columns`, { roles: {}, references: { [name]: ref } }); refresh();
  };

  if (!data || replace) {
    if (loading) return <Spinner />;
    return (
      <div className="space-y-5">
        <Verdict tone="info" title="Upload your two files">
          A <b>count matrix</b> (one row per gene, one column per sample: raw counts from featureCounts, HTSeq, STAR, or Salmon/tximport) and
          a <b>sample sheet</b> (one row per sample, with columns like condition, treatment, donor, date, operator). CSV, TSV or Excel.
        </Verdict>
        <div className="grid grid-cols-2 gap-4">
          <DropZone label="Count matrix" file={counts} setFile={setCounts} hint="genes × samples, raw read counts" />
          <DropZone label="Sample sheet" file={samples} setFile={setSamples} hint="one row per sample with its groups" />
        </div>
        {err && <div className="rounded-xl bg-red-50 px-4 py-3 text-sm text-red-700">{err}</div>}
        <div className="flex gap-2">
          <Button variant="primary" size="lg" disabled={!counts || !samples || busy} onClick={submit} icon={busy ? <Spinner /> : undefined}>{busy ? "Checking files…" : "Upload and check"}</Button>
          {replace && <Button size="lg" variant="ghost" onClick={() => setReplace(false)}>Cancel</Button>}
        </div>
        <p className="text-[13px] text-slate-400">Files stay on this computer. GeneJar repairs common problems (Excel-mangled gene names, outdated symbols, ID formats, mismatched sample names) and tells you what it did.</p>
      </div>
    );
  }

  const s = data.summary;
  const groups: Record<string, any[]> = { error: [], warning: [], fixed: [], info: [] };
  data.issues.forEach((i: any) => groups[i.severity]?.push(i));
  return (
    <div>
      <Verdict tone={s.n_errors ? "bad" : "good"} title={s.headline} actions={<>
        <Button variant="primary" onClick={() => setStep("qc")} icon={<ArrowRight className="h-4 w-4" />}>Continue to Sample doctor</Button>
        <Button onClick={() => setReplace(true)}>Replace files</Button>
        <AskButton q="Walk me through what GeneJar found in my uploaded files and whether my sample sheet is set up right for the comparisons I need." />
      </>}>
        {s.groups}
      </Verdict>
      <div className="mt-5 grid grid-cols-4 gap-3">
        <Stat label="Samples" value={s.n_samples} />
        <Stat label="Genes" value={fmt.n(s.n_genes)} hint={s.id_type === "ensembl" ? "from Ensembl IDs" : "gene symbols"} />
        <Stat label="Median reads" value={fmt.M(s.median_library)} hint={`range ${fmt.M(s.min_library)} – ${fmt.M(s.max_library)}`} />
        <Stat label="Species" value={s.species === "mouse" ? "Mouse" : "Human"} hint="detected from gene names" />
      </div>

      <Section title="What GeneJar checked">
        <div className="space-y-2">
          {(["error", "warning", "fixed", "info"] as const).flatMap((k) => groups[k].map((i) => {
            const S = SEV[k]; const Icon = S.icon;
            return (
              <Card key={i.id}>
                <button className="flex w-full items-start gap-3 px-4 py-3 text-left" onClick={() => setOpen(open === i.id ? null : i.id)}>
                  <div className={cx("mt-0.5 rounded-lg p-1.5", S.bg)}><Icon className={cx("h-4 w-4", S.color)} /></div>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2"><span className="font-medium text-[14px]">{i.title}</span><Pill color={k === "error" ? "red" : k === "warning" ? "amber" : k === "fixed" ? "green" : "slate"}>{S.label}</Pill></div>
                    <div className="mt-0.5 text-[13px] text-slate-500 leading-relaxed">{i.detail}</div>
                    {open === i.id && i.items?.length > 0 && (
                      <div className="mt-2 flex flex-wrap gap-1.5">{i.items.map((x: string) => <code key={x} className="rounded-md bg-slate-100 px-1.5 py-0.5 text-[12px]">{x}</code>)}
                        {i.n_items > i.items.length && <span className="text-xs text-slate-400">+{i.n_items - i.items.length} more</span>}</div>
                    )}
                  </div>
                  {i.items?.length > 0 && <ChevronDown className={cx("mt-1 h-4 w-4 text-slate-400 transition-transform", open === i.id && "rotate-180")} />}
                </button>
              </Card>
            );
          }))}
          {data.issues.length === 0 && <div className="flex items-center gap-2 text-sm text-emerald-700"><CheckCircle2 className="h-4 w-4" /> No issues found.</div>}
        </div>
      </Section>

      <Section title="Your sample sheet: what each column means">
        <Card>
          <CardHeader title="Column roles" subtitle="GeneJar guessed what each column is. Fix anything that's wrong: this decides which comparisons run and what gets corrected for." />
          <table className="w-full text-[13px]">
            <thead><tr className="border-y border-slate-100 text-left text-[11px] uppercase tracking-wider text-slate-400"><th className="px-5 py-2">Column</th><th>Role</th><th>Values</th><th>Baseline group</th></tr></thead>
            <tbody>
              {data.columns.map((c: any) => (
                <tr key={c.name} className="border-b border-slate-50">
                  <td className="px-5 py-2.5 font-medium">{c.name}</td>
                  <td><select value={c.role} onChange={(e) => setRole(c.name, e.target.value)} className="rounded-lg border border-slate-200 bg-white px-2 py-1 text-[13px]">
                    {ROLES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></td>
                  <td className="max-w-[340px] truncate text-slate-500">{c.kind === "numeric" ? "numbers" : Object.entries(c.counts).slice(0, 6).map(([k, v]) => `${k} (${v})`).join(", ")}{c.n_unique > 6 && c.kind !== "numeric" ? ` +${c.n_unique - 6}` : ""}</td>
                  <td>{c.role === "biological" ? <select value={c.reference} onChange={(e) => setRef(c.name, e.target.value)} className="rounded-lg border border-slate-200 bg-white px-2 py-1 text-[13px]">
                    {c.levels.map((l: string) => <option key={l}>{l}</option>)}</select> : <span className="text-slate-300">–</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      </Section>
    </div>
  );
}
