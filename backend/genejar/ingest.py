"""Step 1 - Upload: read the count matrix and sample sheet, validate and repair them.

Every check produces an "issue" with a plain-language title and explanation, so a
wet-lab reader understands what was found and what GeneJar did about it.
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from scipy import stats

from . import reference as ref

ANNOTATION_COLS = {"chr", "chrom", "chromosome", "start", "end", "strand", "length", "gene_length",
                   "gene_type", "gene_biotype", "biotype", "description", "entrezid", "entrez"}
GENE_COL_NAMES = {"gene", "genes", "gene_id", "geneid", "gene_name", "gene_symbol", "symbol", "id",
                  "ensembl", "ensembl_id", "ensembl_gene_id", "name", "feature", "target_id", ""}

ROLE_PATTERNS = {
    "sample": r"^(sample|samples|sample_?id|sample_?name|id|name|library_?id|run|srr)$",
    "pairing": r"(donor|patient|subject|individual|mouse|animal|participant|pair|person|case_?id|organoid_?line)",
    "sex": r"^(sex|gender)$",
    "technical": r"(batch|date|day|run|lane|plate|operator|technician|tech|extraction|library|flowcell|"
                 r"seq|kit|prep|machine|instrument|well|rin|quality|site|center|centre)",
    "biological": r"(condition|group|disease|status|treatment|drug|genotype|time|dose|tissue|phenotype|"
                  r"diagnosis|state|stimul|agent|compound|knockdown|knockout|cell_?type|response|arm|cohort)",
}
REFERENCE_WORDS = ["healthy", "control", "ctrl", "ctl", "wt", "wildtype", "wild-type", "wild_type", "vehicle",
                   "veh", "untreated", "placebo", "dmso", "baseline", "normal", "mock", "sham", "naive", "pbs",
                   "unstimulated", "none", "0h", "day0", "d0", "t0", "scramble", "scr", "sicontrol", "non-targeting"]


@dataclass
class Issue:
    id: str
    severity: str  # error | warning | info | fixed
    title: str
    detail: str
    items: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"id": self.id, "severity": self.severity, "title": self.title, "detail": self.detail,
                "items": self.items[:50], "n_items": len(self.items)}


def read_table(data: bytes, filename: str) -> pd.DataFrame:
    name = filename.lower()
    if name.endswith((".xlsx", ".xls")):
        return pd.read_excel(io.BytesIO(data), dtype=object)
    compression = "gzip" if name.endswith(".gz") else None
    if compression:
        import gzip
        data = gzip.decompress(data)
        name = name[:-3]
    text = data.decode("utf-8-sig", errors="replace")
    lines = [ln for ln in text.splitlines() if ln.strip() and not ln.startswith("#")]
    head = "\n".join(lines[:5])
    sep = "\t" if head.count("\t") >= head.count(",") else ","
    if head.count(";") > max(head.count("\t"), head.count(",")):
        sep = ";"
    return pd.read_csv(io.StringIO("\n".join(lines)), sep=sep, dtype=object)


def _numeric_frac(s: pd.Series) -> float:
    v = pd.to_numeric(s, errors="coerce")
    return float(v.notna().mean())


# ------------------------------------------------------------------------------------------
# Count matrix
# ------------------------------------------------------------------------------------------

def parse_counts(raw: pd.DataFrame) -> tuple[pd.DataFrame, list[Issue], dict]:
    issues: list[Issue] = []
    df = raw.copy()
    df.columns = [str(c).strip() for c in df.columns]
    info: dict = {}

    # Identify the gene column: first mostly non-numeric column
    gene_col = None
    for c in df.columns[:3]:
        if _numeric_frac(df[c]) < 0.5:
            gene_col = c
            break
    if gene_col is None:
        # maybe samples are rows and genes are columns
        raise ValueError("Could not find a column with gene names. The first column should list genes "
                         "(or the first row should list samples).")

    # Prefer a symbol column if both id and name are present (e.g. gene_id + gene_name)
    lower = {c.lower(): c for c in df.columns}
    symbol_col = next((lower[k] for k in ("gene_name", "gene_symbol", "symbol", "external_gene_name") if k in lower), None)

    drop = [c for c in df.columns if c != gene_col and (c.lower() in ANNOTATION_COLS or c.lower() in GENE_COL_NAMES
                                                       or c == symbol_col)]
    numeric_cols = [c for c in df.columns if c not in drop and c != gene_col and _numeric_frac(df[c]) > 0.9]
    other = [c for c in df.columns if c not in numeric_cols and c != gene_col and c not in drop]
    if drop:
        issues.append(Issue("annotation_columns", "fixed", "Removed gene annotation columns",
                            "These columns describe genes rather than samples (for example gene length or chromosome) "
                            "and are not counts, so they were set aside.", drop))
    if other:
        issues.append(Issue("non_numeric_columns", "warning", "Ignored columns that are not numbers",
                            "These columns contain text, so they can't be read counts. If one of them is a sample, "
                            "check the file for stray text in that column.", other))

    ids = df[gene_col].astype(str).str.strip()
    symbols_given = df[symbol_col].astype(str).str.strip() if symbol_col else None
    mat = df[numeric_cols].apply(pd.to_numeric, errors="coerce")
    mat.index = ids

    # orientation check: more "sample" columns than rows and row names don't look like genes
    if mat.shape[0] < mat.shape[1] and mat.shape[0] < 500:
        issues.append(Issue("orientation", "warning", "The table may be sideways",
                            "There are fewer rows than columns. GeneJar expects one row per gene and one column per "
                            "sample. If your file has samples as rows, transpose it first."))

    # HTSeq / featureCounts summary rows
    special = [i for i in mat.index if i.startswith("__") or i.lower() in ("no_feature", "ambiguous", "unassigned",
                                                                         "too_low_aqual", "not_aligned",
                                                                         "alignment_not_unique")]
    if special:
        mat = mat.drop(index=special)
        issues.append(Issue("summary_rows", "fixed", "Removed counting-tool summary rows",
                            "Rows such as '__no_feature' are totals written by HTSeq/featureCounts, not genes.", special))

    # Missing values / negatives
    n_na = int(mat.isna().sum().sum())
    if n_na:
        bad_cols = mat.columns[mat.isna().any()].tolist()
        mat = mat.fillna(0)
        issues.append(Issue("missing_values", "warning", f"{n_na} empty cells were set to zero",
                            "Some count cells were empty or not numbers. They were treated as zero reads. If a whole "
                            "sample is affected, it may have been pasted incorrectly.", bad_cols))
    if (mat < 0).any().any():
        neg = mat.columns[(mat < 0).any()].tolist()
        issues.append(Issue("negative", "error", "Negative numbers found",
                            "Read counts can't be negative. This usually means the data were already transformed "
                            "(for example log-scaled or batch-corrected). DESeq2 needs the original raw counts.", neg))
        mat = mat.clip(lower=0)

    # Integer check / normalized data detection
    frac_nonint = float(((mat % 1) != 0).to_numpy().mean())
    col_sums = mat.sum()
    looks_tpm = bool(np.allclose(col_sums, col_sums.median(), rtol=0.02) and 0.5e6 < col_sums.median() < 1.5e6)
    if looks_tpm:
        issues.append(Issue("normalized", "error", "These look like TPM or normalized values, not raw counts",
                            "Every sample adds up to about one million, which is the signature of TPM/CPM. DESeq2's "
                            "statistics are only valid on raw read counts. Please upload the raw count matrix (for "
                            "example from featureCounts, HTSeq, or Salmon/tximport 'counts')."))
    elif frac_nonint > 0.01:
        issues.append(Issue("rounded", "fixed", "Rounded fractional counts to whole numbers",
                            f"{frac_nonint:.0%} of values had decimals. This is normal for Salmon/kallisto estimated "
                            "counts, and DESeq2 expects whole numbers, so they were rounded."))
    mat = mat.round().astype(np.int64)

    # Gene identifiers ---------------------------------------------------------------------
    sample_ids = mat.index.tolist()
    is_ens = np.mean([bool(re.match(r"^ENS[A-Z]*G\d+", i)) for i in sample_ids[:2000]]) > 0.5
    species = "human"
    if np.mean([i.startswith("ENSMUSG") for i in sample_ids[:2000]]) > 0.5:
        species = "mouse"
    elif not is_ens:
        alpha = [i for i in sample_ids[:3000] if re.match(r"^[A-Za-z]", i)]
        title = np.mean([bool(re.match(r"^[A-Z][a-z0-9]+[a-z]", i)) for i in alpha]) if alpha else 0
        if title > 0.5:
            species = "mouse"
    info["species"] = species
    info["id_type"] = "ensembl" if is_ens else "symbol"

    new_index = list(mat.index)
    if is_ens:
        stripped = [re.sub(r"\.\d+$", "", i.split("|")[0]) for i in new_index]
        if any(a != b for a, b in zip(stripped, new_index)):
            issues.append(Issue("ens_version", "fixed", "Removed Ensembl version suffixes",
                                "IDs like ENSG00000141510.17 were shortened to ENSG00000141510 so they match databases."))
        emap = ref.ensembl_map(species)
        mapped = []
        unmapped = []
        for i, e in enumerate(stripped):
            sym = None
            if symbols_given is not None:
                s = symbols_given.iloc[i]
                sym = s if s and s.lower() != "nan" else None
            sym = sym or emap.get(e)
            if sym:
                mapped.append(sym)
            else:
                mapped.append(e)
                unmapped.append(e)
        info["n_unmapped_ids"] = len(unmapped)
        issues.append(Issue("ensembl_mapped", "info", "Translated Ensembl IDs to gene names",
                            f"{len(stripped) - len(unmapped):,} of {len(stripped):,} IDs were matched to official gene "
                            "symbols (the rest are kept as IDs; they are usually unnamed or retired genes).",
                            unmapped[:50]))
        new_index = mapped
    elif species == "human":
        dmap = ref.excel_date_map()
        resolver = ref.symbol_resolver()
        hg = ref.hgnc()
        date_fixed, renamed, unknown = [], [], []
        out = []
        present = set(new_index)
        for g in new_index:
            if g in dmap or re.match(r"^\d{1,2}-(Mar|Sep|Dec|MAR|SEP|DEC)$", g) or re.match(r"^\d{4}-\d{2}-\d{2}", g):
                tgt = dmap.get(g)
                if tgt:
                    date_fixed.append(f"{g} → {tgt}")
                    out.append(tgt)
                    continue
                unknown.append(g)
                out.append(g)
                continue
            if g in hg.index:
                out.append(g)
                continue
            new = resolver.get(g.upper())
            if new and new != g and new not in present:
                renamed.append(f"{g} → {new}")
                out.append(new)
            else:
                out.append(g)
                if not new:
                    unknown.append(g)
        new_index = out
        if date_fixed:
            issues.append(Issue("excel_dates", "fixed", f"Repaired {len(date_fixed)} gene names that Excel turned into dates",
                                "Spreadsheet programs silently convert some gene names into dates (SEPT2 becomes "
                                "'2-Sep', MARCH1 becomes '1-Mar'). This affects about 1 in 5 published gene lists. "
                                "GeneJar restored the real gene names.", date_fixed))
        if renamed:
            issues.append(Issue("outdated_symbols", "fixed", f"Updated {len(renamed)} outdated gene names",
                                "Some gene names have been officially renamed by the HUGO naming committee. They were "
                                "updated so they match current pathway databases.", renamed))
        info["n_unknown_symbols"] = len(unknown)
        if len(unknown) > 0.3 * len(new_index):
            issues.append(Issue("unknown_symbols", "warning", "Many gene names were not recognized",
                                "Over 30% of the names are not current human gene symbols. Check the species and the "
                                "identifier type; enrichment results will be weaker for unrecognized genes.", unknown[:50]))

    mat.index = new_index
    dups = mat.index[mat.index.duplicated()].unique().tolist()
    if dups:
        mat = mat.groupby(level=0, sort=False).sum()
        issues.append(Issue("duplicates", "fixed", f"Merged {len(dups)} duplicated gene names",
                            "Some genes appeared on more than one row (common after translating IDs). Their counts "
                            "were added together.", dups))
    mat.index.name = "gene"

    # Empty genes / samples
    zero_genes = int((mat.sum(axis=1) == 0).sum())
    if zero_genes:
        issues.append(Issue("zero_genes", "info", f"{zero_genes:,} genes have zero reads in every sample",
                            "That's normal: not every gene is active in every tissue. They're kept in the file but "
                            "ignored by the analysis."))
    empty = mat.columns[mat.sum() == 0].tolist()
    if empty:
        issues.append(Issue("empty_samples", "error", "Some samples have no reads at all",
                            "These columns are all zeros. They were probably pasted incorrectly.", empty))
    info["n_genes"] = int(mat.shape[0])
    info["n_samples"] = int(mat.shape[1])
    info["library_sizes"] = {k: int(v) for k, v in mat.sum().items()}
    return mat, issues, info


# ------------------------------------------------------------------------------------------
# Sample sheet
# ------------------------------------------------------------------------------------------

def _norm_id(s: str) -> str:
    s = str(s).strip().lower()
    s = re.sub(r"^x(?=\d)", "", s)  # R's make.names prefix
    return re.sub(r"[^a-z0-9]", "", s)


def guess_role(name: str, series: pd.Series, n_samples: int) -> str:
    lname = name.lower().strip()
    nun = series.nunique(dropna=True)
    if re.search(ROLE_PATTERNS["sex"], lname):
        return "sex"
    if re.search(ROLE_PATTERNS["pairing"], lname) and 1 < nun < n_samples:
        return "pairing"
    if re.search(ROLE_PATTERNS["technical"], lname):
        return "technical"
    if re.search(ROLE_PATTERNS["biological"], lname):
        return "biological"
    if nun == n_samples:
        return "id"
    if pd.api.types.is_numeric_dtype(pd.to_numeric(series, errors="coerce")) and _numeric_frac(series) > 0.9 and nun > 5:
        return "covariate"
    if nun <= 1:
        return "constant"
    return "other"


def reference_level(levels: list[str]) -> str:
    low = {str(lv).lower(): lv for lv in levels}
    for w in REFERENCE_WORDS:
        for k, v in low.items():
            if k == w or k.startswith(w + "_") or k.startswith(w + " ") or k.endswith("_" + w):
                return v
    for w in REFERENCE_WORDS:
        for k, v in low.items():
            if w in k:
                return v
    return sorted(levels, key=str)[0]


def cramers_v(a: pd.Series, b: pd.Series) -> float:
    tab = pd.crosstab(a, b)
    if tab.shape[0] < 2 or tab.shape[1] < 2:
        return 0.0
    chi2 = stats.chi2_contingency(tab, correction=False)[0]
    n = tab.to_numpy().sum()
    return float(np.sqrt(chi2 / (n * (min(tab.shape) - 1))))


def parse_samples(raw: pd.DataFrame, count_samples: list[str]) -> tuple[pd.DataFrame, list[Issue], list[dict]]:
    issues: list[Issue] = []
    df = raw.copy()
    df.columns = [str(c).strip() for c in df.columns]
    df = df.dropna(how="all")
    cs_norm = {_norm_id(c): c for c in count_samples}

    # choose the ID column: the one matching most count-matrix sample names
    best, best_hits = None, -1
    for c in df.columns:
        hits = sum(_norm_id(v) in cs_norm for v in df[c].astype(str))
        if hits > best_hits:
            best, best_hits = c, hits
    if best_hits <= 0:
        raise ValueError("None of the sample sheet columns match the sample names in the count matrix. "
                         "Make sure one column lists exactly the same sample names as the count file's header.")
    id_col = best
    df[id_col] = df[id_col].astype(str).str.strip()
    exact = sum(v in count_samples for v in df[id_col])
    mapping = {v: cs_norm.get(_norm_id(v)) for v in df[id_col]}
    if exact < best_hits:
        fixed = [f"{k} → {v}" for k, v in mapping.items() if v and k != v]
        issues.append(Issue("id_mismatch_fixed", "fixed", "Matched sample names that were written slightly differently",
                            "Some names differ only in punctuation or capitalization between the two files "
                            "(e.g. 'S1-A' vs 's1_a'). They were matched up.", fixed))
    df["__sid"] = df[id_col].map(mapping)
    missing_in_counts = df.loc[df["__sid"].isna(), id_col].tolist()
    if missing_in_counts:
        issues.append(Issue("sheet_only", "warning", "Samples in the sheet without counts",
                            "These samples are described in the sample sheet but have no column in the count file, so "
                            "they were left out.", missing_in_counts))
    df = df.dropna(subset=["__sid"])
    dup = df["__sid"][df["__sid"].duplicated()].tolist()
    if dup:
        issues.append(Issue("dup_samples", "error", "The same sample appears twice in the sheet",
                            "Each sample must have exactly one row.", dup))
        df = df.drop_duplicates("__sid")
    df = df.set_index("__sid")
    df.index.name = "sample"
    if id_col != df.index.name:
        df = df.drop(columns=[id_col])
    missing_in_sheet = [c for c in count_samples if c not in df.index]
    if missing_in_sheet:
        issues.append(Issue("counts_only", "warning", "Samples with counts but no description",
                            "These columns of the count file have no row in the sample sheet, so GeneJar doesn't know "
                            "their group. They were left out.", missing_in_sheet))

    n = len(df)
    columns = []
    for c in df.columns:
        s = df[c]
        s_clean = s.astype(str).str.strip().replace({"nan": np.nan, "": np.nan, "NA": np.nan, "None": np.nan})
        df[c] = s_clean
        num = pd.to_numeric(s_clean, errors="coerce")
        is_num = num.notna().mean() > 0.9 and s_clean.nunique() > 5
        is_date = False
        if not is_num:
            parsed = pd.to_datetime(s_clean, errors="coerce", format="mixed")
            is_date = parsed.notna().mean() > 0.9 and s_clean.str.contains(r"\d{1,4}[-/.]\d{1,2}", regex=True).mean() > 0.9
        role = guess_role(c, s_clean, n)
        if is_date and role in ("other", "biological"):
            role = "technical"
        if is_num:
            df[c] = num
        levels = sorted(s_clean.dropna().unique().tolist(), key=str) if not is_num else []
        col = {"name": c, "role": role, "kind": "numeric" if is_num else ("date" if is_date else "category"),
               "n_unique": int(s_clean.nunique()), "n_missing": int(s_clean.isna().sum()),
               "levels": levels[:30], "counts": {str(k): int(v) for k, v in s_clean.value_counts().items()} if not is_num else {}}
        if role == "biological" and levels:
            col["reference"] = reference_level(levels)
        columns.append(col)
        if col["n_missing"] and role in ("biological", "pairing", "sex"):
            issues.append(Issue(f"missing_{c}", "warning", f"Missing values in '{c}'",
                                f"{col['n_missing']} samples have no value for '{c}'. They may be left out of comparisons "
                                "that need it."))

    bio = [c for c in columns if c["role"] == "biological"]
    if not bio:
        cands = [c for c in columns if c["role"] == "other" and 2 <= c["n_unique"] <= max(2, n // 2)]
        if cands:
            cands[0]["role"] = "biological"
            cands[0]["reference"] = reference_level(cands[0]["levels"])
            bio = [cands[0]]
    if not bio:
        issues.append(Issue("no_groups", "error", "No group column found",
                            "GeneJar couldn't find a column describing the groups to compare (for example 'condition' "
                            "with values 'healthy' and 'sick'). Set a column's role to 'biological' below."))

    # group sizes
    for c in bio:
        small = {k: v for k, v in c["counts"].items() if v < 3}
        if small:
            issues.append(Issue(f"small_groups_{c['name']}", "warning", f"Very small groups in '{c['name']}'",
                                "Groups with fewer than 3 samples give unreliable statistics; DESeq2 can run, but treat "
                                "results with caution.", [f"{k}: {v} sample(s)" for k, v in small.items()]))

    issues.extend(design_traps(df, columns))
    return df, issues, columns


def design_traps(df: pd.DataFrame, columns: list[dict]) -> list[Issue]:
    """Detect technical variables that are tangled up with the biology (confounding)."""
    issues: list[Issue] = []
    bio = [c["name"] for c in columns if c["role"] == "biological"]
    tech = [c["name"] for c in columns if c["role"] == "technical" and c["kind"] != "numeric"]
    for t in tech:
        for b in bio:
            sub = df[[t, b]].dropna()
            if sub[t].nunique() < 2 or sub[b].nunique() < 2:
                continue
            v = cramers_v(sub[t], sub[b])
            tab = pd.crosstab(sub[t], sub[b])
            # perfect confounding: every technical level contains only one biological level and vice versa
            perfect = ((tab > 0).sum(axis=1) == 1).all() and ((tab > 0).sum(axis=0) == 1).all()
            table = [f"{idx}: " + ", ".join(f"{col} {int(n)}" for col, n in row.items() if n) for idx, row in tab.iterrows()]
            if perfect:
                issues.append(Issue(f"confounded_{t}_{b}", "error", f"'{t}' and '{b}' are completely tangled",
                                    f"Every {t} contains only one {b} group, so a difference between groups can't be told "
                                    f"apart from a difference between {t}s. No statistics can fix this; if possible, "
                                    "process more samples so groups are mixed across batches.", table))
            elif v >= 0.4:
                issues.append(Issue(f"partial_{t}_{b}", "warning", f"'{t}' is unevenly spread across '{b}' groups",
                                    f"Some {t}s contain mostly one group (strength of the link: {v:.2f} on a 0 to 1 "
                                    f"scale). If {t} affected the samples, it could look like biology. GeneJar will check "
                                    "for this in the Sample doctor and can correct for it.", table))
    # crossed biological factors with empty cells
    if len(bio) >= 2:
        tab = pd.crosstab(df[bio[0]], df[bio[1]])
        if (tab == 0).any().any():
            issues.append(Issue("unbalanced_design", "info", f"Not every combination of '{bio[0]}' and '{bio[1]}' exists",
                                "Some comparisons (like interactions) won't be possible.",
                                [f"{i} × {j}" for i in tab.index for j in tab.columns if tab.loc[i, j] == 0]))
    return issues


def summarize(counts: pd.DataFrame, samples: pd.DataFrame, columns: list[dict], issues: list[Issue], info: dict) -> dict:
    bio = [c for c in columns if c["role"] == "biological"]
    n_err = sum(i.severity == "error" for i in issues)
    n_fix = sum(i.severity == "fixed" for i in issues)
    lib = counts.sum()
    groups = ""
    if bio:
        groups = "; ".join(f"{c['name']}: " + ", ".join(f"{k} ({v})" for k, v in c["counts"].items()) for c in bio)
    if n_err:
        headline = f"{n_err} problem{'s' if n_err > 1 else ''} need{'s' if n_err == 1 else ''} your attention before analysis."
    else:
        headline = (f"Your data look usable: {counts.shape[1]} samples and {counts.shape[0]:,} genes. "
                    f"GeneJar repaired {n_fix} thing{'s' if n_fix != 1 else ''} automatically.")
    return {"headline": headline, "groups": groups, "n_samples": int(counts.shape[1]), "n_genes": int(counts.shape[0]),
            "median_library": int(lib.median()), "min_library": int(lib.min()), "max_library": int(lib.max()),
            "species": info.get("species", "human"), "id_type": info.get("id_type"), "n_errors": n_err, "n_fixed": n_fix}
