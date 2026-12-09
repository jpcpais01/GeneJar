"""Step 2 - Sample doctor: per-sample health checks with plain-language verdicts.

Classic, transparent statistics do the diagnosing (independent benchmarks show they are
at least as reliable as foundation-model embeddings for this job). Each finding carries
its evidence so the user can see exactly why a sample was flagged.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats
from scipy.cluster.hierarchy import leaves_list, linkage
from scipy.spatial.distance import squareform
from sklearn.decomposition import PCA

from . import reference as ref

# --------------------------------------------------------------------------------------
# Normalization helpers (shared with later steps)
# --------------------------------------------------------------------------------------


def size_factors(counts: pd.DataFrame) -> pd.Series:
    """DESeq2 median-of-ratios size factors (poscounts-style fallback for sparse data)."""
    c = counts.astype(float)
    pos = (c > 0).all(axis=1)
    if pos.sum() < 100:
        logc = np.log(c.where(c > 0))
        geo = logc.mean(axis=1, skipna=True)
        ratios = logc.sub(geo, axis=0)
    else:
        logc = np.log(c[pos])
        geo = logc.mean(axis=1)
        ratios = logc.sub(geo, axis=0)
    sf = np.exp(ratios.median(axis=0, skipna=True))
    return sf / np.exp(np.log(sf).mean())


def expressed_genes(counts: pd.DataFrame, min_cpm: float = 1.0) -> pd.Index:
    cpm = counts / counts.sum() * 1e6
    k = max(2, min(5, int(np.ceil(counts.shape[1] * 0.15))))
    return counts.index[(cpm >= min_cpm).sum(axis=1) >= k]


def log_normalized(counts: pd.DataFrame) -> pd.DataFrame:
    sf = size_factors(counts.loc[expressed_genes(counts)])
    return np.log2(counts / sf + 1)


def robust_z(x: pd.Series) -> pd.Series:
    med = x.median()
    mad = (x - med).abs().median() * 1.4826
    scale = max(mad, 1e-9, 0.05 * abs(med) if med else 1e-9)
    return (x - med) / scale


# --------------------------------------------------------------------------------------

METRIC_INFO = {
    "lib_size": ("Reads", "How many reads were counted for the sample. Very low counts make everything noisy."),
    "detected": ("Genes detected", "How many genes have at least 5 reads. Damaged or empty samples detect fewer genes."),
    "pct_mito": ("Mitochondrial reads", "Share of reads from mitochondrial genes. High values often mean stressed, "
                 "dying cells or degraded RNA."),
    "pct_ribo": ("Ribosomal-protein reads", "Share of reads from ribosomal-protein genes; unusual values can reflect "
                 "library preparation differences."),
    "pct_hb": ("Hemoglobin reads", "Share of reads from hemoglobin genes. High values mean blood got into the sample."),
    "pct_top50": ("Top-50 gene share", "Share of reads taken by the 50 busiest genes. Very high values mean a few "
                  "genes dominate, typical of degraded or low-complexity libraries."),
    "mean_corr": ("Similarity to others", "Average correlation with all other samples. A sample that resembles nobody "
                  "is suspicious."),
}


def _assoc(values: np.ndarray, var: pd.Series) -> tuple[float, float]:
    ok = var.notna().to_numpy()
    v = values[ok]
    x = var[ok]
    if len(v) < 4:
        return 0.0, 1.0
    num = pd.to_numeric(x, errors="coerce")
    if num.notna().all() and x.nunique() > 5:
        r, p = stats.pearsonr(num.astype(float), v)
        return float(r * r), float(p)
    groups = [v[(x == lv).to_numpy()] for lv in x.unique()]
    groups = [g for g in groups if len(g) > 0]
    if len(groups) < 2:
        return 0.0, 1.0
    ss_tot = ((v - v.mean()) ** 2).sum()
    ss_between = sum(len(g) * (g.mean() - v.mean()) ** 2 for g in groups)
    r2 = float(ss_between / ss_tot) if ss_tot > 0 else 0.0
    if all(len(g) > 1 for g in groups):
        p = float(stats.f_oneway(*groups).pvalue)
    else:
        p = 1.0
    return r2, p


def _design_matrix(samples: pd.DataFrame, factors: list[str]) -> np.ndarray:
    cols = [np.ones(len(samples))]
    if factors:
        grp = samples[factors].astype(str).agg("|".join, axis=1)
        for lv in sorted(grp.unique())[1:]:
            cols.append((grp == lv).to_numpy(float))
    return np.column_stack(cols)


def hidden_factors(logexpr: pd.DataFrame, samples: pd.DataFrame, bio: list[str], max_k: int = 3,
                   n_perm: int = 12, seed: int = 0) -> tuple[pd.DataFrame, list[float]]:
    """Find structure left over after removing the biological groups (an SVA-like approach).

    Returns sample x factor scores and the share of residual variance each explains.
    The number of factors is chosen by parallel analysis (compare against shuffled data).
    """
    X = _design_matrix(samples, bio)
    Y = logexpr.T.to_numpy()  # samples x genes
    Y = Y - Y.mean(axis=0)
    beta, *_ = np.linalg.lstsq(X, Y, rcond=None)
    R = Y - X @ beta
    # top variable residual genes
    var = R.var(axis=0)
    top = np.argsort(var)[::-1][: min(3000, R.shape[1])]
    R = R[:, top]
    R = (R - R.mean(axis=0)) / (R.std(axis=0) + 1e-9)
    n = R.shape[0]
    df_resid = n - np.linalg.matrix_rank(X)
    if df_resid < 4:
        return pd.DataFrame(index=samples.index), []
    U, S, _ = np.linalg.svd(R, full_matrices=False)
    ev = S ** 2 / (S ** 2).sum()
    rng = np.random.default_rng(seed)
    null = []
    for _ in range(n_perm):
        Rp = np.column_stack([rng.permutation(R[:, j]) for j in range(R.shape[1])])
        Sp = np.linalg.svd(Rp, compute_uv=False)
        null.append(Sp ** 2 / (Sp ** 2).sum())
    thr = np.quantile(np.array(null), 0.95, axis=0)
    k = 0
    while k < min(max_k, df_resid - 2, len(ev)) and ev[k] > thr[k] * 1.05:
        k += 1
    scores = pd.DataFrame(U[:, :k] * S[:k], index=samples.index, columns=[f"Hidden factor {i + 1}" for i in range(k)])
    return scores, [float(x) for x in ev[:k]]


def run(counts: pd.DataFrame, samples: pd.DataFrame, columns: list[dict], species: str = "human",
        progress=lambda f, m="": None) -> tuple[dict, pd.DataFrame]:
    progress(0.05, "Measuring each sample")
    samples = samples.loc[counts.columns]
    lib = counts.sum()
    genes = counts.index
    is_mt = genes.str.upper().str.startswith("MT-")
    is_ribo = genes.str.match(r"^(RPL|RPS|Rpl|Rps)\d+[A-Z]?\d*$")
    hb = ref.HB_GENES_HS if species == "human" else ref.HB_GENES_MM
    is_hb = genes.isin(hb)
    m = pd.DataFrame(index=counts.columns)
    m["lib_size"] = lib
    m["detected"] = (counts >= 5).sum()
    m["pct_mito"] = counts[is_mt].sum() / lib * 100
    m["pct_ribo"] = counts[is_ribo].sum() / lib * 100
    m["pct_hb"] = counts[is_hb].sum() / lib * 100
    top50 = counts.apply(lambda s: np.sort(s.to_numpy())[-50:].sum()) / lib * 100
    m["pct_top50"] = top50

    expr_genes = expressed_genes(counts)
    logx = log_normalized(counts).loc[expr_genes]
    # remove mito/hb genes from structure analyses so contamination doesn't dominate
    sexg = set(ref.Y_GENES_HS + ref.X_GENES_HS + ref.Y_GENES_MM + ref.X_GENES_MM)
    struct_genes = [g for g in logx.index if not (g.upper().startswith("MT-") or g in hb or g in sexg)]
    lx = logx.loc[struct_genes]
    hv = lx.var(axis=1).sort_values(ascending=False).index[: min(2000, len(lx))]
    top = lx.loc[hv]

    # Samples with a severe technical failure would dominate every pattern; analyse the
    # structure without them and project them in afterwards.
    zl = robust_z(np.log10(m["lib_size"]))
    severe = ((m["lib_size"] < 0.2 * m["lib_size"].median()) | (zl < -4) |
              ((robust_z(m["pct_mito"]) > 5) & (m["pct_mito"] > 2 * m["pct_mito"].median())) |
              (robust_z(m["detected"]) < -6))
    struct_samples = [s for s in counts.columns if not severe[s]]
    if len(struct_samples) < 4:
        struct_samples = list(counts.columns)

    progress(0.2, "Comparing samples to each other")
    corr = np.corrcoef(top.T.to_numpy())
    corr_df = pd.DataFrame(corr, index=counts.columns, columns=counts.columns)
    m["mean_corr"] = (corr_df.sum() - 1) / (len(corr_df) - 1)

    # ---- sex check ----------------------------------------------------------------------
    progress(0.3, "Checking sex genes")
    cpm = counts / lib * 1e6
    ygenes = [g for g in (ref.Y_GENES_HS if species == "human" else ref.Y_GENES_MM) if g in genes]
    xgenes = [g for g in (ref.X_GENES_HS if species == "human" else ref.X_GENES_MM) if g in genes][:1]
    sex_col = next((c["name"] for c in columns if c["role"] == "sex"), None)
    sex_available = bool(ygenes and xgenes)
    if sex_available:
        y = np.log2(cpm.loc[ygenes].sum() + 1)
        x = np.log2(cpm.loc[xgenes].sum() + 1)
        m["y_score"] = y
        m["xist_score"] = x
        d = y - x
        inferred = pd.Series("unclear", index=counts.columns)
        inferred[(d > 2) & (y > 2)] = "male"
        inferred[(d < -2) & (x > 2)] = "female"
        m["inferred_sex"] = inferred

    # ---- PCA ----------------------------------------------------------------------------
    progress(0.4, "Finding the main patterns (PCA)")
    Zs = top[struct_samples].T.to_numpy()
    mu = Zs.mean(axis=0)
    ncomp = int(min(8, Zs.shape[0] - 1))
    pca = PCA(n_components=ncomp).fit(Zs - mu)
    pcs_all = pca.transform(top.T.to_numpy() - mu)
    in_struct = np.array([s in set(struct_samples) for s in counts.columns])
    pcs = pcs_all[in_struct]
    pc_df = pd.DataFrame(pcs_all, index=counts.columns, columns=[f"PC{i + 1}" for i in range(ncomp)])
    ssamp = samples.loc[struct_samples]
    varexp = pca.explained_variance_ratio_.tolist()

    variables = {c["name"]: samples[c["name"]] for c in columns if c["role"] not in ("id", "constant")}
    qc_vars = {"Reads (log)": np.log10(m["lib_size"]), "Mitochondrial %": m["pct_mito"], "Genes detected": m["detected"]}
    drivers = []
    for i in range(min(6, ncomp)):
        for name, var in {**variables, **qc_vars}.items():
            r2, p = _assoc(pcs[:, i], pd.Series(np.asarray(var), index=counts.columns)[struct_samples])
            drivers.append({"pc": f"PC{i + 1}", "variance": varexp[i], "variable": name, "r2": r2, "p": p,
                            "kind": "quality" if name in qc_vars else next(c["role"] for c in columns if c["name"] == name)})

    # robust outlier distance on PCs covering 80% variance
    kk = int(np.searchsorted(np.cumsum(varexp), 0.8) + 1)
    kk = max(2, min(kk, ncomp))
    sc = pcs_all[:, :kk] / (np.sqrt(pca.explained_variance_[:kk]) + 1e-9)
    dist = np.sqrt((sc ** 2).sum(axis=1))
    m["pca_distance"] = dist
    m["pca_distance_z"] = robust_z(pd.Series(dist, index=counts.columns))

    # ---- group affinity (possible mislabel) ----------------------------------------------
    progress(0.55, "Checking that each sample resembles its own group")
    bio_cols = [c for c in columns if c["role"] == "biological"]
    primary = None
    for c in bio_cols:
        vc = samples[c["name"]].value_counts()
        if len(vc) >= 2 and vc.min() >= 3:
            # prefer the factor that drives the most expression variance
            r2 = max((d["r2"] for d in drivers if d["variable"] == c["name"] and d["pc"] in ("PC1", "PC2", "PC3")), default=0)
            if primary is None or r2 > primary[1]:
                primary = (c["name"], r2)
    affinity = {}
    if primary:
        pname = primary[0]
        lab = samples[pname].astype(str)
        Fv, _ = stats.f_oneway(*[lx.loc[:, lab == lv].to_numpy().T for lv in lab.unique()], axis=0)
        Fv = np.nan_to_num(Fv)
        disc = lx.index[np.argsort(Fv)[::-1][:400]]
        D = lx.loc[disc]
        D = D.sub(D.mean(axis=1), axis=0)
        for s in counts.columns:
            scores = {}
            for lv in lab.unique():
                members = [x for x in lab.index[lab == lv] if x != s]
                if not members:
                    continue
                cen = D[members].mean(axis=1)
                scores[lv] = float(np.corrcoef(D[s], cen)[0, 1])
            own = scores.get(lab[s], np.nan)
            best = max(scores, key=scores.get)
            affinity[s] = {"own": lab[s], "own_score": own, "best": best, "best_score": scores[best],
                           "scores": scores}
        m["group_match"] = [affinity[s]["own_score"] for s in counts.columns]

    # ---- hidden factors / batch traps ----------------------------------------------------
    progress(0.7, "Looking for hidden factors and batch effects")
    bio_names = [c["name"] for c in bio_cols]
    hf, hf_var = hidden_factors(lx[struct_samples], ssamp, bio_names)
    hidden = []
    for col in hf.columns:
        matches = []
        for name, var in {**{k: v for k, v in variables.items() if k not in bio_names}, **qc_vars}.items():
            r2, p = _assoc(hf[col].to_numpy(), pd.Series(np.asarray(var), index=counts.columns)[struct_samples])
            if p < 0.01 and r2 > 0.25:
                matches.append({"variable": name, "r2": r2, "p": p})
        matches.sort(key=lambda d: -d["r2"])
        if matches:
            top_m = matches[0]
            interp = (f"Matches '{top_m['variable']}' (explains {top_m['r2']:.0%} of it). Something about "
                      f"{top_m['variable']} changed the samples, unrelated to the biology.")
        else:
            interp = ("Doesn't match anything in your sample sheet. Common culprits are RNA quality (RIN), time "
                      "before freezing, or dissection differences. Ask the lab if they recorded these.")
        hidden.append({"name": col, "variance": hf_var[len(hidden)], "matches": matches[:4], "interpretation": interp,
                       "scores": hf[col].to_dict()})

    traps = []
    for i in range(min(4, ncomp)):
        pc = f"PC{i + 1}"
        if varexp[i] < 0.06:
            continue
        cands = sorted([d for d in drivers if d["pc"] == pc and d["p"] < 0.01], key=lambda d: -d["r2"])
        if not cands:
            continue
        topd = cands[0]
        if topd["kind"] in ("technical", "quality") and topd["r2"] > 0.3:
            traps.append({"severity": "warning", "variable": topd["variable"], "pc": pc,
                          "title": f"'{topd['variable']}' is one of the biggest sources of variation",
                          "plain": (f"Pattern {pc}, which accounts for {varexp[i]:.0%} of all differences between samples, "
                                    f"lines up with {topd['variable']} ({topd['r2']:.0%} of it), not with the biology. "
                                    "GeneJar will correct for it in the statistics so it isn't mistaken for a real effect.")})
        elif topd["kind"] == "biological" and i == 0:
            traps.append({"severity": "good", "variable": topd["variable"], "pc": pc,
                          "title": f"The strongest pattern in the data is '{topd['variable']}'",
                          "plain": (f"Good sign: the largest source of variation ({varexp[i]:.0%}) is your biology "
                                    f"({topd['variable']}), not processing.")})

    # ---- per-sample verdicts ---------------------------------------------------------------
    progress(0.85, "Writing verdicts")
    z = {k: robust_z(m[k]) for k in ("lib_size", "detected", "pct_mito", "pct_hb", "pct_top50", "mean_corr")}
    zlog_lib = robust_z(np.log10(m["lib_size"]))
    pairing = next((c["name"] for c in columns if c["role"] == "pairing"), None)
    out_samples = []
    sev_rank = {"ok": 0, "watch": 1, "problem": 2}
    for s in counts.columns:
        reasons = []

        def add(code, severity, title, plain, metric=None, value=None, typical=None):
            reasons.append({"code": code, "severity": severity, "title": title, "plain": plain, "metric": metric,
                            "value": value, "typical": typical})

        med_lib = float(m["lib_size"].median())
        if m.at[s, "lib_size"] < 0.2 * med_lib or zlog_lib[s] < -4:
            add("low_reads", "problem", "Very few reads",
                f"Only {m.at[s, 'lib_size'] / 1e6:.1f} million reads versus a typical {med_lib / 1e6:.1f} million. "
                "Too little data to measure most genes reliably; the library probably failed.",
                "lib_size", float(m.at[s, "lib_size"]), med_lib)
        elif zlog_lib[s] < -2.5:
            add("lowish_reads", "watch", "Fewer reads than the others",
                f"{m.at[s, 'lib_size'] / 1e6:.1f} million reads versus a typical {med_lib / 1e6:.1f} million. Usable, "
                "since DESeq2 adjusts for depth, but noisier.", "lib_size", float(m.at[s, "lib_size"]), med_lib)
        if z["pct_mito"][s] > 5 and m.at[s, "pct_mito"] > 2 * m["pct_mito"].median():
            add("high_mito", "problem", "Signs of damaged or degraded RNA",
                f"{m.at[s, 'pct_mito']:.1f}% of reads come from mitochondria (typical: {m['pct_mito'].median():.1f}%). "
                "This usually means the cells were stressed or dying, or the RNA degraded before processing.",
                "pct_mito", float(m.at[s, "pct_mito"]), float(m["pct_mito"].median()))
        if z["detected"][s] < -4:
            add("few_genes", "problem" if z["detected"][s] < -6 else "watch", "Fewer genes detected",
                f"{int(m.at[s, 'detected']):,} genes detected versus a typical {int(m['detected'].median()):,}.",
                "detected", float(m.at[s, "detected"]), float(m["detected"].median()))
        if z["pct_hb"][s] > 5 and m.at[s, "pct_hb"] > 0.3:
            add("blood", "watch", "Blood contamination",
                f"{m.at[s, 'pct_hb']:.2f}% of reads come from hemoglobin genes (typical: {m['pct_hb'].median():.3f}%). "
                "Blood got into this sample. Blood-cell genes will look 'up' in it; keep it only if the comparison "
                "isn't about immune or blood genes, or correct for it.",
                "pct_hb", float(m.at[s, "pct_hb"]), float(m["pct_hb"].median()))
        if z["pct_top50"][s] > 5:
            add("low_complexity", "watch", "A few genes dominate the library",
                f"The 50 busiest genes take {m.at[s, 'pct_top50']:.1f}% of reads (typical: "
                f"{m['pct_top50'].median():.1f}%).", "pct_top50", float(m.at[s, "pct_top50"]),
                float(m["pct_top50"].median()))
        if z["mean_corr"][s] < -5 or m.at[s, "pca_distance_z"] > 5:
            add("outlier", "watch", "Doesn't resemble the other samples",
                "This sample sits far away from all others in the overall expression pattern.",
                "mean_corr", float(m.at[s, "mean_corr"]), float(m["mean_corr"].median()))
        if sex_available and sex_col and pd.notna(samples.at[s, sex_col]):
            lab_sex = str(samples.at[s, sex_col]).strip().lower()
            lab_norm = "female" if lab_sex in ("f", "female", "woman", "w") else "male" if lab_sex in ("m", "male", "man") else None
            inf = m.at[s, "inferred_sex"]
            if lab_norm and inf != "unclear" and inf != lab_norm:
                add("sex_mismatch", "problem", "Sex genes don't match the label",
                    f"The sheet says {lab_norm}, but the genes say {inf} (XIST {'on' if inf == 'female' else 'off'}, "
                    f"Y-chromosome genes {'on' if inf == 'male' else 'off'}). This is the classic sign of a sample "
                    "mix-up or mislabelled tube.", "y_score", float(m.at[s, "y_score"]), None)
        if pairing and sex_available and pd.notna(samples.at[s, pairing]):
            mates = [x for x in samples.index[samples[pairing] == samples.at[s, pairing]] if x != s]
            def _matches_label(x):
                if not sex_col or pd.isna(samples.at[x, sex_col]):
                    return None
                return str(samples.at[x, sex_col]).strip().lower()[:1] == str(m.at[x, "inferred_sex"])[:1]
            for mate in mates:
                if _matches_label(s) is True and _matches_label(mate) is False:
                    continue  # the partner is the mislabelled one; this sample is consistent
                if m.at[s, "inferred_sex"] != "unclear" and m.at[mate, "inferred_sex"] != "unclear" and \
                        m.at[s, "inferred_sex"] != m.at[mate, "inferred_sex"]:
                    add("pair_mismatch", "problem", f"Doesn't match its partner sample {mate}",
                        f"{s} and {mate} should come from the same {pairing}, but one looks male and the other female. "
                        "At least one of them is not who the sheet says.", None, None, None)
                    break
        if s in affinity:
            a = affinity[s]
            if a["best"] != a["own"] and a["best_score"] - a["own_score"] > 0.25 and a["own_score"] < 0.3:
                add("group_mismatch", "watch" if not any(r["code"] in ("sex_mismatch", "pair_mismatch") for r in reasons)
                    else "problem", f"Looks more like '{a['best']}' than '{a['own']}'",
                    f"On the genes that best separate the groups, this sample resembles '{a['best']}' samples "
                    f"(similarity {a['best_score']:.2f}) more than its own '{a['own']}' group ({a['own_score']:.2f}). "
                    "Either a label mix-up or an unusual sample.", "group_match", a["own_score"], None)
        status = max((r["severity"] for r in reasons), key=lambda x: sev_rank[x], default="ok")
        if status == "problem":
            if any(r["code"] in ("sex_mismatch", "pair_mismatch") for r in reasons):
                rec = "Check the label with the lab. Leave it out until it's resolved."
            else:
                rec = "Leave this sample out of the analysis."
        elif status == "watch":
            rec = "Keep, but keep an eye on it. GeneJar will show whether results depend on it."
        else:
            rec = "Healthy sample."
        out_samples.append({"id": s, "status": status, "reasons": reasons, "recommendation": rec,
                            "suggest_exclude": status == "problem",
                            "metrics": {k: (None if pd.isna(v) else (v if isinstance(v, str) else float(v)))
                                        for k, v in m.loc[s].items()},
                            "meta": {k: (None if pd.isna(v) else v) for k, v in samples.loc[s].items()},
                            "affinity": affinity.get(s)})

    # ---- swap pairs ----------------------------------------------------------------------
    swaps = []
    flagged = [o for o in out_samples if any(r["code"] in ("sex_mismatch", "group_mismatch") for r in o["reasons"])]
    for i, a in enumerate(flagged):
        for b in flagged[i + 1:]:
            ok = True
            if sex_available and sex_col:
                ok &= str(samples.at[a["id"], sex_col]).lower()[:1] == str(m.at[b["id"], "inferred_sex"])[:1] and \
                      str(samples.at[b["id"], sex_col]).lower()[:1] == str(m.at[a["id"], "inferred_sex"])[:1]
            if primary and a["id"] in affinity and b["id"] in affinity:
                ok &= affinity[a["id"]]["best"] == affinity[b["id"]]["own"] and affinity[b["id"]]["best"] == affinity[a["id"]]["own"]
            if ok:
                swaps.append({"a": a["id"], "b": b["id"],
                              "plain": (f"{a['id']} and {b['id']} look swapped: each one's genes match the other's "
                                        "label. Swapping their labels back would fix both.")})

    # correlation heatmap order
    dist_m = np.clip(1 - corr, 0, None)
    np.fill_diagonal(dist_m, 0)
    order = leaves_list(linkage(squareform(dist_m, checks=False), "average"))
    order_ids = [counts.columns[i] for i in order]

    n_problem = sum(o["status"] == "problem" for o in out_samples)
    n_watch = sum(o["status"] == "watch" for o in out_samples)
    if n_problem:
        headline = (f"{n_problem} sample{'s have' if n_problem > 1 else ' has'} a real problem and "
                    f"{n_watch} need{'s' if n_watch == 1 else ''} watching. The other "
                    f"{len(out_samples) - n_problem - n_watch} look healthy.")
    elif n_watch:
        headline = f"No serious problems. {n_watch} sample{'s' if n_watch > 1 else ''} worth keeping an eye on."
    else:
        headline = "All samples look healthy."
    points = []
    if swaps:
        points.append(f"{len(swaps)} likely label swap{'s' if len(swaps) > 1 else ''} found.")
    for t in traps:
        points.append(t["title"] + ".")
    if hidden:
        points.append(f"{len(hidden)} hidden factor{'s' if len(hidden) > 1 else ''} found beyond your groups; "
                      "GeneJar can correct for them in DESeq2.")

    result = {
        "headline": headline, "points": points, "samples": out_samples, "swaps": swaps, "traps": traps,
        "hidden_factors": hidden, "structure_samples": struct_samples,
        "set_aside": [x for x in counts.columns if x not in set(struct_samples)], "primary_factor": primary[0] if primary else None,
        "pca": {"coords": {s: pc_df.loc[s].round(4).tolist() for s in pc_df.index}, "variance": varexp,
                "drivers": drivers},
        "correlation": {"order": order_ids,
                        "matrix": corr_df.loc[order_ids, order_ids].round(4).to_numpy().tolist()},
        "sex_check": {"available": sex_available, "label_column": sex_col, "y_genes": ygenes, "x_genes": xgenes},
        "metric_info": {k: {"label": v[0], "help": v[1]} for k, v in METRIC_INFO.items()},
        "n_genes_used": int(len(top)),
    }
    return result, logx
