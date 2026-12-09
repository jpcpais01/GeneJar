"""The sidekick: a Claude agent with tools over the whole project.

It can read every result, run pipeline steps, exclude samples, run ad-hoc Python on the
data (with the user's approval), search the literature, and drive the UI (navigate,
highlight samples/genes/terms, open the gene panel). The loop runs here, next to the data,
using the Messages API with streaming; only summaries and tool outputs go to Claude.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import textwrap
import time
import uuid
from pathlib import Path
from typing import Iterator

import anthropic
import pandas as pd

from . import de as demod
from . import enrich, jobs, literature, llm, pipeline
from .store import Project, clean_json

MAX_TOOL_CHARS = 14000
MAX_TURNS = 16

SYSTEM = """You are the GeneJar sidekick, a sharp, friendly bioinformatics colleague built into GeneJar, a \
guided bulk RNA-seq suite. The user is either a bioinformatician or a wet-lab scientist; match their level, \
default to plain language and explain jargon in passing.

The GeneJar workflow has 7 steps: 1 Upload (count matrix + sample sheet, validated), 2 Sample doctor (QC, \
outliers, swaps, batch traps, hidden factors), 3 Cell types (marker-based deconvolution), 4 DESeq2 (every \
sensible comparison, corrected for batch/hidden factors), 5 Why (enrichment + grounded stories), 6 Virtual lab \
(predicted knockdowns that move disease toward healthy; co-expression engine, optional CellGemma), 7 Report.

How to work:
- Use tools to look at the real results before answering. Never invent numbers, genes or samples.
- DESeq2 statistics are the judge. Foundation-model or virtual-lab predictions are hypotheses.
- Show, don't just tell: when you talk about specific samples, genes, terms or experiments, call ui_highlight \
(and ui_navigate if they are on another step) so the user sees them in the app. Use ui_show_gene to open a \
gene's panel.
- You may change the analysis (exclude/include samples, swap labels, re-run steps) when the user asks or \
clearly agrees; say what you changed and that downstream steps need re-running. Re-running a step takes from \
seconds (QC) to a couple of minutes (DESeq2).
- run_python runs code on the user's machine with their data loaded; the user approves each run. Use it for \
custom analyses the other tools can't do. Keep code short and print concise results.
- Keep answers short and scannable: lead with the answer, then the evidence. Use markdown sparingly."""


def _tool(name: str, description: str, props: dict, required: list[str] | None = None) -> dict:
    return {"name": name, "description": description, "eager_input_streaming": True,
            "input_schema": {"type": "object", "properties": props, "required": required or [],
                             "additionalProperties": False}}


TOOLS = [
    _tool("get_project_overview", "Status of every step, samples, groups, headlines and comparisons.", {}),
    _tool("get_samples", "Sample table with metadata, QC status and whether each is excluded.",
          {"status": {"type": "string", "enum": ["all", "problem", "watch", "ok", "excluded"]}}),
    _tool("get_sample_qc", "Full Sample doctor findings for one sample (metrics, reasons, recommendation).",
          {"sample_id": {"type": "string"}}, ["sample_id"]),
    _tool("get_qc_overview", "Sample doctor overview: traps, hidden factors, swaps, PCA drivers.", {}),
    _tool("get_deconvolution", "Cell-type composition results and group shifts.", {}),
    _tool("list_contrasts", "All DESeq2 comparisons with model, sample counts and number of genes up/down.", {}),
    _tool("get_de_genes", "Differential expression results for one comparison.",
          {"contrast_id": {"type": "string"}, "direction": {"type": "string", "enum": ["up", "down", "both"]},
           "only_significant": {"type": "boolean"}, "limit": {"type": "integer"},
           "query": {"type": "string", "description": "substring of gene name to filter"}}, ["contrast_id"]),
    _tool("get_gene", "Everything about one gene: description, pathways, expression per sample/group, DE in "
          "every comparison, cell-type link.", {"symbol": {"type": "string"}}, ["symbol"]),
    _tool("get_enrichment", "Enriched gene-set themes and terms for one comparison and direction.",
          {"contrast_id": {"type": "string"}, "direction": {"type": "string", "enum": ["up", "down"]},
           "limit": {"type": "integer"}}, ["contrast_id"]),
    _tool("get_stories", "The plain-language 'why' stories for one comparison.", {"contrast_id": {"type": "string"}},
          ["contrast_id"]),
    _tool("get_virtual_lab", "Virtual-lab ranked experiments, reality check and reviews.", {}),
    _tool("simulate_perturbation", "Predict what knocking down or boosting one gene does to the disease signature "
          "(co-expression engine).", {"symbol": {"type": "string"},
                                      "mode": {"type": "string", "enum": ["knockdown", "activation"]},
                                      "contrast_id": {"type": "string"}}, ["symbol"]),
    _tool("set_sample_exclusion", "Exclude samples from (or return them to) the analysis.",
          {"sample_ids": {"type": "array", "items": {"type": "string"}}, "exclude": {"type": "boolean"},
           "reason": {"type": "string"}}, ["sample_ids", "exclude"]),
    _tool("swap_sample_labels", "Swap the sample-sheet labels (group, sex, donor) of two samples, e.g. to fix a "
          "detected mix-up.", {"a": {"type": "string"}, "b": {"type": "string"}}, ["a", "b"]),
    _tool("run_step", "Run (or re-run) a pipeline step and wait for it to finish.",
          {"step": {"type": "string", "enum": ["qc", "deconvolution", "de", "why", "virtual_lab"]},
           "contrast_id": {"type": "string", "description": "for virtual_lab: which comparison"}}, ["step"]),
    _tool("run_python", "Run Python on the user's machine with the data preloaded: `counts` (genes x samples raw), "
          "`samples` (sheet), `logx` (log2 normalized, expressed genes), `active` (included sample ids), `de` (dict "
          "contrast_id -> DataFrame with log2FoldChange, padj...), `np`, `pd`, `stats` (scipy.stats). Print results. "
          "To show a plot, use matplotlib and call `show()` (provided).",
          {"code": {"type": "string"}, "purpose": {"type": "string", "description": "one line shown to the user"}},
          ["code", "purpose"]),
    _tool("search_literature", "Search Europe PMC for papers.", {"query": {"type": "string"}}, ["query"]),
    _tool("ui_navigate", "Switch the app to a step (and optionally a comparison).",
          {"step": {"type": "string", "enum": ["upload", "qc", "deconvolution", "de", "why", "virtual_lab", "report"]},
           "contrast_id": {"type": "string"}}, ["step"]),
    _tool("ui_highlight", "Highlight items in the app with a short note.",
          {"kind": {"type": "string", "enum": ["sample", "gene", "term", "experiment", "cell_type", "contrast"]},
           "ids": {"type": "array", "items": {"type": "string"}}, "note": {"type": "string"}}, ["kind", "ids"]),
    _tool("ui_show_gene", "Open the gene panel for a gene.", {"symbol": {"type": "string"}}, ["symbol"]),
]
WEB_SEARCH = {"type": "web_search_20260318", "name": "web_search", "max_uses": 3}
UI_TOOLS = {"ui_navigate", "ui_highlight", "ui_show_gene"}


def _trim(obj) -> str:
    s = json.dumps(clean_json(obj), default=str)
    if len(s) > MAX_TOOL_CHARS:
        s = s[:MAX_TOOL_CHARS] + f'... [truncated {len(s) - MAX_TOOL_CHARS} chars]'
    return s


# ------------------------------------------------------------------------------------------
# Tool implementations
# ------------------------------------------------------------------------------------------

def overview(p: Project) -> dict:
    m = p.meta
    out = {"project": m["name"], "description": m.get("description", ""), "species": m["species"],
           "steps": {k: v.get("status") for k, v in m["steps"].items()}, "excluded": m["settings"].get("excluded", [])}
    up = p.load_json("upload")
    if up:
        out["data"] = up["summary"]
        out["columns"] = [{"name": c["name"], "role": c["role"], "levels": c.get("levels", [])[:10]} for c in up["columns"]]
    q = p.load_json("qc")
    if q:
        out["qc"] = {"headline": q["headline"], "points": q["points"],
                     "flagged": {s["id"]: s["status"] for s in q["samples"] if s["status"] != "ok"}}
    d = p.load_json("deconvolution")
    if d:
        out["cell_types"] = {"headline": d["headline"], "shifting": d["shifting"]}
    de = p.load_json("de")
    if de:
        out["contrasts"] = [{"id": c["id"], "label": c["label"], "up": c["n_up"], "down": c["n_down"],
                             "model": c["model"]} for c in de["contrasts"]]
    v = p.load_json("virtual_lab")
    if v:
        out["virtual_lab"] = v["headline"]
    return out


def _get_samples(p: Project, status: str = "all") -> list[dict]:
    q = p.load_json("qc") or {"samples": []}
    st = {s["id"]: s["status"] for s in q["samples"]}
    ex = set(p.settings.get("excluded", []))
    rows = []
    for sid, r in p.samples().iterrows():
        row = {"id": sid, "qc": st.get(sid), "excluded": sid in ex, **{k: (None if pd.isna(v) else v) for k, v in r.items()}}
        if status == "all" or (status == "excluded" and row["excluded"]) or row["qc"] == status:
            rows.append(row)
    return rows


def _run_step(p: Project, step: str, contrast_id: str | None = None) -> dict:
    fns = {"qc": pipeline.run_qc, "deconvolution": pipeline.run_deconv, "de": pipeline.run_de,
           "why": pipeline.run_why,
           "virtual_lab": lambda pr, progress: pipeline.run_vlab(pr, contrast_id, progress=progress)}
    job = jobs.submit(p.id, step, lambda progress: fns[step](p, progress=progress), label=f"Sidekick: {step}")
    j = jobs.wait(job["id"], timeout=900)
    if j["status"] == "error":
        return {"error": j["error"]}
    return {"done": step, "result": j.get("result")}


RUNNER = textwrap.dedent('''
import pickle, sys, json, io, base64, warnings
warnings.filterwarnings("ignore")
import numpy as np, pandas as pd
from scipy import stats
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
d = pickle.load(open(sys.argv[1], "rb"))
counts, samples, logx, active, de = d["counts"], d["samples"], d["logx"], d["active"], d["de"]
_figs = []
def show():
    buf = io.BytesIO()
    plt.gcf().savefig(buf, format="png", dpi=110, bbox_inches="tight")
    _figs.append(base64.b64encode(buf.getvalue()).decode())
    plt.close("all")
pd.set_option("display.width", 160); pd.set_option("display.max_columns", 20)
exec(open(sys.argv[2]).read())
open(sys.argv[3], "w").write(json.dumps(_figs))
''')


def run_python(p: Project, code: str, timeout: int = 90) -> dict:
    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        import pickle
        data = {"counts": p.counts(), "samples": p.samples(), "logx": p.load_obj("logx"),
                "active": p.active_samples(), "de": p.load_obj("de_tables") or {}}
        (tdp / "data.pkl").write_bytes(pickle.dumps(data))
        (tdp / "code.py").write_text(code)
        (tdp / "runner.py").write_text(RUNNER)
        try:
            proc = subprocess.run([sys.executable, "-I", str(tdp / "runner.py"), str(tdp / "data.pkl"),
                                   str(tdp / "code.py"), str(tdp / "figs.json")], capture_output=True, text=True,
                                  timeout=timeout, cwd=td)
        except subprocess.TimeoutExpired:
            return {"error": f"Timed out after {timeout}s"}
        figs = json.loads((tdp / "figs.json").read_text()) if (tdp / "figs.json").exists() else []
        out = proc.stdout[-6000:]
        err = proc.stderr[-3000:] if proc.returncode else ""
        return {"stdout": out, "stderr": err, "ok": proc.returncode == 0, "figures": figs}


def execute(p: Project, name: str, args: dict) -> tuple[object, list[dict]]:
    """Run one tool. Returns (result for Claude, UI events)."""
    ui: list[dict] = []
    if name == "get_project_overview":
        return overview(p), ui
    if name == "get_samples":
        return _get_samples(p, args.get("status", "all")), ui
    if name == "get_sample_qc":
        q = p.load_json("qc") or {}
        s = next((x for x in q.get("samples", []) if x["id"] == args["sample_id"]), None)
        return s or {"error": "No such sample or QC not run"}, ui
    if name == "get_qc_overview":
        q = p.load_json("qc") or {}
        return {k: q.get(k) for k in ("headline", "points", "traps", "swaps", "primary_factor")} | {
            "hidden_factors": [{k: v for k, v in h.items() if k != "scores"} for h in q.get("hidden_factors", [])],
            "pca_variance": (q.get("pca") or {}).get("variance"),
            "top_pca_drivers": sorted((q.get("pca") or {}).get("drivers", []), key=lambda d: -d["r2"])[:12],
            "flagged_samples": [{"id": s["id"], "status": s["status"], "reasons": s.get("reasons")}
                                for s in q.get("samples", []) if s["status"] != "ok"],
            "excluded": p.settings.get("excluded", [])}, ui
    if name == "get_deconvolution":
        d = p.load_json("deconvolution") or {}
        return {k: d.get(k) for k in ("headline", "points", "comparisons", "shifting", "explain", "reference_group")}, ui
    if name == "list_contrasts":
        de = p.load_json("de") or {"contrasts": []}
        return [{k: c[k] for k in ("id", "label", "question", "kind", "n_samples", "n_up", "n_down", "model",
                                   "model_plain", "covariates", "notes", "composition_fraction", "headline")}
                for c in de["contrasts"]], ui
    if name == "get_de_genes":
        t = pipeline.de_tables(p)[args["contrast_id"]]
        d = args.get("direction", "both")
        if d == "up":
            t = t[t["log2FoldChange"] > 0]
        elif d == "down":
            t = t[t["log2FoldChange"] < 0]
        return demod.gene_table(t, min(int(args.get("limit", 40)), 200), args.get("query"),
                                args.get("only_significant", True)), ui
    if name == "get_gene":
        return pipeline.gene_profile(p, args["symbol"]), ui
    if name == "get_enrichment":
        e = p.load_json(f"enrich/{args['contrast_id']}")
        if not e:
            return {"error": "Run the Why step first."}, ui
        d = e[args.get("direction", "up")]
        lim = int(args.get("limit", 15))
        return {"themes": d["themes"][:lim],
                "terms": [{k: v for k, v in t.items() if k != "description"} | {"hits": t["hits"][:20]}
                          for t in d["terms"][:lim]]}, ui
    if name == "get_stories":
        return p.load_json(f"stories/{args['contrast_id']}") or {"error": "Run the Why step first."}, ui
    if name == "get_virtual_lab":
        v = p.load_json("virtual_lab") or {"error": "Run the Virtual lab first."}
        if "experiments" in v:
            v = {**v, "all": v["all"][:25]}
        return v, ui
    if name == "simulate_perturbation":
        return pipeline.simulate_gene(p, args["symbol"], args.get("mode", "knockdown"), args.get("contrast_id")), ui
    if name == "set_sample_exclusion":
        ex = pipeline.set_excluded(p, args["sample_ids"], bool(args["exclude"]))
        ui.append({"type": "refresh"})
        ui.append({"type": "highlight", "kind": "sample", "ids": args["sample_ids"],
                   "note": ("Excluded" if args["exclude"] else "Included") + (f": {args['reason']}" if args.get("reason") else "")})
        return {"excluded_now": ex, "note": "Downstream steps are now marked out of date; re-run them."}, ui
    if name == "swap_sample_labels":
        r = pipeline.swap_labels(p, args["a"], args["b"])
        ui.append({"type": "refresh"})
        return r | {"note": "Labels swapped. Re-run the Sample doctor and later steps."}, ui
    if name == "run_step":
        r = _run_step(p, args["step"], args.get("contrast_id"))
        ui.append({"type": "refresh"})
        return r, ui
    if name == "search_literature":
        return literature.search(args["query"], 6), ui
    if name == "ui_navigate":
        ui.append({"type": "navigate", "step": args["step"], "contrast_id": args.get("contrast_id")})
        return {"ok": True}, ui
    if name == "ui_highlight":
        ui.append({"type": "highlight", "kind": args["kind"], "ids": args["ids"], "note": args.get("note", "")})
        return {"ok": True}, ui
    if name == "ui_show_gene":
        ui.append({"type": "gene", "symbol": args["symbol"]})
        return {"ok": True}, ui
    if name == "run_python":
        r = run_python(p, args["code"])
        figs = r.pop("figures", [])
        for f in figs:
            ui.append({"type": "figure", "png": f})
        if figs:
            r["figures_shown_to_user"] = len(figs)
        return r, ui
    return {"error": f"Unknown tool {name}"}, ui


# ------------------------------------------------------------------------------------------
# Conversation loop
# ------------------------------------------------------------------------------------------

def _conv(p: Project) -> dict:
    return p.load_json("chat", {"messages": [], "display": [], "pending": None})


def _save(p: Project, conv: dict) -> None:
    p.save_json("chat", conv)


def _block_dicts(content) -> list[dict]:
    out = []
    for b in content:
        d = b.to_dict() if hasattr(b, "to_dict") else dict(b)
        out.append(d)
    return out


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(clean_json(data))}\n\n"


def reset(p: Project) -> None:
    _save(p, {"messages": [], "display": [], "pending": None})


def chat(p: Project, message: str, ui_context: dict | None = None, auto_approve: bool = False) -> Iterator[str]:
    conv = _conv(p)
    if conv.get("pending"):
        # an unanswered approval: decline it so the conversation stays valid
        yield from _resolve_pending(p, conv, approve=False, stream_after=False)
        conv = _conv(p)
    ctx = json.dumps(clean_json({"ui": ui_context or {}, "project": overview(p)}))
    content = [{"type": "text", "text": message},
               {"type": "text", "text": f"<app_state>{ctx}</app_state>"}]
    conv["messages"].append({"role": "user", "content": content})
    conv["display"].append({"role": "user", "text": message, "id": uuid.uuid4().hex[:8], "t": time.time()})
    _save(p, conv)
    yield from _loop(p, conv, auto_approve)


def approve(p: Project, decision: bool, auto_approve: bool = False) -> Iterator[str]:
    conv = _conv(p)
    if not conv.get("pending"):
        yield _sse("error", {"message": "Nothing is waiting for approval."})
        return
    yield from _resolve_pending(p, conv, decision, stream_after=True, auto_approve=auto_approve)


def _resolve_pending(p: Project, conv: dict, approve: bool, stream_after: bool, auto_approve: bool = False) -> Iterator[str]:
    pend = conv["pending"]
    results = pend["results"]
    for tu in pend["awaiting"]:
        if approve:
            yield _sse("tool_start", {"name": tu["name"], "input": tu["input"], "id": tu["id"]})
            res, ui = execute(p, tu["name"], tu["input"])
            for u in ui:
                yield _sse("ui", u)
                if u["type"] == "figure":
                    conv["display"].append({"role": "figure", "png": u["png"], "id": uuid.uuid4().hex[:8]})
            results.append({"type": "tool_result", "tool_use_id": tu["id"], "content": _trim(res)})
            conv["display"].append({"role": "tool", "name": tu["name"], "input": tu["input"], "ok": True,
                                    "id": uuid.uuid4().hex[:8]})
            yield _sse("tool_done", {"name": tu["name"], "id": tu["id"], "ok": "error" not in (res or {})})
        else:
            results.append({"type": "tool_result", "tool_use_id": tu["id"], "is_error": True,
                            "content": "The user declined to run this code."})
            conv["display"].append({"role": "tool", "name": tu["name"], "input": tu["input"], "ok": False,
                                    "declined": True, "id": uuid.uuid4().hex[:8]})
    conv["messages"].append({"role": "user", "content": results})
    conv["pending"] = None
    _save(p, conv)
    if stream_after:
        yield from _loop(p, conv, auto_approve)


def _loop(p: Project, conv: dict, auto_approve: bool) -> Iterator[str]:
    c = llm.client()
    if c is None or not llm.available():
        msg = ("I'm not connected to Claude yet. Open Settings (gear icon) and add an Anthropic API key, then ask "
               "me again.")
        conv["display"].append({"role": "assistant", "text": msg, "id": uuid.uuid4().hex[:8]})
        conv["messages"].pop()  # keep the API transcript valid
        _save(p, conv)
        yield _sse("text", {"text": msg})
        yield _sse("done", {})
        return
    for _turn in range(MAX_TURNS):
        text_parts: list[str] = []
        try:
            with c.beta.messages.stream(
                model=llm.model(), max_tokens=32000, betas=[llm.FALLBACK_BETA], fallbacks="default",
                system=[{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
                thinking={"type": "adaptive"}, output_config={"effort": "medium"},
                tools=TOOLS + [WEB_SEARCH], messages=conv["messages"],
            ) as stream:
                for ev in stream:
                    if ev.type == "text":
                        text_parts.append(ev.text)
                        yield _sse("text", {"text": ev.text})
                    elif ev.type == "content_block_start" and getattr(ev.content_block, "type", "") == "server_tool_use":
                        yield _sse("tool_start", {"name": "web_search", "input": {}, "id": ev.content_block.id})
                resp = stream.get_final_message()
        except ValueError:
            yield _sse("error", {"message": "Claude sent a malformed tool call; please ask again."})
            break
        except anthropic.APIStatusError as e:
            yield _sse("error", {"message": f"Claude API error ({e.status_code}): {e.message}"})
            break
        except anthropic.APIConnectionError:
            yield _sse("error", {"message": "Couldn't reach the Claude API."})
            break
        conv["messages"].append({"role": "assistant", "content": _block_dicts(resp.content)})
        if text_parts:
            conv["display"].append({"role": "assistant", "text": "".join(text_parts), "id": uuid.uuid4().hex[:8]})
        _save(p, conv)
        if resp.stop_reason == "pause_turn":
            continue
        if resp.stop_reason == "refusal":
            yield _sse("error", {"message": "Claude declined to continue this request."})
            break
        tool_uses = [b for b in resp.content if b.type == "tool_use"]
        if not tool_uses:
            break
        if resp.stop_reason == "max_tokens":
            yield _sse("error", {"message": "The answer was cut off."})
            break
        results, awaiting = [], []
        for tu in tool_uses:
            args = tu.input if isinstance(tu.input, dict) else {}
            spec = next((t for t in TOOLS if t["name"] == tu.name), None)
            missing = [k for k in (spec or {}).get("input_schema", {}).get("required", []) if k not in args]
            if spec is None or missing:
                results.append({"type": "tool_result", "tool_use_id": tu.id, "is_error": True,
                                "content": f"Invalid input; missing {missing}" if spec else "Unknown tool"})
                continue
            if tu.name == "run_python" and not auto_approve:
                awaiting.append({"id": tu.id, "name": tu.name, "input": args})
                continue
            if tu.name not in UI_TOOLS:
                yield _sse("tool_start", {"name": tu.name, "input": args, "id": tu.id})
            try:
                res, ui = execute(p, tu.name, args)
                ok = not (isinstance(res, dict) and "error" in res)
            except Exception as e:  # noqa: BLE001 - report tool failures to Claude
                res, ui, ok = {"error": f"{type(e).__name__}: {e}"}, [], False
            for u in ui:
                yield _sse("ui", u)
                if u["type"] == "figure":
                    conv["display"].append({"role": "figure", "png": u["png"], "id": uuid.uuid4().hex[:8]})
            if tu.name not in UI_TOOLS:
                conv["display"].append({"role": "tool", "name": tu.name, "input": args, "ok": ok,
                                        "id": uuid.uuid4().hex[:8]})
            else:
                conv["display"].append({"role": "ui", "action": ui[0] if ui else {}, "id": uuid.uuid4().hex[:8]})
            if tu.name not in UI_TOOLS:
                yield _sse("tool_done", {"name": tu.name, "id": tu.id, "ok": ok})
            results.append({"type": "tool_result", "tool_use_id": tu.id, "content": _trim(res),
                            **({"is_error": True} if not ok else {})})
        if awaiting:
            conv["pending"] = {"results": results, "awaiting": awaiting}
            conv["display"].append({"role": "approval", "items": awaiting, "id": uuid.uuid4().hex[:8]})
            _save(p, conv)
            yield _sse("approval", {"items": awaiting})
            yield _sse("done", {"pending": True})
            return
        conv["messages"].append({"role": "user", "content": results})
        _save(p, conv)
    yield _sse("done", {})
