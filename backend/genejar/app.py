"""GeneJar web API (FastAPI). Serves the React front end from frontend/dist when built."""
from __future__ import annotations
import time

import math
import os
from pathlib import Path

import numpy as np
import pandas as pd
from fastapi import Body, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import __version__, agent, demo, enrich, jobs, llm, pipeline, report
from . import de as demod
from . import virtual_lab as vlab
from .store import Project, clean_json

app = FastAPI(title="GeneJar", version=__version__)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["*"], allow_headers=["*"])


def J(obj, status: int = 200) -> JSONResponse:
    return JSONResponse(clean_json(obj), status_code=status)


def proj(pid: str) -> Project:
    try:
        return Project(pid)
    except KeyError:
        raise HTTPException(404, "Project not found")


def need(obj, msg: str):
    if obj is None:
        raise HTTPException(409, msg)
    return obj


# ---- settings ---------------------------------------------------------------------------

@app.get("/api/health")
def health():
    return {"ok": True, "version": __version__}


@app.get("/api/settings")
def get_settings():
    cfg = llm.load_config()
    return J({"claude": llm.status(), "has_key": bool(cfg.get("api_key")),
              "auto_approve_code": bool(cfg.get("auto_approve_code", False)), "cpus": pipeline.N_CPUS})


@app.put("/api/settings")
def put_settings(body: dict = Body(...)):
    kw = {}
    if "api_key" in body:
        kw["api_key"] = body["api_key"] or ""
    for k in ("model", "auto_approve_code"):
        if k in body:
            kw[k] = body[k]
    llm.save_config(**kw)
    return get_settings()


@app.get("/api/autostart")
def get_autostart():
    from . import launcher
    return {"on": launcher.autostart_path().exists()}


@app.put("/api/autostart")
def put_autostart(body: dict = Body(...)):
    from . import launcher
    msg = launcher.autostart(bool(body.get("on")))
    return {"on": launcher.autostart_path().exists(), "message": msg}


# ---- projects ---------------------------------------------------------------------------

@app.get("/api/projects")
def list_projects():
    return J(Project.list())


@app.post("/api/projects")
def create_project(body: dict = Body(...)):
    p = Project.create(body.get("name") or "Untitled study", body.get("description", ""))
    return J(p.meta)


@app.post("/api/projects/demo")
def create_demo():
    p = Project.create("Colitis explants × JAK-inhibitor (demo)",
                       "Colon tissue explants from 10 healthy donors and 10 donors with colitis; each explant split and "
                       "treated with a JAK-inhibitor-like drug or vehicle. Synthetic demo data with realistic problems.")
    counts, samples = demo.generate()
    cb = counts.to_csv().encode()
    sb = samples.to_csv(index=False).encode()
    pipeline.ingest_files(p, cb, "colitis_explants_counts.csv", sb, "colitis_explants_samples.csv")
    jobs.submit(p.id, "qc", lambda progress: pipeline.run_qc(p, progress), "Sample doctor")
    return J(p.meta)


@app.get("/api/projects/{pid}")
def get_project(pid: str):
    p = proj(pid)
    return J({**p.meta, "jobs": jobs.for_project(pid)})


@app.patch("/api/projects/{pid}")
def patch_project(pid: str, body: dict = Body(...)):
    p = proj(pid)
    p.update_meta(lambda m: m.update({k: v for k, v in body.items() if k in ("name", "description")}))
    if "thresholds" in body:
        p.update_settings(thresholds=body["thresholds"])
        p.invalidate_from("de")
    return J(p.meta)


@app.delete("/api/projects/{pid}")
def delete_project(pid: str):
    proj(pid).delete()
    return {"ok": True}


@app.get("/api/projects/{pid}/jobs")
def get_jobs(pid: str):
    return J(jobs.for_project(pid))


# ---- step 1 -----------------------------------------------------------------------------

@app.post("/api/projects/{pid}/upload")
async def upload(pid: str, counts: UploadFile = File(...), samples: UploadFile = File(...)):
    p = proj(pid)
    try:
        rep = pipeline.ingest_files(p, await counts.read(), counts.filename or "counts.csv", await samples.read(),
                                    samples.filename or "samples.csv")
    except ValueError as e:
        raise HTTPException(422, str(e))
    jobs.submit(p.id, "qc", lambda progress: pipeline.run_qc(p, progress), "Sample doctor")
    return J(rep)


@app.get("/api/projects/{pid}/upload")
def get_upload(pid: str):
    return J(need(proj(pid).load_json("upload"), "No data uploaded yet"))


@app.put("/api/projects/{pid}/columns")
def put_columns(pid: str, body: dict = Body(...)):
    p = proj(pid)
    rep = pipeline.set_column_roles(p, body.get("roles", {}), body.get("references"))
    return J(rep)


# ---- run steps --------------------------------------------------------------------------

STEP_LABELS = {"qc": "Sample doctor", "deconvolution": "Cell types", "de": "DESeq2", "why": "Why layer",
               "virtual_lab": "Virtual lab"}


@app.post("/api/projects/{pid}/run/{step}")
def run_step(pid: str, step: str, body: dict = Body(default={})):
    p = proj(pid)
    if step == "qc":
        fn = lambda progress: pipeline.run_qc(p, progress)  # noqa: E731
    elif step == "deconvolution":
        fn = lambda progress: pipeline.run_deconv(p, progress)  # noqa: E731
    elif step == "de":
        fn = lambda progress: pipeline.run_de(p, progress)  # noqa: E731
    elif step == "why":
        fn = lambda progress: pipeline.run_why(p, body.get("contrasts"), body.get("use_llm", True), progress)  # noqa: E731
    elif step == "virtual_lab":
        fn = lambda progress: pipeline.run_vlab(p, body.get("contrast"), None, body.get("use_llm", True), progress)  # noqa: E731
    elif step == "all":
        def fn(progress):
            seq = [("qc", pipeline.run_qc), ("deconvolution", pipeline.run_deconv), ("de", pipeline.run_de),
                   ("why", pipeline.run_why), ("virtual_lab", pipeline.run_vlab)]
            for i, (name, f) in enumerate(seq):
                status = p.meta["steps"].get(name, {}).get("status")
                if status == "done" and name != "qc":
                    continue
                f(p, progress=lambda fr, m="", i=i: progress((i + fr) / len(seq), m))
            return {"ok": True}
    else:
        raise HTTPException(404, "Unknown step")
    if step != "all":
        p.set_step(step, "running")
    job = jobs.submit(pid, step, fn, STEP_LABELS.get(step, "Full pipeline"))
    return J(job)


# ---- step 2 -----------------------------------------------------------------------------

@app.get("/api/projects/{pid}/qc")
def get_qc(pid: str):
    p = proj(pid)
    q = need(p.load_json("qc"), "Sample doctor has not run yet")
    q["excluded"] = p.settings.get("excluded", [])
    q["label_edits"] = p.load_json("label_edits", [])
    return J(q)


@app.post("/api/projects/{pid}/exclude")
def exclude(pid: str, body: dict = Body(...)):
    p = proj(pid)
    try:
        ex = pipeline.set_excluded(p, body["ids"], bool(body.get("exclude", True)))
    except KeyError as e:
        raise HTTPException(404, str(e))
    return J({"excluded": ex})


@app.post("/api/projects/{pid}/swap")
def swap(pid: str, body: dict = Body(...)):
    p = proj(pid)
    r = pipeline.swap_labels(p, body["a"], body["b"])
    jobs.submit(p.id, "qc", lambda progress: pipeline.run_qc(p, progress), "Sample doctor")
    return J(r)


# ---- step 3 -----------------------------------------------------------------------------

@app.get("/api/projects/{pid}/deconvolution")
def get_deconv(pid: str):
    return J(need(proj(pid).load_json("deconvolution"), "Cell-type step has not run yet"))


@app.post("/api/projects/{pid}/deconvolution/reference")
async def upload_reference(pid: str, file: UploadFile = File(...)):
    from . import ingest
    p = proj(pid)
    df = ingest.read_table(await file.read(), file.filename or "ref.csv")
    df = df.set_index(df.columns[0]).apply(pd.to_numeric, errors="coerce").dropna(how="all").fillna(0)
    p.save_obj("deconv_reference", df)
    p.invalidate_from("deconvolution")
    return J({"cell_types": list(df.columns), "n_genes": int(len(df))})


# ---- step 4 -----------------------------------------------------------------------------

@app.get("/api/projects/{pid}/de/plan")
def de_plan(pid: str):
    p = proj(pid)
    out = pipeline.plan(p)
    return J(out)


@app.put("/api/projects/{pid}/design")
def put_design(pid: str, body: dict = Body(...)):
    p = proj(pid)
    p.update_settings(design={k: body.get(k) for k in ("factors", "contrasts", "use_hidden", "composition",
                                                       "extra_covariates") if k in body})
    p.invalidate_from("de")
    return J(pipeline.plan(p))


@app.get("/api/projects/{pid}/de")
def get_de(pid: str):
    return J(need(proj(pid).load_json("de"), "DESeq2 has not run yet"))


@app.get("/api/projects/{pid}/de/{cid}/genes")
def de_genes(pid: str, cid: str, limit: int = 200, query: str | None = None, only_sig: bool = False,
             sort: str = "padj", offset: int = 0):
    p = proj(pid)
    t = pipeline.de_tables(p).get(cid)
    if t is None:
        raise HTTPException(404, "Unknown comparison")
    rows = demod.gene_table(t, None, query, only_sig, sort)
    return J({"total": len(rows), "rows": rows[offset: offset + limit]})


@app.get("/api/projects/{pid}/de/{cid}/volcano")
def de_volcano(pid: str, cid: str):
    p = proj(pid)
    t = pipeline.de_tables(p).get(cid)
    if t is None:
        raise HTTPException(404, "Unknown comparison")
    t = t.dropna(subset=["padj"])
    y = -np.log10(t["padj"].clip(lower=1e-300))
    return J({"genes": t.index.tolist(), "lfc": t["log2FoldChange"].round(4).tolist(), "y": y.round(3).tolist(),
              "sig": t["significant"].astype(int).tolist(), "base": np.log10(t["baseMean"] + 1).round(3).tolist(),
              "comp": (t["composition"] != "").astype(int).tolist()})


@app.get("/api/projects/{pid}/genes/{symbol}")
def gene(pid: str, symbol: str):
    p = proj(pid)
    try:
        return J(pipeline.gene_profile(p, symbol))
    except KeyError as e:
        raise HTTPException(404, str(e))


@app.get("/api/genes/search")
def gene_search(q: str, pid: str | None = None):
    if pid:
        idx = proj(pid).counts().index
        ql = q.upper()
        hits = [g for g in idx if g.upper().startswith(ql)][:15]
        return J(hits)
    return J([])


# ---- step 5 -----------------------------------------------------------------------------

@app.get("/api/projects/{pid}/why/{cid}")
def why(pid: str, cid: str):
    p = proj(pid)
    enr = p.load_json(f"enrich/{cid}")
    st = p.load_json(f"stories/{cid}")
    if enr is None:
        raise HTTPException(409, "The why step has not run for this comparison yet")
    return J({"enrichment": enr, "stories": st})


# ---- step 6 -----------------------------------------------------------------------------

@app.get("/api/projects/{pid}/virtual-lab")
def get_vlab(pid: str):
    p = proj(pid)
    v = p.load_json("virtual_lab")
    return J(v or {"empty": True, "default_contrast": pipeline.default_vlab_contrast(p) if p.load_json("de") else None})


@app.post("/api/projects/{pid}/virtual-lab/simulate")
def simulate(pid: str, body: dict = Body(...)):
    p = proj(pid)
    try:
        return J(pipeline.simulate_gene(p, body["gene"], body.get("mode", "knockdown"), body.get("contrast")))
    except KeyError as e:
        raise HTTPException(404, str(e).strip("'"))


# ---- step 7 -----------------------------------------------------------------------------

@app.get("/api/projects/{pid}/report.html", response_class=HTMLResponse)
def report_html(pid: str, ai: bool = True, rebuild: bool = False, download: bool = False):
    """The report is cached so that previewing it does not call Claude again; it rebuilds when results change."""
    p = proj(pid)
    cached = p.load_json("report_meta") or {}
    path = p.dir / "results" / "report.html"
    latest = p.meta.get("updated", 0)  # any change to samples, settings or step results
    if rebuild or not path.exists() or cached.get("built_at", 0) < latest or cached.get("ai") != ai:
        html = report.build(p, use_llm=ai)
        path.write_text(html, encoding="utf-8")
        p.set_step("report", "done")
        p.save_json("report_meta", {"built_at": time.time() + 0.5, "ai": ai})
    html = path.read_text(encoding="utf-8")
    headers = {"Content-Disposition": f'attachment; filename="genejar_report_{pid}.html"'} if download else {}
    return HTMLResponse(html, headers=headers)


@app.get("/api/projects/{pid}/export.xlsx")
def export_xlsx(pid: str):
    data = report.excel(proj(pid))
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="genejar_results.xlsx"'})


@app.get("/api/projects/{pid}/reproduce.R", response_class=PlainTextResponse)
def export_r(pid: str):
    return PlainTextResponse(report.r_script(proj(pid)), headers={"Content-Disposition": 'attachment; filename="reproduce_deseq2.R"'})


@app.get("/api/projects/{pid}/counts.csv", response_class=PlainTextResponse)
def export_counts(pid: str):
    return PlainTextResponse(proj(pid).counts().to_csv(), headers={"Content-Disposition": 'attachment; filename="counts.csv"'})


@app.get("/api/projects/{pid}/samples.csv", response_class=PlainTextResponse)
def export_samples(pid: str):
    return PlainTextResponse(proj(pid).samples().to_csv(), headers={"Content-Disposition": 'attachment; filename="samples.csv"'})


# ---- sidekick ---------------------------------------------------------------------------

def _stream(gen):
    return StreamingResponse(gen, media_type="text/event-stream", headers={"Cache-Control": "no-cache",
                                                                           "X-Accel-Buffering": "no"})


@app.get("/api/projects/{pid}/agent")
def agent_history(pid: str):
    p = proj(pid)
    conv = p.load_json("chat", {"display": [], "pending": None})
    return J({"display": conv.get("display", []), "pending": bool(conv.get("pending")),
              "claude": llm.status()})


@app.post("/api/projects/{pid}/agent/chat")
def agent_chat(pid: str, body: dict = Body(...)):
    p = proj(pid)
    auto = bool(llm.load_config().get("auto_approve_code", False))
    return _stream(agent.chat(p, body.get("message", ""), body.get("ui_context"), auto))


@app.post("/api/projects/{pid}/agent/approve")
def agent_approve(pid: str, body: dict = Body(...)):
    p = proj(pid)
    auto = bool(llm.load_config().get("auto_approve_code", False))
    return _stream(agent.approve(p, bool(body.get("approve")), auto))


@app.delete("/api/projects/{pid}/agent")
def agent_reset(pid: str):
    agent.reset(proj(pid))
    return {"ok": True}


# ---- front end --------------------------------------------------------------------------

DIST = Path(os.environ.get("GENEJAR_FRONTEND", Path(__file__).resolve().parents[2] / "frontend" / "dist"))
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        f = DIST / path
        if path and f.is_file() and DIST in f.resolve().parents:
            return FileResponse(f)
        return FileResponse(DIST / "index.html")
