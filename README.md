# GeneJar

**From raw RNA-seq counts to answers the lab can act on.**

GeneJar is a web app for bulk RNA-seq studies. You upload a count table and a sample sheet; it checks every
sample, finds hidden traps, runs DESeq2 on every sensible comparison, explains *why* genes changed, and ranks the
bench experiments most likely to matter. An AI sidekick (Claude) knows the whole project, can run analyses, and
points things out on screen.

It is written for people who do not live in R: every result comes with a plain-language verdict, and every
verdict links to the numbers behind it.

## The seven steps

| Step | What it does | How |
| --- | --- | --- |
| 1. Upload | Reads CSV/TSV/Excel (also gzipped), repairs gene names Excel turned into dates (`1-Mar` → `MARCHF1`), updates outdated symbols, maps Ensembl IDs, merges duplicates, detects species, guesses what each sample-sheet column means and warns about design traps (e.g. a batch that lines up with your groups). | `ingest.py`, HGNC |
| 2. Sample doctor | Flags low-quality, degraded, contaminated (blood) and outlier samples; catches label swaps using sex genes and paired donors; finds what drives the main patterns (PCA) and hidden factors (RNA quality, processing day). One click to leave samples out or swap labels back. | `qc.py` |
| 3. Cell types | Estimates the cell mix of every sample from marker genes (optionally real proportions from your own single-cell reference), tests which cell types shift between groups, and marks genes that only follow the cell mix. | `deconv.py` |
| 4. DESeq2 | Plans every sensible comparison (between groups, within strata, paired donors, interactions) and runs DESeq2 (PyDESeq2), corrected for hidden factors and, if you choose, cell mix. Includes a robustness check. | `de.py` |
| 5. Why | Over-representation against Hallmark, GO, Reactome, WikiPathways and transcription-factor target sets, grouped into themes. Claude writes short stories from that evidence; every gene and pathway it cites is checked against your data and anything unverifiable is removed. Related papers from Europe PMC. | `enrich.py`, `stories.py` |
| 6. Virtual lab | Learns from your own samples which genes move together, then predicts which single knock-down or boost would push the disease state back toward healthy, with bootstrap confidence and a reality check against treatments you actually tested. Claude reviews each idea against known biology (and flags "brakes" that would backfire). Optional CellGemma predictions. | `virtual_lab.py` |
| 7. Report | A self-contained HTML report for the whole lab (print to PDF), an Excel workbook with everything, and an R script that reproduces the analysis with DESeq2 + clusterProfiler. | `report.py` |

**The sidekick** (right-hand panel) is Claude with 20 tools: it reads any result, opens genes, navigates and
highlights samples/genes/panels, excludes samples or fixes labels (it tells you what it changed), re-runs steps,
searches the literature and the web, and writes and runs Python on your data in a sandbox (each code run needs
your approval unless you turn that off in Settings).

## Try it in two minutes

The demo study (40 colon explants, colitis vs healthy, drug vs vehicle) hides a label swap, a degraded library,
blood contamination, a processing-day batch effect and Excel-damaged gene names. Open it from the home page and
see how many GeneJar catches.

### With Docker

```bash
docker compose up -d --build
# open http://localhost:8000
```

Data are stored in the `genejar-data` volume. By default the app is only reachable from your own computer; see
the comment in `docker-compose.yml` to share it on your lab network.

### Without Docker

Needs Python 3.11+ and Node 20+.

```bash
make install     # pip install -e ./backend[dev] and npm install
make serve       # builds the interface and starts http://localhost:8000
```

`make dev` runs the API with auto-reload and the interface on http://localhost:5173.

## Connect Claude

GeneJar works without AI (statistics, plots and template explanations). Claude adds the written stories, the
biology review of the virtual-lab ideas, the report summary and the sidekick. Any of these work:

- `ant auth login` on the machine that runs GeneJar (browser sign-in, no key to copy), or
- set `ANTHROPIC_API_KEY` (in your shell or in `docker-compose.yml`), or
- paste a key in **Settings & AI** inside the app (stored in `~/.genejar/config.json`, or `/data` in Docker).

The default model is Claude Opus 5.5 (`claude-opus-5-5`); you can switch in Settings. Requests use adaptive
thinking, structured outputs for anything the app parses, and server-side fallbacks.

### What leaves your computer

Nothing, unless you connect Claude or use the literature search:

- **Claude** receives summaries (gene lists, statistics, pathway names, your study description) and whatever
  the sidekick reads with its tools. It never receives raw FASTQ files. Code the sidekick writes runs locally.
- **Europe PMC** receives gene and pathway names for paper searches.

## Optional: CellGemma (virtual knock-downs in a single-cell model)

GeneJar can ask CellGemma (Google DeepMind's single-cell model) for a second opinion on the top virtual-lab ideas
through a CellGemma server that exposes `/v1/info`, `/v1/decoders` and `/v1/predict` (for example the
`cellgemma-mlx` app). Enter its address in Settings (default `http://127.0.0.1:18792`) and press *Test*.
CellGemma predicts responses in the cell type behind the chosen decoder (often a cell line), so treat agreement
as supporting evidence, not proof.

## Honest limits

- **Statistics are the judge.** AI never decides what is significant; it explains, reviews and suggests.
- **Co-expression is not causation.** The virtual lab ranks hypotheses for the bench. Independent benchmarks find
  that simple models like the one used here are hard to beat for perturbation prediction, but none are reliable
  enough to skip the experiment.
- **Marker-based cell mix** gives relative changes between samples, not absolute proportions (upload a reference
  for proportions).
- **Foundation-model QC (e.g. BulkFormer) is not included yet.** Its weights and API could not be verified for
  this release; the sample doctor uses transparent statistics (PCA, correlation, robust z-scores, sex genes).

## Data sources and licences

- Gene names: [HGNC](https://www.genenames.org) (free to use).
- Gene sets: [MSigDB](https://www.gsea-msigdb.org) 2026.1 Hallmark, GO, Reactome, WikiPathways, GTRD TF targets and
  cell-type signatures (CC BY 4.0). KEGG and BioCarta are excluded because of their licences.
- Ensembl ID → symbol mappings come from the same MSigDB release.
- `scripts/build_reference.py` rebuilds everything in `backend/genejar/data/`.

## Development

```
backend/genejar/   FastAPI app and analysis engine (one module per step), Claude client and sidekick agent
backend/tests/     pytest: ingest, planted-problem recovery on the demo, story fact-checking, and the Claude
                   calls and sidekick loop against a local fake of the Messages API
frontend/src/      React 19 + TypeScript + Tailwind + ECharts; steps/ has one page per step
```

```bash
make test
```

Settings via environment: `GENEJAR_DATA` (storage folder, default `~/.genejar`), `GENEJAR_CPUS` (DESeq2 cores),
`GENEJAR_FRONTEND` (path to the built interface).
