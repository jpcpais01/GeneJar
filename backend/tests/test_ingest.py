import pandas as pd

from genejar import ingest


def _raw(genes, n=4, seed=0):
    import numpy as np
    rng = np.random.default_rng(seed)
    df = pd.DataFrame(rng.poisson(50, size=(len(genes), n)), columns=[f"S{i}" for i in range(n)])
    df.insert(0, "gene", genes)
    return df


def test_excel_dates_and_outdated_names_are_repaired():
    raw = _raw(["1-Mar", "2-Sep", "IL8", "SEPT9", "GAPDH", "ACTB"])
    mat, issues, info = ingest.parse_counts(raw)
    assert {"MARCHF1", "SEPTIN2", "CXCL8", "SEPTIN9"} <= set(mat.index)
    kinds = " ".join(i.title for i in issues)
    assert "Excel" in kinds and "outdated" in kinds
    assert info["species"] == "human"


def test_ensembl_ids_with_versions_map_to_symbols():
    raw = _raw(["ENSG00000111640.15", "ENSG00000075624.17", "ENSG00000141510.18"])
    mat, issues, info = ingest.parse_counts(raw)
    assert {"GAPDH", "ACTB", "TP53"} <= set(mat.index)


def test_htseq_summary_rows_and_duplicates():
    raw = _raw(["GAPDH", "GAPDH", "ACTB", "__no_feature", "__ambiguous"])
    mat, issues, info = ingest.parse_counts(raw)
    assert "__no_feature" not in mat.index
    assert list(mat.index).count("GAPDH") == 1


def test_perfect_confounding_is_an_error():
    samples = pd.DataFrame({"sample": ["a", "b", "c", "d"], "condition": ["x", "x", "y", "y"],
                            "batch": ["1", "1", "2", "2"]})
    df, issues, columns = ingest.parse_samples(samples, ["a", "b", "c", "d"])
    roles = {c["name"]: c["role"] for c in columns}
    assert roles["condition"] == "biological"
    traps = ingest.design_traps(df, columns)
    assert any(t.severity == "error" for t in traps)


def test_sample_sheet_mismatch_is_reported():
    samples = pd.DataFrame({"sample": ["a", "b", "zzz"], "condition": ["x", "y", "y"]})
    df, issues, columns = ingest.parse_samples(samples, ["a", "b", "c"])
    assert any(i.severity in ("error", "warning") for i in issues)
