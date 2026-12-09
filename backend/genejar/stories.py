"""Step 5b - The 'why' layer: turn statistics into grounded, plain-language stories.

Claude receives only the evidence (DE genes with their statistics, enriched gene-set themes
with database IDs, cell-composition shifts and QC caveats) and must cite that evidence for
every story. GeneJar then verifies each citation against the actual results and removes
anything unsupported, so every claim on screen is one click away from its source.
"""
from __future__ import annotations

import re

import pandas as pd

from . import literature, llm
from . import reference as ref

SYSTEM = """You are the explanation engine of GeneJar, an RNA-seq analysis suite used by a bioinformatician \
and the wet-lab biologists they work with. You receive the results of a DESeq2 comparison plus gene-set \
enrichment themes (with database identifiers) and must explain WHY the genes changed, as a small number of \
clear biological stories.

Rules:
- Ground every story in the evidence provided. Cite theme ids (like "up:T1") and gene symbols that appear in \
the provided tables. Never cite a gene or theme that is not in the input.
- Statistics are the judge: don't claim effects the data don't show, don't overstate weak themes, and say \
when a theme may reflect changed cell composition rather than changed gene activity (themes and genes carry \
a composition share; above ~0.3 deserves a caveat).
- Write the summary for a wet-lab scientist with no statistics background: short sentences, no jargon, \
explain any technical term in passing. Write the detail for a bioinformatician: specific, mention key genes, \
direction and size of change.
- Suggest one concrete, cheap lab follow-up per story (e.g. qPCR of named genes, a staining, a cytokine assay).
- Prefer 3 to 6 stories, ordered by importance. Merge overlapping themes into one story.
- Confidence: high = strong, consistent multi-gene evidence; medium = clear but smaller or composition-linked; \
low = suggestive only."""

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["overview", "stories"],
    "properties": {
        "overview": {"type": "string", "description": "2-3 sentence plain-language overview of the comparison."},
        "stories": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["title", "summary", "detail", "direction", "theme_ids", "genes", "confidence",
                             "confidence_reason", "caveats", "lab_followup"],
                "properties": {
                    "title": {"type": "string"},
                    "summary": {"type": "string"},
                    "detail": {"type": "string"},
                    "direction": {"type": "string", "enum": ["up", "down", "mixed"]},
                    "theme_ids": {"type": "array", "items": {"type": "string"}},
                    "genes": {"type": "array", "items": {"type": "string"}},
                    "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
                    "confidence_reason": {"type": "string"},
                    "caveats": {"type": "array", "items": {"type": "string"}},
                    "lab_followup": {"type": "string"},
                },
            },
        },
    },
}


def _evidence_bundle(contrast: dict, res: pd.DataFrame, enr: dict, deconv: dict | None, qc: dict | None) -> str:
    lines = [f"COMPARISON: {contrast['label']}", f"Question: {contrast['question']}",
             f"Model: {contrast['model_plain']}",
             f"Samples: {contrast['n_a']} {contrast['numerator']} vs {contrast['n_b']} {contrast['denominator']}",
             f"Significant genes: {contrast['n_up']} up, {contrast['n_down']} down "
             "(padj < 0.05 and fold change >= 1.5)", ""]
    sig = res[res["significant"]]
    for direction, sign in (("UP", 1), ("DOWN", -1)):
        sub = sig[sig["log2FoldChange"] * sign > 0].sort_values("padj").head(40)
        lines.append(f"TOP {direction} GENES (symbol | full name | log2FC | padj | composition-linked):")
        for g, r in sub.iterrows():
            info = ref.gene_info(g)
            lines.append(f"  {g} | {info.name if info else ''} | {r['log2FoldChange']:.2f} | {r['padj']:.1e} | "
                         f"{r['composition'] or '-'}")
        lines.append("")
    for direction in ("up", "down"):
        lines.append(f"ENRICHED THEMES IN {direction.upper()} GENES (id | lead gene set | library | source id | padj "
                     "| #terms merged | composition share | hit genes):")
        tmap = {t["term_id"]: t for t in enr[direction]["terms"]}
        for th in enr[direction]["themes"][:12]:
            lead = tmap[th["lead"]]
            members = "; ".join(tmap[m]["name"] for m in th["members"][1:5])
            lines.append(f"  {direction}:{th['id']} | {lead['name']} | {lead['library']} | {lead['source_id']} | "
                         f"{th['padj']:.1e} | {th['n_terms']} | {th['composition_share']:.2f} | "
                         f"{', '.join(th['genes'][:25])}" + (f" | related: {members}" if members else ""))
        lines.append("")
    if deconv and deconv.get("comparisons"):
        lines.append("CELL COMPOSITION SHIFTS (marker-based, relative):")
        for comp in deconv["comparisons"]:
            sh = [f"{r['cell_type']} x{r['fold']:.2f}" for r in comp["rows"] if r["shift"]]
            if sh:
                lines.append(f"  {comp['level']} vs {comp['reference']}: " + ", ".join(sh))
        lines.append("")
    if qc:
        lines.append("QC NOTES: " + " ".join(qc.get("points", [])))
    return "\n".join(lines)


def _validate(raw: dict, res: pd.DataFrame, enr: dict) -> tuple[list[dict], list[str]]:
    themes = {f"{d}:{t['id']}": (d, t) for d in ("up", "down") for t in enr[d]["themes"]}
    tested = set(res.index)
    sig = set(res.index[res["significant"]])
    removed: list[str] = []
    stories = []
    for s in raw.get("stories", []):
        tids = [t for t in s.get("theme_ids", []) if t in themes]
        bad_t = [t for t in s.get("theme_ids", []) if t not in themes]
        genes = [g for g in s.get("genes", []) if g in tested]
        bad_g = [g for g in s.get("genes", []) if g not in tested]
        if bad_t or bad_g:
            removed.append(f"'{s.get('title')}': dropped citations not found in the results: " + ", ".join(bad_t + bad_g))
        if not tids and len([g for g in genes if g in sig]) < 3:
            removed.append(f"Removed story '{s.get('title')}' because its evidence couldn't be verified.")
            continue
        # check gene-looking words in the text against the data
        text = " ".join([s.get("summary", ""), s.get("detail", "")])
        mentioned = set(re.findall(r"\b[A-Z][A-Z0-9]{1,9}\b", text))
        hg = ref.hgnc().index
        unverified = sorted(g for g in mentioned if g in hg and g not in tested)
        ev_genes = sorted(set(genes) | {g for t in tids for g in themes[t][1]["genes"]})
        lfc = {g: float(res.at[g, "log2FoldChange"]) for g in ev_genes if g in tested}
        padj = {g: float(res.at[g, "padj"]) for g in ev_genes if g in tested and pd.notna(res.at[g, "padj"])}
        stories.append({**s, "theme_ids": tids, "genes": genes, "evidence_genes": ev_genes[:60],
                        "gene_lfc": lfc, "gene_padj": padj,
                        "themes": [{"key": t, "direction": themes[t][0], **{k: v for k, v in themes[t][1].items()
                                                                           if k != "genes"}} for t in tids],
                        "unverified_mentions": unverified, "verified": not unverified})
    return stories, removed


def _p(v: float) -> str:
    return "< 1e-300" if v <= 0 else (f"= {v:.1e}" if v < 1e-3 else f"= {v:.3f}")


def _fallback(contrast: dict, res: pd.DataFrame, enr: dict) -> dict:
    stories = []
    tmap = {d: {t["term_id"]: t for t in enr[d]["terms"]} for d in ("up", "down")}
    for d in ("up", "down"):
        for th in enr[d]["themes"][:3]:
            lead = tmap[d][th["lead"]]
            g = th["genes"][:6]
            word = "higher" if d == "up" else "lower"
            stories.append({
                "title": lead["name"],
                "summary": (f"Genes involved in '{lead['name']}' are {word} in {contrast['numerator']} than "
                            f"in {contrast['denominator']} (for example {', '.join(g[:4])})."),
                "detail": (f"{lead['k']} of the {enr[d]['n_genes']} genes that go {d} belong to the "
                           f"{lead['library']} set '{lead['name']}' ({lead['K']} genes), about "
                           f"{lead['fold']:.0f}x more than chance would give (adjusted p {_p(lead['padj'])})"
                           + (f"; {th['n_terms']} closely related terms were merged into this theme." if th['n_terms'] > 1 else ".")),
                "direction": d, "theme_ids": [f"{d}:{th['id']}"], "genes": g,
                "confidence": "high" if th["padj"] < 1e-6 else ("medium" if th["padj"] < 1e-3 else "low"),
                "confidence_reason": f"Database enrichment, adjusted p {_p(th['padj'])}.",
                "caveats": (["Many of these genes track cell-type shifts, so this may partly reflect composition."]
                            if th["composition_share"] > 0.3 else []),
                "lab_followup": f"Confirm by qPCR of {', '.join(g[:3])}."})
    n = contrast["n_up"] + contrast["n_down"]
    return {"overview": f"{n} genes change in {contrast['label']}. These are the strongest themes from the pathway databases.",
            "stories": stories}


def run(contrast: dict, res: pd.DataFrame, enr: dict, deconv: dict | None, qc: dict | None,
        use_llm: bool = True, with_literature: bool = True) -> dict:
    source = "claude"
    error = None
    raw = None
    if use_llm and llm.available():
        try:
            raw = llm.structured(SYSTEM, _evidence_bundle(contrast, res, enr, deconv, qc), SCHEMA)
        except llm.LLMError as e:
            error = str(e)
    if raw is None:
        raw = _fallback(contrast, res, enr)
        source = "rules"
    stories, removed = _validate(raw, res, enr)
    if with_literature:
        for s in stories:
            topic = s["themes"][0]["lead_name"] if s["themes"] else s["title"]
            s["papers"] = literature.search(literature.gene_topic_query(s["genes"] or s["evidence_genes"], topic), 3)
    return {"contrast": contrast["id"], "overview": raw.get("overview", ""), "stories": stories,
            "removed": removed, "source": source, "model": llm.model() if source == "claude" else None,
            "error": error}
