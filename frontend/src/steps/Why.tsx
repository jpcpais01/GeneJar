import { ArrowRight, BookOpen, ChevronDown, ChevronRight, ExternalLink, Lightbulb, ShieldCheck, Sparkles, TriangleAlert } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { fmt } from "../api";
import { Chart, COLORS, axis } from "../components/Chart";
import { AskButton, Button, Card, CardHeader, GeneChip, Pill, RunPrompt, Section, StaleBanner, Tabs, Verdict, cx } from "../components/ui";
import { useApp, useResource } from "../store";

const CONF = { high: "green", medium: "amber", low: "slate" } as const;

function Story({ s, idx }: { s: any; idx: number }) {
  const { isHl } = useApp();
  const [open, setOpen] = useState(idx === 0);
  const up = s.direction === "up";
  return (
    <Card hl={isHl("story", String(idx)) || isHl("story", s.title)} className="overflow-hidden">
      <div className={cx("h-1", up ? "bg-red-400" : s.direction === "down" ? "bg-blue-400" : "bg-violet-400")} />
      <div className="px-5 py-4">
        <div className="flex items-start justify-between gap-3">
          <h3 className="text-[16px] font-semibold tracking-tight text-slate-900">{s.title}</h3>
          <div className="flex shrink-0 items-center gap-1.5">
            <Pill color={CONF[s.confidence as keyof typeof CONF] || "slate"}>{s.confidence} confidence</Pill>
            {s.verified ? <Pill color="green" icon={<ShieldCheck className="h-3 w-3" />}>checked</Pill> : <Pill color="amber">check names</Pill>}
          </div>
        </div>
        <p className="mt-2 text-[14px] leading-relaxed text-slate-700">{s.summary}</p>
        {s.genes?.length > 0 && <div className="mt-3 flex flex-wrap gap-1">{s.genes.map((g: string) => <GeneChip key={g} g={g} lfc={s.gene_lfc?.[g]} />)}</div>}
        <button onClick={() => setOpen(!open)} className="mt-3 inline-flex items-center gap-1 text-xs font-semibold text-indigo-600 hover:text-indigo-800">
          {open ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}{open ? "Hide evidence" : "Show evidence"}
        </button>
        {open && (
          <div className="mt-3 space-y-3 text-sm text-slate-600 fade-in">
            {s.detail && <p className="leading-relaxed">{s.detail}</p>}
            {s.themes?.length > 0 && (
              <div className="rounded-xl bg-slate-50 px-3 py-2.5">
                <div className="mb-1 text-[11px] font-semibold uppercase tracking-wider text-slate-400">Database evidence</div>
                {s.themes.map((t: any) => (
                  <div key={t.key} className="flex items-center justify-between gap-3 py-0.5 text-xs">
                    <span className="text-slate-700">{t.lead_name} <span className="text-slate-400">· {t.lead_library}{t.members?.length > 1 ? ` · +${t.members.length - 1} related` : ""}</span></span>
                    <span className="tabular-nums text-slate-500">p {fmt.p(t.padj)}</span>
                  </div>
                ))}
              </div>
            )}
            <div className="text-xs"><span className="font-semibold text-slate-700">Why this confidence: </span>{s.confidence_reason}</div>
            {s.caveats?.length > 0 && <div className="rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-800">{s.caveats.map((c: string, i: number) => <div key={i}>⚠ {c}</div>)}</div>}
            {s.unverified_mentions?.length > 0 && <div className="text-xs text-amber-700">Mentioned but not measured in your data: {s.unverified_mentions.join(", ")}</div>}
            {s.lab_followup && <div className="flex gap-2 rounded-lg bg-emerald-50 px-3 py-2 text-xs text-emerald-800"><Lightbulb className="h-3.5 w-3.5 shrink-0 mt-px" /><span><b>Check in the lab: </b>{s.lab_followup}</span></div>}
            {s.papers?.length > 0 && (
              <div>
                <div className="mb-1 text-[11px] font-semibold uppercase tracking-wider text-slate-400">Related papers (Europe PMC)</div>
                {s.papers.map((p: any, i: number) => (
                  <a key={i} href={p.url || "#"} target="_blank" rel="noreferrer" className="flex items-start gap-2 py-1 text-xs text-slate-600 hover:text-indigo-700">
                    <BookOpen className="h-3.5 w-3.5 shrink-0 mt-px text-slate-400" /><span>{p.title} <span className="text-slate-400">· {p.journal} {p.year}</span></span>
                  </a>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
    </Card>
  );
}

export function Why() {
  const { project, contrast, setContrast, setStep, runStep, jobs, isHl } = useApp();
  const st = project?.steps.why.status;
  const done = st === "done" || st === "stale";
  const { data: de } = useResource<any>(done ? "/de" : null);
  const cs: any[] = de?.contrasts || [];
  const c = cs.find((x) => x.id === contrast) || cs[0];
  useEffect(() => { if (c && c.id !== contrast) setContrast(c.id); }, [c, contrast, setContrast]);
  const { data, error } = useResource<any>(done && c ? `/why/${c.id}` : null, [c?.id]);
  const [dir, setDir] = useState<"up" | "down">("up");
  const [lib, setLib] = useState<string>("all");
  const running = jobs.some((j) => j.kind === "why" && (j.status === "running" || j.status === "queued"));

  const terms = useMemo(() => {
    const t: any[] = data?.enrichment?.[dir]?.terms || [];
    return lib === "all" ? t : t.filter((x) => x.library === lib);
  }, [data, dir, lib]);
  const libs = useMemo(() => Array.from(new Set<string>((data?.enrichment?.[dir]?.terms || []).map((t: any) => t.library))), [data, dir]);

  const themeChart = useMemo(() => {
    if (!data) return null;
    const rows = [
      ...data.enrichment.up.themes.slice(0, 8).map((t: any) => ({ ...t, d: 1 })),
      ...data.enrichment.down.themes.slice(0, 8).map((t: any) => ({ ...t, d: -1 })),
    ].map((t) => ({ name: t.lead_name, v: t.d * Math.min(50, -Math.log10(Math.max(t.padj, 1e-300))), d: t.d, n: t.genes.length, p: t.padj }))
      .sort((a, b) => a.v - b.v);
    if (!rows.length) return null;
    return {
      grid: { left: 8, right: 16, top: 8, bottom: 36, containLabel: true },
      tooltip: { formatter: (p: any) => { const r = rows[p.dataIndex]; return `<b>${r.name}</b><br/>${r.d > 0 ? "up" : "down"} · ${r.n} genes · adjusted p ${fmt.p(r.p)}`; } },
      xAxis: axis("← lower in " + (c?.numerator || "") + "   ·   strength (−log10 p)   ·   higher →", { type: "value", axisLabel: { formatter: (v: number) => Math.abs(v), color: COLORS.mute, fontSize: 11 } }),
      yAxis: { type: "category", data: rows.map((r) => r.name.length > 42 ? r.name.slice(0, 40) + "…" : r.name), axisLabel: { fontSize: 11, color: "#334155" }, axisTick: { show: false }, axisLine: { show: false } },
      series: [{ type: "bar", barMaxWidth: 14, data: rows.map((r) => ({ value: r.v, itemStyle: { color: r.d > 0 ? COLORS.up : COLORS.down, borderRadius: r.d > 0 ? [0, 4, 4, 0] : [4, 0, 0, 4] } })) }],
    };
  }, [data, c]);

  if (!done) {
    return <RunPrompt step="why" icon={<Lightbulb className="h-7 w-7" />} label="Explain why these genes change"
      disabled={project?.steps.de.status !== "done" && "Find the changed genes first."}
      desc="GeneJar checks your changed genes against GO, Reactome, Hallmark, WikiPathways and transcription-factor databases, groups the hits into themes, then asks Claude to write short, evidence-backed stories. Every gene and pathway Claude cites is checked against your data." />;
  }
  if (!c) return null;
  const stories = data?.stories;

  return (
    <div className="fade-in">
      <StaleBanner step="why" />
      <div className="mb-4 flex flex-wrap items-center gap-2">
        {cs.map((x) => (
          <button key={x.id} onClick={() => setContrast(x.id)} className={cx("rounded-full border px-3 py-1 text-[13px] font-medium transition-colors",
            x.id === c.id ? "border-indigo-500 bg-indigo-600 text-white" : "border-slate-200 bg-white text-slate-600 hover:border-slate-300", isHl("contrast", x.id) && "hl")}>{x.label}</button>
        ))}
      </div>
      {error && <Card><div className="px-5 py-6 text-sm text-slate-500">This comparison has not been explained yet. <Button size="sm" variant="primary" className="ml-2" onClick={() => runStep("why", { contrasts: [c.id] })}>Explain it now</Button></div></Card>}
      {stories && (
        <Verdict tone="info" title={stories.overview}
          actions={<>
            <Button variant="primary" icon={<ArrowRight className="h-4 w-4" />} onClick={() => setStep("virtual_lab")}>Plan experiments in the virtual lab</Button>
            <Button variant="secondary" disabled={running} icon={<Sparkles className="h-4 w-4" />} onClick={() => runStep("why", { contrasts: [c.id], use_llm: true })}>{running ? "Writing…" : stories.source === "claude" ? "Rewrite with Claude" : "Write stories with Claude"}</Button>
            <AskButton q={`Walk me through the biology of "${c.label}". What is the single most important story, and what would you test first?`} />
          </>}>
          <span className="inline-flex items-center gap-1.5 text-xs">
            {stories.source === "claude"
              ? <><Sparkles className="h-3.5 w-3.5 text-indigo-500" />Written by Claude ({stories.model}) from your results, then fact-checked against them.</>
              : <><TriangleAlert className="h-3.5 w-3.5 text-amber-500" />{stories.error ? `Claude could not be reached (${stories.error}). ` : "Claude is not connected, so these are template stories. "}Connect Claude in Settings for written explanations.</>}
          </span>
        </Verdict>
      )}

      {stories && (
        <Section title="Stories">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {stories.stories.map((s: any, i: number) => <Story key={i} s={s} idx={i} />)}
        </div>
        </Section>
      )}
      {stories?.removed?.length > 0 && (
        <div className="mt-3 rounded-xl border border-slate-200 bg-white px-4 py-3 text-xs text-slate-500">
          <div className="mb-1 font-semibold text-slate-700">Fact-check removed</div>
          {stories.removed.map((r: string, i: number) => <div key={i}>• {r}</div>)}
        </div>
      )}

      {data && (
        <>
          <Section title="Themes at a glance">
            <Card id="themes" hl={isHl("panel", "themes")}>
              <div className="px-3 py-3">{themeChart ? <Chart option={themeChart} height={Math.max(220, 30 * (Math.min(8, data.enrichment.up.themes.length) + Math.min(8, data.enrichment.down.themes.length)) + 50)} /> : <div className="px-2 py-6 text-sm text-slate-500">No themes passed the significance cut-off.</div>}</div>
            </Card>
          </Section>
          <Section title="All enriched terms" right={<div className="flex gap-2">
            <Tabs value={dir} onChange={(v) => { setDir(v); setLib("all"); }} items={[{ value: "up", label: `Up (${data.enrichment.up.n_genes} genes)` }, { value: "down", label: `Down (${data.enrichment.down.n_genes} genes)` }]} />
            <select value={lib} onChange={(e) => setLib(e.target.value)} className="rounded-lg border border-slate-200 bg-white px-2 text-xs"><option value="all">All databases</option>{libs.map((l) => <option key={l}>{l}</option>)}</select>
          </div>}>
            <Card>
              <div className="max-h-[520px] overflow-auto scroll-thin">
                <table className="w-full text-sm">
                  <thead className="sticky top-0 bg-white"><tr className="text-left text-[11px] uppercase tracking-wider text-slate-400 border-b border-slate-100">
                    <th className="px-5 py-2 font-semibold">Term</th><th className="px-3 py-2 font-semibold">Database</th>
                    <th className="px-3 py-2 font-semibold text-right">Genes hit</th><th className="px-3 py-2 font-semibold text-right">Enrichment</th><th className="px-3 py-2 font-semibold text-right">Adjusted p</th>
                  </tr></thead>
                  <tbody>
                    {terms.slice(0, 200).map((t: any) => (
                      <tr key={t.term_id} className={cx("border-b border-slate-50 align-top hover:bg-slate-50", isHl("term", t.term_id) && "hl")}>
                        <td className="px-5 py-2">
                          <a href={t.link} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 font-medium text-slate-800 hover:text-indigo-700">{t.name}<ExternalLink className="h-3 w-3 text-slate-300" /></a>
                          <div className="mt-1 flex flex-wrap gap-1">{t.hits.slice(0, 10).map((g: string) => <GeneChip key={g} g={g} />)}{t.hits.length > 10 && <span className="text-xs text-slate-400">+{t.hits.length - 10}</span>}</div>
                        </td>
                        <td className="px-3 py-2 text-xs text-slate-500 whitespace-nowrap">{t.library}</td>
                        <td className="px-3 py-2 text-right tabular-nums text-slate-600">{t.k} / {t.K}</td>
                        <td className="px-3 py-2 text-right tabular-nums text-slate-600">{t.fold.toFixed(1)}×</td>
                        <td className="px-3 py-2 text-right tabular-nums text-slate-600">{fmt.p(t.padj)}</td>
                      </tr>
                    ))}
                    {terms.length === 0 && <tr><td colSpan={5} className="px-5 py-8 text-center text-sm text-slate-400">No enriched terms.</td></tr>}
                  </tbody>
                </table>
              </div>
              <CardHeader title="" subtitle="Over-representation test (hypergeometric) against MSigDB collections, Benjamini–Hochberg adjusted per database. Background = all genes tested in this comparison." />
            </Card>
          </Section>
        </>
      )}
    </div>
  );
}
