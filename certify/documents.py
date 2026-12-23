"""Parsers for the tagged text and CSV formats. Pure functions, no I/O."""

import csv
import io
import re
from dataclasses import dataclass, field

CLAUSE = re.compile(r"^\[CLAUSE:\s*(.+?)\]\s*(.+)$")
REQUIREMENT = re.compile(r"^\[REQ:\s*(.+?)\]\s*\[DERIVES_FROM:\s*(.+?)\]\s*(.+)$")
IMPLEMENTS = re.compile(r"\[IMPLEMENTS:\s*(.+?)\]", re.IGNORECASE)
STATUSES = {"PASS", "FAIL", "PENDING"}
STATUS_ALIASES = {"PASSED": "PASS", "OK": "PASS", "FAILED": "FAIL", "ERROR": "FAIL"}


@dataclass
class Project:
    """Everything needed to build one compliance graph."""

    regulations: list[dict] = field(default_factory=list)
    requirements: list[dict] = field(default_factory=list)
    tests: list[dict] = field(default_factory=list)
    risks: list[dict] = field(default_factory=list)
    commits: list[dict] = field(default_factory=list)


def _lines(text: str) -> list[str]:
    """Return the non-empty lines, without the code fences LLMs like to add."""
    lines = (line.strip() for line in text.lstrip("\ufeff").splitlines())
    return [line for line in lines if line and not line.startswith("```")]


def _rows(text: str, columns: list[str]) -> list[dict]:
    lines = _lines(text)
    if not lines:
        return []
    reader = csv.DictReader(io.StringIO("\n".join(lines)), skipinitialspace=True)
    missing = [c for c in columns if c not in (reader.fieldnames or [])]
    if missing:
        raise ValueError(f"CSV is missing the column(s): {', '.join(missing)}")
    rows = [{c: (row[c] or "").strip() for c in columns} for row in reader]
    return [row for row in rows if row[columns[0]]]


def normalise_status(status: str) -> str:
    status = status.strip().upper()
    status = STATUS_ALIASES.get(status, status)
    return status if status in STATUSES else "PENDING"


def parse_regulations(text: str) -> list[dict]:
    matches = (CLAUSE.match(line) for line in _lines(text))
    return [{"id": m[1], "text": m[2]} for m in matches if m]


def parse_requirements(text: str) -> list[dict]:
    matches = (REQUIREMENT.match(line) for line in _lines(text))
    return [{"id": m[1], "regulation": m[2], "text": m[3]} for m in matches if m]


def parse_tests(text: str) -> list[dict]:
    return [
        {
            "id": row["test_id"],
            "name": row["test_name"],
            "requirement": row["verifies_req"],
            "status": normalise_status(row["status"]),
        }
        for row in _rows(text, ["test_id", "test_name", "verifies_req", "status"])
    ]


def parse_risks(text: str) -> list[dict]:
    return [
        {
            "id": row["risk_id"],
            "description": row["description"],
            "requirement": row["mitigated_by_req"],
        }
        for row in _rows(text, ["risk_id", "description", "mitigated_by_req"])
    ]


def commit_record(commit_id: str, message: str, author: str) -> dict | None:
    """Return a record for a commit that names requirements, otherwise None."""
    requirements = [
        part.strip()
        for tag in IMPLEMENTS.findall(message)
        for part in tag.split(",")
        if part.strip()
    ]
    if not requirements:
        return None
    return {
        "id": commit_id,
        "message": message.strip(),
        "author": author,
        "requirements": requirements,
    }


def parse_commits(text: str) -> list[dict]:
    rows = _rows(text, ["commit_id", "author", "message"])
    records = (commit_record(r["commit_id"], r["message"], r["author"]) for r in rows)
    return [record for record in records if record]
