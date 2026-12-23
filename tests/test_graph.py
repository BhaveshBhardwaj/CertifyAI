"""Runs against a real Neo4j. Its data is replaced, so point it at a throwaway database."""

import os
from pathlib import Path

import pytest
from neo4j.exceptions import ClientError

from certify import mining
from certify.config import Settings
from certify.extraction import load_folder
from certify.graph import ComplianceGraph

URI = os.getenv("TEST_NEO4J_URI")
pytestmark = pytest.mark.skipif(not URI, reason="TEST_NEO4J_URI is not set")


@pytest.fixture
def graph():
    password = os.environ["TEST_NEO4J_PASSWORD"]
    graph = ComplianceGraph.connect(Settings(URI, "neo4j", password, "", "", ""))
    graph.replace_project(load_folder(Path(__file__).parent.parent / "golden_set"))
    yield graph
    graph.close()


def ids(rows, key="id"):
    return [row[key] for row in rows]


def test_gaps(graph):
    assert len(graph.requirements()) == 7
    assert ids(graph.unverified_requirements()) == ["006", "007"]
    assert ids(graph.unimplemented_requirements()) == ["002", "007"]
    assert graph.failed_tests() == [{"test_id": "T-002", "req_id": "002"}]


def test_reloading_replaces_only_project_data(graph):
    graph.run("CREATE (:Unrelated {id: 1})")
    graph.replace_project(load_folder(Path(__file__).parent.parent / "golden_set"))
    assert len(graph.tests()) == 5
    assert graph.run("MATCH (n:Unrelated) DELETE n RETURN count(n) AS n")[0]["n"] == 1


def test_evidence(graph):
    evidence = graph.evidence("001")
    assert ids(evidence["regulations"]) == ["5.1.1"]
    assert len(evidence["commits"]) == 2
    assert graph.evidence("404") is None


def test_mining_flags_the_untested_battery_alarm(graph):
    assert "006" in ids(mining.find_exceptions(graph.requirement_links()))


def test_add_test_closes_a_gap_and_never_overwrites(graph):
    graph.add_test("T-006", "Battery alarm", "006")
    assert ids(graph.unverified_requirements()) == ["007"]
    with pytest.raises(ValueError):
        graph.add_test("T-001", "Overwrite", "007")
    with pytest.raises(ValueError):
        graph.add_test("T-099", "No such requirement", "404")


def test_read_only_session_rejects_writes(graph):
    assert graph.run_read_only("MATCH (r:Risk) RETURN count(r) AS n") == [{"n": 4}]
    with pytest.raises(ClientError):
        graph.run_read_only("CREATE (:Risk {id: 'x'}) RETURN 1")


def test_elements(graph):
    nodes, edges = graph.elements()
    assert len(nodes) == 24
    assert {e["label"] for e in edges} == {"DERIVES_FROM", "VERIFIES", "MITIGATES", "IMPLEMENTS"}
