"""Step 4 - Differential expression with DESeq2 (PyDESeq2, a faithful Python port).

GeneJar plans every sensible comparison automatically from the sample sheet, picks the
right model for each one (paired by donor when possible, subsets where comparisons
cross nested factors), and corrects for nuisance factors found by the Sample doctor.
DESeq2 statistics remain the final judge; nothing downstream overrides them.
"""
from __future__ import annotations

import itertools
import warnings
from dataclasses import asdict, dataclass, field

import numpy as np
import pandas as pd

from . import qc as qcmod


@dataclass
class Contrast:
    id: str
    label: str
    question: str
    kind: str  # level | within | interaction | overall
    factor: str
    numerator: str
    denominator: str
    subset: dict = field(default_factory=dict)  # column -> level
    paired: bool = False
    other_factor: str | None = None
    other_levels: tuple[str, str] | None = None

    def to_dict(self):
        d = asdict(self)
        d["other_levels"] = list(self.other_levels) if self.other_levels else None
        return d


def _slug(*parts) -> str:
    return "__".join(str(p).replace(" ", "_").replace("/", "_") for p in parts)


def usable_factors(samples: pd.DataFrame, columns: list[dict], active: list[str]) -> list[dict]:
    smp = samples.loc[active]
    out = []
    for c in columns:
        if c["role"] != "biological":
            continue
        vc = smp[c["name"]].value_counts()
        vc = vc[vc >= 2]
        if len(vc) >= 2:
            ref_ = c.get("reference") if c.get("reference") in vc.index else sorted(vc.index, key=str)[0]
            out.append({"name": c["name"], "levels": [ref_] + [x for x in vc.index if x != ref_], "reference": ref_})
    return out


def plan_contrasts(samples: pd.DataFrame, columns: list[dict], active: list[str],
                   factors: list[str] | None = None) -> list[Contrast]:
    smp = samples.loc[active]
    fac = usable_factors(samples, columns, active)
    if factors:
        fac = [f for f in fac if f["name"] in factors] or fac
    fac = fac[:2]
    pairing = next((c["name"] for c in columns if c["role"] == "pairing"), None)
    out: list[Contrast] = []
    if not fac:
        return out
    if len(fac) == 1:
        A = fac[0]
        paired = bool(pairing and smp[pairing].duplicated().any())
        for lv in A["levels"][1:]:
            out.append(Contrast(_slug(A["name"], lv, "vs", A["reference"]), f"{lv} vs {A['reference']}",
                                f"Which genes differ between {lv} and {A['reference']}?", "level", A["name"], lv,
                                A["reference"], paired=paired))
        if len(A["levels"]) > 2:
            for a, b in itertools.combinations(A["levels"][1:], 2):
                if len(out) >= 8:
                    break
                out.append(Contrast(_slug(A["name"], b, "vs", a), f"{b} vs {a}",
                                    f"Which genes differ between {b} and {a}?", "level", A["name"], b, a, paired=paired))
        return out

    A, B = fac[0], fac[1]
    # make the factor with the most levels-within-donor the "treatment" (B)
    if pairing:
        def within(f):
            return smp.groupby(pairing)[f["name"]].nunique().mean()
        if within(A) > within(B):
            A, B = B, A
    tab = pd.crosstab(smp[A["name"]], smp[B["name"]])

    def ok(a, b):
        return a in tab.index and b in tab.columns and tab.loc[a, b] >= 2

    # A contrasts within each level of B (e.g. colitis vs healthy, among vehicle samples)
    for b in B["levels"]:
        for lv in A["levels"][1:]:
            if ok(lv, b) and ok(A["reference"], b):
                sub = {B["name"]: b}
                paired = bool(pairing and smp[smp[B["name"]] == b][pairing].duplicated().any())
                out.append(Contrast(_slug(A["name"], lv, "vs", A["reference"], "in", b),
                                    f"{lv} vs {A['reference']} ({b})",
                                    f"Which genes differ between {lv} and {A['reference']} samples that received {b}?",
                                    "within", A["name"], lv, A["reference"], sub, paired))
    # B contrasts within each level of A (e.g. drug vs vehicle, in colitis)
    for a in A["levels"]:
        for lv in B["levels"][1:]:
            if ok(a, lv) and ok(a, B["reference"]):
                sub = {A["name"]: a}
                s2 = smp[smp[A["name"]] == a]
                paired = bool(pairing and s2[pairing].duplicated().any())
                out.append(Contrast(_slug(B["name"], lv, "vs", B["reference"], "in", a),
                                    f"{lv} vs {B['reference']} ({a})",
                                    f"What does {lv} change compared with {B['reference']} in {a} samples?",
                                    "within", B["name"], lv, B["reference"], sub, paired))
    # Interaction: does the B effect differ between A levels?
    for lv_a in A["levels"][1:]:
        for lv_b in B["levels"][1:]:
            if all(ok(x, y) for x in (A["reference"], lv_a) for y in (B["reference"], lv_b)):
                paired = bool(pairing and smp[pairing].duplicated().any())
                out.append(Contrast(_slug("interaction", A["name"], lv_a, B["name"], lv_b),
                                    f"Does {lv_b} act differently in {lv_a}?",
                                    f"Which genes respond to {lv_b} differently in {lv_a} than in {A['reference']} samples?",
                                    "interaction", B["name"], lv_b, B["reference"], {}, paired, A["name"],
                                    (lv_a, A["reference"])))
    # Overall B effect across all samples (paired when donors were split)
    for lv in B["levels"][1:]:
        paired = bool(pairing and smp[pairing].duplicated().any())
        out.append(Contrast(_slug(B["name"], lv, "vs", B["reference"], "all"), f"{lv} vs {B['reference']} (all samples)",
                            f"What does {lv} change overall, across every {A['name']}?", "overall", B["name"], lv,
                            B["reference"], {}, paired, A["name"]))
    return out


# ------------------------------------------------------------------------------------------
# Covariates
# ------------------------------------------------------------------------------------------

def choose_covariates(logx: pd.DataFrame, samples: pd.DataFrame, columns: list[dict], active: list[str],
                      use_hidden: bool = True, extra: list[str] | None = None,
                      composition: dict | None = None) -> tuple[pd.DataFrame, list[dict]]:
    """Return a table of covariates (samples x covariates) and plain descriptions.

    Hidden factors that match a recorded technical variable are replaced by that variable
    (more interpretable); unexplained hidden factors are used as numeric covariates.
    """
    smp = samples.loc[active]
    bio = [c["name"] for c in columns if c["role"] == "biological"]
    cov = pd.DataFrame(index=active)
    desc = []
    used = set()
    if use_hidden:
        hf, var = qcmod.hidden_factors(logx[active], smp, bio)
        tech = {c["name"]: smp[c["name"]] for c in columns if c["role"] in ("technical",) and c["kind"] != "numeric"}
        for i, col in enumerate(hf.columns):
            best, best_r2 = None, 0.0
            for name, v in tech.items():
                r2, p = qcmod._assoc(hf[col].to_numpy(), v)
                if r2 > best_r2 and p < 0.01:
                    best, best_r2 = name, r2
            if best and best_r2 > 0.5 and best not in used:
                cov[best] = smp[best].astype(str)
                used.add(best)
                desc.append({"name": best, "type": "known", "why": f"Matches hidden factor {i + 1} "
                             f"({best_r2:.0%}); a recorded processing variable that changed the samples."})
            elif not best or best_r2 <= 0.5:
                cov[col] = hf[col]
                desc.append({"name": col, "type": "hidden", "why": "Unexplained variation not linked to your groups "
                             "(for example RNA quality); estimated from the data, as SVA/RUV do."})
    for name in extra or []:
        if name in smp.columns and name not in used:
            cov[name] = smp[name]
            desc.append({"name": name, "type": "user", "why": "Added by you."})
    if composition:
        s = pd.Series(composition).reindex(active)
        if s.notna().all():
            cov["Cell composition"] = s
            desc.append({"name": "Cell composition", "type": "composition",
                         "why": "Score of the cell types that shifted between groups. Adjusting asks 'what changed "
                                "inside cells', but also removes real effects of the disease on cell make-up."})
    return cov, desc


def _design(smp: pd.DataFrame, c: Contrast, pairing: str | None, cov: pd.DataFrame) -> tuple[pd.DataFrame, np.ndarray, list[str]]:
    X = pd.DataFrame({"Intercept": 1.0}, index=smp.index)
    notes = []
    if c.kind == "interaction":
        A = c.other_factor
        lv_a, ref_a = c.other_levels
        is_b = (smp[c.factor] == c.numerator).astype(float)
        if c.paired and pairing:
            donors = sorted(smp[pairing].unique())
            for d in donors[1:]:
                X[f"donor:{d}"] = (smp[pairing] == d).astype(float)
            X[f"{c.numerator}|{ref_a}"] = is_b * (smp[A] == ref_a)
            X[f"{c.numerator}|{lv_a}"] = is_b * (smp[A] == lv_a)
            num_col, den_col = f"{c.numerator}|{lv_a}", f"{c.numerator}|{ref_a}"
        else:
            X[f"{A}:{lv_a}"] = (smp[A] == lv_a).astype(float)
            X[f"{c.factor}:{c.numerator}"] = is_b
            X["interaction"] = is_b * (smp[A] == lv_a)
            num_col, den_col = "interaction", None
    else:
        if c.paired and pairing:
            donors = sorted(smp[pairing].unique())
            for d in donors[1:]:
                X[f"donor:{d}"] = (smp[pairing] == d).astype(float)
        if c.kind == "overall" and c.other_factor and not c.paired:
            for lv in sorted(smp[c.other_factor].unique())[1:]:
                X[f"{c.other_factor}:{lv}"] = (smp[c.other_factor] == lv).astype(float)
        X[f"{c.factor}:{c.numerator}"] = (smp[c.factor] == c.numerator).astype(float)
        num_col, den_col = f"{c.factor}:{c.numerator}", None

    # add covariates one by one, keeping the design full-rank with enough residual df
    for name in cov.columns:
        v = cov.loc[smp.index, name]
        trial = X.copy()
        if pd.api.types.is_numeric_dtype(v):
            z = (v - v.mean()) / (v.std() + 1e-9)
            trial[f"cov:{name}"] = z.astype(float)
        else:
            levels = sorted(v.astype(str).unique())
            if len(levels) < 2:
                continue
            for lv in levels[1:]:
                trial[f"cov:{name}:{lv}"] = (v.astype(str) == lv).astype(float)
        rank = np.linalg.matrix_rank(trial.to_numpy())
        if rank < trial.shape[1]:
            notes.append(f"'{name}' was left out of this comparison because it is already explained by the groups "
                         "or donors here (adding it would make the model impossible to solve).")
            continue
        if len(smp) - rank < 3:
            notes.append(f"'{name}' was left out: too few samples to also estimate it.")
            continue
        X = trial
    contrast = np.zeros(X.shape[1])
    contrast[list(X.columns).index(num_col)] = 1.0
    if den_col:
        contrast[list(X.columns).index(den_col)] = -1.0
    return X, contrast, notes


def _run_deseq(counts: pd.DataFrame, X: pd.DataFrame, contrast: np.ndarray, n_cpus: int = 4) -> pd.DataFrame:
    from pydeseq2.dds import DeseqDataSet
    from pydeseq2.ds import DeseqStats
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        meta = pd.DataFrame({"_": 1}, index=X.index)
        dds = DeseqDataSet(counts=counts.T, metadata=meta, design=X, n_cpus=n_cpus, quiet=True)
        dds.deseq2()
        st = DeseqStats(dds, contrast=contrast, quiet=True, n_cpus=n_cpus)
        st.summary()
        res = st.results_df.copy()
        norm = pd.DataFrame(dds.layers["normed_counts"], index=X.index, columns=counts.index).T
    res["_norm"] = None
    return res, norm


def run(counts: pd.DataFrame, samples: pd.DataFrame, columns: list[dict], active: list[str],
        contrasts: list[Contrast], cov: pd.DataFrame, cov_desc: list[dict], thresholds: dict,
        linked_genes: dict | None = None, sensitivity: bool = True, n_cpus: int = 4,
        progress=lambda f, m="": None) -> tuple[dict, dict[str, pd.DataFrame]]:
    pairing = next((c["name"] for c in columns if c["role"] == "pairing"), None)
    smp_all = samples.loc[active]
    padj_t, lfc_t = thresholds.get("padj", 0.05), thresholds.get("lfc", 0.58)
    tables: dict[str, pd.DataFrame] = {}
    summaries = []
    linked_genes = linked_genes or {}
    n = len(contrasts)
    for i, c in enumerate(contrasts):
        progress(0.05 + 0.85 * i / max(n, 1), f"DESeq2: {c.label}")
        smp = smp_all
        for col, lv in c.subset.items():
            smp = smp[smp[col] == lv]
        if c.kind == "interaction":
            smp = smp[smp[c.factor].isin([c.numerator, c.denominator]) & smp[c.other_factor].isin(c.other_levels)]
        else:
            smp = smp[smp[c.factor].isin([c.numerator, c.denominator])]
        if c.paired and pairing:
            # keep donors that contribute to both sides (true pairs)
            if c.kind == "interaction":
                good = smp.groupby(pairing)[c.factor].nunique()
            else:
                good = smp.groupby(pairing)[c.factor].nunique()
            smp = smp[smp[pairing].isin(good[good == 2].index)]
        sub = counts[smp.index]
        min_n = int(smp[c.factor].value_counts().min())
        keep = (sub >= 10).sum(axis=1) >= max(2, min(min_n, 3))
        sub = sub[keep]
        X, contrast, notes = _design(smp, c, pairing, cov)
        res, norm = _run_deseq(sub, X, contrast, n_cpus)
        res = res.drop(columns=["_norm"])
        num = smp.index[smp[c.factor] == c.numerator]
        den = smp.index[smp[c.factor] == c.denominator]
        res["mean_a"] = norm[num].mean(axis=1)
        res["mean_b"] = norm[den].mean(axis=1)
        res["composition"] = [", ".join(linked_genes.get(g, [])) for g in res.index]
        res["significant"] = (res["padj"] < padj_t) & (res["log2FoldChange"].abs() >= lfc_t)
        tables[c.id] = res

        covs_used = sorted({col.split(":")[1] for col in X.columns if col.startswith("cov:")})
        sens = None
        if sensitivity and i == 0 and covs_used:
            progress(0.05 + 0.85 * (i + 0.5) / max(n, 1), "Checking how much the corrections matter")
            X0, c0, _ = _design(smp, c, pairing, cov.iloc[:, :0])
            r0, _ = _run_deseq(sub, X0, c0, n_cpus)
            sig0 = set(r0.index[(r0["padj"] < padj_t) & (r0["log2FoldChange"].abs() >= lfc_t)])
            sig1 = set(res.index[res["significant"]])
            sens = {"without_corrections": len(sig0), "with_corrections": len(sig1), "shared": len(sig0 & sig1),
                    "only_without": sorted(sig0 - sig1)[:30], "only_with": sorted(sig1 - sig0)[:30]}
        sig = res[res["significant"]]
        up = sig[sig["log2FoldChange"] > 0].sort_values("padj")
        dn = sig[sig["log2FoldChange"] < 0].sort_values("padj")
        comp_frac = float((sig["composition"] != "").mean()) if len(sig) else 0.0
        formula = " + ".join([p for p in (
            pairing if c.paired else None,
            ", ".join(f"'{x}'" for x in covs_used) if covs_used else None,
            (f"{c.other_factor} × {c.factor}" if c.kind == "interaction" else c.factor)) if p])
        summaries.append({
            **c.to_dict(), "n_samples": int(len(smp)), "n_a": int(len(num)), "n_b": int(len(den)),
            "samples": list(smp.index), "n_genes_tested": int(len(res)),
            "n_up": int(len(up)), "n_down": int(len(dn)),
            "top_up": up.index[:12].tolist(), "top_down": dn.index[:12].tolist(),
            "covariates": covs_used, "notes": notes, "model": f"~ {formula}",
            "model_plain": _model_plain(c, pairing, covs_used),
            "composition_fraction": comp_frac, "sensitivity": sens,
            "headline": _headline(c, len(up), len(dn), comp_frac),
        })
    progress(0.97, "Saving results")
    return {"contrasts": summaries, "covariates": cov_desc, "thresholds": {"padj": padj_t, "lfc": lfc_t},
            "engine": "PyDESeq2 (Python implementation of DESeq2; Wald test, BH-adjusted p-values)"}, tables


def _model_plain(c: Contrast, pairing: str | None, covs: list[str]) -> str:
    parts = []
    if c.paired and pairing:
        parts.append(f"each {pairing} is compared with itself (paired), which removes person-to-person differences")
    if covs:
        parts.append("corrected for " + ", ".join(covs))
    if c.subset:
        parts.append("using only " + ", ".join(f"{v} samples" for v in c.subset.values()))
    if c.kind == "interaction":
        parts.append(f"tests whether the {c.numerator} effect is different in {c.other_levels[0]} vs "
                     f"{c.other_levels[1]}")
    return ("DESeq2 model: " + "; ".join(parts) + ".") if parts else "DESeq2 model: straightforward two-group comparison."


def _headline(c: Contrast, up: int, dn: int, comp_frac: float) -> str:
    if c.kind == "interaction":
        h = f"{up + dn} genes respond to {c.numerator} differently in {c.other_levels[0]}."
    elif up + dn == 0:
        h = f"No genes pass the significance bar for {c.label}."
    else:
        h = f"{up} genes go up and {dn} go down in {c.numerator} compared with {c.denominator}."
    if comp_frac > 0.25:
        h += f" About {comp_frac:.0%} of them track cell-type shifts."
    return h


def gene_table(res: pd.DataFrame, limit: int | None = None, query: str | None = None, only_sig: bool = False,
               sort: str = "padj") -> list[dict]:
    df = res
    if query:
        q = query.upper()
        df = df[df.index.str.upper().str.contains(q, regex=False)]
    if only_sig:
        df = df[df["significant"]]
    if sort == "lfc":
        df = df.reindex(df["log2FoldChange"].abs().sort_values(ascending=False).index)
    else:
        df = df.sort_values(["padj", "pvalue"], na_position="last")
    if limit:
        df = df.head(limit)
    out = []
    for g, r in df.iterrows():
        out.append({"gene": g, "baseMean": r["baseMean"], "log2FC": r["log2FoldChange"], "lfcSE": r["lfcSE"],
                    "pvalue": r["pvalue"], "padj": r["padj"], "mean_a": r["mean_a"], "mean_b": r["mean_b"],
                    "significant": bool(r["significant"]), "composition": r["composition"]})
    return out
