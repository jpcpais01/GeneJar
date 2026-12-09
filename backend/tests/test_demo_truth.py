"""The demo study has planted problems; the engine must find each one."""
from genejar import pipeline


def test_sample_doctor_finds_planted_problems(demo_project):
    qc = demo_project.load_json("qc")
    by = {s["id"]: s for s in qc["samples"]}
    assert by["C08_VEH"]["status"] == "problem"          # degraded library
    assert by["H06_VEH"]["status"] in ("watch", "problem")  # blood contamination
    assert any({sw["a"], sw["b"]} == {"H03_DRUG", "C05_DRUG"} for sw in qc["swaps"])
    healthy = [s for s in qc["samples"] if s["status"] == "ok"]
    assert len(healthy) >= 35
    assert qc["primary_factor"] == "condition"
    assert any("processing_date" in t.get("variable", "") or "processing_date" in t.get("title", "")
               for t in qc["traps"]), qc["traps"]


def test_cell_mix_shift_is_detected(demo_project):
    pipeline.run_deconv(demo_project)
    dc = demo_project.load_json("deconvolution")
    rows = {r["cell_type"]: r for r in dc["comparisons"][0]["rows"]}
    assert rows["Neutrophils"]["shift"] and rows["Neutrophils"]["log2_ratio"] > 2
    assert "Neutrophils" in dc["shifting"]
