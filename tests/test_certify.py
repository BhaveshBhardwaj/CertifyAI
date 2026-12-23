import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet

from certify import documents, mining
from certify.config import ConfigError
from certify.extraction import extract_project, load_folder, read_document
from certify.llm import LanguageModel, answer_question, check_read_only, write_report
from certify.repository import validate_repo_url
from certify.similarity import similar_requirements
from certify.storage import load_encrypted, save_encrypted
from certify.suggestions import apply_suggestion, suggest_tests
from certify.visualize import graph_html

GOLDEN = Path(__file__).parent.parent / "golden_set"


class FakeModel:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    def ask(self, instructions, content):
        self.calls.append((instructions, content))
        return self.replies.pop(0)


def test_golden_set_is_complete():
    project = load_folder(GOLDEN)
    sizes = [len(getattr(project, k)) for k in documents.Project.__dataclass_fields__]
    assert sizes == [3, 7, 5, 4, 5]
    assert project.commits[1]["requirements"] == ["001", "003"]


def test_parsers_accept_llm_formatting():
    text = '```csv\ntest_id,test_name,verifies_req,status\nT-1,"Checks a, b",001,passed\n```'
    assert documents.parse_tests(text) == [
        {"id": "T-1", "name": "Checks a, b", "requirement": "001", "status": "PASS"}
    ]
    with pytest.raises(ValueError, match="mitigated_by_req"):
        documents.parse_risks("risk_id,description\nR-1,x")


def test_commits_without_a_tag_are_ignored():
    assert documents.commit_record("a", "Fix typo", "x") is None


@pytest.mark.parametrize(
    "url", ["http://github.com/a/b", "https://localhost/a", "file:///etc", "https://github.com/"]
)
def test_unsafe_repository_urls_are_rejected(url):
    with pytest.raises(ValueError):
        validate_repo_url(url)


def test_structured_files_do_not_need_the_model(tmp_path):
    names = {"regulations": "reg.txt", "requirements": "reqs.txt"}
    names |= {"tests": "tests.csv", "risks": "risk.csv"}
    files = {kind: (name, (GOLDEN / name).read_bytes()) for kind, name in names.items()}

    def no_model():
        raise AssertionError("the model should not be used")

    key = Fernet.generate_key().decode()
    project = extract_project(files, no_model, tmp_path, key)
    assert len(project.requirements) == 7
    assert b"sensor" not in (tmp_path / "reqs.txt").read_bytes()
    assert "sensor" in load_encrypted(tmp_path / "reqs.txt", key)

    files["regulations"] = ("notes.txt", b"Section 5.1.1: plan your work")
    model = FakeModel("[CLAUSE: 5.1.1] plan your work")
    assert extract_project(files, lambda: model).regulations == [
        {"id": "5.1.1", "text": "plan your work"}
    ]
    with pytest.raises(ValueError, match="No regulations"):
        extract_project(files, lambda: FakeModel("Sorry, I can't."))


def test_unsupported_and_empty_documents_are_rejected():
    with pytest.raises(ValueError, match="supported"):
        read_document("a.exe", b"x")
    with pytest.raises(ValueError, match="no text"):
        read_document("a.txt", b"  ")


def test_encryption_needs_the_right_key(tmp_path):
    with pytest.raises(ConfigError):
        save_encrypted(tmp_path / "a", "x", "")
    save_encrypted(tmp_path / "a", "x", Fernet.generate_key().decode())
    with pytest.raises(ConfigError, match="different"):
        load_encrypted(tmp_path / "a", Fernet.generate_key().decode())


@pytest.mark.parametrize(
    "query",
    [
        "MATCH (n) DETACH DELETE n",
        "MATCH (n) SET n.x = 1 RETURN n",
        "CALL db.labels()",
        "MATCH (n) RETURN n; DROP CONSTRAINT x",
        "LOAD CSV FROM 'http://x' AS l RETURN l",
    ],
)
def test_write_queries_are_rejected(query):
    with pytest.raises(ValueError):
        check_read_only(query)


def test_read_queries_are_cleaned():
    query = "```cypher\nMATCH (t:Test) WHERE t.name = 'Set up; create' RETURN t.id;\n```"
    assert check_read_only(query) == "MATCH (t:Test) WHERE t.name = 'Set up; create' RETURN t.id"


def test_question_is_answered_from_query_results():
    graph = SimpleNamespace(run_read_only=lambda query: [{"id": "T-002"}])
    model = FakeModel("MATCH (t:Test) RETURN t.id AS id", "T-002 verifies it.")
    assert answer_question(graph, model, "What verifies 002?") == "T-002 verifies it."
    assert "T-002" in model.calls[1][1]


def test_report_needs_an_existing_requirement():
    with pytest.raises(ValueError, match="does not exist"):
        write_report(SimpleNamespace(evidence=lambda _: None), FakeModel(), "404")


def test_missing_groq_key_is_explained():
    with pytest.raises(ConfigError, match="GROQ_API_KEY"):
        LanguageModel.connect(SimpleNamespace(groq_api_key=""))


def test_mining_finds_the_untested_requirement_that_breaks_a_pattern():
    links = [
        {"id": str(i), "text": f"r{i}", "has_test": i != 4, "has_code": i < 5, "has_risk": i < 5}
        for i in range(5)
    ] + [{"id": "9", "text": "r9", "has_test": False, "has_code": False, "has_risk": False}]
    found = mining.find_exceptions(links)
    assert [f["id"] for f in found] == ["4"]
    assert found[0]["confidence"] == 0.8
    assert mining.find_exceptions([]) == []


def test_suggested_ids_never_clash():
    graph = SimpleNamespace(tests=lambda: [{"id": "T-001"}, {"id": "T-003"}])
    gaps = [{"id": "a", "text": "x"}, {"id": "b", "text": "y"}]
    result = suggest_tests(graph, FakeModel('"Checks x"', ""), gaps)
    assert [s["test_id"] for s in result] == ["T-002", "T-004"]
    assert [s["test_name"] for s in result] == ["Checks x", "Unnamed test"]
    with pytest.raises(ValueError):
        apply_suggestion(graph, {"test_id": "T-9"})


def test_similarity_ranks_related_wording_first():
    requirements = load_folder(GOLDEN).requirements
    assert similar_requirements(requirements, "004")[0]["id"] == "006"


def test_graph_page_cannot_be_broken_out_of():
    node = {"key": "k", "label": "Risk", "properties": {"id": "R", "description": "</script><b>"}}
    page = graph_html([node], [])
    assert "</script><b>" not in page and json.dumps("Risk")[1:-1] in page
