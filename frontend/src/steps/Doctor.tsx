import { AlertTriangle, ArrowLeftRight, ArrowRight, CheckCircle2, CircleAlert, Eye, EyeOff, Stethoscope, Fingerprint, Ghost, ShieldCheck } from "lucide-react";
import { useMemo, useState } from "react";
import { api, fmt } from "../api";
import { Chart, COLORS, axis } from "../components/Chart";
import { AskButton, Button, Card, CardHeader, ComingSoon, Pill, RunPrompt, Section, StaleBanner, Verdict, cx } from "../components/ui";
import { useApp, useResource } from "../store";

const STATUS = {
  problem: { color: "red", dot: "bg-red-500", label: "Problem" },
  watch: { color: "amber", dot: "bg-amber-400", label: "Watch" },
  ok: { color: "green", dot: "bg-emerald-500", label: "Healthy" },
} as const;

const RANK = { problem: 0, watch: 1, ok: 2 };

export function Doctor() {
  const { project, refresh, setStep, isHl, highlight } = useApp();
  const done = project?.steps.qc.status === "done" || project?.steps.qc.status === "stale";
  const { data } = useResource<any>(done ? "/qc" : null);
  const [colorBy, setColorBy] = useState<string | null>(null);
  const [metric, setMetric] = useState("lib_size");
  const [open, setOpen] = useState<string | null>(null);
  const [showAll, setShowAll] = useState(false);
  const [pcs, setPcs] = useState<[number, number]>([0, 1]);

  const excluded: string[] = data?.excluded || [];
  const metaCols = useMemo(() => (data ? Object.keys(data.samples[0]?.meta || {}) : []), [data]);
  const by = colorBy || data?.primary_factor || metaCols[0];

  const pcaOption = useMemo(() => {
    if (!data) return null;
    const levels = Array.from(new Set(data.samples.map((s: any) => String(s.meta[by])))) as string[];
    const hl = highlight?.kind === "sample" ? new Set(highlight.ids) : null;
    return {
      grid: { left: 56, right: 16, top: 30, bottom: 48 },
      legend: { top: 0, right: 0, textStyle: { fontSize: 11, color: COLORS.mute }, itemWidth: 10, itemHeight: 10 },
      tooltip: { formatter: (p: any) => `<b>${p.data.name}</b><br/>${by}: ${p.seriesName}<br/>${p.data.status === "ok" ? "" : `<span style="color:#b45309">${p.data.status}</span>`}` },
      xAxis: axis(`PC${pcs[0] + 1} (${fmt.pct(data.pca.variance[pcs[0]])})`, { type: "value", scale: true }),
      yAxis: axis(`PC${pcs[1] + 1} (${fmt.pct(data.pca.variance[pcs[1]])})`, { type: "value", scale: true, nameGap: 40 }),
      series: levels.map((lv, i) => ({
        type: "scatter", name: lv, symbolSize: 12,
        itemStyle: { color: COLORS.series[i % 8], borderColor: "#fff", borderWidth: 1.5 },
        emphasis: { scale: 1.4 },
        label: { show: true, formatter: (p: any) => (p.data.status !== "ok" || hl?.has(p.data.name) ? p.data.name : ""), position: "right", fontSize: 10, color: "#334155" },
        data: data.samples.filter((s: any) => String(s.meta[by]) === lv).map((s: any) => ({
          name: s.id, status: s.status, value: [data.pca.coords[s.id][pcs[0]], data.pca.coords[s.id][pcs[1]]],
          symbol: excluded.includes(s.id) ? "emptyCircle" : s.status === "problem" ? "diamond" : s.status === "watch" ? "triangle" : "circle",
          symbolSize: hl?.has(s.id) ? 20 : 12,
          itemStyle: hl?.has(s.id) ? { borderColor: "#0b7a70", borderWidth: 3 } : undefined,
        })),
      })),
    };
  }, [data, by, pcs, excluded, highlight]);

  const metricOption = useMemo(() => {
    if (!data) return null;
    const ids = data.samples.map((s: any) => s.id);
    return {
      grid: { left: 56, right: 8, top: 10, bottom: 70 },
      tooltip: { trigger: "item", formatter: (p: any) => `<b>${p.name}</b><br/>${data.metric_info[metric]?.label}: ${metric === "lib_size" ? fmt.M(p.value) : fmt.n(p.value, 2)}` },
      xAxis: axis(undefined, { type: "category", data: ids, axisLabel: { rotate: 60, fontSize: 9, color: COLORS.mute }, splitLine: { show: false } }),
      yAxis: axis(undefined, { type: "value", axisLabel: { formatter: (v: number) => (metric === "lib_size" ? `${v / 1e6}M` : v), color: COLORS.mute, fontSize: 11 } }),
      series: [{ type: "bar", barMaxWidth: 14, data: data.samples.map((s: any) => ({ value: s.metrics[metric], name: s.id,
        itemStyle: { borderRadius: [4, 4, 0, 0], color: excluded.includes(s.id) ? "#e2e8f0" : s.status === "problem" ? "#e5484d" : s.status === "watch" ? "#f2a600" : "#94a3b8" } })) }],
    };
  }, [data, metric, excluded]);

  const heatOption = useMemo(() => {
    if (!data) return null;
    const o = data.correlation.order;
    const vals: any[] = [];
    // robust colour scale: ignore problem samples so one bad library doesn't wash out everything else
    const bad = new Set(data.samples.filter((s: any) => s.status === "problem" || excluded.includes(s.id)).map((s: any) => s.id));
    const off: number[] = [];
    data.correlation.matrix.forEach((row: number[], i: number) => row.forEach((v, j) => {
      vals.push([j, i, v]);
      if (i !== j && !bad.has(o[i]) && !bad.has(o[j])) off.push(v);
    }));
    off.sort((a, b) => a - b);
    const mn = off.length ? off[Math.floor(off.length * 0.02)] : 0;
    const mx = off.length ? off[Math.floor(off.length * 0.995)] : 1;
    return {
      grid: { left: 80, right: 60, top: 8, bottom: 80 },
      tooltip: { formatter: (p: any) => `${o[p.value[1]]} × ${o[p.value[0]]}<br/>correlation ${p.value[2].toFixed(3)}` },
      xAxis: { type: "category", data: o, axisLabel: { rotate: 60, fontSize: 9, color: COLORS.mute }, axisTick: { show: false }, axisLine: { show: false } },
      yAxis: { type: "category", data: o, axisLabel: { fontSize: 9, color: COLORS.mute }, axisTick: { show: false }, axisLine: { show: false } },
      visualMap: { min: +mn.toFixed(3), max: +mx.toFixed(3), precision: 3, right: 0, top: "middle", itemHeight: 120, calculable: false, inRange: { color: ["#f8fafc", "#b6d5f8", "#338ced", "#0e3d7e"] }, textStyle: { fontSize: 10 } },
      series: [{ type: "heatmap", data: vals, progressive: 0 }],
    };
  }, [data, excluded]);

  const driverOption = useMemo(() => {
    if (!data) return null;
    const pcsL = Array.from(new Set(data.pca.drivers.map((d: any) => d.pc))) as string[];
    const vars = Array.from(new Set(data.pca.drivers.map((d: any) => d.variable))) as string[];
    return {
      grid: { left: 120, right: 60, top: 8, bottom: 30 },
      tooltip: { formatter: (p: any) => `${vars[p.value[1]]} explains ${fmt.pct(p.value[2])} of ${pcsL[p.value[0]]}` },
      xAxis: { type: "category", data: pcsL.map((pc, i) => `${pc} · ${fmt.pct(data.pca.variance[i])}`), axisLabel: { fontSize: 10, color: COLORS.mute }, axisTick: { show: false }, axisLine: { show: false } },
      yAxis: { type: "category", data: vars, axisLabel: { fontSize: 11, color: COLORS.mute }, axisTick: { show: false }, axisLine: { show: false } },
      visualMap: { min: 0, max: 1, right: 0, top: "middle", itemHeight: 100, inRange: { color: ["#ffffff", "#a6eadc", "#0b7a70"] }, textStyle: { fontSize: 10 } },
      series: [{ type: "heatmap", data: data.pca.drivers.map((d: any) => [pcsL.indexOf(d.pc), vars.indexOf(d.variable), +d.r2.toFixed(3)]),
        label: { show: true, fontSize: 9, formatter: (p: any) => (p.value[2] > 0.25 ? Math.round(p.value[2] * 100) : ""), color: "#032624" }, itemStyle: { borderColor: "#fff", borderWidth: 2 } }],
    };
  }, [data]);

  if (!done) return <RunPrompt step="qc" label="Run the Sample doctor" icon={<Stethoscope className="h-7 w-7" />} desc="Checks every sample for low reads, degraded RNA, contamination, label swaps (sex genes), outliers and batch effects." />;
  if (!data) return null;

  const toggle = async (ids: string[], exclude: boolean) => { await api.post(`/api/projects/${project!.id}/exclude`, { ids, exclude }); refresh(); };
  const suggested = data.samples.filter((s: any) => s.suggest_exclude && !excluded.includes(s.id)).map((s: any) => s.id);
  const nProblem = data.samples.filter((s: any) => s.status === "problem").length;
  const swap = async (a: string, b: string) => { await api.post(`/api/projects/${project!.id}/swap`, { a, b }); refresh(); };

  return (
    <div>
      <StaleBanner step="qc" />
      <Verdict tone={nProblem ? "warn" : "good"} title={data.headline} actions={<>
        {suggested.length > 0 && <Button variant="primary" onClick={() => toggle(suggested, true)}>Leave out the {suggested.length} problem sample{suggested.length > 1 ? "s" : ""}</Button>}
        <Button onClick={() => setStep("deconvolution")} icon={<ArrowRight className="h-4 w-4" />}>Continue to Cell types</Button>
        <AskButton q="Go through the Sample doctor findings with me: which samples are a real problem, what probably happened to each, and what should I do?" />
      </>}>
        <ul className="space-y-0.5">{data.points.map((p: string) => <li key={p}>• {p}</li>)}</ul>
      </Verdict>

      {data.swaps.length > 0 && data.swaps.map((sw: any) => (
        <Card key={sw.a + sw.b} className="mt-4 border-violet-200 bg-violet-50/40" hl={isHl("sample", sw.a) || isHl("sample", sw.b)}>
          <div className="flex items-center gap-4 px-5 py-4">
            <div className="rounded-xl bg-violet-100 p-2.5 text-violet-700"><ArrowLeftRight className="h-5 w-5" /></div>
            <div className="flex-1"><div className="font-semibold">Likely label swap: {sw.a} ↔ {sw.b}</div><div className="text-[13px] text-slate-600">{sw.plain}</div></div>
            <Button variant="primary" onClick={() => swap(sw.a, sw.b)}>Swap labels back</Button>
            <Button onClick={() => toggle([sw.a, sw.b], true)}>Exclude both</Button>
          </div>
        </Card>
      ))}
      {data.label_edits?.length > 0 && <div className="mt-3 text-[13px] text-violet-700">Label edits applied: {data.label_edits.map((e: any) => e.swap.join(" ↔ ")).join(", ")}</div>}

      <Section title="Every sample" right={<div className="flex gap-3 text-[12px] text-slate-500">{Object.entries(STATUS).map(([k, v]) => <span key={k} className="flex items-center gap-1.5"><span className={cx("h-2 w-2 rounded-full", v.dot)} />{data.samples.filter((s: any) => s.status === k).length} {v.label.toLowerCase()}</span>)}</div>}>
        <div className="grid grid-cols-2 gap-2 xl:grid-cols-3">
          {[...data.samples].sort((a: any, b: any) => RANK[a.status as keyof typeof RANK] - RANK[b.status as keyof typeof RANK])
            .filter((s: any, i: number) => showAll || s.status !== "ok" || i < 9 || isHl("sample", s.id) || excluded.includes(s.id)).map((s: any) => {
            const st = STATUS[s.status as keyof typeof STATUS];
            const ex = excluded.includes(s.id);
            return (
              <Card key={s.id} hl={isHl("sample", s.id)} className={cx("transition-all", ex && "opacity-60", open === s.id && "col-span-2 xl:col-span-3")}>
                <div className="flex cursor-pointer items-center gap-3 px-4 py-3" onClick={() => setOpen(open === s.id ? null : s.id)}>
                  <span className={cx("h-2.5 w-2.5 shrink-0 rounded-full", st.dot)} />
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2"><span className="font-mono text-[13px] font-semibold">{s.id}</span>{ex && <Pill>excluded</Pill>}</div>
                    <div className="truncate text-[12px] text-slate-500">{s.reasons.length ? s.reasons.map((r: any) => r.title).join(" · ") : `${fmt.M(s.metrics.lib_size)} reads · ${Object.values(s.meta).slice(0, 3).join(" · ")}`}</div>
                  </div>
                  <button title={ex ? "Include" : "Exclude"} onClick={(e) => { e.stopPropagation(); toggle([s.id], !ex); }} className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700">{ex ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}</button>
                </div>
                {open === s.id && (
                  <div className="border-t border-slate-100 px-5 py-4">
                    <div className="mb-3 text-[13px]"><b>Recommendation:</b> {s.recommendation}</div>
                    {s.reasons.map((r: any) => (
                      <div key={r.code} className="mb-2 flex gap-2.5 text-[13px]">
                        {r.severity === "problem" ? <CircleAlert className="mt-0.5 h-4 w-4 shrink-0 text-red-500" /> : <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-500" />}
                        <div><b>{r.title}.</b> <span className="text-slate-600">{r.plain}</span></div>
                      </div>
                    ))}
                    <div className="mt-3 grid grid-cols-4 gap-2 text-[12px] xl:grid-cols-7">
                      {Object.entries(data.metric_info).map(([k, v]: any) => (
                        <div key={k} title={v.help} className="rounded-lg bg-slate-50 px-2.5 py-1.5"><div className="text-slate-400">{v.label}</div>
                          <div className="font-semibold">{k === "lib_size" ? fmt.M(s.metrics[k]) : k.startsWith("pct") ? `${fmt.n(s.metrics[k], 2)}%` : fmt.n(s.metrics[k], 2)}</div></div>
                      ))}
                      {s.metrics.inferred_sex && <div className="rounded-lg bg-slate-50 px-2.5 py-1.5"><div className="text-slate-400">Sex from genes</div><div className="font-semibold">{s.metrics.inferred_sex}</div></div>}
                    </div>
                    <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-[12px] text-slate-500">{Object.entries(s.meta).map(([k, v]: any) => <span key={k}>{k}: <b className="text-slate-700">{String(v)}</b></span>)}</div>
                    <div className="mt-3"><AskButton q={`What's going on with sample ${s.id}? Should I keep it?`} label="Ask about this sample" /></div>
                  </div>
                )}
              </Card>
            );
          })}
        </div>
        {data.samples.length > 9 && <div className="mt-3 text-center"><Button variant="ghost" onClick={() => setShowAll(!showAll)}>{showAll ? "Show fewer" : `Show all ${data.samples.length} samples`}</Button></div>}

      </Section>

      <Section title="The big picture">
        <div className="grid grid-cols-5 gap-4">
          <Card className="col-span-3">
            <CardHeader title="Sample map (PCA)" subtitle="Samples that sit close together have similar overall expression. Problem samples are labelled." right={<>
              <select value={pcs.join(",")} onChange={(e) => setPcs(e.target.value.split(",").map(Number) as any)} className="rounded-lg border border-slate-200 px-2 py-1 text-xs">
                {[[0, 1], [0, 2], [1, 2], [2, 3]].map((p) => <option key={p.join()} value={p.join()}>PC{p[0] + 1} vs PC{p[1] + 1}</option>)}</select>
              <select value={by} onChange={(e) => setColorBy(e.target.value)} className="rounded-lg border border-slate-200 px-2 py-1 text-xs">{metaCols.map((c) => <option key={c}>{c}</option>)}</select></>} />
            <div className="px-3 pb-3">{pcaOption && <Chart option={pcaOption} height={360} />}</div>
          </Card>
          <Card className="col-span-2">
            <CardHeader title="What drives each pattern" subtitle="How much of each PCA pattern lines up with each sample-sheet column or quality measure (%)." />
            <div className="px-3 pb-3">{driverOption && <Chart option={driverOption} height={360} />}</div>
          </Card>
        </div>
        <div className="mt-4 grid grid-cols-2 gap-4">
          {data.traps.map((t: any) => (
            <Card key={t.title + t.pc} className={t.severity === "good" ? "border-emerald-200" : "border-amber-200"}>
              <div className="flex gap-3 px-5 py-4">{t.severity === "good" ? <CheckCircle2 className="h-5 w-5 shrink-0 text-emerald-600" /> : <AlertTriangle className="h-5 w-5 shrink-0 text-amber-500" />}
                <div><div className="font-semibold text-[14px]">{t.title}</div><div className="mt-0.5 text-[13px] text-slate-600">{t.plain}</div></div></div>
            </Card>
          ))}
          {data.hidden_factors.map((h: any) => (
            <Card key={h.name}>
              <div className="flex gap-3 px-5 py-4"><Ghost className="h-5 w-5 shrink-0 text-violet-500" />
                <div><div className="font-semibold text-[14px]">{h.name} <span className="font-normal text-slate-400">· {fmt.pct(h.variance)} of leftover variation</span></div>
                  <div className="mt-0.5 text-[13px] text-slate-600">{h.interpretation}</div></div></div>
            </Card>
          ))}
        </div>
      </Section>

      <Section title="Quality measures">
        <div className="grid grid-cols-2 gap-4">
          <Card>
            <CardHeader title={data.metric_info[metric]?.label} subtitle={data.metric_info[metric]?.help} right={
              <select value={metric} onChange={(e) => setMetric(e.target.value)} className="rounded-lg border border-slate-200 px-2 py-1 text-xs">
                {Object.entries(data.metric_info).map(([k, v]: any) => <option key={k} value={k}>{v.label}</option>)}</select>} />
            <div className="px-3 pb-3">{metricOption && <Chart option={metricOption} height={300} />}</div>
          </Card>
          <Card>
            <CardHeader title="Sample-to-sample similarity" subtitle="Correlation of expression; samples are ordered so similar ones sit together. A row of pale squares is an outlier." />
            <div className="px-3 pb-3">{heatOption && <Chart option={heatOption} height={300} />}</div>
          </Card>
        </div>
        <p className="mt-3 flex items-center gap-1.5 text-[12px] text-slate-400"><ShieldCheck className="h-3.5 w-3.5" /> Built on transparent statistics (PCA, correlation, robust z-scores, sex genes), which independent benchmarks find as reliable as foundation-model embeddings for QC.</p>
        <ComingSoon className="mt-3" icon={<Fingerprint className="h-4 w-4" />} title="BulkFormer sample fingerprints">An AI model trained on hundreds of thousands of RNA-seq samples, as an extra check for odd samples.</ComingSoon>
      </Section>
    </div>
  );
}
