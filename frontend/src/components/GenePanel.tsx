import { ExternalLink, FlaskConical, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { api, fmt } from "../api";
import { useApp } from "../store";
import { Chart, COLORS, axis } from "./Chart";
import { AskButton, Button, Pill, Spinner } from "./ui";

export function GenePanel() {
  const { gene, openGene, project, refreshKey } = useApp();
  const [data, setData] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const [group, setGroup] = useState<string | null>(null);
  const [sim, setSim] = useState<any>(null);
  const [simLoading, setSimLoading] = useState(false);

  useEffect(() => {
    if (!gene || !project) return;
    setData(null); setErr(null); setSim(null);
    api.get(`/api/projects/${project.id}/genes/${encodeURIComponent(gene)}`).then(setData).catch((e) => setErr(e.message));
  }, [gene, project?.id, refreshKey]);

  const cols = useMemo(() => {
    if (!data) return [];
    const skip = new Set(["id", "norm", "log2", "excluded"]);
    return Object.keys(data.samples[0] || {}).filter((k) => !skip.has(k));
  }, [data]);
  const by = group && cols.includes(group) ? group : cols.find((c) => ["condition", "group", "treatment"].includes(c.toLowerCase())) || cols[0];

  const option = useMemo(() => {
    if (!data || !by) return null;
    const second = cols.find((c) => c !== by && ["treatment", "condition", "group"].includes(c.toLowerCase()));
    const keyOf = (s: any) => second ? `${s[by]} · ${s[second]}` : String(s[by]);
    const cats = Array.from(new Set(data.samples.map(keyOf))).sort() as string[];
    const series = cats.map((cat, i) => ({
      type: "scatter", name: cat, symbolSize: 9,
      itemStyle: { color: COLORS.series[i % 8], opacity: 0.85, borderColor: "#fff", borderWidth: 1 },
      data: data.samples.filter((s: any) => keyOf(s) === cat).map((s: any) => ({
        value: [cats.indexOf(cat) + (Math.random() - 0.5) * 0.35, s.log2], name: s.id,
        itemStyle: s.excluded ? { color: "#fff", borderColor: "#94a3b8", borderWidth: 1.5 } : undefined,
      })),
    }));
    return {
      grid: { left: 48, right: 12, top: 16, bottom: 64 },
      tooltip: { ...({} as any), formatter: (p: any) => `<b>${p.data.name}</b><br/>log2 normalized: ${p.data.value[1].toFixed(2)}` },
      xAxis: axis(undefined, { type: "value", min: -1, max: cats.length, interval: 1, splitLine: { show: false },
        axisLabel: { formatter: (v: number) => (Number.isInteger(v) && cats[v] ? cats[v].replace(" · ", "\n") : ""), color: COLORS.mute, fontSize: 11 } }),
      yAxis: axis("log2 expression", { type: "value", nameGap: 32, scale: true }),
      series,
    };
  }, [data, by, cols]);

  if (!gene) return null;
  const simulate = async (mode: string) => {
    if (!project) return;
    setSimLoading(true);
    try { setSim(await api.post(`/api/projects/${project.id}/virtual-lab/simulate`, { gene: data?.gene || gene, mode })); }
    catch (e: any) { setSim({ error: e.message }); }
    setSimLoading(false);
  };
  const ctx = data?.context;
  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-slate-900/10 backdrop-blur-[1px]" onClick={() => openGene(null)}>
      <div className="fade-in h-full w-[520px] overflow-y-auto scroll-thin border-l border-slate-200 bg-white shadow-2xl" onClick={(e) => e.stopPropagation()}>
        <div className="sticky top-0 z-10 flex items-start justify-between border-b border-slate-100 bg-white/95 px-6 py-4 backdrop-blur">
          <div>
            <div className="font-mono text-xl font-semibold">{data?.gene || gene}</div>
            <div className="text-sm text-slate-500">{ctx?.name || (err ? "" : "Loading…")}</div>
          </div>
          <button onClick={() => openGene(null)} className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100"><X className="h-5 w-5" /></button>
        </div>
        {err && <div className="m-6 rounded-xl bg-red-50 p-4 text-sm text-red-700">{err}</div>}
        {!data && !err && <div className="p-10 text-center"><Spinner className="mx-auto h-6 w-6 text-slate-400" /></div>}
        {data && (
          <div className="space-y-6 px-6 py-5">
            <div className="flex flex-wrap gap-2 text-xs">
              {ctx?.location && <Pill>{ctx.location}</Pill>}
              {ctx?.type && <Pill>{ctx.type}</Pill>}
              {data.composition?.length > 0 && <Pill color="amber">tracks {data.composition.join(", ")}</Pill>}
              <a className="inline-flex items-center gap-1 text-indigo-600 hover:underline" href={ctx?.genecards} target="_blank" rel="noreferrer">GeneCards <ExternalLink className="h-3 w-3" /></a>
              <a className="inline-flex items-center gap-1 text-indigo-600 hover:underline" href={ctx?.ncbi} target="_blank" rel="noreferrer">NCBI <ExternalLink className="h-3 w-3" /></a>
            </div>
            <div>
              <div className="mb-1 flex items-center justify-between">
                <div className="text-[13px] font-semibold text-slate-700">Expression in every sample</div>
                <select className="rounded-lg border border-slate-200 px-2 py-1 text-xs" value={by} onChange={(e) => setGroup(e.target.value)}>
                  {cols.map((c) => <option key={c}>{c}</option>)}
                </select>
              </div>
              {option && <Chart option={option} height={260} />}
              <div className="text-[11px] text-slate-400">Hollow dots are excluded samples.</div>
            </div>
            {data.de.length > 0 && (
              <div>
                <div className="mb-2 text-[13px] font-semibold text-slate-700">In each comparison</div>
                <div className="space-y-1.5">
                  {data.de.map((d: any) => (
                    <div key={d.contrast} className="flex items-center gap-3 text-[13px]">
                      <div className="w-48 truncate text-slate-600" title={d.label}>{d.label}</div>
                      <div className="relative h-4 flex-1 rounded bg-slate-50">
                        <div className="absolute top-0 bottom-0 left-1/2 w-px bg-slate-300" />
                        <div className="absolute top-0.5 bottom-0.5 rounded" style={{
                          background: d.significant ? (d.log2FC > 0 ? COLORS.up : COLORS.down) : "#cbd5e1",
                          left: d.log2FC >= 0 ? "50%" : `${50 - Math.min(50, Math.abs(d.log2FC) * 10)}%`, width: `${Math.min(50, Math.abs(d.log2FC) * 10)}%` }} />
                      </div>
                      <div className="w-24 text-right font-mono text-xs">{fmt.fold(d.log2FC)}</div>
                      <div className="w-16 text-right text-[11px] text-slate-400">{fmt.p(d.padj)}</div>
                    </div>
                  ))}
                </div>
              </div>
            )}
            <div className="rounded-xl border border-slate-200 p-4">
              <div className="flex items-center justify-between">
                <div className="text-[13px] font-semibold text-slate-700">Virtual knockdown</div>
                <div className="flex gap-2">
                  <Button size="sm" icon={<FlaskConical className="h-3.5 w-3.5" />} onClick={() => simulate("knockdown")} disabled={simLoading}>Knock down</Button>
                  <Button size="sm" onClick={() => simulate("activation")} disabled={simLoading}>Boost</Button>
                </div>
              </div>
              {simLoading && <div className="mt-3"><Spinner /></div>}
              {sim && (sim.error ? <div className="mt-3 text-sm text-amber-700">{sim.error}</div> : (
                <div className="mt-3 text-sm text-slate-600">
                  <p>{sim.plain}</p>
                  <div className="mt-2 flex flex-wrap gap-1">{Object.entries(sim.top_toward).slice(0, 10).map(([g, v]: any) => <span key={g} className="rounded bg-emerald-50 px-1.5 py-0.5 font-mono text-[11px] text-emerald-700">{g} {v > 0 ? "↑" : "↓"}</span>)}</div>
                </div>))}
              {!sim && !simLoading && <p className="mt-1 text-xs text-slate-400">Predict how the disease signature would respond (co-expression engine, needs DESeq2 results).</p>}
            </div>
            {ctx?.sets?.length > 0 && (
              <div>
                <div className="mb-2 text-[13px] font-semibold text-slate-700">Known roles (pathways it belongs to)</div>
                <div className="space-y-1">
                  {ctx.sets.map((s: any) => (
                    <a key={s.id} href={s.link} target="_blank" rel="noreferrer" className="flex items-center justify-between rounded-lg px-2 py-1 text-[13px] hover:bg-slate-50">
                      <span className="truncate text-slate-700">{s.pretty}</span><span className="ml-2 shrink-0 text-[11px] text-slate-400">{s.library}</span>
                    </a>
                  ))}
                </div>
              </div>
            )}
            {ctx?.regulated_by?.length > 0 && (
              <div className="text-[13px] text-slate-600"><span className="font-semibold text-slate-700">Known regulators (GTRD): </span>{ctx.regulated_by.slice(0, 12).join(", ")}</div>
            )}
            <AskButton q={`Tell me about ${data.gene} in this study: what it does, how it changes in each comparison, and whether it's worth following up.`} label={`Ask about ${data.gene}`} />
          </div>
        )}
      </div>
    </div>
  );
}
