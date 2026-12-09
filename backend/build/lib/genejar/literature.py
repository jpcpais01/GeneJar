"""Literature lookup through Europe PMC (free, no key). Best effort: returns [] offline."""
from __future__ import annotations

import httpx

EPMC = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"


def search(query: str, limit: int = 5, timeout: float = 8.0) -> list[dict]:
    try:
        r = httpx.get(EPMC, params={"query": query, "format": "json", "pageSize": limit, "resultType": "lite",
                                    "sort": "RELEVANCE"}, timeout=timeout)
        r.raise_for_status()
        items = r.json().get("resultList", {}).get("result", [])
    except Exception:  # noqa: BLE001 - offline or service down: literature is optional
        return []
    out = []
    for it in items[:limit]:
        pmid = it.get("pmid")
        out.append({"title": it.get("title", "").rstrip("."), "authors": it.get("authorString", ""),
                    "journal": it.get("journalTitle", ""), "year": it.get("pubYear", ""), "pmid": pmid,
                    "doi": it.get("doi"),
                    "url": f"https://europepmc.org/article/MED/{pmid}" if pmid else
                    (f"https://doi.org/{it['doi']}" if it.get("doi") else None)})
    return out


def gene_topic_query(genes: list[str], topic: str) -> str:
    g = " OR ".join(f'"{x}"' for x in genes[:4])
    t = topic.replace('"', "")
    return f'({g}) AND "{t}"'
