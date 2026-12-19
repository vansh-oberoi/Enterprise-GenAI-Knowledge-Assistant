"""Compile the versioned, self-contained LaTeX technical report.

From the repository root, run: python -m docs.build_report
Requires pdfLaTeX and standard TeX Live packages (including TikZ and PGFPlots).
The same .tex file can be uploaded directly to Overleaf.
"""
from pathlib import Path
import shutil
import subprocess
import tempfile

DOCS = Path(__file__).resolve().parent
NAME = "Project_6_Technical_Report"


def main() -> None:
    compiler = shutil.which("pdflatex")
    if compiler is None:
        raise SystemExit("Install TeX Live (pdfLaTeX, LaTeX extra, pictures and fonts).")
    source = DOCS / f"{NAME}.tex"
    with tempfile.TemporaryDirectory(prefix="project6-report-") as directory:
        work = Path(directory)
        shutil.copy2(source, work / source.name)
        for _ in range(3):
            subprocess.run(
                [compiler, "-interaction=nonstopmode", "-halt-on-error", source.name],
                cwd=work,
                check=True,
            )
        shutil.copy2(work / f"{NAME}.pdf", DOCS / f"{NAME}.pdf")
    print(f"Compiled {DOCS / (NAME + '.pdf')}")


if __name__ == "__main__":
    main()
