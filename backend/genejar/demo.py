"""Realistic synthetic demo study for GeneJar.

The story (fully synthetic, but built from real gene programs):
  Colon tissue explants from 10 healthy donors and 10 donors with colitis. Each donor's
  explant is split in two and treated ex vivo with a JAK-inhibitor-like drug or vehicle
  (a paired design, 40 samples). Explants were processed on four different days by two
  operators.

Planted truths that GeneJar should find (documented so tests can check them):
  * Colitis raises inflammatory programs (IFN-gamma / JAK-STAT, TNF/NF-kB, neutrophil
    chemokines, antimicrobial genes) and lowers epithelial metabolism genes.
  * Colitis explants contain more immune cells (neutrophils, plasma cells, T cells,
    macrophages) and less epithelium, so part of the "colitis genes" are composition.
  * The drug dampens the IFN-gamma / JAK-STAT program strongly in colitis and barely in
    healthy tissue (an interaction), and induces a small xenobiotic response.
  * Processing day 2026-03-18 has a technical batch effect and mostly colitis samples.
  * A hidden RNA-quality factor (not in the sample sheet) affects a subset of genes.
  * Sample problems: H03_DRUG and C05_DRUG labels are swapped (sex check fails),
    C08_VEH is degraded (tiny library, high mitochondrial reads), H06_VEH has blood
    contamination (hemoglobin genes).
  * Spreadsheet damage: four gene names were turned into dates by Excel, and three genes
    use outdated symbols.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from . import reference as ref

SEED = 20261209
CORRUPTED = {"MARCHF1": "1-Mar", "MARCHF6": "6-Mar", "SEPTIN2": "2-Sep", "SEPTIN7": "7-Sep"}
OUTDATED = {"CXCL8": "IL8", "SEPTIN9": "SEPT9", "H2AZ1": "H2AFZ"}

COLITIS_UP = {"DUOX2": 3.2, "DUOXA2": 2.8, "LCN2": 3.0, "REG1A": 3.0, "REG1B": 2.6, "REG4": 2.2,
              "DMBT1": 2.4, "NOS2": 2.6, "MMP3": 2.8, "MMP7": 2.2, "MMP1": 2.5, "MMP10": 2.0,
              "CXCL1": 2.2, "CXCL2": 2.0, "CXCL3": 1.8, "CXCL5": 2.6, "CXCL8": 2.4, "IL1B": 2.2,
              "SAA1": 2.5, "SAA2": 2.3, "PI3": 2.4, "TNIP3": 1.6, "CHI3L1": 2.4, "SERPINB5": 1.5,
              "IL1RN": 1.4, "TIMP1": 1.2, "OSMR": 1.1, "LBP": 1.3, "TFF1": 1.6, "C4BPB": 1.4}
COLITIS_DOWN = {"AQP8": -3.0, "SLC26A2": -2.2, "HMGCS2": -2.4, "ABCG2": -1.8, "CLDN8": -2.0,
                "PCK1": -2.2, "UGT2A3": -1.9, "CHP2": -1.6, "ABCB1": -1.5, "SLC3A1": -1.4,
                "GUCA2B": -2.0, "GUCA2A": -1.6, "CA7": -1.8, "ADH1C": -1.5, "TRPM6": -1.4,
                "MEP1A": -1.3, "SLC51B": -1.5, "PPARGC1A": -1.2, "HSD3B2": -1.6, "CDKN2B": -1.0}
DRUG_DIRECT = {"CYP1A1": 2.2, "CYP1B1": 1.4, "TIPARP": 1.2, "AHRR": 1.3, "SOCS3": -1.1, "CISH": -1.3,
               "SOCS1": -0.9, "PIM1": -0.8, "BCL3": -0.6}

BASE_COMPOSITION = {
    "Epithelial cells": 0.46, "Fibroblasts": 0.14, "Endothelial cells": 0.07, "Smooth muscle": 0.08,
    "T cells": 0.06, "CD8 T / cytotoxic": 0.03, "NK cells": 0.01, "B cells": 0.03, "Plasma cells": 0.06,
    "Monocytes / macrophages": 0.035, "Dendritic cells": 0.006, "Neutrophils": 0.004,
    "Mast cells": 0.01, "Red blood cells": 0.002,
}
COLITIS_SHIFT = {"Neutrophils": 9.0, "Plasma cells": 1.8, "T cells": 1.6, "CD8 T / cytotoxic": 1.7,
                 "Monocytes / macrophages": 1.9, "B cells": 1.3, "Epithelial cells": 0.72,
                 "Smooth muscle": 0.85}


def _gene_universe(rng: np.random.Generator) -> list[str]:
    h = ref.hgnc()
    pc = h[h["locus_group"] == "protein-coding gene"]["symbol"].tolist()
    nc = h[(h["locus_group"] == "non-coding RNA") & h["symbol"].str.startswith("LINC")]["symbol"].tolist()
    nc = list(rng.choice(nc, size=min(1500, len(nc)), replace=False))
    extra = [g for g in ref.X_GENES_HS + ["MALAT1", "NEAT1"] if g in h.index]
    return sorted(set(pc) | set(nc) | set(extra))


def generate(out_dir: str | Path | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (counts genes x samples with symbols in index, sample sheet)."""
    rng = np.random.default_rng(SEED)
    genes = _gene_universe(rng)
    G = len(genes)
    gi = {g: i for i, g in enumerate(genes)}
    _, sets = ref.gene_sets("human")
    by_name = {s.name: s for s in sets.values()}

    # ---- baseline expression (proportions) -------------------------------------------
    log10_mean = rng.normal(1.0, 0.85, G)
    off = rng.random(G) < 0.28  # genes not expressed in colon tissue
    log10_mean[off] = rng.normal(-1.3, 0.6, off.sum())
    for g in genes:
        if g.startswith("LINC"):
            log10_mean[gi[g]] -= 0.6
        if g.startswith(("RPL", "RPS")) and not g.startswith("RPS6K") and g[3:4].isdigit():
            log10_mean[gi[g]] = rng.normal(3.1, 0.25)
        if g.startswith("MT-"):
            log10_mean[gi[g]] = rng.normal(3.9, 0.3)
    for g, v in {"ACTB": 4.3, "GAPDH": 4.1, "EEF1A1": 4.4, "TPT1": 4.0, "FTL": 4.0, "B2M": 3.9,
                 "TMSB4X": 4.0, "MYL6": 3.7, "PIGR": 4.1, "CEACAM5": 3.8, "FABP1": 3.6, "LGALS4": 3.6,
                 "PHGR1": 3.6, "MUC2": 3.6, "CA1": 3.5, "CA2": 3.5, "SLC26A3": 3.2, "CDX2": 2.5}.items():
        if g in gi:
            log10_mean[gi[g]] = v
    # sex genes are handled separately
    for g in ref.Y_GENES_HS + ref.X_GENES_HS:
        if g in gi:
            log10_mean[gi[g]] = -3
    # programme genes must be expressed
    prog_genes = set(COLITIS_UP) | set(COLITIS_DOWN) | set(DRUG_DIRECT)
    for name in ("HALLMARK_INTERFERON_GAMMA_RESPONSE", "HALLMARK_TNFA_SIGNALING_VIA_NFKB"):
        prog_genes |= set(by_name[name].genes)
    for g in prog_genes:
        if g in gi and log10_mean[gi[g]] < 0.8:
            log10_mean[gi[g]] = rng.normal(1.3, 0.4)
    for g in ("CYP1A1", "SAA1", "SAA2", "DUOX2", "NOS2", "MMP3", "REG1A", "CXCL5", "MMP1"):
        log10_mean[gi[g]] = 0.6
    base = 10 ** log10_mean

    # cell-type marker profiles: expression of markers proportional to cell fraction
    markers = ref.cell_markers("human")
    marker_level = {g: 10 ** rng.normal(1.9, 0.35) for ct in markers for g in markers[ct]}

    # gene-level technical covariates
    gc_like = rng.normal(0, 1, G)
    long_gene = rng.random(G) < 0.12
    batch_hit = rng.random(G) < 0.08
    batch_eff = rng.normal(0, 0.75, G) * batch_hit + 0.2 * gc_like
    disp0 = 0.035 * np.exp(rng.normal(0, 0.45, G))

    ifn_genes = [g for g in by_name["HALLMARK_INTERFERON_GAMMA_RESPONSE"].genes if g in gi]
    nfkb_genes = [g for g in by_name["HALLMARK_TNFA_SIGNALING_VIA_NFKB"].genes if g in gi]
    ifn_w = {g: rng.uniform(0.5, 1.5) for g in ifn_genes}
    for g in ("STAT1", "IRF1", "CXCL9", "CXCL10", "CXCL11", "GBP1", "GBP5", "IDO1", "IFI27", "UBD"):
        if g in ifn_w:
            ifn_w[g] = rng.uniform(1.5, 2.4)
    nfkb_w = {g: rng.uniform(0.4, 1.3) for g in nfkb_genes}

    # ---- design ---------------------------------------------------------------------
    donors = [f"H{i:02d}" for i in range(1, 11)] + [f"C{i:02d}" for i in range(1, 11)]
    sex = dict(zip(donors, ["F", "M", "F", "M", "F", "F", "M", "M", "F", "M",
                            "M", "F", "M", "F", "M", "F", "M", "F", "M", "F"]))
    age = {d: int(rng.integers(24, 68)) for d in donors}
    dates = {"2026-03-04": ["H01", "H02", "H04", "H05", "C01"],
             "2026-03-11": ["H03", "H06", "H07", "C02", "C03"],
             "2026-03-18": ["H08", "C04", "C05", "C06", "C07", "C08"],
             "2026-03-25": ["H09", "H10", "C09", "C10"]}
    date_of = {d: day for day, ds in dates.items() for d in ds}
    operator = {d: ("Ana" if i % 3 else "Ben") for i, d in enumerate(donors)}
    donor_ifn = {d: (rng.normal(1.15, 0.45) if d.startswith("C") else rng.normal(0.0, 0.2)) for d in donors}
    donor_nfkb = {d: (rng.normal(1.0, 0.4) if d.startswith("C") else rng.normal(0.0, 0.2)) for d in donors}
    donor_noise = {d: rng.normal(0, 0.18, G) for d in donors}

    rows, cols = [], []
    for d in donors:
        colitis = d.startswith("C")
        comp0 = {k: v * (COLITIS_SHIFT.get(k, 1.0) if colitis else 1.0) for k, v in BASE_COMPOSITION.items()}
        donor_comp = np.array(list(comp0.values())) * np.exp(rng.normal(0, 0.25, len(comp0)))
        for trt in ("vehicle", "drug"):
            sid = f"{d}_{'VEH' if trt == 'vehicle' else 'DRUG'}"
            comp = dict(zip(comp0.keys(), donor_comp * np.exp(rng.normal(0, 0.08, len(comp0)))))
            if sid == "H06_VEH":
                comp["Red blood cells"] = 0.25
            tot = sum(comp.values())
            comp = {k: v / tot for k, v in comp.items()}
            lfc = donor_noise[d] + rng.normal(0, 0.08, G)
            # intrinsic colitis biology
            if colitis:
                for g, v in COLITIS_UP.items():
                    lfc[gi[g]] += v
                for g, v in COLITIS_DOWN.items():
                    lfc[gi[g]] += v
            ifn = donor_ifn[d] * (0.3 if trt == "drug" else 1.0)
            if trt == "drug" and not colitis:
                ifn = donor_ifn[d] - 0.1
            for g, w in ifn_w.items():
                lfc[gi[g]] += w * ifn
            nf = donor_nfkb[d] * (0.85 if trt == "drug" else 1.0)
            for g, w in nfkb_w.items():
                lfc[gi[g]] += w * nf * 0.8
            if trt == "drug":
                for g, v in DRUG_DIRECT.items():
                    lfc[gi[g]] += v
            # technical: batch day + hidden RNA quality
            if date_of[d] == "2026-03-18":
                lfc += batch_eff
            rin = rng.normal(0, 1)
            lfc[long_gene] += -0.35 * rin
            mu = base * np.power(2.0, lfc)
            # composition-driven marker expression
            for ct, gs in markers.items():
                ratio = comp[ct] / BASE_COMPOSITION[ct]
                for g in gs:
                    if g in gi:
                        mu[gi[g]] = marker_level[g] * ratio * np.power(2.0, rng.normal(0, 0.15))
            # sex genes
            s = sex[d]
            for g in ref.Y_GENES_HS:
                if g in gi:
                    mu[gi[g]] = (10 ** rng.normal(1.2, 0.2)) if s == "M" else 0.003
            mu[gi["XIST"]] = (10 ** rng.normal(1.9, 0.15)) if s == "F" else 0.01
            if "TSIX" in gi:
                mu[gi["TSIX"]] = 0.4 if s == "F" else 0.002
            lib = rng.lognormal(np.log(24e6), 0.22)
            if date_of[d] == "2026-03-18":
                lib *= 0.75
            if sid == "C08_VEH":
                lib = 1.3e6
                mt = np.array([g.startswith("MT-") for g in genes])
                mu[mt] *= 5.0
                drop = rng.random(G) < 0.3
                mu[drop] *= 0.08
            p = mu / mu.sum()
            m = p * lib
            r = 1.0 / (disp0 * (1 + 2.5 / np.sqrt(m + 1)))
            counts = rng.negative_binomial(r, r / (r + m))
            rows.append(counts)
            cols.append(sid)

    counts = pd.DataFrame(np.array(rows).T, index=genes, columns=cols)
    # label swap between H03_DRUG and C05_DRUG
    counts = counts.rename(columns={"H03_DRUG": "C05_DRUG", "C05_DRUG": "H03_DRUG"})[cols]

    meta = []
    for sid in cols:
        d, t = sid.split("_")
        meta.append({"sample_id": sid, "donor": d, "condition": "colitis" if d.startswith("C") else "healthy",
                     "treatment": "vehicle" if t == "VEH" else "drug", "sex": sex[d], "age": age[d],
                     "processing_date": date_of[d], "operator": operator[d]})
    meta = pd.DataFrame(meta)

    # spreadsheet damage
    rename = {**CORRUPTED, **OUTDATED}
    counts.index = [rename.get(g, g) for g in counts.index]
    counts.index.name = "gene"

    if out_dir:
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        counts.to_csv(out / "colitis_explants_counts.csv")
        meta.to_csv(out / "colitis_explants_samples.csv", index=False)
    return counts, meta
