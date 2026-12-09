"""Claude's stories are fact-checked against the data before anyone sees them."""
import pandas as pd

from genejar import stories


def _res():
    genes = ["CXCL10", "STAT1", "IRF1", "GBP1", "IDO1", "ACTB"]
    return pd.DataFrame({"log2FoldChange": [3, 2, 2, 1.5, 2.5, 0.0], "padj": [1e-10, 1e-8, 1e-6, 1e-5, 1e-9, 0.9],
                         "significant": [True, True, True, True, True, False]}, index=genes)


ENR = {"up": {"n_genes": 5, "terms": [], "themes": [{"id": "T1", "lead": "M1", "lead_name": "Interferon gamma response",
                                                      "lead_library": "Hallmark", "padj": 1e-9, "members": ["M1"],
                                                      "genes": ["CXCL10", "STAT1", "IRF1"]}]},
       "down": {"n_genes": 0, "terms": [], "themes": []}}


def test_invented_citations_are_removed():
    raw = {"overview": "x", "stories": [
        {"title": "Real", "summary": "CXCL10 and STAT1 go up.", "detail": "", "theme_ids": ["up:T1"],
         "genes": ["CXCL10", "FAKEGENE1"], "confidence": "high"},
        {"title": "Made up", "summary": "Something", "detail": "", "theme_ids": ["up:T9"], "genes": ["TP53"],
         "confidence": "low"},
    ]}
    out, removed = stories._validate(raw, _res(), ENR)
    assert [s["title"] for s in out] == ["Real"]
    assert out[0]["genes"] == ["CXCL10"]
    assert any("FAKEGENE1" in r for r in removed) and any("Made up" in r for r in removed)


def test_untested_gene_mentions_are_flagged():
    raw = {"stories": [{"title": "IFN", "summary": "Driven by JAK1 signalling through STAT1.", "detail": "",
                        "theme_ids": ["up:T1"], "genes": ["STAT1"], "confidence": "high"}]}
    out, _ = stories._validate(raw, _res(), ENR)
    assert "JAK1" in out[0]["unverified_mentions"] and not out[0]["verified"]
