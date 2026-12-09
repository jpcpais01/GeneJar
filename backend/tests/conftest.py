import os
import tempfile

import pytest

# Isolate every test run from the user's real ~/.genejar
os.environ["GENEJAR_DATA"] = tempfile.mkdtemp(prefix="genejar-test-")
os.environ.pop("ANTHROPIC_API_KEY", None)


@pytest.fixture(scope="session")
def demo_project():
    """The demo study ingested and through the sample doctor + cell types (fast steps)."""
    from genejar import demo, pipeline
    from genejar.store import Project
    counts, samples = demo.generate()
    p = Project.create("demo test", "")
    pipeline.ingest_files(p, counts.reset_index().rename(columns={"index": "gene"}).to_csv(index=False).encode(),
                          "counts.csv", samples.reset_index().to_csv(index=False).encode(), "samples.csv")
    pipeline.run_qc(p)
    return p
