import { ArrowRight, Dna, FlaskConical, Plus, Sparkles, Trash2, Stethoscope, Layers, Lightbulb } from "lucide-react";
import { useEffect, useState } from "react";
import { api, type ProjectMeta } from "../api";
import { Button, Card, Spinner } from "../components/ui";
import { useApp } from "../store";

export function Home() {
  const { setProjectId, setStep, setSettingsOpen } = useApp();
  const [list, setList] = useState<ProjectMeta[] | null>(null);
  const [name, setName] = useState("");
  const [desc, setDesc] = useState("");
  const [busy, setBusy] = useState(false);
  const load = () => api.get<ProjectMeta[]>("/api/projects").then(setList);
  useEffect(() => { load(); }, []);

  const create = async () => {
    setBusy(true);
    const p = await api.post<ProjectMeta>("/api/projects", { name: name || "New study", description: desc });
    setStep("upload"); setProjectId(p.id);
  };
  const demo = async () => {
    setBusy(true);
    const p = await api.post<ProjectMeta>("/api/projects/demo");
    setStep("upload"); setProjectId(p.id);
  };
  return (
    <div className="h-full overflow-y-auto scroll-thin">
      <div className="mx-auto max-w-5xl px-8 py-14">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="grid h-11 w-11 place-items-center rounded-2xl bg-indigo-600 text-white shadow-lg shadow-indigo-600/30"><Dna className="h-6 w-6" /></div>
            <div className="text-2xl font-semibold tracking-tight">GeneJar</div>
          </div>
          <Button variant="ghost" onClick={() => setSettingsOpen(true)}>Settings & AI</Button>
        </div>
        <h1 className="mt-12 max-w-3xl text-[42px] font-semibold leading-[1.1] tracking-tight text-balance">
          From raw counts to <span className="bg-gradient-to-r from-indigo-600 to-violet-600 bg-clip-text text-transparent">answers the lab can act on.</span>
        </h1>
        <p className="mt-4 max-w-2xl text-[17px] leading-relaxed text-slate-500">
          Upload a count matrix and a sample sheet. GeneJar checks every sample, finds hidden traps, runs DESeq2 on every
          sensible comparison, explains why genes changed, and proposes the bench experiments most likely to matter,
          with an AI sidekick that knows the whole project.
        </p>
        <div className="mt-8 grid grid-cols-4 gap-3 text-[13px]">
          {[[Stethoscope, "Sample doctor", "Swaps, outliers, contamination, batch traps"], [Layers, "Cell types", "Separates composition from regulation"],
            [Lightbulb, "Why layer", "Pathways turned into grounded stories"], [FlaskConical, "Virtual lab", "Ranks knockdowns to try first"]].map(([I, t, d]: any) => (
            <div key={t} className="rounded-2xl border border-slate-200 bg-white p-4"><I className="h-5 w-5 text-indigo-600" /><div className="mt-2 font-semibold">{t}</div><div className="mt-0.5 text-slate-500">{d}</div></div>
          ))}
        </div>

        <div className="mt-10 grid grid-cols-5 gap-5">
          <Card className="col-span-3 p-6">
            <div className="text-[15px] font-semibold">Start a new study</div>
            <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Study name, e.g. 'Liver fibrosis, drug X'" className="mt-4 h-10 w-full rounded-xl border border-slate-200 px-3 text-sm outline-none focus:border-indigo-300 focus:ring-4 focus:ring-indigo-50" />
            <textarea value={desc} onChange={(e) => setDesc(e.target.value)} rows={2} placeholder="One or two sentences about the experiment (helps the AI explain results)" className="mt-2 w-full rounded-xl border border-slate-200 px-3 py-2 text-sm outline-none focus:border-indigo-300 focus:ring-4 focus:ring-indigo-50" />
            <Button variant="primary" className="mt-3" onClick={create} disabled={busy} icon={<Plus className="h-4 w-4" />}>Create study</Button>
          </Card>
          <Card className="col-span-2 flex flex-col justify-between bg-gradient-to-br from-indigo-600 to-violet-600 p-6 text-white border-0">
            <div>
              <Sparkles className="h-5 w-5 text-indigo-200" />
              <div className="mt-2 text-[15px] font-semibold">Try the demo study</div>
              <p className="mt-1 text-[13px] leading-relaxed text-indigo-100">40 colon explants: colitis vs healthy, drug vs vehicle. Hidden inside: a sample swap, a degraded library, blood contamination, a processing-day batch effect and Excel-damaged gene names.</p>
            </div>
            <Button className="mt-4 self-start !bg-white !text-indigo-700 hover:!bg-indigo-50" onClick={demo} disabled={busy} icon={busy ? <Spinner /> : <ArrowRight className="h-4 w-4" />}>Open demo</Button>
          </Card>
        </div>

        <div className="mt-10">
          <div className="mb-3 text-[13px] font-semibold uppercase tracking-wider text-slate-400">Your studies</div>
          {!list ? <Spinner /> : list.length === 0 ? <div className="text-sm text-slate-400">None yet.</div> : (
            <div className="grid grid-cols-2 gap-3">
              {list.map((p) => {
                const done = Object.values(p.steps).filter((s) => s.status === "done").length;
                return (
                  <Card key={p.id} className="group flex cursor-pointer items-center justify-between p-4 hover:border-indigo-200">
                    <div className="min-w-0 flex-1" onClick={() => setProjectId(p.id)}>
                      <div className="truncate font-medium">{p.name}</div>
                      <div className="mt-1 flex items-center gap-2 text-xs text-slate-400">
                        <div className="h-1.5 w-24 overflow-hidden rounded-full bg-slate-100"><div className="h-full bg-indigo-500" style={{ width: `${(done / 7) * 100}%` }} /></div>
                        {done}/7 steps · {new Date(p.updated * 1000).toLocaleDateString()}
                      </div>
                    </div>
                    <button title="Delete" onClick={async () => { if (confirm(`Delete "${p.name}"?`)) { await api.del(`/api/projects/${p.id}`); load(); } }} className="ml-3 rounded-lg p-1.5 text-slate-300 opacity-0 hover:bg-red-50 hover:text-red-500 group-hover:opacity-100"><Trash2 className="h-4 w-4" /></button>
                  </Card>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
