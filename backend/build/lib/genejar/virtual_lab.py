"""Step 6 - Virtual lab: "if we knock gene X down, does the sick state move toward healthy?"

Two engines, both reported honestly as hypothesis generators:

1. Built-in co-expression engine (always available, fast). It learns how genes move
   together *within* groups in your own samples and propagates a knockdown through those
   relationships. Simple linear models like this are hard to beat in independent
   perturbation benchmarks, but correlation is not causation, so the ranking also weighs
   prior knowledge (is the gene a known regulator of the disease genes?) and stability.

2. CellGemma (Google DeepMind, Apache 2.0), when a CellGemma service is running (for
   example the open-source cellgemma-mlx app on a Mac). It predicts the response of a
   real perturbation in a cell line; GeneJar scores how much that predicted response
   opposes your disease signature.

A reality check compares any real treatment in the data with the disease signature, so
the predicted numbers can be read against something measured.
"""
from __future__ import annotations

import math

import httpx
import numpy as np
import pandas as pd
from scipy import stats

from . import reference as ref

LN2 = math.log(2)


def _residuals(logx: pd.DataFrame, samples: pd.DataFrame, bio: list[str]) -> pd.DataFrame:
    grp = samples[bio].astype(str).agg("|".join, axis=1) if bio else pd.Series("all", index=samples.index)
    out = logx.copy()
    for g in grp.unique():
        idx = grp.index[grp == g]
        out[idx] = logx[idx].sub(logx[idx].mean(axis=1), axis=0)
    return out


def _signature(res: pd.DataFrame, max_genes: int = 400) -> pd.Series:
    sig = res[res["significant"]].sort_values("padj").head(max_genes)
    return sig["log2FoldChange"]


def _predict_shift(R: np.ndarray, gidx: int, delta: float, n: int) -> np.ndarray:
    """Linear propagation of a change `delta` in gene gidx through within-group correlations."""
    x = R[gidx]
    sx = x.std() + 1e-9
    Rs = R.std(axis=1) + 1e-9
    r = (R @ (x - x.mean())) / (n * Rs * sx)
    r_crit = 2.6 / math.sqrt(max(n - 2, 1))  # ~p<0.01 for n samples
    w = np.clip(1 - (r_crit / (np.abs(r) + 1e-9)) ** 2, 0, None)
    beta = r * Rs / sx * w
    out = beta * delta
    out[gidx] = delta
    return out


def _reversal(S: np.ndarray, delta: np.ndarray) -> float:
    after = S + delta
    return float(1 - np.linalg.norm(after) / (np.linalg.norm(S) + 1e-9))


def _regulator_evidence(gene: str, up_genes: set, down_genes: set, background: set, species: str) -> dict | None:
    _, sets = ref.gene_sets(species)
    key = f"{gene.upper()}_TARGET_GENES"
    s = next((x for x in sets.values() if x.library == "TF targets (GTRD)" and x.name == key), None)
    if not s:
        return None
    tg = s.genes & background
    best = None
    for name, genes in (("up", up_genes), ("down", down_genes)):
        k = len(tg & genes)
        if k < 3:
            continue
        p = stats.hypergeom.sf(k - 1, len(background), len(tg), len(genes))
        if best is None or p < best["p"]:
            best = {"direction": name, "k": k, "n_targets": len(tg), "p": float(p),
                    "set": s.name, "link": s.link}
    return best


def run(res: pd.DataFrame, contrast: dict, logx: pd.DataFrame, samples: pd.DataFrame, columns: list[dict],
        active: list[str], other_contrasts: list[dict] | None = None, tables: dict | None = None,
        species: str = "human", n_candidates: int = 120, n_boot: int = 25, cellgemma: dict | None = None,
        pathway_sets: list[set] | None = None, progress=lambda f, m="": None) -> dict:
    progress(0.05, "Building the disease signature")
    S_full = _signature(res)
    lx = logx.loc[logx.index.intersection(res.index), active]
    S = S_full[S_full.index.isin(lx.index)]
    if len(S) < 10:
        raise ValueError("Too few significant genes in this comparison to build a disease signature (need 10).")
    bio = [c["name"] for c in columns if c["role"] == "biological"]
    R = _residuals(lx, samples.loc[active], bio)
    genes = list(R.index)
    gi = {g: i for i, g in enumerate(genes)}
    Rm = R.to_numpy()
    n = Rm.shape[1]
    s_idx = np.array([gi[g] for g in S.index])
    s_vec = S.to_numpy()

    up = set(res.index[res["significant"] & (res["log2FoldChange"] > 0)])
    dn = set(res.index[res["significant"] & (res["log2FoldChange"] < 0)])
    background = set(res.index)

    progress(0.15, "Choosing candidate genes")
    cand = []
    sig = res[res["significant"]].sort_values("padj")
    for g, r in sig.iterrows():
        if g not in gi or g.upper().startswith("MT-"):
            continue
        if r["baseMean"] < 20:
            continue
        cand.append((g, "knockdown" if r["log2FoldChange"] > 0 else "activation"))
        if len(cand) >= n_candidates:
            break
    # regulators whose known targets are enriched among disease genes
    _, sets = ref.gene_sets(species)
    for s in sets.values():
        if s.library != "TF targets (GTRD)":
            continue
        tf = s.name.replace("_TARGET_GENES", "")
        if tf in gi and tf not in dict(cand):
            ev = _regulator_evidence(tf, up, dn, background, species)
            if ev and ev["p"] < 1e-4:
                cand.append((tf, "knockdown" if ev["direction"] == "up" else "activation"))

    progress(0.3, "Simulating knockdowns")
    rows = []
    for g, mode in cand:
        idx = gi[g]
        lfc = float(res.at[g, "log2FoldChange"]) if g in res.index else 0.0
        if mode == "knockdown":
            delta = -max(1.0, abs(lfc)) if lfc > 0 else -1.0
        else:
            delta = max(1.0, abs(lfc))
        shift = _predict_shift(Rm, idx, delta, n)
        d_sig = shift[s_idx]
        rev = _reversal(s_vec, d_sig)
        moved_toward = int(np.sum((np.sign(d_sig) == -np.sign(s_vec)) & (np.abs(d_sig) > 0.25)))
        moved_away = int(np.sum((np.sign(d_sig) == np.sign(s_vec)) & (np.abs(d_sig) > 0.25)))
        n_partners = int(np.sum(np.abs(shift) > 0.1)) - 1
        reg = _regulator_evidence(g, up, dn, background, species)
        prior = 0.0
        if reg and reg["p"] < 1e-3:
            prior = min(1.0, -math.log10(reg["p"]) / 10)
        centrality = (sum(g in ps for ps in pathway_sets) / len(pathway_sets)) if pathway_sets else 0.0
        prior = max(prior, 0.7 * centrality)
        rows.append({"gene": g, "mode": mode, "delta": delta, "reversal": rev, "toward": moved_toward,
                     "away": moved_away, "partners": n_partners, "regulator": reg, "prior": prior,
                     "centrality": centrality, "lfc": lfc, "padj": float(res.at[g, "padj"]) if g in res.index else None,
                     "baseMean": float(res.at[g, "baseMean"]) if g in res.index else None,
                     "_shift": shift})
    rows.sort(key=lambda r: -r["reversal"])

    progress(0.6, "Checking how stable the predictions are")
    rng = np.random.default_rng(7)
    top = [r for r in rows if r["reversal"] > 0][:30]
    for r in top:
        vals = []
        for _ in range(n_boot):
            cols = rng.choice(n, n, replace=True)
            Rb = Rm[:, cols]
            Rb = Rb - Rb.mean(axis=1, keepdims=True)
            vals.append(_reversal(s_vec, _predict_shift(Rb, gi[r["gene"]], r["delta"], n)[s_idx]))
        vals = np.array(vals)
        r["ci"] = [float(np.quantile(vals, 0.1)), float(np.quantile(vals, 0.9))]
        r["stability"] = float(np.mean(vals > 0.05))
    for r in rows:
        r.setdefault("ci", None)
        r.setdefault("stability", 0.0)
        r["score"] = max(r["reversal"], 0) * (0.55 + 0.45 * r["prior"]) * (0.5 + 0.5 * r["stability"])
    rows.sort(key=lambda r: -r["score"])

    # ---- CellGemma -------------------------------------------------------------------------
    cg_status = None
    if cellgemma and cellgemma.get("enabled"):
        progress(0.75, "Asking CellGemma about the top candidates")
        cg_status = run_cellgemma([r for r in rows[:cellgemma.get("top_n", 6)]], S, cellgemma)

    # ---- reality check: real treatments ---------------------------------------------------
    progress(0.9, "Comparing with real treatments in your data")
    observed = []
    for oc in other_contrasts or []:
        if oc["id"] == contrast["id"] or oc["kind"] != "within" or not tables or oc["id"] not in tables:
            continue
        if oc.get("subset", {}).get(contrast["factor"]) != contrast["numerator"]:
            continue
        t = tables[oc["id"]]
        common = S.index.intersection(t.index)
        if len(common) < 10:
            continue
        eff = t.loc[common, "log2FoldChange"].fillna(0).to_numpy()
        rev = _reversal(S.loc[common].to_numpy(), eff)
        observed.append({"contrast": oc["id"], "label": oc["label"], "treatment": oc["numerator"],
                         "reversal": rev, "plain": (f"In your real data, {oc['numerator']} closed {max(rev, 0):.0%} of the "
                                                    f"gap between {contrast['numerator']} and {contrast['denominator']}."
                                                    if rev > 0 else f"{oc['numerator']} did not move "
                                                    f"{contrast['numerator']} samples toward {contrast['denominator']}.")})

    experiments = []
    for r in rows[:12]:
        shift = r.pop("_shift")
        d_sig = pd.Series(shift[s_idx], index=S.index)
        toward = d_sig[(np.sign(d_sig) == -np.sign(S)) & (d_sig.abs() > 0.25)]
        toward = toward.reindex(toward.abs().sort_values(ascending=False).index)
        readouts = [g for g in toward.index if g != r["gene"]][:5]
        verb = "Knock down" if r["mode"] == "knockdown" else "Boost"
        info = ref.gene_info(r["gene"])
        why = []
        if r["lfc"]:
            why.append(f"{r['gene']} is {'higher' if r['lfc'] > 0 else 'lower'} in {contrast['numerator']} "
                       f"({2 ** abs(r['lfc']):.1f}x).")
        if r["regulator"] and r["regulator"]["p"] < 1e-3:
            why.append(f"It is a known regulator: {r['regulator']['k']} of its known target genes are among the "
                       f"{'raised' if r['regulator']['direction'] == 'up' else 'lowered'} disease genes "
                       f"(p = {r['regulator']['p']:.0e}, GTRD).")
        if r.get("centrality", 0) >= 0.4:
            why.append(f"It sits in {r['centrality']:.0%} of the main disease pathways found in the 'why' step.")
        why.append(f"In your samples it moves together with {r['partners']} other genes, so changing it is predicted "
                   f"to pull {r['toward']} disease genes back toward {contrast['denominator']}.")
        experiments.append({
            **{k: v for k, v in r.items() if not k.startswith("_")},
            "title": f"{verb} {r['gene']}", "gene_name": info.name if info else "",
            "plain": " ".join(why),
            "readouts": readouts, "readout_shift": {g: float(toward[g]) for g in readouts},
            "predicted": {g: float(v) for g, v in d_sig.reindex(d_sig.abs().sort_values(ascending=False).index)[:25].items()},
            "protocol": (f"{verb} {r['gene']} in {contrast['numerator']} cells or tissue (e.g. "
                         f"{'siRNA or CRISPRi' if r['mode'] == 'knockdown' else 'CRISPRa or overexpression'}) next to a "
                         f"non-targeting control. After 48-72 h, measure {', '.join(readouts[:3]) or 'the readout genes'} "
                         "by qPCR. Success = they move toward the healthy level."),
        })
    for r in rows[12:]:
        r.pop("_shift", None)

    top_exp = experiments[0] if experiments else None
    headline = (f"Top idea: {top_exp['title']}, predicted to close about {max(top_exp['reversal'], 0):.0%} of "
                f"the gap to {contrast['denominator']}." if top_exp else "No candidate is predicted to help.")
    return {
        "contrast": contrast["id"], "label": contrast["label"], "headline": headline,
        "signature_size": int(len(S)), "n_candidates": len(rows), "n_samples": n,
        "experiments": experiments,
        "all": [{k: v for k, v in r.items() if not k.startswith("_")} for r in rows[:80]],
        "observed": observed, "cellgemma": cg_status,
        "method": ("Co-expression engine: learns which genes rise and fall together within each group of your own "
                   "samples, then pushes the chosen gene down (or up) and lets connected genes follow. 'Closes X% of the "
                   "gap' compares the predicted state with the disease signature. Ranking also rewards known regulators "
                   "of the disease genes (GTRD) and predictions that hold when samples are resampled."),
        "limits": ["Correlation is not causation: genes that move together may share a cause rather than drive each "
                   "other.", "Predictions are linear and assume a 50-75% knockdown.",
                   "These are hypotheses to test, ranked to make bench time count, not results."],
    }


# ------------------------------------------------------------------------------------------
# Claude as a critic: does known biology support each idea?
# ------------------------------------------------------------------------------------------

CRITIC_SYSTEM = """You review candidate bench experiments proposed by a statistical engine for an RNA-seq study. The engine ranks genes by how much perturbing them is predicted (from co-expression in the user's own samples) to move the disease state toward healthy. Co-expression cannot tell drivers from feedback: e.g. a negative regulator induced by inflammation correlates with inflammation, yet knocking it down would make things worse. Use established biology to judge each candidate. Be candid and specific, in plain language a wet-lab scientist understands. Mention approved drugs or tool compounds that hit the gene when you know them. Never invent citations; say "well established" or "reported" instead of naming papers."""

CRITIC_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["reviews"],
    "properties": {"reviews": {"type": "array", "items": {
        "type": "object", "additionalProperties": False,
        "required": ["gene", "verdict", "reason", "known_role", "tools"],
        "properties": {
            "gene": {"type": "string"},
            "verdict": {"type": "string", "enum": ["promising", "plausible", "doubtful", "likely_backwards"]},
            "reason": {"type": "string"},
            "known_role": {"type": "string"},
            "tools": {"type": "string", "description": "Drugs, inhibitors or reagents that target it, or ''"},
        }}}},
}


def review(experiments: list[dict], contrast: dict, context: str = "") -> dict:
    from . import literature, llm
    if not llm.available():
        return {"source": None, "reviews": {}}
    lines = [f"Study comparison: {contrast['label']} ({contrast['question']})", context, "Candidates:"]
    for e in experiments:
        lines.append(f"- {e['title']} ({e.get('gene_name', '')}); gene is {2 ** abs(e['lfc']):.1f}x "
                     f"{'higher' if e['lfc'] > 0 else 'lower'} in {contrast['numerator']}; predicted to close "
                     f"{max(e['reversal'], 0):.0%} of the gap; expected readouts: {', '.join(e['readouts'][:5])}")
    try:
        out = llm.structured(CRITIC_SYSTEM, "\n".join(lines), CRITIC_SCHEMA, effort="high")
    except llm.LLMError as e:
        return {"source": None, "error": str(e), "reviews": {}}
    revs = {r["gene"]: r for r in out.get("reviews", [])}
    for g, r in revs.items():
        r["papers"] = literature.search(f'"{g}" AND ("{contrast["numerator"]}" OR inflammation OR disease)', 3)
    return {"source": "claude", "model": llm.model(), "reviews": revs}


# ------------------------------------------------------------------------------------------
# CellGemma
# ------------------------------------------------------------------------------------------

def cellgemma_info(base_url: str, timeout: float = 4.0) -> dict:
    try:
        r = httpx.get(base_url.rstrip("/") + "/v1/info", timeout=timeout)
        r.raise_for_status()
        info = r.json()
        dec = httpx.get(base_url.rstrip("/") + "/v1/decoders", timeout=timeout).json()
        return {"ok": True, "info": info, "decoders": dec}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"Can't reach CellGemma at {base_url} ({type(e).__name__})."}


def run_cellgemma(rows: list[dict], S: pd.Series, cfg: dict) -> dict:
    base = cfg.get("base_url", "http://127.0.0.1:18792").rstrip("/")
    decoder = cfg.get("decoder", "k562")
    results = []
    err = None
    for r in rows:
        pert = {"type": "knockdown" if r["mode"] == "knockdown" else "activation",
                "genes": [r["gene"]] if r["mode"] == "knockdown" else r["gene"]}
        body = {"perturbation": pert, "control": {"decoder": decoder, "bundled_cell": int(cfg.get("bundled_cell", 0))},
                "sampling": {"replicates": int(cfg.get("replicates", 3)), "max_new_tokens": 1024, "seed": 7},
                "top": 100, "include_vectors": True}
        try:
            resp = httpx.post(base + "/v1/predict", json=body, timeout=float(cfg.get("timeout", 900)))
            if resp.status_code >= 400:
                r["cellgemma"] = {"ok": False, "error": resp.text[:200]}
                continue
            data = resp.json()
        except Exception as e:  # noqa: BLE001
            err = f"CellGemma request failed: {type(e).__name__}"
            break
        genes = data.get("genes") or []
        lfc = data.get("mean_lfc") or []
        resid = data.get("mean_residual") or []
        vec = pd.Series(np.asarray(resid if resid else lfc, dtype=float) / LN2, index=[g.upper() for g in genes]) \
            if genes else pd.Series(dtype=float)
        common = [g for g in S.index if g.upper() in vec.index]
        cos = None
        if len(common) >= 10:
            a = vec.reindex([g.upper() for g in common]).fillna(0).to_numpy()
            b = S.loc[common].to_numpy()
            denom = (np.linalg.norm(a) * np.linalg.norm(b)) or 1.0
            cos = float(a @ b / denom)
        top = data.get("top_genes", [])[:10]
        r["cellgemma"] = {"ok": True, "opposes_disease": (cos is not None and cos < -0.05), "cosine": cos,
                          "n_overlap": len(common), "top_genes": top, "decoder": decoder,
                          "replicate_overlap": data.get("replicate_overlap_top50"),
                          "mock": data.get("mock_mode", False)}
        results.append({"gene": r["gene"], **r["cellgemma"]})
    return {"enabled": True, "decoder": decoder, "results": results, "error": err,
            "note": ("CellGemma predicts responses in the cell line behind the chosen decoder (for example K562 "
                     "leukemia cells), not in your tissue. Agreement with the co-expression engine raises confidence; "
                     "disagreement is a reason to test both, not to discard either.")}
