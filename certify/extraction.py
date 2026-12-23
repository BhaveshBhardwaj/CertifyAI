"""Turn uploaded documents into the tagged formats that `documents` parses."""

import io
from pathlib import Path

import docx
import pypdf

from . import documents
from .documents import Project
from .llm import LanguageModel
from .storage import save_encrypted

COMMON = "Copy the wording from the document. Never invent entries. Output nothing else."

# name -> (output file, parser, instructions)
KINDS = {
    "regulations": (
        "reg.txt",
        documents.parse_regulations,
        "Extract every regulation clause, one per line, as:\n[CLAUSE: <clause_id>] <clause_text>",
    ),
    "requirements": (
        "reqs.txt",
        documents.parse_requirements,
        "Extract every requirement, one per line, as:\n"
        "[REQ: <req_id>] [DERIVES_FROM: <clause_id>] <requirement_text>",
    ),
    "tests": (
        "tests.csv",
        documents.parse_tests,
        "Extract every test case as CSV, quoting values that contain commas, with the header:\n"
        "test_id,test_name,verifies_req,status\nStatus is PASS, FAIL or PENDING.",
    ),
    "risks": (
        "risk.csv",
        documents.parse_risks,
        "Extract every risk as CSV, quoting values that contain commas, with the header:\n"
        "risk_id,description,mitigated_by_req",
    ),
}


def read_document(name: str, data: bytes) -> str:
    """Return the text of a PDF, DOCX, TXT or CSV file."""
    suffix = Path(name).suffix.lower()
    if suffix == ".pdf":
        text = "\n".join(p.extract_text() or "" for p in pypdf.PdfReader(io.BytesIO(data)).pages)
    elif suffix == ".docx":
        document = docx.Document(io.BytesIO(data))
        cells = [" | ".join(c.text for c in row.cells) for t in document.tables for row in t.rows]
        text = "\n".join([p.text for p in document.paragraphs] + cells)
    elif suffix in {".txt", ".csv"}:
        text = data.decode("utf-8-sig")
    else:
        raise ValueError(f"{name}: only PDF, DOCX, TXT and CSV files are supported")
    if not text.strip():
        raise ValueError(f"{name}: no text found (a scanned PDF needs OCR first)")
    return text


def _parse(kind: str, text: str) -> list[dict]:
    try:
        return KINDS[kind][1](text)
    except ValueError:
        return []


def extract_project(
    files: dict[str, tuple[str, bytes]],
    get_model,
    output_dir: Path | None = None,
    secret_key: str = "",
) -> Project:
    """Build a Project from `{kind: (file name, bytes)}`.

    Files already in the expected format are used as they are. The language model (from
    `get_model()`) is only called for free-form ones.
    """
    project = Project()
    for kind, (output_name, _, instructions) in KINDS.items():
        name, data = files[kind]
        text = read_document(name, data)
        rows = _parse(kind, text)
        if not rows:
            model: LanguageModel = get_model()
            text = model.ask(f"{instructions}\n{COMMON}", text)
            rows = _parse(kind, text)
        if not rows:
            raise ValueError(f"No {kind} could be extracted from {name}")
        setattr(project, kind, rows)
        if output_dir and secret_key:
            save_encrypted(output_dir / output_name, text, secret_key)
    return project


def load_folder(folder: Path) -> Project:
    """Load a project already in the expected formats, such as the golden set."""

    def read(name: str) -> str:
        return (folder / name).read_text(encoding="utf-8")

    return Project(
        regulations=documents.parse_regulations(read("reg.txt")),
        requirements=documents.parse_requirements(read("reqs.txt")),
        tests=documents.parse_tests(read("tests.csv")),
        risks=documents.parse_risks(read("risk.csv")),
        commits=documents.parse_commits(read("commits.csv")),
    )
