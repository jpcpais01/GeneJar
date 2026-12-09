"""Step 5a - Gene-set enrichment (the statistical half of the 'why' layer).

Over-representation analysis (hypergeometric test, like GOfuncR/clusterProfiler's enricher)
of up- and down-regulated genes separately, against the genes actually tested as the
background. Libraries: Hallmark, GO, Reactome, WikiPathways and transcription-factor
targets (GTRD) from MSigDB, bundled offline. Redundant terms are grouped into themes.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats
from statsmodels.stats.multitest import multipletests

from . import reference as ref

LIBRARIES = ("Hallmark", "GO biological process", "GO molecular function", "Reactome", "WikiPathways",
             "TF targets (GTRD)", "Cell type signatures")


def _ora(genes: set[str], background: set[str], sets: dict, min_size: int = 10, max_size: int = 500) -> list[dict]:
    N = len(background)
    n = len(genes)
    rows = []
    if n == 0:
        return rows
    for s in sets.values():
        if s.library not in LIBRARIES:
            continue
        members = s.genes & background
        K = len(members)
        if K < min_size or K > max_size:
            continue
        hits = genes & members
        k = len(hits)
        if k < 2:
            continue
        p = stats.hypergeom.sf(k - 1, N, K, n)
        rows.append({"id": s.id, "set": s, "k": k, "K": K, "n": n, "N": N, "p": float(p),
                     "fold": (k / n) / (K / N), "hits": sorted(hits)})
    # BH per library
    if rows:
        df = pd.DataFrame({"lib": [r["set"].library for r in rows], "p": [r["p"] for r in rows]})
        df["padj"] = 1.0
        for lib, idx in df.groupby("lib").groups.items():
            df.loc[idx, "padj"] = multipletests(df.loc[idx, "p"], method="fdr_bh")[1]
        for r, q in zip(rows, df["padj"]):
            r["padj"] = float(q)
    return rows


def _themes(terms: list[dict], jaccard: float = 0.35, max_themes: int = 15) -> list[dict]:
    themes: list[dict] = []
    for t in sorted(terms, key=lambda r: r["p"]):
        hs = set(t["hits"])
        placed = False
        for th in themes:
            inter = len(hs & th["_lead_hits"])
            union = len(hs | th["_lead_hits"])
            if union and inter / union >= jaccard:
                th["members"].append(t["term_id"])
                th["_genes"] |= hs
                placed = True
                break
        if not placed and len(themes) < max_themes:
            themes.append({"id": f"T{len(themes) + 1}", "lead": t["term_id"], "lead_name": t["name"],
                           "lead_library": t["library"], "padj": t["padj"], "members": [t["term_id"]],
                           "_lead_hits": hs, "_genes": set(hs)})
    for th in themes:
        th["genes"] = sorted(th.pop("_genes"))
        th.pop("_lead_hits")
    return themes


def run_contrast(res: pd.DataFrame, species: str = "human", padj_t: float = 0.05, lfc_t: float = 0.58,
                 linked: dict | None = None) -> dict:
    _, sets = ref.gene_sets(species)
    background = set(res.index[res["baseMean"] > 0])
    linked = linked or {}
    out = {}
    for direction, sign in (("up", 1), ("down", -1)):
        sig = res[(res["padj"] < padj_t) & (res["log2FoldChange"] * sign >= lfc_t)]
        genes = set(sig.index)
        if len(genes) < 3:
            # relax the fold-change cut-off for subtle contrasts so there is something to explain
            sig = res[(res["padj"] < padj_t) & (res["log2FoldChange"] * sign > 0)]
            genes = set(sig.index)
        rows = _ora(genes, background, sets)
        keep = [r for r in rows if r["padj"] < 0.05]
        keep.sort(key=lambda r: r["p"])
        terms = []
        for r in keep[:120]:
            s = r["set"]
            comp = [g for g in r["hits"] if g in linked]
            lfcs = res.loc[r["hits"], "log2FoldChange"]
            terms.append({"term_id": s.id, "name": s.pretty, "raw_name": s.name, "library": s.library,
                          "source_id": s.source_id, "link": s.link, "pmid": s.pmid, "description": s.description,
                          "k": r["k"], "K": r["K"], "n": r["n"], "fold": round(r["fold"], 2), "p": r["p"],
                          "padj": r["padj"], "hits": r["hits"], "mean_lfc": float(lfcs.mean()),
                          "composition_share": len(comp) / max(1, r["k"])})
        order = res["padj"].fillna(1).to_dict()
        for t in terms:
            t["hits"] = sorted(t["hits"], key=lambda g: order.get(g, 1))
        themes = _themes([t for t in terms if t["library"] != "Cell type signatures"])
        for th in themes:
            th["genes"] = sorted(th["genes"], key=lambda g: order.get(g, 1))
        tmap = {t["term_id"]: t for t in terms}
        for th in themes:
            th["composition_share"] = float(np.mean([g in linked for g in th["genes"]])) if th["genes"] else 0
            th["n_terms"] = len(th["members"])
            th["libraries"] = sorted({tmap[m]["library"] for m in th["members"]})
        out[direction] = {"n_genes": len(genes), "terms": terms, "themes": themes}
    return out


def gene_context(symbol: str, species: str = "human", limit: int = 12) -> dict:
    info = ref.gene_info(symbol) if species == "human" else None
    sets = ref.sets_for_gene(symbol, species, ("Hallmark", "GO biological process", "Reactome"))
    # Most informative first: Hallmark programs, then well-known mid-sized pathways (not tiny niche GO terms).
    rank = {"Hallmark": 0, "Reactome": 1, "GO biological process": 2}
    sets = sorted(sets, key=lambda s: (rank.get(s.library, 3) if 15 <= len(s.genes) <= 400 else 4,
                                       abs(np.log(len(s.genes) / 80))))[:limit]
    tf = [s.name.replace("_TARGET_GENES", "") for s in ref.sets_for_gene(symbol, species, ("TF targets (GTRD)",))]
    return {"symbol": symbol, "name": info.name if info else "", "location": info.location if info else "",
            "type": info.locus_group if info else "",
            "genecards": f"https://www.genecards.org/cgi-bin/carddisp.pl?gene={symbol}",
            "ncbi": f"https://www.ncbi.nlm.nih.gov/gene/?term={symbol}%5Bsym%5D",
            "sets": [s.to_dict() for s in sets], "regulated_by": tf[:20]}
