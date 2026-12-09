"""Bundled reference data: gene annotation (HGNC) and gene sets (MSigDB)."""
from __future__ import annotations

import gzip
import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import pandas as pd

DATA = Path(__file__).parent / "data"

# Sex-chromosome genes used for sex checks (robustly expressed in most tissues)
Y_GENES_HS = ["RPS4Y1", "DDX3Y", "KDM5D", "UTY", "EIF1AY", "USP9Y", "ZFY", "NLGN4Y"]
X_GENES_HS = ["XIST", "TSIX"]
Y_GENES_MM = ["Ddx3y", "Kdm5d", "Uty", "Eif2s3y"]
X_GENES_MM = ["Xist", "Tsix"]
HB_GENES_HS = ["HBB", "HBA1", "HBA2", "HBD"]
HB_GENES_MM = ["Hbb-bs", "Hbb-bt", "Hba-a1", "Hba-a2"]

# Excel turns these gene symbols into dates. Map the date-looking strings back.
# Current HGNC symbols (SEPT* -> SEPTIN*, MARCH* -> MARCHF*, DEC1 -> DELEC1).
_EXCEL_MONTHS = {
    "Sep": ("SEPTIN", range(1, 15)),
    "Mar": ("MARCHF", range(1, 12)),
}


def excel_date_map() -> dict[str, str]:
    m: dict[str, str] = {}
    for mon, (prefix, rng) in _EXCEL_MONTHS.items():
        for i in rng:
            target = f"{prefix}{i}"
            for form in (f"{i}-{mon}", f"{i:02d}-{mon}", f"{mon}-{i}", f"{mon}-{i:02d}",
                         f"{i}-{mon.upper()}", f"{mon.upper()}-{i}", f"{i}/{mon}"):
                m[form] = target
    m.update({"1-Dec": "DELEC1", "01-Dec": "DELEC1", "Dec-1": "DELEC1", "1-DEC": "DELEC1"})
    return m


@dataclass
class GeneInfo:
    symbol: str
    name: str
    location: str
    locus_group: str
    ensembl: str


@lru_cache(maxsize=1)
def hgnc() -> pd.DataFrame:
    df = pd.read_csv(DATA / "hgnc_genes.tsv.gz", sep="\t", dtype=str, keep_default_na=False)
    return df.set_index("symbol", drop=False)


@lru_cache(maxsize=1)
def symbol_resolver() -> dict[str, str]:
    """Map previous symbols and aliases (upper-cased) to current HGNC symbols.

    Current symbols win over previous symbols, which win over aliases.
    """
    df = hgnc()
    res: dict[str, str] = {}
    for col in ("alias_symbol", "prev_symbol"):
        for sym, vals in zip(df["symbol"], df[col]):
            if not vals:
                continue
            for v in vals.split("|"):
                res[v.strip().upper()] = sym
    for sym in df["symbol"]:
        res[sym.upper()] = sym
    return res


@lru_cache(maxsize=2)
def ensembl_map(species: str = "human") -> dict[str, str]:
    m: dict[str, str] = {}
    if species == "human":
        df = hgnc()
        m.update({e: s for e, s in zip(df["ensembl_gene_id"], df["symbol"]) if e})
    f = DATA / ("ensembl_hs.tsv.gz" if species == "human" else "ensembl_mm.tsv.gz")
    extra = pd.read_csv(f, sep="\t", dtype=str)
    for e, s in zip(extra["db_ensembl_gene"], extra["db_gene_symbol"]):
        m.setdefault(e, s)
    return m


def gene_info(symbol: str) -> GeneInfo | None:
    df = hgnc()
    if symbol not in df.index:
        return None
    r = df.loc[symbol]
    return GeneInfo(r["symbol"], r["name"], r["location"], r["locus_group"], r["ensembl_gene_id"])


_ACRONYMS = {"TNFA", "NFKB", "JAK", "STAT", "STAT3", "IL", "ADME", "DNA", "RNA", "ATP", "MHC", "II", "NK", "TGF",
             "TGFB", "MTORC1", "MYC", "E2F", "G2M", "UV", "KRAS", "P53", "PI3K", "AKT", "MTOR", "IFN", "TCR", "BCR",
             "ECM", "GTP", "GTPASE", "NADH", "NADPH", "ER", "UPR", "WNT", "TNF", "EGFR", "MAPK", "ERK", "HIV",
             "SARS", "COVID", "CD4", "CD8", "NAD", "FC", "IGG", "IGA", "TLR", "NOD", "RIG", "ROS", "HDL", "LDL"}


@dataclass
class GeneSet:
    id: str
    name: str
    library: str
    description: str
    source_id: str
    pmid: str
    url: str
    genes: frozenset

    @property
    def pretty(self) -> str:
        n = self.name
        for p in ("HALLMARK_", "GOBP_", "GOMF_", "GOCC_", "REACTOME_", "WP_"):
            if n.startswith(p):
                n = n[len(p):]
                break
        words = n.replace("_", " ").lower().split()
        out = []
        for w in words:
            if w.upper() in _ACRONYMS or (any(ch.isdigit() for ch in w) and len(w) <= 9):
                out.append(w.upper())
            else:
                out.append(w)
        n = " ".join(out)
        if self.library == "TF targets (GTRD)":
            n = n.replace(" target genes", " targets")
        return n[:1].upper() + n[1:]

    @property
    def link(self) -> str:
        if self.source_id.startswith("GO:"):
            return f"https://amigo.geneontology.org/amigo/term/{self.source_id}"
        if self.source_id.startswith("R-"):
            return f"https://reactome.org/content/detail/{self.source_id}"
        if self.source_id.startswith("WP"):
            return f"https://www.wikipathways.org/pathways/{self.source_id}"
        species = "mouse" if self.id.startswith("MM") else "human"
        return f"https://www.gsea-msigdb.org/gsea/msigdb/{species}/geneset/{self.name}.html"

    def to_dict(self, with_genes: bool = False) -> dict:
        d = {"id": self.id, "name": self.name, "pretty": self.pretty, "library": self.library,
             "description": self.description, "source_id": self.source_id, "pmid": self.pmid,
             "link": self.link, "size": len(self.genes)}
        if with_genes:
            d["genes"] = sorted(self.genes)
        return d


@lru_cache(maxsize=2)
def gene_sets(species: str = "human") -> tuple[dict, dict[str, GeneSet]]:
    f = DATA / ("genesets_hs.json.gz" if species == "human" else "genesets_mm.json.gz")
    with gzip.open(f, "rt") as fh:
        raw = json.load(fh)
    sets = {s["id"]: GeneSet(s["id"], s["name"], s["library"], s["description"], s["source_id"],
                             s["pmid"], s["url"], frozenset(s["genes"])) for s in raw["sets"]}
    return raw["meta"], sets


def sets_for_gene(symbol: str, species: str = "human", libraries: tuple[str, ...] | None = None) -> list[GeneSet]:
    _, sets = gene_sets(species)
    return [s for s in sets.values() if symbol in s.genes and (libraries is None or s.library in libraries)]


# Canonical cell-type marker genes for marker-based deconvolution (human symbols).
# Chosen from widely used, highly specific markers (MCP-counter / PanglaoDB-style canon).
CELL_MARKERS_HS: dict[str, list[str]] = {
    "Epithelial cells": ["EPCAM", "KRT8", "KRT18", "KRT19", "CDH1", "CLDN4", "ELF3", "CDX1"],
    "Fibroblasts": ["COL1A1", "COL1A2", "COL3A1", "DCN", "LUM", "PDGFRA", "FBLN1", "COL6A3"],
    "Endothelial cells": ["PECAM1", "VWF", "CDH5", "CLDN5", "EMCN", "KDR", "TIE1", "ESAM"],
    "Smooth muscle": ["ACTA2", "MYH11", "DES", "CNN1", "ACTG2", "TAGLN", "LMOD1", "SYNPO2"],
    "T cells": ["CD3D", "CD3E", "CD3G", "CD2", "CD5", "CD6", "TRAT1", "LCK"],
    "CD8 T / cytotoxic": ["CD8A", "CD8B", "GZMK", "GZMA", "PRF1", "NKG7", "CCL5", "GZMH"],
    "NK cells": ["KLRD1", "KLRF1", "NCR1", "GNLY", "SH2D1B", "KIR2DL4", "KLRC1", "NCAM1"],
    "B cells": ["MS4A1", "CD19", "CD79A", "CD79B", "BANK1", "CD22", "FCRL1", "PAX5"],
    "Plasma cells": ["JCHAIN", "MZB1", "IGHA1", "IGKC", "TNFRSF17", "DERL3", "IGHG1", "XBP1"],
    "Monocytes / macrophages": ["CD14", "CD68", "CSF1R", "C1QA", "C1QB", "C1QC", "MS4A7", "FCGR1A"],
    "Dendritic cells": ["CLEC9A", "XCR1", "CD1C", "FCER1A", "CLEC10A", "LAMP3", "CCR7", "FLT3"],
    "Neutrophils": ["FCGR3B", "CXCR2", "CSF3R", "FPR1", "CMTM2", "MME", "PROK2", "S100P"],
    "Mast cells": ["TPSAB1", "TPSB2", "CPA3", "MS4A2", "HDC", "KIT", "GATA2", "SIGLEC6"],
    "Red blood cells": ["HBB", "HBA1", "HBA2", "HBD", "ALAS2", "CA1", "SLC4A1", "GYPA"],
}

# Cell types that are "immune" (for plain-language composition messages)
IMMUNE_TYPES = {"T cells", "CD8 T / cytotoxic", "NK cells", "B cells", "Plasma cells",
                "Monocytes / macrophages", "Dendritic cells", "Neutrophils", "Mast cells"}


def cell_markers(species: str = "human") -> dict[str, list[str]]:
    if species == "human":
        return CELL_MARKERS_HS
    # Mouse: title-case orthologs work for nearly all of these canonical markers
    out = {}
    for k, genes in CELL_MARKERS_HS.items():
        out[k] = [g[:1] + g[1:].lower() for g in genes]
    return out
