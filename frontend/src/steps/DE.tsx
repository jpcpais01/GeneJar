import { ArrowDown, ArrowRight, ArrowUp, ChevronDown, ChevronRight, FlaskConical, Layers, Search, SlidersHorizontal } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { api, fmt } from "../api";
import { Chart, COLORS, axis } from "../components/Chart";
import { AskButton, Button, Card, CardHeader, GeneChip, Pill, RunPrompt, Section, Spinner, StaleBanner, Tabs, Verdict, cx } from "../components/ui";
import { useApp, useResource } from "../store";

/** Design panel: which comparisons, and what to correct for. */
function DesignPanel({ plan, setPlan, compact }: { plan: any; setPlan: (p: any) => void; compact?: boolean }) {
  const { project, refresh, isHl } = useApp();
  const [open, setOpen] = useState(!compact);
  const save = async (patch: any) => {
    if (!project) return;
    setPlan(await api.put(`/api/projects/${project.id}/design`, patch));
    refresh();
  };
  const selected: string[] = plan.contrasts.filter((c: any) => c.selected).map((c: any) => c.id);
  const toggle = (id: string) => {
    const next = selected.includes(id) ? selected.filter((x) => x !== id) : [...selected, id];
    if (next.length) save({ contrasts: next });
  };
  const extra: string[] = plan.extra_covariates || [];
  return (
    <Card hl={isHl("panel", "design")} id="design">
      <button className="flex w-full items-center justify-between px-5 py-4 text-left" onClick={() => setOpen(!open)}>
        <div className="flex items-center gap-3">
          <SlidersHorizontal className="h-4 w-4 text-slate-400" />
          <div>
            <div className="text-[15px] font-semibold text-slate-900">Analysis plan</div>
            <div className="text-[13px] text-slate-500">{selected.length} comparisons · {plan.use_hidden ? "correcting hidden factors" : "no hidden-factor correction"}{plan.composition ? " · correcting cell mix" : ""}{extra.length ? ` · +${extra.join(", ")}` : ""}</div>
          </div>
        </div>
        {open ? <ChevronDown className="h-4 w-4 text-slate-400" /> : <ChevronRight className="h-4 w-4 text-slate-400" />}
      </button>
      {open && (
        <div className="border-t border-slate-100 px-5 py-4 grid grid-cols-1 lg:grid-cols-2 gap-6">
          <div>
            <div className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-400">Comparisons GeneJar will run</div>
            <div className="space-y-1.5">
              {plan.contrasts.map((c: any) => (
                <label key={c.id} className="flex cursor-pointer items-start gap-3 rounded-xl border border-slate-100 px-3 py-2 hover:bg-slate-50">
                  <input type="checkbox" className="mt-1 accent-indigo-600" checked={c.selected} onChange={() => toggle(c.id)} />
                  <div className="min-w-0">
                    <div className="text-sm font-medium text-slate-800 flex items-center gap-2">{c.label}
                      {c.paired && <Pill color="violet">paired</Pill>}{c.kind === "interaction" && <Pill color="amber">interaction</Pill>}</div>
                    <div className="text-xs text-slate-500">{c.question}</div>
                  </div>
                </label>
              ))}
            </div>
          </div>
          <div className="space-y-4">
            <div className="text-xs font-semibold uppercase tracking-wider text-slate-400">Corrections</div>
            <label className="flex cursor-pointer items-start gap-3">
              <input type="checkbox" className="mt-1 accent-indigo-600" checked={plan.use_hidden} onChange={(e) => save({ use_hidden: e.target.checked })} />
              <div><div className="text-sm font-medium text-slate-800">Correct for hidden factors</div>
                <div className="text-xs text-slate-500">Removes unexplained variation found by the sample doctor (RNA quality, batch, handling). Recommended.</div></div>
            </label>
            <label className="flex cursor-pointer items-start gap-3">
              <input type="checkbox" className="mt-1 accent-indigo-600" checked={plan.composition} onChange={(e) => save({ composition: e.target.checked })} />
              <div><div className="text-sm font-medium text-slate-800">Correct for cell mix</div>
                <div className="text-xs text-slate-500">Asks "what changes inside the cells" rather than "what changes in the tissue". Use when the cell-types step found shifts.</div></div>
            </label>
            {plan.available_covariates.length > 0 && (
              <div>
                <div className="text-sm font-medium text-slate-800">Also correct for</div>
                <div className="mt-1.5 flex flex-wrap gap-1.5">
                  {plan.available_covariates.map((c: string) => {
                    const on = extra.includes(c);
                    return <button key={c} onClick={() => save({ extra_covariates: on ? extra.filter((x) => x !== c) : [...extra, c] })}
                      className={cx("rounded-lg border px-2.5 py-1 text-xs font-medium", on ? "border-indigo-300 bg-indigo-50 text-indigo-700" : "border-slate-200 text-slate-600 hover:bg-slate-50")}>{c}</button>;
                  })}
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </Card>
  );
}

function Volcano({ pid, cid, mode, onPick }: { pid: string; cid: string; mode: "volcano" | "ma"; onPick: (g: string) => void }) {
  const { highlight, refreshKey } = useApp();
  const [v, setV] = useState<any>(null);
  useEffect(() => { setV(null); api.get(`/api/projects/${pid}/de/${cid}/volcano`).then(setV).catch(() => {}); }, [pid, cid, refreshKey]);
  const option = useMemo(() => {
    if (!v) return null;
    const hl = highlight?.kind === "gene" ? new Set(highlight.ids) : new Set<string>();
    const up: any[] = [], down: any[] = [], ns: any[] = [], marks: any[] = [];
    const n = v.genes.length;
    const top = new Set<number>(Array.from({ length: n }, (_, i) => i).filter((i) => v.sig[i]).sort((a, b) => v.y[b] - v.y[a]).slice(0, 12));
    for (let i = 0; i < n; i++) {
      const pt = mode === "volcano" ? [v.lfc[i], v.y[i], i] : [v.base[i], v.lfc[i], i];
      if (!v.sig[i]) ns.push(pt); else if (v.lfc[i] > 0) up.push(pt); else down.push(pt);
      if (hl.has(v.genes[i]) || (top.has(i) && hl.size === 0)) marks.push({ value: pt, name: v.genes[i], hl: hl.has(v.genes[i]) });
    }
    const tip = (p: any) => { const i = p.value[2]; return `<b>${v.genes[i]}</b><br/>${fmt.fold(v.lfc[i])} · adjusted p ${fmt.p(Math.pow(10, -v.y[i]))}${v.comp[i] ? "<br/><span style='color:#b45309'>follows the cell mix</span>" : ""}`; };
    const sc = (name: string, data: any[], color: string, size: number, z = 2) => ({ type: "scatter", name, data, symbolSize: size, large: data.length > 4000, largeThreshold: 4000, itemStyle: { color, opacity: name === "No change" ? 0.6 : 0.8 }, z, tooltip: { formatter: tip } });
    return {
      grid: { left: 56, right: 64, top: 30, bottom: 48 },
      legend: { data: ["Up", "Down", "No change"], top: 0, right: 0, itemWidth: 10, itemHeight: 10, textStyle: { fontSize: 11, color: COLORS.mute } },
      tooltip: { trigger: "item" },
      xAxis: axis(mode === "volcano" ? "log2 fold change" : "average expression (log10)", { type: "value", scale: mode === "ma" }),
      yAxis: axis(mode === "volcano" ? "significance (−log10 adjusted p)" : "log2 fold change", { type: "value", nameGap: 38 }),
      series: [
        sc("No change", ns, "#aab4c3", 3, 1), sc("Up", up, COLORS.up, 6), sc("Down", down, COLORS.down, 6),
        { type: "scatter", name: "labels", data: marks, symbolSize: (_: any, p: any) => (p.data.hl ? 13 : 8), z: 5, legendHoverLink: false,
          itemStyle: { color: "transparent", borderColor: "#0f172a", borderWidth: 1.5 },
          label: { show: true, formatter: (p: any) => p.name, position: "right", fontSize: 11, fontWeight: 600, color: "#0f172a", textBorderColor: "#fff", textBorderWidth: 3 },
          labelLayout: { hideOverlap: true }, tooltip: { formatter: tip } },
      ],
    };
  }, [v, mode, highlight]);
  if (!option) return <div className="flex h-[440px] items-center justify-center"><Spinner className="h-5 w-5 text-slate-300" /></div>;
  return <Chart option={option} height={440} onClick={(p) => p.value && onPick(v.genes[p.value[2]])} />;
}

function GeneTable({ pid, c }: { pid: string; c: any }) {
  const { openGene, isHl, refreshKey } = useApp();
  const [q, setQ] = useState("");
  const [onlySig, setOnlySig] = useState(true);
  const [sort, setSort] = useState<"padj" | "lfc">("padj");
  const [page, setPage] = useState(0);
  const [data, setData] = useState<any>(null);
  const per = 25;
  useEffect(() => { setPage(0); }, [q, onlySig, sort, c.id]);
  useEffect(() => {
    const t = setTimeout(() => {
      api.get(`/api/projects/${pid}/de/${c.id}/genes?limit=${per}&offset=${page * per}&only_sig=${onlySig}&sort=${sort}${q ? `&query=${encodeURIComponent(q)}` : ""}`).then(setData).catch(() => {});
    }, 150);
    return () => clearTimeout(t);
  }, [pid, c.id, q, onlySig, sort, page, refreshKey]);
  const pages = data ? Math.ceil(data.total / per) : 0;
  return (
    <Card id="gene_table" hl={isHl("panel", "gene_table")}>
      <div className="flex flex-wrap items-center gap-3 px-5 py-3 border-b border-slate-100">
        <div className="relative">
          <Search className="absolute left-2.5 top-2 h-4 w-4 text-slate-400" />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find a gene…" className="h-8 w-52 rounded-lg border border-slate-200 pl-8 pr-2 text-sm outline-none focus:border-indigo-400" />
        </div>
        <Tabs value={onlySig ? "sig" : "all"} onChange={(v) => setOnlySig(v === "sig")} items={[{ value: "sig", label: "Changed only" }, { value: "all", label: "All genes" }]} />
        <Tabs value={sort} onChange={setSort} items={[{ value: "padj", label: "Most certain" }, { value: "lfc", label: "Biggest change" }]} />
        <div className="ml-auto text-xs text-slate-500">{data ? `${fmt.n(data.total)} genes` : ""}</div>
      </div>
      <div className="overflow-auto">
        <table className="w-full text-sm">
          <thead><tr className="text-left text-[11px] uppercase tracking-wider text-slate-400 border-b border-slate-100">
            <th className="px-5 py-2 font-semibold">Gene</th><th className="px-3 py-2 font-semibold">Change</th>
            <th className="px-3 py-2 font-semibold text-right">{c.numerator}</th><th className="px-3 py-2 font-semibold text-right">{c.denominator}</th>
            <th className="px-3 py-2 font-semibold text-right">log2FC</th><th className="px-3 py-2 font-semibold text-right">Adjusted p</th><th className="px-3 py-2 font-semibold">Note</th>
          </tr></thead>
          <tbody>
            {data?.rows.map((r: any) => (
              <tr key={r.gene} onClick={() => openGene(r.gene)} className={cx("border-b border-slate-50 cursor-pointer hover:bg-indigo-50/40", isHl("gene", r.gene) && "hl")}>
                <td className="px-5 py-2 font-mono font-semibold text-slate-800">{r.gene}</td>
                <td className="px-3 py-2">
                  <span className={cx("inline-flex items-center gap-1 font-semibold", !r.significant ? "text-slate-400" : r.log2FC > 0 ? "text-red-600" : "text-blue-600")}>
                    {r.log2FC > 0 ? <ArrowUp className="h-3.5 w-3.5" /> : <ArrowDown className="h-3.5 w-3.5" />}{fmt.fold(r.log2FC).slice(2)}
                  </span>
                </td>
                <td className="px-3 py-2 text-right tabular-nums text-slate-600">{fmt.n(r.mean_a, 0)}</td>
                <td className="px-3 py-2 text-right tabular-nums text-slate-600">{fmt.n(r.mean_b, 0)}</td>
                <td className="px-3 py-2 text-right tabular-nums text-slate-600">{r.log2FC?.toFixed(2)}</td>
                <td className="px-3 py-2 text-right tabular-nums text-slate-600">{fmt.p(r.padj)}</td>
                <td className="px-3 py-2">{r.composition && <Pill color="amber" icon={<Layers className="h-3 w-3" />}>{r.composition}</Pill>}</td>
              </tr>
            ))}
            {data && data.rows.length === 0 && <tr><td colSpan={7} className="px-5 py-8 text-center text-sm text-slate-400">No genes match.</td></tr>}
          </tbody>
        </table>
      </div>
      {pages > 1 && (
        <div className="flex items-center justify-between px-5 py-2.5 text-xs text-slate-500">
          <span>Page {page + 1} of {pages} · average normalized counts shown per group</span>
          <div className="flex gap-1.5">
            <Button size="sm" disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</Button>
            <Button size="sm" disabled={page >= pages - 1} onClick={() => setPage(page + 1)}>Next</Button>
          </div>
        </div>
      )}
    </Card>
  );
}

export function DE() {
  const { project, contrast, setContrast, setStep, openGene, isHl } = useApp();
  const st = project?.steps.de.status;
  const done = st === "done" || st === "stale";
  const { data: plan, setData: setPlan } = useResource<any>(project?.steps.qc.status === "done" || project?.steps.qc.status === "stale" ? "/de/plan" : null);
  const { data } = useResource<any>(done ? "/de" : null);
  const [mode, setMode] = useState<"volcano" | "ma">("volcano");

  const cs: any[] = data?.contrasts || [];
  const c = cs.find((x) => x.id === contrast) || cs[0];
  useEffect(() => { if (c && c.id !== contrast) setContrast(c.id); }, [c, contrast, setContrast]);

  if (!done) {
    return (
      <div className="fade-in space-y-5">
        {plan && <DesignPanel plan={plan} setPlan={setPlan} />}
        <RunPrompt step="de" icon={<FlaskConical className="h-7 w-7" />} label="Find the genes that change"
          disabled={!plan && "Run the sample doctor first."}
          desc="Runs DESeq2 on every comparison in the plan above, correcting for the hidden factors and anything else you ticked. A run takes about a minute for a typical study." />
      </div>
    );
  }
  if (!data || !c) return null;
  const total = cs.reduce((a, x) => a + x.n_up + x.n_down, 0);

  return (
    <div className="fade-in">
      <StaleBanner step="de" />
      <Verdict tone="info" title={`${cs.length} comparisons done. ${fmt.n(total)} gene changes found in total.`}
        actions={<>
          <Button variant="primary" icon={<ArrowRight className="h-4 w-4" />} onClick={() => setStep("why")}>Explain why these genes change</Button>
          <AskButton q={`Summarize what changed in "${c.label}" and whether I should trust it.`} />
        </>}>
        Stats are the judge here: every gene below passed DESeq2 with an adjusted p-value under {data.thresholds.padj} and at least a {Math.pow(2, data.thresholds.lfc).toFixed(1)}× change.
      </Verdict>

      <Section title="Comparisons">
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
        {cs.map((x) => (
          <button key={x.id} onClick={() => setContrast(x.id)}
            className={cx("rounded-xl border bg-white px-4 py-3 text-left transition-all", x.id === c.id ? "border-indigo-400 ring-2 ring-indigo-100" : "border-slate-200 hover:border-slate-300", isHl("contrast", x.id) && "hl")}>
            <div className="flex items-center justify-between gap-2">
              <div className="truncate text-sm font-semibold text-slate-900" title={x.label}>{x.label}</div>
              {x.paired && <Pill color="violet">paired</Pill>}
            </div>
            <div className="mt-1.5 flex items-center gap-3 text-sm">
              <span className="inline-flex items-center gap-1 font-semibold text-red-600"><ArrowUp className="h-3.5 w-3.5" />{fmt.n(x.n_up)}</span>
              <span className="inline-flex items-center gap-1 font-semibold text-blue-600"><ArrowDown className="h-3.5 w-3.5" />{fmt.n(x.n_down)}</span>
              <span className="text-xs text-slate-400">{x.n_samples} samples</span>
            </div>
          </button>
        ))}
      </div>
      </Section>

      <Section title="Results">
        <div className="grid grid-cols-1 xl:grid-cols-5 gap-5">
        <Card className="xl:col-span-3" id="volcano" hl={isHl("panel", "volcano")}>
          <CardHeader title={c.headline} subtitle={c.question}
            right={<Tabs value={mode} onChange={setMode} items={[{ value: "volcano", label: "Volcano" }, { value: "ma", label: "MA" }]} />} />
          <div className="px-3 pb-2"><Volcano pid={project!.id} cid={c.id} mode={mode} onPick={openGene} /></div>
          <div className="px-5 pb-4 text-xs text-slate-500">Each dot is a gene. Right = higher in {c.numerator}, left = lower; higher up = more certain. Click any dot to open the gene.</div>
        </Card>
        <div className="xl:col-span-2 space-y-5">
          <Card>
            <CardHeader title="Strongest changes" />
            <div className="px-5 pb-4 space-y-3">
              <div><div className="mb-1.5 text-xs font-semibold text-red-600">Higher in {c.numerator}</div><div className="flex flex-wrap gap-1">{c.top_up.map((g: string) => <GeneChip key={g} g={g} lfc={1} />)}</div></div>
              <div><div className="mb-1.5 text-xs font-semibold text-blue-600">Lower in {c.numerator}</div><div className="flex flex-wrap gap-1">{c.top_down.map((g: string) => <GeneChip key={g} g={g} lfc={-1} />)}</div></div>
            </div>
          </Card>
          <Card id="model" hl={isHl("panel", "model")}>
            <CardHeader title="How this was tested" />
            <div className="px-5 pb-4 space-y-2.5 text-sm text-slate-600">
              <p>{c.model_plain}</p>
              <p className="text-xs text-slate-500">{c.n_a} {c.numerator} vs {c.n_b} {c.denominator} samples · {fmt.n(c.n_genes_tested)} genes tested{c.paired ? " · each donor compared with itself" : ""}</p>
              {c.composition_fraction > 0.15 && <p className="rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-800">{fmt.pct(c.composition_fraction)} of the changed genes follow the cell mix. Consider turning on "Correct for cell mix" in the plan.</p>}
              {c.notes.map((n: string, i: number) => <p key={i} className="rounded-lg bg-slate-50 px-3 py-2 text-xs">{n}</p>)}
              {c.sensitivity && (
                <div className="rounded-lg border border-slate-100 px-3 py-2 text-xs">
                  <div className="font-semibold text-slate-700">Robustness check</div>
                  Without the corrections: {c.sensitivity.without_corrections} genes; with them: {c.sensitivity.with_corrections}. {c.sensitivity.shared} are found either way, so the core result does not depend on the corrections.
                </div>
              )}
              <p className="text-[11px] text-slate-400">{data.engine}</p>
            </div>
          </Card>
        </div>
      </div>
      </Section>

      <Section title="All genes" right={<span className="font-mono text-[11px] text-slate-400">{c.label}</span>}><GeneTable pid={project!.id} c={c} /></Section>
      <Section title="Plan for the next run">{plan && <DesignPanel plan={plan} setPlan={setPlan} compact />}</Section>
    </div>
  );
}
