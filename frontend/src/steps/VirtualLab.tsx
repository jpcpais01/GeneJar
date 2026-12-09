import { ArrowRight, Beaker, ChevronDown, ChevronRight, Cpu, FlaskRound, Info, Play, Sparkles, TriangleAlert } from "lucide-react";
import { useMemo, useState } from "react";
import { api, fmt } from "../api";
import { Chart, COLORS, axis } from "../components/Chart";
import { AskButton, Button, Card, CardHeader, GeneChip, Pill, RunPrompt, Section, Spinner, StaleBanner, Tabs, Verdict, cx } from "../components/ui";
import { useApp, useResource } from "../store";

const VERDICT: Record<string, { color: string; label: string }> = {
  promising: { color: "green", label: "Claude: promising" },
  plausible: { color: "blue", label: "Claude: plausible" },
  doubtful: { color: "amber", label: "Claude: doubtful" },
  likely_backwards: { color: "red", label: "Claude: likely backwards" },
};

function GapBar({ value, ci }: { value: number; ci?: [number, number] }) {
  const pct = (v: number) => `${Math.max(0, Math.min(1, v)) * 100}%`;
  return (
    <div className="relative h-2.5 w-full rounded-full bg-slate-100" title={ci ? `95% range ${fmt.pct(ci[0])} to ${fmt.pct(ci[1])}` : undefined}>
      {ci && <div className="absolute top-0 h-2.5 rounded-full bg-emerald-200" style={{ left: pct(ci[0]), width: `calc(${pct(ci[1])} - ${pct(ci[0])})` }} />}
      <div className="absolute top-0 h-2.5 rounded-full bg-emerald-500" style={{ width: pct(value) }} />
    </div>
  );
}

function Experiment({ e, rank, c, cg }: { e: any; rank: number; c: any; cg: any }) {
  const { isHl, openGene } = useApp();
  const [open, setOpen] = useState(rank === 1);
  const r = e.review;
  const v = r ? VERDICT[r.verdict] : null;
  const cgr = cg?.results?.find((x: any) => x.gene === e.gene);
  return (
    <Card hl={isHl("experiment", e.gene) || isHl("gene", e.gene)} className={cx(r?.verdict === "likely_backwards" && "opacity-80")}>
      <div className="px-5 py-4">
        <div className="flex items-start gap-4">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-indigo-50 text-sm font-bold text-indigo-700">{rank}</div>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <button onClick={() => openGene(e.gene)} className="text-[16px] font-semibold tracking-tight text-slate-900 hover:text-indigo-700">{e.title}</button>
              {v && <Pill color={v.color}>{v.label}</Pill>}
              {e.regulator && <Pill color="violet">known regulator</Pill>}
              {cgr?.ok && <Pill color={cgr.opposes_disease ? "green" : "slate"} icon={<Cpu className="h-3 w-3" />}>CellGemma {cgr.opposes_disease ? "agrees" : "unclear"}</Pill>}
            </div>
            <div className="text-xs text-slate-500">{e.gene_name}</div>
            <p className="mt-2 text-[14px] leading-relaxed text-slate-700">{e.plain}</p>
            <div className="mt-3 grid grid-cols-1 sm:grid-cols-[1fr_auto] items-center gap-x-4 gap-y-1">
              <GapBar value={e.reversal} ci={e.ci} />
              <div className="text-xs text-slate-600 whitespace-nowrap"><b className="text-emerald-700">{fmt.pct(Math.max(0, e.reversal))}</b> of the gap closed · {fmt.pct(e.stability)} stable</div>
            </div>
          </div>
        </div>
        <button onClick={() => setOpen(!open)} className="mt-3 inline-flex items-center gap-1 pl-[52px] text-xs font-semibold text-indigo-600 hover:text-indigo-800">
          {open ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}{open ? "Hide plan" : "Show plan and readouts"}
        </button>
        {open && (
          <div className="mt-3 space-y-3 pl-[52px] text-sm text-slate-600 fade-in">
            {r && (
              <div className="rounded-xl border border-indigo-100 bg-indigo-50/50 px-3 py-2.5 text-[13px]">
                <div className="mb-1 flex items-center gap-1.5 text-xs font-semibold text-indigo-700"><Sparkles className="h-3.5 w-3.5" />Claude's biology check</div>
                <p>{r.reason}</p>
                {r.known_role && <p className="mt-1 text-xs text-slate-500"><b>Known role:</b> {r.known_role}</p>}
                {r.tools && <p className="mt-1 text-xs text-slate-500"><b>Tools / drugs:</b> {r.tools}</p>}
              </div>
            )}
            <div>
              <div className="mb-1 text-[11px] font-semibold uppercase tracking-wider text-slate-400">Measure these to see if it worked</div>
              <div className="flex flex-wrap gap-1.5">
                {e.readouts.map((g: string) => <span key={g} className="inline-flex items-center gap-1"><GeneChip g={g} lfc={e.readout_shift?.[g]} /><span className="text-[11px] tabular-nums text-slate-500">{fmt.fold(e.readout_shift?.[g] ?? 0)}</span></span>)}
              </div>
            </div>
            <div className="rounded-lg bg-slate-50 px-3 py-2 text-[13px]"><b className="text-slate-700">Suggested protocol: </b>{e.protocol}</div>
            <div className="text-xs text-slate-500">{e.toward} disease genes predicted to move back toward {c.denominator}, {e.away} further away. Gene is {fmt.fold(e.lfc)} in {c.numerator} (adjusted p {fmt.p(e.padj)}).</div>
            {cgr && (cgr.ok
              ? <div className="text-xs text-slate-500"><b>CellGemma ({cgr.decoder}):</b> predicted response {cgr.opposes_disease ? "opposes" : "does not clearly oppose"} the disease signature (similarity {cgr.cosine?.toFixed(2)}, {cgr.n_overlap} shared genes){cgr.mock ? " · running in mock mode" : ""}.</div>
              : <div className="text-xs text-amber-700">CellGemma call failed: {cgr.error}</div>)}
          </div>
        )}
      </div>
    </Card>
  );
}

function Simulator({ c }: { c: any }) {
  const { project, openGene } = useApp();
  const [gene, setGene] = useState("");
  const [mode, setMode] = useState<"knockdown" | "activation">("knockdown");
  const [res, setRes] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const run = async () => {
    if (!project || !gene.trim()) return;
    setBusy(true); setErr(null);
    try { setRes(await api.post(`/api/projects/${project.id}/virtual-lab/simulate`, { gene: gene.trim(), mode, contrast: c.id })); }
    catch (e: any) { setErr(e.message); setRes(null); }
    finally { setBusy(false); }
  };
  const chart = useMemo(() => {
    if (!res) return null;
    const rows = [...Object.entries(res.top_toward || {}).slice(0, 10).map(([g, v]) => ({ g, v: v as number, ok: true })),
      ...Object.entries(res.top_away || {}).slice(0, 6).map(([g, v]) => ({ g, v: v as number, ok: false }))].reverse();
    return {
      grid: { left: 8, right: 40, top: 8, bottom: 30, containLabel: true },
      tooltip: { formatter: (p: any) => `<b>${rows[p.dataIndex].g}</b><br/>predicted ${fmt.fold(rows[p.dataIndex].v)}<br/>${rows[p.dataIndex].ok ? "moves toward healthy" : "moves away"}` },
      xAxis: axis("predicted log2 change", { type: "value" }),
      yAxis: { type: "category", data: rows.map((r) => r.g), axisLabel: { fontSize: 11, color: "#334155", fontFamily: "ui-monospace, monospace" }, axisTick: { show: false }, axisLine: { show: false } },
      series: [{ type: "bar", barMaxWidth: 12, data: rows.map((r) => ({ value: +r.v.toFixed(3), itemStyle: { color: r.ok ? "#00b894" : "#f2a600", borderRadius: 3 } })) }],
    };
  }, [res]);
  return (
    <Card id="simulator">
      <CardHeader icon={<FlaskRound className="h-4 w-4" />} title="Try any gene" subtitle="Predict what happens to the disease signature if you knock a gene down or boost it." />
      <div className="px-5 pb-5">
        <div className="flex flex-wrap items-center gap-2">
          <input value={gene} onChange={(e) => setGene(e.target.value)} onKeyDown={(e) => e.key === "Enter" && run()} placeholder="Gene, e.g. STAT1"
            className="h-9 w-44 rounded-xl border border-slate-200 px-3 font-mono text-sm outline-none focus:border-indigo-400" />
          <Tabs value={mode} onChange={setMode} items={[{ value: "knockdown", label: "Knock down" }, { value: "activation", label: "Boost" }]} />
          <Button variant="primary" disabled={busy || !gene.trim()} onClick={run} icon={busy ? <Spinner /> : <Play className="h-4 w-4" />}>Simulate</Button>
        </div>
        {err && <div className="mt-3 text-sm text-red-600">{err}</div>}
        {res && (
          <div className="mt-4 fade-in">
            <p className="text-sm text-slate-700">{res.plain}</p>
            <div className="mt-2 max-w-md"><GapBar value={res.reversal} /></div>
            {chart && <Chart option={chart} height={360} onClick={(p) => openGene(p.name)} />}
            <div className="text-xs text-slate-500">Green = disease genes predicted to move back toward {c.denominator}. Amber = predicted to move further away.</div>
          </div>
        )}
      </div>
    </Card>
  );
}

export function VirtualLab() {
  const { project, runStep, jobs, setStep, isHl } = useApp();
  const st = project?.steps.virtual_lab.status;
  const done = st === "done" || st === "stale";
  const { data } = useResource<any>(done ? "/virtual-lab" : null);
  const { data: de } = useResource<any>(project?.steps.de.status === "done" ? "/de" : null);
  const running = jobs.some((j) => j.kind === "virtual_lab" && (j.status === "running" || j.status === "queued"));
  const [showAll, setShowAll] = useState(false);

  const c = de?.contrasts?.find((x: any) => x.id === data?.contrast);
  const levelContrasts = (de?.contrasts || []).filter((x: any) => x.kind !== "interaction");

  const scatter = useMemo(() => {
    if (!data) return null;
    const all = data.all.slice(0, 80);
    return {
      grid: { left: 56, right: 64, top: 16, bottom: 48 },
      tooltip: { formatter: (p: any) => { const e = all[p.dataIndex]; return `<b>${e.mode === "knockdown" ? "Knock down" : "Boost"} ${e.gene}</b><br/>closes ${fmt.pct(Math.max(0, e.reversal))} of the gap<br/>stability ${fmt.pct(e.stability)}`; } },
      xAxis: axis("share of the gap closed", { type: "value", axisLabel: { formatter: (v: number) => fmt.pct(v), color: COLORS.mute, fontSize: 11 } }),
      yAxis: axis("prior evidence (regulator / pathway hub)", { type: "value", nameGap: 38, max: 1 }),
      series: [{ type: "scatter", data: all.map((e: any) => ({ value: [Math.max(0, e.reversal), e.prior], name: e.gene,
        symbolSize: 6 + 10 * e.stability, itemStyle: { color: e.mode === "knockdown" ? COLORS.down : COLORS.up, opacity: 0.75, borderColor: "#fff", borderWidth: 1 } })),
        label: { show: true, formatter: (p: any) => (p.dataIndex < 8 ? p.name : ""), position: "right", fontSize: 10, color: "#334155" }, labelLayout: { hideOverlap: true } }],
    };
  }, [data]);

  if (!done) {
    return <RunPrompt step="virtual_lab" icon={<Beaker className="h-7 w-7" />} label="Rank experiments before you do them"
      disabled={project?.steps.de.status !== "done" && "Find the changed genes first."}
      desc="The virtual lab learns from your own samples which genes move together, then predicts which single knock-down or boost would push the disease state back toward healthy. Claude double-checks each idea against known biology, and CellGemma can add a single-cell model's opinion." />;
  }
  if (!data) return null;
  const exps = showAll ? data.experiments : data.experiments.slice(0, 6);
  const cc = c || { numerator: "disease", denominator: "control", id: data.contrast };

  return (
    <div className="fade-in">
      <StaleBanner step="virtual_lab" />
      <Verdict tone="info" title={data.headline}
        actions={<>
          <Button variant="primary" icon={<ArrowRight className="h-4 w-4" />} onClick={() => setStep("report")}>Build the report</Button>
          <AskButton q="Which of these virtual-lab experiments would you actually do first, and why? Be honest about the risks." />
          {levelContrasts.length > 1 && (
            <select disabled={running} value={data.contrast} onChange={(e) => runStep("virtual_lab", { contrast: e.target.value })}
              className="h-9 rounded-xl border border-slate-200 bg-white px-3 text-sm text-slate-700">
              {levelContrasts.map((x: any) => <option key={x.id} value={x.id}>Target: {x.label}</option>)}
            </select>
          )}
          {running && <Spinner className="h-5 w-5 text-indigo-500" />}
        </>}>
        Based on "{data.label}": {fmt.n(data.n_candidates)} candidate genes tested against a {data.signature_size}-gene disease signature, learned from {data.n_samples} samples.
      </Verdict>

      {data.observed?.length > 0 && (
        <Card className="mt-4" hl={isHl("panel", "reality_check")} id="reality_check">
          <div className="flex flex-wrap items-center gap-4 px-5 py-4">
            <div className="rounded-xl bg-emerald-50 p-2.5 text-emerald-600"><Info className="h-5 w-5" /></div>
            <div className="min-w-0 flex-1">
              <div className="text-sm font-semibold text-slate-900">Reality check from your own data</div>
              {data.observed.map((o: any) => <div key={o.contrast} className="text-sm text-slate-600">{o.plain}</div>)}
              <div className="text-xs text-slate-400">Use this as a yardstick: a single-gene idea that closes a similar share would be as strong as the treatment you already tested.</div>
            </div>
          </div>
        </Card>
      )}

      {!data.review && <div className="mt-4 flex items-center gap-2 rounded-xl border border-amber-200 bg-amber-50 px-4 py-2.5 text-sm text-amber-800"><TriangleAlert className="h-4 w-4" />Claude is not connected, so ideas have not been checked against known biology. Some may be backwards (for example a brake that rises with inflammation).</div>}

      <Section title="Ranked experiments">
        <div className="space-y-3">{exps.map((e: any, i: number) => <Experiment key={e.gene + e.mode} e={e} rank={i + 1} c={cc} cg={data.cellgemma} />)}</div>
        {data.experiments.length > 6 && <div className="mt-3 text-center"><Button variant="ghost" onClick={() => setShowAll(!showAll)}>{showAll ? "Show fewer" : `Show all ${data.experiments.length}`}</Button></div>}
      </Section>

      <div className="mt-8 grid grid-cols-1 xl:grid-cols-2 gap-5">
        <Simulator c={cc} />
        <Card>
          <CardHeader title="The whole field of candidates" subtitle="Right = bigger predicted effect. Up = more outside evidence. Blue = knock down, red = boost. Bigger dots are more stable across resampling." />
          <div className="px-3 pb-3">{scatter && <Chart option={scatter} height={360} />}</div>
        </Card>
      </div>

      <Section title="How it works and its limits">
        <Card>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-6 px-5 py-4 text-sm text-slate-600">
            <div><div className="mb-1 font-semibold text-slate-800">Method</div><p className="leading-relaxed">{data.method}</p>
              {data.cellgemma?.enabled
                ? <p className="mt-2 text-xs text-slate-500"><b>CellGemma:</b> {data.cellgemma.note}{data.cellgemma.error ? ` (${data.cellgemma.error})` : ""}</p>
                : <p className="mt-2 text-xs text-slate-500">Optional: connect CellGemma in Settings to add predictions from Google DeepMind's single-cell model for the top ideas.</p>}
            </div>
            <div><div className="mb-1 font-semibold text-slate-800">Be careful</div>
              <ul className="space-y-1.5">{data.limits.map((l: string, i: number) => <li key={i} className="flex gap-2"><TriangleAlert className="h-3.5 w-3.5 shrink-0 mt-0.5 text-amber-500" />{l}</li>)}</ul>
            </div>
          </div>
        </Card>
      </Section>
    </div>
  );
}
