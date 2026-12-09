"""Glue between the analysis modules and project storage. Used by the API and the agent."""
from __future__ import annotations

import os

import pandas as pd

from . import de as demod
from . import deconv, enrich, ingest, llm, qc, stories
from . import virtual_lab as vlab
from .store import Project

N_CPUS = int(os.environ.get("GENEJAR_CPUS", os.cpu_count() or 2))


# ---- Step 1 ---------------------------------------------------------------------------

def ingest_files(p: Project, counts_bytes: bytes, counts_name: str, samples_bytes: bytes, samples_name: str) -> dict:
    raw_c = ingest.read_table(counts_bytes, counts_name)
    counts, issues, info = ingest.parse_counts(raw_c)
    raw_s = ingest.read_table(samples_bytes, samples_name)
    samples, issues2, columns = ingest.parse_samples(raw_s, list(counts.columns))
    counts = counts[[c for c in counts.columns if c in samples.index]]
    samples = samples.loc[counts.columns]
    p.save_obj("counts", counts)
    p.save_obj("samples", samples)
    p.save_obj("samples_original", samples.copy())
    all_issues = issues + issues2
    report = {"summary": ingest.summarize(counts, samples, columns, all_issues, info),
              "issues": [i.to_dict() for i in all_issues], "columns": columns, "info": info,
              "files": {"counts": counts_name, "samples": samples_name},
              "preview": {"samples": _records(samples.reset_index()), "genes": counts.head(8).reset_index().to_dict("records")}}
    p.save_json("upload", report)
    p.update_meta(lambda m: m.update({"species": info.get("species", "human")}))
    p.update_settings(excluded=[], design=None)
    p.set_step("upload", "done")
    p.invalidate_from("qc")
    return report


def _records(df: pd.DataFrame) -> list[dict]:
    return [{k: (None if pd.isna(v) else v) for k, v in r.items()} for r in df.to_dict("records")]


def columns(p: Project) -> list[dict]:
    return p.load_json("upload")["columns"]


def set_column_roles(p: Project, roles: dict[str, str], references: dict[str, str] | None = None) -> dict:
    up = p.load_json("upload")
    samples = p.samples()
    for c in up["columns"]:
        if c["name"] in roles:
            c["role"] = roles[c["name"]]
            if c["role"] == "biological" and not c.get("reference"):
                c["reference"] = ingest.reference_level(c["levels"])
        if references and c["name"] in references:
            c["reference"] = references[c["name"]]
    traps = ingest.design_traps(samples, up["columns"])
    up["issues"] = [i for i in up["issues"] if not i["id"].startswith(("confounded_", "partial_", "unbalanced_"))] + \
                   [t.to_dict() for t in traps]
    up["summary"]["n_errors"] = sum(i["severity"] == "error" for i in up["issues"])
    p.save_json("upload", up)
    p.invalidate_from("qc")
    return up


# ---- Step 2 ---------------------------------------------------------------------------

def run_qc(p: Project, progress=lambda f, m="": None) -> dict:
    counts, samples = p.counts(), p.samples()
    res, logx = qc.run(counts, samples, columns(p), p.meta["species"], progress)
    p.save_obj("logx", logx)
    p.save_json("qc", res)
    p.set_step("qc", "done")
    p.invalidate_from("deconvolution")
    return {"headline": res["headline"]}


def set_excluded(p: Project, sample_ids: list[str], exclude: bool) -> list[str]:
    ex = set(p.settings.get("excluded", []))
    valid = set(p.samples().index)
    for s in sample_ids:
        if s not in valid:
            raise KeyError(f"Unknown sample {s}")
        (ex.add if exclude else ex.discard)(s)
    p.update_settings(excluded=sorted(ex))
    p.invalidate_from("deconvolution")
    return sorted(ex)


def swap_labels(p: Project, a: str, b: str, cols: list[str] | None = None) -> dict:
    samples = p.samples()
    cols = cols or [c["name"] for c in columns(p) if c["role"] in ("biological", "sex", "pairing")]
    for c in cols:
        samples.loc[a, c], samples.loc[b, c] = samples.loc[b, c], samples.loc[a, c]
    p.save_obj("samples", samples)
    edits = p.load_json("label_edits", [])
    edits.append({"swap": [a, b], "columns": cols})
    p.save_json("label_edits", edits)
    p.invalidate_from("qc")
    return {"swapped": [a, b], "columns": cols}


# ---- Step 3 ---------------------------------------------------------------------------

def run_deconv(p: Project, progress=lambda f, m="": None) -> dict:
    logx = p.load_obj("logx")
    if logx is None:
        raise RuntimeError("Run the Sample doctor first.")
    ref_matrix = p.load_obj("deconv_reference")
    res = deconv.run(p.counts(), logx, p.samples(), columns(p), p.active_samples(), p.meta["species"], ref_matrix,
                     progress)
    p.save_json("deconvolution", res)
    p.set_step("deconvolution", "done")
    p.invalidate_from("de")
    return {"headline": res["headline"]}


# ---- Step 4 ---------------------------------------------------------------------------

def plan(p: Project) -> dict:
    active = p.active_samples()
    s = p.settings
    design = s.get("design") or {}
    contrasts = demod.plan_contrasts(p.samples(), columns(p), active, design.get("factors"))
    chosen = design.get("contrasts")
    out = []
    for c in contrasts:
        d = c.to_dict()
        d["selected"] = chosen is None or c.id in chosen
        out.append(d)
    return {"contrasts": out, "factors": demod.usable_factors(p.samples(), columns(p), active),
            "use_hidden": design.get("use_hidden", True), "composition": design.get("composition", False),
            "extra_covariates": design.get("extra_covariates", []),
            "available_covariates": [c["name"] for c in columns(p) if c["role"] in ("technical", "covariate")]}


def run_de(p: Project, progress=lambda f, m="": None) -> dict:
    active = p.active_samples()
    samples = p.samples()
    cols = columns(p)
    design = p.settings.get("design") or {}
    contrasts = demod.plan_contrasts(samples, cols, active, design.get("factors"))
    if design.get("contrasts"):
        contrasts = [c for c in contrasts if c.id in set(design["contrasts"])] or contrasts
    if not contrasts:
        raise RuntimeError("No comparisons possible: check that a column is marked as 'biological' with at least "
                           "two groups of 2+ samples.")
    logx = p.load_obj("logx")
    dc = p.load_json("deconvolution")
    progress(0.02, "Finding hidden factors to correct for")
    cov, desc = demod.choose_covariates(logx, samples, cols, active, use_hidden=design.get("use_hidden", True),
                                        extra=design.get("extra_covariates"),
                                        composition=(dc or {}).get("composition_score") if design.get("composition") else None)
    summary, tables = demod.run(p.counts(), samples, cols, active, contrasts, cov, desc,
                                p.settings.get("thresholds", {}), (dc or {}).get("linked_genes"), n_cpus=N_CPUS,
                                progress=progress)
    p.save_obj("de_tables", tables)
    p.save_json("de", summary)
    p.set_step("de", "done")
    p.invalidate_from("why")
    return {"n": len(summary["contrasts"])}


def de_tables(p: Project) -> dict[str, pd.DataFrame]:
    t = p.load_obj("de_tables")
    if t is None:
        raise RuntimeError("Run the DESeq2 step first.")
    return t


def contrast_info(p: Project, cid: str) -> dict:
    de = p.load_json("de")
    for c in de["contrasts"]:
        if c["id"] == cid:
            return c
    raise KeyError(cid)


# ---- Step 5 ---------------------------------------------------------------------------

def run_why(p: Project, contrast_ids: list[str] | None = None, use_llm: bool = True,
            progress=lambda f, m="": None) -> dict:
    de = p.load_json("de")
    tables = de_tables(p)
    dc = p.load_json("deconvolution")
    qcres = p.load_json("qc")
    ids = contrast_ids or [c["id"] for c in de["contrasts"]]
    linked = (dc or {}).get("linked_genes", {})
    th = p.settings.get("thresholds", {})
    done = []
    for i, cid in enumerate(ids):
        c = contrast_info(p, cid)
        progress(0.05 + 0.9 * i / len(ids), f"Enrichment: {c['label']}")
        enr = enrich.run_contrast(tables[cid], p.meta["species"], th.get("padj", 0.05), th.get("lfc", 0.58), linked)
        p.save_json(f"enrich/{cid}", enr)
        progress(0.05 + 0.9 * (i + 0.4) / len(ids), f"Writing stories: {c['label']}" +
                 (" (Claude)" if use_llm and llm.available() else ""))
        st = stories.run(c, tables[cid], enr, dc, qcres, use_llm=use_llm)
        p.save_json(f"stories/{cid}", st)
        done.append(cid)
    p.set_step("why", "done", contrasts=done)
    p.invalidate_from("virtual_lab")
    return {"contrasts": done}


# ---- Step 6 ---------------------------------------------------------------------------

def default_vlab_contrast(p: Project) -> str | None:
    de = p.load_json("de")
    if not de:
        return None
    for c in de["contrasts"]:
        if c["kind"] in ("within", "level") and not c.get("paired") and c["n_up"] + c["n_down"] >= 10:
            return c["id"]
    return de["contrasts"][0]["id"]


def run_vlab(p: Project, contrast_id: str | None = None, cellgemma: dict | None = None, use_llm: bool = True,
             progress=lambda f, m="": None) -> dict:
    cid = contrast_id or default_vlab_contrast(p)
    de = p.load_json("de")
    c = contrast_info(p, cid)
    tables = de_tables(p)
    enr = p.load_json(f"enrich/{cid}")
    ps = None
    if enr:
        ps = [set(t["genes"]) for t in enr["up"]["themes"][:8]] + [set(t["genes"]) for t in enr["down"]["themes"][:4]]
    # CellGemma is "coming soon": its client stays in virtual_lab.py but is switched off for now.
    cg = None
    res = vlab.run(tables[cid], c, p.load_obj("logx"), p.samples(), columns(p), p.active_samples(), de["contrasts"],
                   tables, p.meta["species"], cellgemma=cg, pathway_sets=ps, progress=progress)
    if use_llm and llm.available():
        progress(0.95, "Claude is reviewing the ideas against known biology")
        rv = vlab.review(res["experiments"][:10], c, p.meta.get("description", ""))
        res["review"] = rv
        for e in res["experiments"]:
            r = rv["reviews"].get(e["gene"])
            if r:
                e["review"] = r
        penalty = {"likely_backwards": 0.15, "doubtful": 0.6, "plausible": 1.0, "promising": 1.15}
        res["experiments"].sort(key=lambda e: -e["score"] * penalty.get((e.get("review") or {}).get("verdict"), 1.0))
        top = res["experiments"][0]
        res["headline"] = (f"Top idea: {top['title']}, predicted to close about {max(top['reversal'], 0):.0%} of the "
                           f"gap to {c['denominator']}.")
    p.save_json("virtual_lab", res)
    p.set_step("virtual_lab", "done", contrast=cid)
    return {"headline": res["headline"]}


def simulate_gene(p: Project, gene: str, mode: str = "knockdown", contrast_id: str | None = None) -> dict:
    """Ad-hoc 'what if' for one gene, using the co-expression engine."""
    import numpy as np
    cid = contrast_id or (p.load_json("virtual_lab") or {}).get("contrast") or default_vlab_contrast(p)
    c = contrast_info(p, cid)
    res = de_tables(p)[cid]
    logx = p.load_obj("logx")
    if gene not in logx.index:
        gene = {g.upper(): g for g in logx.index}.get(gene.upper(), gene)
    if gene not in logx.index:
        raise KeyError(f"{gene} is not expressed enough in these samples to simulate.")
    active = p.active_samples()
    S = vlab._signature(res)
    S = S[S.index.isin(logx.index)]
    bio = [x["name"] for x in columns(p) if x["role"] == "biological"]
    R = vlab._residuals(logx.loc[logx.index.intersection(res.index).union([gene]), active], p.samples().loc[active], bio)
    genes = list(R.index)
    gi = {g: i for i, g in enumerate(genes)}
    lfc = float(res.at[gene, "log2FoldChange"]) if gene in res.index else 0.0
    delta = -max(1.0, abs(lfc)) if mode == "knockdown" else max(1.0, abs(lfc))
    shift = vlab._predict_shift(R.to_numpy(), gi[gene], delta, R.shape[1])
    s_idx = np.array([gi[g] for g in S.index if g in gi])
    Sv = S[[g for g in S.index if g in gi]]
    d = shift[s_idx]
    rev = vlab._reversal(Sv.to_numpy(), d)
    ds = pd.Series(d, index=Sv.index)
    toward = ds[(np.sign(ds) == -np.sign(Sv)) & (ds.abs() > 0.25)]
    away = ds[(np.sign(ds) == np.sign(Sv)) & (ds.abs() > 0.25)]
    return {"gene": gene, "mode": mode, "contrast": cid, "reversal": rev, "n_toward": int(len(toward)),
            "n_away": int(len(away)),
            "top_toward": {g: float(v) for g, v in toward.reindex(toward.abs().sort_values(ascending=False).index)[:15].items()},
            "top_away": {g: float(v) for g, v in away.reindex(away.abs().sort_values(ascending=False).index)[:10].items()},
            "plain": (f"{'Knocking down' if mode == 'knockdown' else 'Boosting'} {gene} is predicted to close "
                      f"{max(rev, 0):.0%} of the gap between {c['numerator']} and {c['denominator']}"
                      f" ({len(toward)} disease genes move back, {len(away)} move further away).")}


def gene_profile(p: Project, gene: str) -> dict:
    counts, samples = p.counts(), p.samples()
    if gene not in counts.index:
        # case-insensitive lookup
        m = {g.upper(): g for g in counts.index}
        if gene.upper() not in m:
            raise KeyError(f"{gene} not found in the data")
        gene = m[gene.upper()]
    logx = p.load_obj("logx")
    from .qc import size_factors, expressed_genes
    sf = size_factors(counts.loc[expressed_genes(counts)])
    norm = (counts.loc[gene] / sf)
    active = set(p.active_samples())
    out = {"gene": gene, "context": enrich.gene_context(gene, p.meta["species"]),
           "samples": [{"id": s, "norm": float(norm[s]), "log2": float((logx.loc[gene, s]) if logx is not None and gene in logx.index else 0),
                        "excluded": s not in active, **{k: (None if pd.isna(v) else v) for k, v in samples.loc[s].items()}}
                       for s in counts.columns],
           "de": []}
    tables = p.load_obj("de_tables") or {}
    de = p.load_json("de") or {"contrasts": []}
    dc = p.load_json("deconvolution") or {}
    for c in de["contrasts"]:
        t = tables.get(c["id"])
        if t is not None and gene in t.index:
            r = t.loc[gene]
            out["de"].append({"contrast": c["id"], "label": c["label"], "log2FC": float(r["log2FoldChange"]),
                              "padj": None if pd.isna(r["padj"]) else float(r["padj"]),
                              "significant": bool(r["significant"])})
    out["composition"] = (dc.get("linked_genes") or {}).get(gene, [])
    return out
