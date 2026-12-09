"""Build GeneJar's bundled reference data (run once by maintainers; output is committed).

Sources
- HGNC complete set (public domain / free use): gene symbols, names, aliases, previous
  symbols, Ensembl IDs, chromosome location, locus type.
- MSigDB via the msigdbrdata package (MIT code; gene sets CC BY 4.0 from MSigDB 2026.1):
  Hallmark, GO (BP/MF/CC), Reactome, WikiPathways, GTRD transcription-factor targets,
  and C8 cell-type signatures, for human and mouse.

Usage: python scripts/build_reference.py /path/to/hgnc_complete_set.txt /path/to/msigdbrdata_sysdata.rda
"""
import gzip
import json
import sys
from pathlib import Path

import pandas as pd
import pyreadr

OUT = Path(__file__).resolve().parents[1] / "backend" / "genejar" / "data"

KEEP = {
    ("H", ""): "Hallmark",
    ("C5", "GO:BP"): "GO biological process",
    ("C5", "GO:MF"): "GO molecular function",
    ("C5", "GO:CC"): "GO cellular component",
    ("C2", "CP:REACTOME"): "Reactome",
    ("C2", "CP:WIKIPATHWAYS"): "WikiPathways",
    ("C3", "TFT:GTRD"): "TF targets (GTRD)",
    ("C8", ""): "Cell type signatures",
    # mouse collections
    ("MH", ""): "Hallmark",
    ("M5", "GO:BP"): "GO biological process",
    ("M5", "GO:MF"): "GO molecular function",
    ("M5", "GO:CC"): "GO cellular component",
    ("M2", "CP:REACTOME"): "Reactome",
    ("M2", "CP:WIKIPATHWAYS"): "WikiPathways",
    ("M3", "GTRD"): "TF targets (GTRD)",
    ("M8", ""): "Cell type signatures",
}


def build_hgnc(path: str) -> None:
    df = pd.read_csv(path, sep="\t", dtype=str, low_memory=False)
    df = df[df["status"] == "Approved"]
    cols = ["symbol", "name", "locus_group", "location", "alias_symbol", "prev_symbol",
            "ensembl_gene_id", "entrez_id"]
    df = df[cols].fillna("")
    df.to_csv(OUT / "hgnc_genes.tsv.gz", sep="\t", index=False, compression="gzip")
    print("hgnc", len(df))


def build_sets(path: str) -> None:
    r = pyreadr.read_r(path)
    for sp in ("hs", "mm"):
        det = r[f"gene_set_details_{sp}"].fillna("")
        version = str(det["db_version"].iloc[0])
        mem = r[f"gene_set_members_{sp}"]
        det["key"] = list(zip(det["gs_collection"], det["gs_subcollection"]))
        det = det[det["key"].isin(KEEP.keys())]
        mem = mem[mem["gs_id"].isin(det["gs_id"])]
        genes = mem.groupby("gs_id")["db_gene_symbol"].apply(lambda s: sorted(set(s)))
        sets = []
        for _, row in det.iterrows():
            g = genes.get(row["gs_id"], [])
            if len(g) < 5:
                continue
            sets.append({
                "id": row["gs_id"],
                "name": row["gs_name"],
                "library": KEEP[row["key"]],
                "description": row["gs_description"],
                "source_id": row["gs_exact_source"],
                "pmid": row["gs_pmid"],
                "url": row["gs_url"],
                "genes": g,
            })
        meta = {"version": version, "n_sets": len(sets),
                "license": "MSigDB gene sets, CC BY 4.0 (Broad Institute/UC San Diego); via msigdbrdata (MIT)"}
        with gzip.open(OUT / f"genesets_{sp}.json.gz", "wt") as fh:
            json.dump({"meta": meta, "sets": sets}, fh, separators=(",", ":"))
        # Ensembl -> symbol map (covers mouse, where HGNC does not apply)
        ens = mem[["db_ensembl_gene", "db_gene_symbol"]].drop_duplicates("db_ensembl_gene")
        ens.to_csv(OUT / f"ensembl_{sp}.tsv.gz", sep="\t", index=False, compression="gzip")
        print(sp, meta)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    build_hgnc(sys.argv[1])
    build_sets(sys.argv[2])
