"""Step 7 - Plain-language report (self-contained HTML), Excel tables and an R script that
reproduces the DESeq2 analysis with the original Bioconductor packages."""
from __future__ import annotations

import html
import io
import math
import time

import numpy as np
import pandas as pd

from . import __version__, llm
from .store import Project

E = html.escape

EXEC_SYSTEM = """You write the executive summary of an RNA-seq study report for wet-lab biologists. \
Use only the facts provided. Plain language, short sentences, no statistics jargon (say 'clearly higher' \
rather than 'padj < 0.05'). Be honest about caveats (sample problems, cell-composition effects, model limits)."""

EXEC_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["title", "paragraphs", "key_findings", "next_steps"],
               "properties": {"title": {"type": "string"},
                              "paragraphs": {"type": "array", "items": {"type": "string"}},
                              "key_findings": {"type": "array", "items": {"type": "string"}},
                              "next_steps": {"type": "array", "items": {"type": "string"}}}}

CSS = """
:root{--ink:#0f172a;--mute:#64748b;--line:#e2e8f0;--accent:#4f46e5;--up:#dc2626;--down:#2563eb;--bg:#f8fafc}
*{box-sizing:border-box}body{font-family:Inter,ui-sans-serif,system-ui,-apple-system,Segoe UI,Roboto,sans-serif;color:var(--ink);
margin:0;background:var(--bg);line-height:1.55}main{max-width:920px;margin:0 auto;padding:48px 28px 80px;background:#fff}
h1{font-size:30px;margin:0 0 4px;letter-spacing:-.02em}h2{font-size:21px;margin:44px 0 10px;padding-top:18px;border-top:1px solid var(--line)}
h3{font-size:16px;margin:24px 0 6px}.mute{color:var(--mute)}.lead{font-size:17px}.pill{display:inline-block;padding:1px 9px;border-radius:99px;
font-size:12px;font-weight:600;background:#eef2ff;color:var(--accent);margin-right:6px}.pill.up{background:#fee2e2;color:var(--up)}
.pill.down{background:#dbeafe;color:var(--down)}.pill.warn{background:#fef3c7;color:#b45309}.pill.bad{background:#fee2e2;color:#b91c1c}
.card{border:1px solid var(--line);border-radius:14px;padding:16px 18px;margin:12px 0;background:#fff}
table{border-collapse:collapse;width:100%;font-size:13px;margin:8px 0}th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--line)}
th{color:var(--mute);font-weight:600;font-size:12px;text-transform:uppercase;letter-spacing:.04em}
details{margin:6px 0}summary{cursor:pointer;color:var(--accent);font-weight:600;font-size:13px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px}.stat{font-size:26px;font-weight:700}
a{color:var(--accent)}ul{padding-left:20px}.foot{font-size:12px;color:var(--mute);margin-top:40px}
@media print{body{background:#fff}main{padding:0}details{display:block}details>*{display:block}h2{break-before:auto}.card{break-inside:avoid}}
"""


def volcano_svg(t: pd.DataFrame, highlight: list[str], w: int = 560, h: int = 300) -> str:
    df = t.dropna(subset=["padj"]).copy()
    if df.empty:
        return ""
    df["y"] = -np.log10(df["padj"].clip(lower=1e-300))
    xmax = max(1.0, float(df["log2FoldChange"].abs().quantile(0.999)) * 1.1)
    ymax = max(2.0, float(df["y"].quantile(0.999)) * 1.08)
    pad = 36

    def X(v):
        return pad + (min(max(v, -xmax), xmax) + xmax) / (2 * xmax) * (w - 2 * pad)

    def Y(v):
        return h - pad - min(v, ymax) / ymax * (h - 2 * pad)
    pts = []
    sample = pd.concat([df[df["significant"]], df[~df["significant"]].sample(min(1200, (~df["significant"]).sum()), random_state=0)])
    for g, r in sample.iterrows():
        col = "#cbd5e1"
        if r["significant"]:
            col = "#dc2626" if r["log2FoldChange"] > 0 else "#2563eb"
        pts.append(f'<circle cx="{X(r["log2FoldChange"]):.1f}" cy="{Y(r["y"]):.1f}" r="2.1" fill="{col}" fill-opacity=".6"/>')
    labels = []
    for g in highlight[:10]:
        if g in df.index:
            r = df.loc[g]
            labels.append(f'<text x="{X(r["log2FoldChange"]) + 4:.1f}" y="{Y(r["y"]) - 3:.1f}" font-size="10" fill="#0f172a">{E(g)}</text>')
    axes = (f'<line x1="{pad}" y1="{h - pad}" x2="{w - pad}" y2="{h - pad}" stroke="#94a3b8"/>'
            f'<line x1="{X(0):.1f}" y1="{pad}" x2="{X(0):.1f}" y2="{h - pad}" stroke="#e2e8f0"/>'
            f'<text x="{w / 2}" y="{h - 8}" font-size="11" text-anchor="middle" fill="#64748b">log2 fold change (right = higher)</text>'
            f'<text x="12" y="{h / 2}" font-size="11" fill="#64748b" transform="rotate(-90 12 {h / 2})" text-anchor="middle">evidence (-log10 padj)</text>')
    return f'<svg viewBox="0 0 {w} {h}" width="100%" role="img">{axes}{"".join(pts)}{"".join(labels)}</svg>'


def _exec_summary(p: Project, facts: str) -> dict:
    if llm.available():
        try:
            return llm.structured(EXEC_SYSTEM, facts, EXEC_SCHEMA, effort="medium") | {"source": "claude"}
        except llm.LLMError:
            pass
    return {"title": p.meta["name"], "paragraphs": [facts.split("\n")[0]], "key_findings": [], "next_steps": [],
            "source": "rules"}


def build(p: Project, use_llm: bool = True) -> str:
    m = p.meta
    up = p.load_json("upload") or {}
    q = p.load_json("qc") or {}
    dc = p.load_json("deconvolution") or {}
    de = p.load_json("de") or {"contrasts": []}
    vl = p.load_json("virtual_lab") or {}
    tables = p.load_obj("de_tables") or {}
    excluded = m["settings"].get("excluded", [])

    facts = [f"Study: {m['name']}. {m.get('description', '')}",
             f"Data: {up.get('summary', {}).get('n_samples')} samples, {up.get('summary', {}).get('n_genes')} genes. "
             f"Groups: {up.get('summary', {}).get('groups')}",
             f"Quality: {q.get('headline', '')} {' '.join(q.get('points', []))} Excluded: {', '.join(excluded) or 'none'}.",
             f"Cell make-up: {dc.get('headline', '')}"]
    for c in de["contrasts"]:
        st = p.load_json(f"stories/{c['id']}") or {}
        facts.append(f"Comparison '{c['label']}': {c['headline']} Stories: " +
                     "; ".join(f"{s['title']} ({s['confidence']})" for s in st.get("stories", [])[:5]))
    if vl:
        facts.append(f"Virtual lab: {vl.get('headline', '')} " + " ".join(o["plain"] for o in vl.get("observed", [])))
    summary = _exec_summary(p, "\n".join(facts)) if use_llm else {"title": m["name"], "paragraphs": [facts[0]],
                                                                    "key_findings": [], "next_steps": [], "source": "rules"}

    H = [f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
         f"<title>{E(m['name'])} - GeneJar report</title><style>{CSS}</style></head><body><main>",
         f"<div class='mute'>GeneJar report · {time.strftime('%d %B %Y')}</div><h1>{E(summary.get('title') or m['name'])}</h1>"]
    for para in summary.get("paragraphs", []):
        H.append(f"<p class='lead'>{E(para)}</p>")
    if summary.get("key_findings"):
        H.append("<div class='card'><h3 style='margin-top:0'>Key findings</h3><ul>" +
                 "".join(f"<li>{E(k)}</li>" for k in summary["key_findings"]) + "</ul></div>")
    if summary.get("next_steps"):
        H.append("<div class='card'><h3 style='margin-top:0'>Suggested next steps</h3><ul>" +
                 "".join(f"<li>{E(k)}</li>" for k in summary["next_steps"]) + "</ul></div>")

    # Data & quality
    s = up.get("summary", {})
    H.append("<h2>1. The data</h2>")
    H.append(f"<div class='grid'><div class='card'><div class='stat'>{s.get('n_samples', '?')}</div><div class='mute'>samples</div></div>"
             f"<div class='card'><div class='stat'>{s.get('n_genes', 0):,}</div><div class='mute'>genes measured</div></div>"
             f"<div class='card'><div class='stat'>{s.get('median_library', 0) / 1e6:.1f}M</div><div class='mute'>median reads per sample</div></div></div>")
    H.append(f"<p>Groups: {E(s.get('groups', ''))}</p>")
    fixes = [i for i in up.get("issues", []) if i["severity"] in ("fixed", "error", "warning")]
    if fixes:
        H.append("<details><summary>What GeneJar checked and repaired in the files</summary><ul>" +
                 "".join(f"<li><b>{E(i['title'])}</b>: {E(i['detail'])}</li>" for i in fixes) + "</ul></details>")

    H.append("<h2>2. Sample quality</h2>")
    H.append(f"<p class='lead'>{E(q.get('headline', 'Not run.'))}</p>")
    for pt in q.get("points", []):
        H.append(f"<p>• {E(pt)}</p>")
    bad = [x for x in q.get("samples", []) if x["status"] != "ok"]
    if bad:
        H.append("<table><tr><th>Sample</th><th>Verdict</th><th>Why</th><th>In analysis</th></tr>")
        for x in bad:
            cls = "bad" if x["status"] == "problem" else "warn"
            H.append(f"<tr><td>{E(x['id'])}</td><td><span class='pill {cls}'>{E(x['status'])}</span></td><td>" +
                     "<br>".join(E(r["title"] + ": " + r["plain"]) for r in x["reasons"]) +
                     f"</td><td>{'no' if x['id'] in excluded else 'yes'}</td></tr>")
        H.append("</table>")
    for hf in q.get("hidden_factors", []):
        H.append(f"<p><span class='pill'>{E(hf['name'])}</span>{E(hf['interpretation'])}</p>")

    H.append("<h2>3. Cell make-up</h2>")
    H.append(f"<p class='lead'>{E(dc.get('headline', 'Not run.'))}</p>")
    for pt in dc.get("points", []):
        H.append(f"<p>• {E(pt)}</p>")
    if dc.get("comparisons"):
        comp = dc["comparisons"][0]
        H.append(f"<table><tr><th>Cell type</th><th>{E(comp['level'])} vs {E(comp['reference'])}</th><th>Clear difference?</th></tr>")
        for r in sorted(comp["rows"], key=lambda r: -abs(r["log2_ratio"])):
            H.append(f"<tr><td>{E(r['cell_type'])}</td><td>×{r['fold']:.2f}</td><td>{'yes' if r['shift'] else 'no'}</td></tr>")
        H.append("</table>")
        H.append(f"<p class='mute'>{E(dc.get('explain', ''))}</p>")

    H.append("<h2>4. What changed, and why</h2>")
    H.append(f"<p class='mute'>{E(de.get('engine', ''))}. A gene counts as changed when the adjusted p-value is below "
             f"{de.get('thresholds', {}).get('padj', 0.05)} and it changes at least 1.5-fold.</p>")
    for c in de["contrasts"]:
        st = p.load_json(f"stories/{c['id']}") or {}
        t = tables.get(c["id"])
        H.append(f"<h3>{E(c['label'])}</h3><p class='mute'>{E(c['question'])} · {c['n_a']} vs {c['n_b']} samples · "
                 f"{E(c['model_plain'])}</p>")
        H.append(f"<p><span class='pill up'>{c['n_up']} up</span><span class='pill down'>{c['n_down']} down</span> {E(c['headline'])}</p>")
        if t is not None:
            H.append(volcano_svg(t, c["top_up"][:5] + c["top_down"][:5]))
        if st.get("overview"):
            H.append(f"<p>{E(st['overview'])}</p>")
        for story in st.get("stories", []):
            pill = {"up": "up", "down": "down"}.get(story["direction"], "")
            H.append(f"<div class='card'><span class='pill {pill}'>{E(story['direction'])}</span>"
                     f"<span class='pill'>{E(story['confidence'])} confidence</span><h3 style='margin:6px 0'>{E(story['title'])}</h3>"
                     f"<p>{E(story['summary'])}</p>")
            if story.get("caveats"):
                H.append("<p class='mute'>Caveat: " + E(" ".join(story["caveats"])) + "</p>")
            H.append(f"<p><b>Lab follow-up:</b> {E(story.get('lab_followup', ''))}</p><details><summary>Evidence</summary>"
                     f"<p>{E(story['detail'])}</p><ul>")
            for th in story.get("themes", []):
                H.append(f"<li>{E(th['lead_name'])} ({E(th['lead_library'])}), adjusted p = {th['padj']:.1e}</li>")
            H.append("</ul><table><tr><th>Gene</th><th>log2 fold change</th><th>adjusted p</th></tr>")
            for g in story.get("genes", [])[:12]:
                if g in story.get("gene_lfc", {}):
                    H.append(f"<tr><td>{E(g)}</td><td>{story['gene_lfc'][g]:+.2f}</td><td>{story['gene_padj'].get(g, float('nan')):.1e}</td></tr>")
            H.append("</table>")
            for paper in story.get("papers", [])[:3]:
                H.append(f"<p class='mute'>📄 <a href='{E(paper.get('url') or '#')}'>{E(paper['title'])}</a> "
                         f"({E(str(paper.get('year', '')))})</p>")
            H.append("</details></div>")

    if vl:
        H.append("<h2>5. Ideas for the bench (virtual lab)</h2>")
        H.append(f"<p class='lead'>{E(vl.get('headline', ''))}</p>")
        for o in vl.get("observed", []):
            H.append(f"<p>Reality check: {E(o['plain'])}</p>")
        H.append("<table><tr><th>#</th><th>Experiment</th><th>Predicted effect</th><th>Measure</th><th>Review</th></tr>")
        for i, e in enumerate(vl.get("experiments", [])[:8], 1):
            rv = e.get("review") or {}
            H.append(f"<tr><td>{i}</td><td><b>{E(e['title'])}</b><br><span class='mute'>{E(e.get('gene_name', ''))}</span></td>"
                     f"<td>closes ~{max(e['reversal'], 0):.0%} of the gap</td><td>{E(', '.join(e['readouts'][:3]))}</td>"
                     f"<td>{E(rv.get('verdict', '').replace('_', ' '))}<br><span class='mute'>{E(rv.get('reason', ''))}</span></td></tr>")
        H.append("</table><p class='mute'>" + E(vl.get("method", "")) + " " + E(" ".join(vl.get("limits", []))) + "</p>")

    H.append("<h2>Methods</h2><ul>")
    H.append(f"<li>Analysis by GeneJar {__version__}. Statistics: {E(de.get('engine', 'DESeq2'))}.</li>")
    H.append("<li>Quality control: library size, detected genes, mitochondrial/hemoglobin read share, sex-gene check "
             "(XIST vs Y-chromosome genes), correlation and PCA outliers, group-affinity check, hidden factors by "
             "residual PCA with parallel analysis.</li>")
    H.append("<li>Cell types: marker-gene scores (relative abundance), Welch t-test with BH correction.</li>")
    covs = ", ".join(c["name"] for c in de.get("covariates", [])) or "none"
    H.append(f"<li>Corrections included in DESeq2 models where estimable: {E(covs)}.</li>")
    H.append("<li>Enrichment: hypergeometric over-representation against tested genes; MSigDB 2026.1 Hallmark, GO, "
             "Reactome, WikiPathways and GTRD collections (CC BY 4.0); BH correction per library.</li>")
    if summary.get("source") == "claude" or any((p.load_json(f"stories/{c['id']}") or {}).get("source") == "claude" for c in de["contrasts"]):
        H.append(f"<li>Explanations drafted by Claude ({E(llm.model())}) from the statistics only; every cited gene and "
                 "gene set was verified against the results.</li>")
    H.append("</ul><p class='foot'>Generated by GeneJar. Results are for research use; virtual-lab predictions are hypotheses.</p>")
    H.append("</main></body></html>")
    return "".join(H)


def excel(p: Project) -> bytes:
    tables = p.load_obj("de_tables") or {}
    de = p.load_json("de") or {"contrasts": []}
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        pd.DataFrame([{k: c[k] for k in ("label", "question", "n_a", "n_b", "n_up", "n_down", "model")}
                      for c in de["contrasts"]]).to_excel(xw, sheet_name="Overview", index=False)
        for i, c in enumerate(de["contrasts"], 1):
            t = tables.get(c["id"])
            if t is None:
                continue
            out = t.rename(columns={"mean_a": f"mean_{c['numerator']}", "mean_b": f"mean_{c['denominator']}"})
            out.sort_values("padj").to_excel(xw, sheet_name=f"{i} {c['label']}"[:31].replace("/", "-").replace("?", ""))
    return buf.getvalue()


def r_script(p: Project) -> str:
    de = p.load_json("de") or {"contrasts": []}
    samples = p.samples()
    ex = p.settings.get("excluded", [])
    lines = ["# Reproduce GeneJar's DESeq2 analysis with Bioconductor (DESeq2) and GO enrichment (clusterProfiler).",
             "# Files: counts.csv (genes x samples, raw counts) and samples.csv exported from GeneJar.",
             "library(DESeq2)", "library(clusterProfiler)", "library(org.Hs.eg.db)", "",
             'counts <- as.matrix(read.csv("counts.csv", row.names = 1, check.names = FALSE))',
             'samples <- read.csv("samples.csv", row.names = 1, check.names = FALSE, stringsAsFactors = TRUE)',
             f"excluded <- c({', '.join(repr(x) for x in ex)})",
             "keep <- setdiff(colnames(counts), excluded)",
             "counts <- counts[, keep]; samples <- samples[keep, , drop = FALSE]", ""]
    for c in de["contrasts"]:
        lines.append(f"## {c['label']}  ({c['question']})")
        lines.append(f"s <- samples[c({', '.join(repr(x) for x in c['samples'])}), , drop = FALSE]")
        covs = [x for x in c["covariates"] if not x.startswith("Hidden factor")]
        hidden = [x for x in c["covariates"] if x.startswith("Hidden factor")]
        if hidden:
            lines.append(f"# GeneJar also corrected for {', '.join(hidden)} (estimated from the data; use sva::svaseq to "
                         "re-estimate them in R).")
        terms = []
        if c.get("paired"):
            pairing = next((x for x in samples.columns if x.lower() in ("donor", "patient", "subject", "individual")), "donor")
            terms.append(pairing)
        terms += [f"`{x}`" for x in covs]
        if c["kind"] == "interaction":
            lines.append(f"s${c['other_factor']} <- relevel(factor(s${c['other_factor']}), ref = '{c['other_levels'][1]}')")
            lines.append(f"s${c['factor']} <- relevel(factor(s${c['factor']}), ref = '{c['denominator']}')")
            design = " + ".join(terms + [f"{c['other_factor']}:{c['factor']}" if c.get("paired") else f"{c['other_factor']} * {c['factor']}"])
            lines.append("# For the paired interaction model, see the DESeq2 vignette section on 'group-specific condition "
                         "effects, individuals nested within groups'.")
        else:
            lines.append(f"s${c['factor']} <- relevel(factor(s${c['factor']}), ref = '{c['denominator']}')")
            design = " + ".join(terms + [c["factor"]])
        lines += [f"dds <- DESeqDataSetFromMatrix(counts[, rownames(s)], s, design = ~ {design})",
                  "dds <- dds[rowSums(counts(dds) >= 10) >= 3, ]", "dds <- DESeq(dds)",
                  f"res <- results(dds, name = resultsNames(dds)[length(resultsNames(dds))], alpha = 0.05)",
                  "summary(res)",
                  "up <- rownames(subset(res, padj < 0.05 & log2FoldChange >= 0.58))",
                  "ego <- enrichGO(up, OrgDb = org.Hs.eg.db, keyType = 'SYMBOL', ont = 'BP', universe = rownames(res))",
                  "head(as.data.frame(ego))", ""]
    return "\n".join(lines)
