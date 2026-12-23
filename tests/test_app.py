from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from certify.graph import ComplianceGraph

ROOT = Path(__file__).parent.parent


class FakeGraph:
    def __init__(self):
        self.project = None

    def replace_project(self, project):
        self.project = project

    def requirements(self):
        return self.project.requirements if self.project else []

    def tests(self):
        return self.project.tests

    def unverified_requirements(self):
        return self.requirements()[5:]

    unimplemented_requirements = unverified_requirements

    def failed_tests(self):
        return []


@pytest.fixture
def app(monkeypatch):
    graph = FakeGraph()
    monkeypatch.setattr(ComplianceGraph, "connect", lambda settings: graph)
    return AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()


def test_empty_graph_then_demo(app):
    assert not app.exception
    assert "empty" in app.info[0].value
    app.sidebar.button[0].click().run()
    assert not app.exception
    assert not app.error
    assert app.success[0].value == "Demo project loaded."
    assert len(app.tabs) == 5


def test_missing_api_key_is_shown_not_raised(app, monkeypatch):
    app.sidebar.button[0].click().run()
    app.text_input[-1].set_value("Which test failed?").run()
    assert not app.exception
