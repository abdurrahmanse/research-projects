"""Build the research proposal and the defense presentation (both PDF).

Numbers are read from ../results through the book's loader, so both documents
always match the last notebook run. Personal details come from details.json;
a field left empty is printed as a blank line to fill in by hand.

Requirements:  pip install jinja2 pandas pymupdf      and Google Chrome installed.
Run:           python build.py
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import pymupdf
from jinja2 import Environment, FileSystemLoader, StrictUndefined

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "book"))
from build_book import CHROME, load_context  # noqa: E402

OUTPUTS = {"proposal.html.j2": "Research_Proposal.pdf", "slides.html.j2": "Proposal_Presentation.pdf"}


def main():
    env = Environment(loader=FileSystemLoader(HERE), undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True)
    env.filters["f1"] = lambda v: f"{float(v):.1f}"
    env.filters["f2"] = lambda v: f"{float(v):.2f}"
    env.filters["f3"] = lambda v: f"{float(v):.3f}"
    context = load_context()
    context["d"] = json.loads((HERE / "details.json").read_text())

    with tempfile.TemporaryDirectory() as tmp:
        for template, pdf_name in OUTPUTS.items():
            html_path = Path(tmp) / template.replace(".j2", "")
            html_path.write_text(env.get_template(template).render(**context), encoding="utf-8")
            subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                            f"--print-to-pdf={HERE / pdf_name}", html_path.as_uri()],
                           check=True, capture_output=True, timeout=300)
            with pymupdf.open(HERE / pdf_name) as doc:
                doc.set_metadata({**doc.metadata, "author": context["d"]["student_name"], "title": context["d"]["title"]})
                doc.saveIncr()
                print(f"Wrote {pdf_name}: {doc.page_count} pages")


if __name__ == "__main__":
    main()
