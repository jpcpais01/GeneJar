import { ArrowRight, Microscope, Upload as UploadIcon } from "lucide-react";
import { useMemo, useRef, useState } from "react";
import { api, fmt } from "../api";
import { Chart, COLORS, axis } from "../components/Chart";
import { AskButton, Button, Card, CardHeader, GeneChip, Pill, RunPrompt, Section, StaleBanner, Verdict, cx } from "../components/ui";
import { useApp, useResource } from "../store";

export function CellTypes() {
  const { project, setStep, isHl, refresh, highlight } = useApp();
  const st = project?.steps.deconvolution.status;
  const done = st === "done" || st === "stale";
  const { data } = useResource<any>(done ? "/deconvolution" : null);
  const { data: qc } = useResource<any>(done ? "/qc" : null);
  const { data: plan, setData: setPlan } = useResource<any>(done ? "/de/plan" : null);
  const [ct, setCt] = useState<string | null>(null);
  const [cmpIdx, setCmpIdx] = useState(0);
  const fileRef = useRef<HTMLInputElement>(null);
  const [refMsg, setRefMsg] = useState<string | null>(null);

  const meta: Record<string, Record<string, any>> = useMemo(() => {
    const m: Record<string, any> = {};
    (qc?.samples || []).forEach((s: any) => (m[s.id] = s.meta));
    return m;
  }, [qc]);

  const factor = data?.primary_factor;
  const sampleOrder: string[] = useMemo(() => {
    if (!data) return [];
    const ids = Object.keys(data.relative);
    return ids.sort((a, b) => String(meta[a]?.[factor] ?? "").localeCompare(String(meta[b]?.[factor] ?? "")) || a.localeCompare(b));
  }, [data, meta, factor]);

  const heat = useMemo(() => {
    if (!data) return null;
    const types: string[] = data.cell_types;
    const vals: any[] = [];
    sampleOrder.forEach((s, i) => types.forEach((t, j) => {
      const v = data.relative[s][t];
      vals.push([i, j, v > 0 ? +Math.log2(v).toFixed(2) : 0]);
    }));
    const hlS = highlight?.kind === "sample" ? new Set(highlight.ids) : null;
    return {
      grid: { left: 150, right: 70, top: 10, bottom: 80 },
      tooltip: { formatter: (p: any) => `<b>${sampleOrder[p.value[0]]}</b> · ${factor}: ${meta[sampleOrder[p.value[0]]]?.[factor] ?? "?"}<br/>${types[p.value[1]]}: ${(Math.pow(2, p.value[2])).toFixed(2)}× the ${data.reference_group || "average"} level` },
      xAxis: { type: "category", data: sampleOrder, axisLabel: { rotate: 60, fontSize: 9, color: (v: string) => (hlS?.has(v) ? COLORS.accent : COLORS.mute) }, axisTick: { show: false }, axisLine: { show: false } },
      yAxis: { type: "category", data: types, axisLabel: { fontSize: 11, color: COLORS.mute }, axisTick: { show: false }, axisLine: { show: false } },
      visualMap: { min: -3, max: 3, calculable: false, orient: "vertical", right: 0, top: "middle", itemHeight: 120, itemWidth: 10, text: ["more", "less"], textStyle: { fontSize: 10, color: COLORS.mute },
        inRange: { color: ["#2f7de1", "#9cc3f0", "#f1f5f9", "#f2a3a5", "#e5484d"] } },
      series: [{ type: "heatmap", data: vals, itemStyle: { borderColor: "#fff", borderWidth: 1 }, emphasis: { itemStyle: { borderColor: "#0f172a", borderWidth: 1 } } }],
    };
  }, [data, sampleOrder, meta, factor, highlight]);

  const cmp = data?.comparisons?.[cmpIdx];
  const bars = useMemo(() => {
    if (!cmp) return null;
    const rows = [...cmp.rows].sort((a: any, b: any) => a.log2_ratio - b.log2_ratio);
    return {
      grid: { left: 150, right: 60, top: 10, bottom: 36 },
      tooltip: { formatter: (p: any) => { const r = rows[p.dataIndex]; return `<b>${r.cell_type}</b><br/>${fmt.fold(r.log2_ratio)} in ${cmp.level}<br/>adjusted p ${fmt.p(r.padj)}${r.shift ? "<br/><b>Real shift</b>" : ""}`; } },
      xAxis: axis(`log2 change, ${cmp.level} vs ${cmp.reference}`, { type: "value" }),
      yAxis: { type: "category", data: rows.map((r: any) => r.cell_type), axisLabel: { fontSize: 11, color: COLORS.mute }, axisTick: { show: false }, axisLine: { show: false } },
      series: [{
        type: "bar", barMaxWidth: 14,
        data: rows.map((r: any) => ({ value: +r.log2_ratio.toFixed(3), itemStyle: { color: r.shift ? (r.log2_ratio > 0 ? COLORS.up : COLORS.down) : COLORS.neutral, borderRadius: r.log2_ratio > 0 ? [0, 4, 4, 0] : [4, 0, 0, 4] } })),
        label: { show: true, position: "right", fontSize: 10, color: COLORS.mute, formatter: (p: any) => (rows[p.dataIndex].shift ? fmt.fold(rows[p.dataIndex].log2_ratio) : "") },
      }],
    };
  }, [cmp]);

  const sel = ct || data?.shifting?.[0] || data?.cell_types?.[0];
  const strip = useMemo(() => {
    if (!data || !sel || !factor) return null;
    const levels = Array.from(new Set(sampleOrder.map((s) => String(meta[s]?.[factor])))) as string[];
    return {
      grid: { left: 56, right: 16, top: 16, bottom: 36 },
      tooltip: { formatter: (p: any) => `<b>${p.data.name}</b><br/>${p.data.value[1].toFixed(2)}× the ${data.reference_group || "average"} level` },
      xAxis: { type: "category", data: levels, axisLabel: { color: COLORS.mute }, axisTick: { show: false }, axisLine: { lineStyle: { color: "#cbd5e1" } } },
      yAxis: axis(`${sel} (relative)`, { type: "log", logBase: 2, nameGap: 40, axisLabel: { formatter: (v: number) => `${v}×`, color: COLORS.mute, fontSize: 11 } }),
      series: levels.map((lv, i) => ({
        type: "scatter", name: lv, symbolSize: 10, itemStyle: { color: COLORS.series[i % 8], borderColor: "#fff", borderWidth: 1.5, opacity: 0.9 },
        data: sampleOrder.filter((s) => String(meta[s]?.[factor]) === lv).map((s, k) => ({
          name: s, value: [i + ((k % 7) - 3) * 0.05, Math.max(data.relative[s][sel], 0.01)],
          itemStyle: isHl("sample", s) ? { borderColor: COLORS.accent, borderWidth: 3 } : undefined,
        })),
      })).map((s) => ({ ...s, xAxisIndex: 0 })),
    };
  }, [data, sel, sampleOrder, meta, factor, isHl]);

  // ECharts category axis with jittered numeric x needs a value axis; rebuild accordingly
  const stripFixed = useMemo(() => {
    if (!strip) return null;
    const levels = strip.xAxis.data;
    return { ...strip, xAxis: { type: "value", min: -1, max: levels.length, interval: 1, axisLabel: { formatter: (v: number) => levels[Math.round(v)] ?? "", color: COLORS.mute }, splitLine: { show: false }, axisTick: { show: false }, axisLine: { lineStyle: { color: "#cbd5e1" } } } };
  }, [strip]);

  const linkedByType = useMemo(() => {
    const m: Record<string, string[]> = {};
    Object.entries(data?.linked_genes || {}).forEach(([g, ts]: any) => ts.forEach((t: string) => (m[t] = [...(m[t] || []), g])));
    return m;
  }, [data]);

  const setComposition = async (on: boolean) => {
    if (!project) return;
    const p = await api.put(`/api/projects/${project.id}/design`, { composition: on });
    setPlan(p);
    refresh();
  };

  const uploadRef = async (f: File) => {
    if (!project) return;
    const fd = new FormData(); fd.append("file", f);
    try { const r = await api.upload(`/api/projects/${project.id}/deconvolution/reference`, fd); setRefMsg(`Reference with ${r.cell_types.length} cell types and ${r.n_genes} genes saved. Re-run this step to use it.`); refresh(); }
    catch (e: any) { setRefMsg(e.message); }
  };

  if (!done) {
    return <RunPrompt step="deconvolution" icon={<Microscope className="h-7 w-7" />} label="Which cells are in each sample?"
      disabled={project?.steps.qc.status !== "done" && "Run the sample doctor first."}
      desc="Bulk RNA-seq mixes many cell types together. This step estimates how much of each cell type is in every sample, and warns you when a 'gene change' is really just a change in which cells are present." />;
  }
  if (!data) return null;
  const anyShift = (data.shifting || []).length > 0;

  return (
    <div className="fade-in">
      <StaleBanner step="deconvolution" />
      <Verdict tone={anyShift ? "warn" : "good"} title={data.headline}
        actions={<>
          {anyShift && plan && (plan.composition
            ? <Button variant="secondary" onClick={() => setComposition(false)}>Composition correction is ON · turn off</Button>
            : <Button variant="primary" onClick={() => setComposition(true)}>Correct the gene analysis for cell mix</Button>)}
          <Button variant={anyShift ? "secondary" : "primary"} icon={<ArrowRight className="h-4 w-4" />} onClick={() => setStep("de")}>Continue to gene changes</Button>
          <AskButton q="Explain the cell-type results in plain words. Should I correct the differential expression for composition?" />
        </>}>
        <ul className="mt-1 space-y-1">{data.points.map((p: string, i: number) => <li key={i} className="flex gap-2"><span className="text-slate-400">•</span>{p}</li>)}</ul>
      </Verdict>

      <Section title="Cell mix">
        <div className="grid grid-cols-1 xl:grid-cols-5 gap-5">
        <Card className="xl:col-span-3" hl={isHl("panel", "cell_heatmap")} id="cell_heatmap">
          <CardHeader title="Cell mix per sample" subtitle={`Each square compares a sample to the typical ${data.reference_group || ""} sample. Red = more of that cell type, blue = less.`} />
          <div className="px-3 pb-3">{heat && <Chart option={heat} height={Math.max(380, data.cell_types.length * 24 + 100)} onClick={(p) => setCt(data.cell_types[p.value[1]])} />}</div>
        </Card>
        <Card className="xl:col-span-2" hl={isHl("panel", "cell_shifts")} id="cell_shifts">
          <CardHeader title="What shifts between groups" subtitle="Colored bars are real shifts (adjusted p < 0.05 and at least 1.5×)." />
          {data.comparisons.length > 1 && (
            <div className="px-5 pb-1">
              <select className="rounded-lg border border-slate-200 bg-white px-2 py-1 text-xs" value={cmpIdx} onChange={(e) => setCmpIdx(+e.target.value)}>
                {data.comparisons.map((c: any, i: number) => <option key={i} value={i}>{c.factor}: {c.level} vs {c.reference}</option>)}
              </select>
            </div>)}
          <div className="px-3 pb-3">{bars && <Chart option={bars} height={Math.max(380, data.cell_types.length * 24 + 60)} onClick={(p) => setCt(p.name)} />}</div>
        </Card>
      </div>
      </Section>

      <Section title="Look closer">
        <div className="grid grid-cols-1 xl:grid-cols-5 gap-5">
        <Card className="xl:col-span-2">
          <CardHeader title="One cell type, every sample" right={<select className="rounded-lg border border-slate-200 bg-white px-2 py-1 text-xs" value={sel} onChange={(e) => setCt(e.target.value)}>
            {data.cell_types.map((t: string) => <option key={t}>{t}</option>)}</select>}
            subtitle={`${sel} · markers: ${(data.quality[sel]?.markers || []).join(", ")}`} />
          <div className="px-3 pb-3">{stripFixed && <Chart option={stripFixed} height={300} />}</div>
        </Card>
        <Card className="xl:col-span-3" hl={isHl("panel", "linked_genes")} id="linked_genes">
          <CardHeader title="Genes that just follow the cell mix" subtitle="These genes rise and fall with a cell type inside each group. If they show up as 'changed' later, the change may simply mean more or fewer of those cells, not that cells switched the gene on." />
          <div className="px-5 pb-5 space-y-3 max-h-[300px] overflow-auto scroll-thin">
            {Object.keys(linkedByType).length === 0 && <div className="text-sm text-slate-500">No genes are strongly tied to the cell mix.</div>}
            {Object.entries(linkedByType).sort((a, b) => b[1].length - a[1].length).map(([t, gs]) => (
              <div key={t}>
                <div className="mb-1 flex items-center gap-2 text-xs font-semibold text-slate-600">{t}<Pill>{gs.length}</Pill>{data.shifting.includes(t) && <Pill color="amber">shifting</Pill>}</div>
                <div className="flex flex-wrap gap-1">{gs.slice(0, 40).map((g) => <GeneChip key={g} g={g} />)}{gs.length > 40 && <span className="text-xs text-slate-400">+{gs.length - 40} more</span>}</div>
              </div>
            ))}
          </div>
        </Card>
      </div>
      </Section>

      <Section title="How reliable is each estimate">
        <Card>
          <div className="overflow-auto">
            <table className="w-full text-sm">
              <thead><tr className="text-left text-[11px] uppercase tracking-wider text-slate-400 border-b border-slate-100">
                <th className="px-5 py-2.5 font-semibold">Cell type</th><th className="px-3 py-2.5 font-semibold">Marker genes found</th>
                <th className="px-3 py-2.5 font-semibold">Markers agree</th><th className="px-3 py-2.5 font-semibold">Verdict</th>
                {cmp && <th className="px-3 py-2.5 font-semibold text-right">{cmp.level} vs {cmp.reference}</th>}
              </tr></thead>
              <tbody>
                {data.cell_types.map((t: string) => {
                  const q = data.quality[t]; const r = cmp?.rows.find((x: any) => x.cell_type === t);
                  return (
                    <tr key={t} onClick={() => setCt(t)} className={cx("border-b border-slate-50 hover:bg-slate-50 cursor-pointer", isHl("cell_type", t) && "hl")}>
                      <td className="px-5 py-2 font-medium text-slate-800">{t}</td>
                      <td className="px-3 py-2 text-slate-600">{q.n_markers}</td>
                      <td className="px-3 py-2"><div className="flex items-center gap-2"><div className="h-1.5 w-24 rounded-full bg-slate-100"><div className="h-1.5 rounded-full bg-indigo-500" style={{ width: `${Math.max(0, Math.min(1, q.coherence)) * 100}%` }} /></div><span className="text-xs text-slate-500">{q.coherence.toFixed(2)}</span></div></td>
                      <td className="px-3 py-2">{q.reliable ? <Pill color="green">trustworthy</Pill> : <Pill color="amber">weak signal</Pill>}</td>
                      {cmp && <td className={cx("px-3 py-2 text-right tabular-nums", r?.shift ? (r.log2_ratio > 0 ? "text-red-600 font-semibold" : "text-blue-600 font-semibold") : "text-slate-400")}>{r ? `${fmt.fold(r.log2_ratio)} · p ${fmt.p(r.padj)}` : "–"}</td>}
                    </tr>);
                })}
              </tbody>
            </table>
          </div>
          <div className="border-t border-slate-100 px-5 py-3 text-xs text-slate-500 leading-relaxed">{data.explain}</div>
        </Card>
      </Section>

      <Section title="Advanced">
        <Card>
          <div className="flex flex-wrap items-center justify-between gap-4 px-5 py-4">
            <div className="text-sm text-slate-600 max-w-2xl">
              <div className="font-medium text-slate-800">Use your own reference (optional)</div>
              Have a single-cell reference for this tissue? Upload a genes × cell-types table of average expression and GeneJar will estimate real proportions with it (non-negative least squares), next to the marker scores.
              {data.method !== "marker" && <div className="mt-1 text-emerald-700">Using your uploaded reference.</div>}
              {refMsg && <div className="mt-1 text-indigo-700">{refMsg}</div>}
            </div>
            <input ref={fileRef} type="file" className="hidden" accept=".csv,.tsv,.txt,.gz,.xlsx" onChange={(e) => e.target.files?.[0] && uploadRef(e.target.files[0])} />
            <Button icon={<UploadIcon className="h-4 w-4" />} onClick={() => fileRef.current?.click()}>Upload reference</Button>
          </div>
        </Card>
      </Section>
    </div>
  );
}
