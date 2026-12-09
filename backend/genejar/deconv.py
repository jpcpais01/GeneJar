"""Step 3 - Cell-type deconvolution of bulk samples.

Default method: marker-gene scores (in the spirit of MCP-counter). For each cell type we
average the expression of highly specific marker genes. This gives a *relative* amount of
each cell type that is comparable between samples (not an absolute percentage).
If the user uploads a reference profile matrix (genes x cell types, e.g. from their own
single-cell data), GeneJar also estimates proportions with non-negative least squares.

The key output for the wet lab: whether groups differ in cell make-up, and which
differentially expressed genes might simply reflect "more of cell type X".
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats
from scipy.optimize import nnls
from statsmodels.stats.multitest import multipletests

from . import reference as ref


def _lc(name: str) -> str:
    """Lower-case a cell-type name for use mid-sentence, keeping acronyms (CD8, NK, T)."""
    first = name.split()[0]
    if len(first) <= 3 or first[:2].isupper():
        return name
    return name[:1].lower() + name[1:]


def marker_scores(logx: pd.DataFrame, species: str = "human") -> tuple[pd.DataFrame, dict]:
    markers = ref.cell_markers(species)
    scores, quality = {}, {}
    for ct, genes in markers.items():
        g = [x for x in genes if x in logx.index]
        if len(g) < 3:
            continue
        sub = logx.loc[g]
        scores[ct] = sub.mean(axis=0)
        if len(g) >= 2 and sub.shape[1] > 3:
            c = np.corrcoef(sub.to_numpy())
            coh = float(np.nanmean(c[np.triu_indices(len(g), 1)]))
        else:
            coh = float("nan")
        quality[ct] = {"markers": g, "n_markers": len(g), "coherence": coh,
                       "reliable": bool(coh > 0.3 and sub.to_numpy().mean() > 1.0)}
    return pd.DataFrame(scores), quality


def nnls_proportions(counts: pd.DataFrame, reference: pd.DataFrame) -> pd.DataFrame:
    common = counts.index.intersection(reference.index)
    if len(common) < 50:
        raise ValueError("Fewer than 50 genes are shared between your data and the reference profiles.")
    cpm = counts.loc[common] / counts.sum() * 1e6
    R = reference.loc[common].astype(float)
    R = R / R.sum() * 1e6
    w = 1 / (R.mean(axis=1) + 1)
    A = R.to_numpy() * w.to_numpy()[:, None]
    out = {}
    for s in cpm.columns:
        b = cpm[s].to_numpy() * w.to_numpy()
        coef, _ = nnls(A, b)
        tot = coef.sum()
        out[s] = coef / tot if tot > 0 else coef
    return pd.DataFrame(out, index=reference.columns).T


def run(counts: pd.DataFrame, logx: pd.DataFrame, samples: pd.DataFrame, columns: list[dict], active: list[str],
        species: str = "human", reference: pd.DataFrame | None = None, progress=lambda f, m="": None) -> dict:
    progress(0.1, "Scoring cell-type marker genes")
    lx = logx[active]
    smp = samples.loc[active]
    scores, quality = marker_scores(lx, species)

    bio = [c for c in columns if c["role"] == "biological"]
    primary = None
    for c in bio:
        vc = smp[c["name"]].value_counts()
        if len(vc) >= 2 and vc.min() >= 2:
            primary = c
            break
    if primary:
        refgrp = primary.get("reference") or sorted(smp[primary["name"]].dropna().unique())[0]
        base = scores[smp[primary["name"]] == refgrp].median()
    else:
        refgrp = None
        base = scores.median()
    rel = np.power(2.0, scores - base)  # relative abundance, 1 = typical in reference group

    progress(0.4, "Comparing groups")
    comparisons = []
    for c in bio:
        var = smp[c["name"]]
        levels = [lv for lv in var.dropna().unique() if (var == lv).sum() >= 2]
        if len(levels) < 2:
            continue
        refl = c.get("reference") if c.get("reference") in levels else sorted(levels)[0]
        for lv in levels:
            if lv == refl:
                continue
            rows = []
            for ct in scores.columns:
                a = scores.loc[var == lv, ct]
                b = scores.loc[var == refl, ct]
                lfc = float(a.mean() - b.mean())
                p = float(stats.ttest_ind(a, b, equal_var=False).pvalue) if a.std() > 0 or b.std() > 0 else 1.0
                rows.append({"cell_type": ct, "log2_ratio": lfc, "fold": float(2 ** lfc), "p": p})
            ps = [r["p"] if np.isfinite(r["p"]) else 1.0 for r in rows]
            padj = multipletests(ps, method="fdr_bh")[1]
            for r, q in zip(rows, padj):
                r["padj"] = float(q)
                r["shift"] = bool(q < 0.05 and abs(r["log2_ratio"]) >= 0.58)
            comparisons.append({"factor": c["name"], "level": lv, "reference": refl, "rows": rows})

    # composition-linked genes ------------------------------------------------------------
    progress(0.6, "Finding genes that track cell-type amounts")
    shifting = sorted({r["cell_type"] for comp in comparisons for r in comp["rows"] if r["shift"]})
    linked: dict[str, list[str]] = {}
    comp_score = None
    if shifting and len(active) >= 6:
        # correlate within biological groups, so a gene that merely differs between groups
        # isn't mistaken for a cell-type marker
        bio_names = [c["name"] for c in bio]
        grp = smp[bio_names].astype(str).agg("|".join, axis=1) if bio_names else pd.Series("all", index=smp.index)
        lxr = lx.copy()
        scr = scores.copy()
        for g_ in grp.unique():
            idx = grp.index[grp == g_]
            lxr[idx] = lx[idx].sub(lx[idx].mean(axis=1), axis=0)
            scr.loc[idx] = scores.loc[idx] - scores.loc[idx].mean()
        X = lxr.to_numpy()
        Xc = X - X.mean(axis=1, keepdims=True)
        Xn = Xc / (np.linalg.norm(Xc, axis=1, keepdims=True) + 1e-9)
        for ct in shifting:
            v = scr[ct].to_numpy()
            v = (v - v.mean()) / (np.linalg.norm(v - v.mean()) + 1e-9)
            r = Xn @ v
            for g in lx.index[r > 0.6]:
                linked.setdefault(g, []).append(ct)
        Z = scores[shifting]
        Z = (Z - Z.mean()) / (Z.std() + 1e-9)
        if Z.shape[1] == 1:
            comp_score = Z.iloc[:, 0]
        else:
            u, s_, vt = np.linalg.svd(Z.to_numpy(), full_matrices=False)
            pc = u[:, 0] * s_[0]
            # orient so that higher = more of the most-shifted immune signal
            if np.corrcoef(pc, Z.mean(axis=1))[0, 1] < 0:
                pc = -pc
            comp_score = pd.Series(pc, index=Z.index)

    props = None
    if reference is not None:
        progress(0.8, "Estimating proportions from your reference")
        props = nnls_proportions(counts[active], reference)

    # headline --------------------------------------------------------------------------
    headline = "No clear differences in cell make-up between your groups."
    points = []
    if comparisons:
        main = comparisons[0]
        ups = sorted([r for r in main["rows"] if r["shift"] and r["log2_ratio"] > 0], key=lambda r: -r["log2_ratio"])
        downs = sorted([r for r in main["rows"] if r["shift"] and r["log2_ratio"] < 0], key=lambda r: r["log2_ratio"])
        if ups or downs:
            parts = []
            if ups:
                parts.append("more " + ", ".join(f"{_lc(r['cell_type'])} (×{r['fold']:.1f})" for r in ups[:4]))
            if downs:
                parts.append("fewer " + ", ".join(f"{_lc(r['cell_type'])} (×{r['fold']:.2f})" for r in downs[:3]))
            headline = f"'{main['level']}' samples contain " + " and ".join(parts) + f" than '{main['reference']}'."
            imm = [r for r in ups if r["cell_type"] in ref.IMMUNE_TYPES]
            if imm:
                points.append("Immune cells are more abundant, so some genes that look 'up' may come from extra "
                              "immune cells rather than from cells changing their behaviour.")
            points.append(f"{len(linked):,} genes closely track these cell-type shifts. They're marked with a cell "
                          "icon in the results so you can tell composition from regulation.")
    unreliable = [k for k, v in quality.items() if not v["reliable"]]
    if unreliable:
        points.append("Low-confidence cell types (markers barely expressed or inconsistent): " + ", ".join(unreliable) + ".")

    return {
        "headline": headline, "points": points, "method": "marker" if reference is None else "marker+nnls",
        "reference_group": refgrp, "primary_factor": primary["name"] if primary else None,
        "cell_types": list(scores.columns), "quality": quality,
        "relative": {s: rel.loc[s].round(4).to_dict() for s in rel.index},
        "scores": {s: scores.loc[s].round(4).to_dict() for s in scores.index},
        "comparisons": comparisons, "shifting": shifting,
        "linked_genes": linked, "composition_score": comp_score.round(4).to_dict() if comp_score is not None else None,
        "proportions": {s: props.loc[s].round(4).to_dict() for s in props.index} if props is not None else None,
        "explain": ("Each cell type gets a score from genes that are switched on almost only in that cell type. "
                    "A value of 2 means about twice as much of that cell type's signal as in a typical "
                    f"{refgrp or 'reference'} sample. These are relative amounts, not percentages."),
    }
