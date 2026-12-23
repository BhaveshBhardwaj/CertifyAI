"""Certify AI dashboard. Run with: streamlit run app.py"""

from pathlib import Path

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from certify import mining
from certify.config import get_settings
from certify.extraction import extract_project, load_folder
from certify.graph import ComplianceGraph
from certify.llm import LanguageModel, answer_question, write_report
from certify.repository import read_remote_commits
from certify.similarity import similar_requirements
from certify.suggestions import apply_suggestion, suggest_tests
from certify.visualize import graph_html

ROOT = Path(__file__).parent
SETTINGS = get_settings()


@st.cache_resource
def get_graph() -> ComplianceGraph:
    return ComplianceGraph.connect(SETTINGS)


@st.cache_resource
def get_model() -> LanguageModel:
    return LanguageModel.connect(SETTINGS)


def table(rows: list[dict], empty: str) -> None:
    if rows:
        st.dataframe(pd.DataFrame(rows), hide_index=True)
    else:
        st.caption(empty)


def replace_project(graph: ComplianceGraph, project, message: str) -> None:
    graph.replace_project(project)
    st.session_state.pop("suggestions", None)
    st.session_state["notice"] = message
    st.rerun()


def sidebar(graph: ComplianceGraph) -> None:
    st.sidebar.header("Load a project")
    st.sidebar.caption("Loading a project replaces the one in the graph.")
    if st.sidebar.button("Load the demo project"):
        replace_project(graph, load_folder(ROOT / "golden_set"), "Demo project loaded.")

    with st.sidebar.form("custom"):
        st.subheader("Your own project")
        documents, tables = ["pdf", "docx", "txt"], ["pdf", "docx", "txt", "csv"]
        uploads = {
            "regulations": st.file_uploader("Regulations", type=documents),
            "requirements": st.file_uploader("Requirements", type=documents),
            "tests": st.file_uploader("Test cases", type=tables),
            "risks": st.file_uploader("Risks", type=tables),
        }
        url = st.text_input("Git repository URL", placeholder="https://github.com/owner/repo")
        submitted = st.form_submit_button("Build graph", type="primary")
    if submitted:
        if not all(uploads.values()) or not url:
            st.sidebar.error("Add all four documents and a repository URL.")
            return
        with st.spinner("Reading documents and commit history..."):
            files = {kind: (f.name, f.getvalue()) for kind, f in uploads.items()}
            output = ROOT / "processed_set"
            project = extract_project(files, get_model, output, SETTINGS.secret_key)
            project.commits = read_remote_commits(url)
        replace_project(graph, project, "Project loaded.")


def gaps_tab(graph: ComplianceGraph) -> None:
    left, right = st.columns(2)
    with left:
        st.subheader("Unverified requirements")
        table(graph.unverified_requirements(), "Every requirement has a test.")
        st.subheader("Failed tests")
        table(graph.failed_tests(), "No failing tests.")
    with right:
        st.subheader("Unimplemented requirements")
        table(graph.unimplemented_requirements(), "Every requirement has a commit.")
        st.subheader("All tests")
        table(graph.tests(), "No tests.")


def ask_tab(graph: ComplianceGraph) -> None:
    question = st.text_input("Question", placeholder="Which test verifies requirement 002?")
    if question:
        with st.spinner("Thinking..."):
            st.write(answer_question(graph, get_model(), question))


def report_tab(graph: ComplianceGraph, requirements: list[dict]) -> None:
    texts = {r["id"]: r["text"] for r in requirements}
    req_id = st.selectbox("Requirement", texts, format_func=lambda i: f"{i} - {texts[i]}")
    if st.button("Write report"):
        with st.spinner("Writing..."):
            st.markdown(write_report(graph, get_model(), req_id))
    st.subheader("Requirements with similar wording")
    table(similar_requirements(requirements, req_id), "Nothing similar.")


def suggestions_tab(graph: ComplianceGraph) -> None:
    st.write("Suggest a test for requirements that have none. Nothing is saved until you approve.")
    every, mined = st.columns(2)
    gaps = None
    if every.button("All unverified requirements"):
        gaps = graph.unverified_requirements()
    if mined.button("Only those that break a mined pattern"):
        gaps = mining.find_exceptions(graph.requirement_links())
    if gaps is not None:
        with st.spinner("Suggesting tests..."):
            st.session_state["suggestions"] = (
                suggest_tests(graph, get_model(), gaps) if gaps else []
            )
        if not gaps:
            st.info("No gaps found.")
    for suggestion in list(st.session_state.get("suggestions", [])):
        with st.container(border=True):
            st.write(f"**{suggestion['req_id']}** {suggestion['req_text']}")
            st.caption(suggestion["reason"])
            st.write(f"Add test **{suggestion['test_id']}**: {suggestion['test_name']}")
            if st.button("Approve", key=suggestion["test_id"]):
                apply_suggestion(graph, suggestion)
                st.session_state["suggestions"].remove(suggestion)
                st.rerun()


def graph_tab(graph: ComplianceGraph) -> None:
    if st.button("Draw graph"):
        components.html(graph_html(*graph.elements()), height=780, scrolling=True)


def main() -> None:
    st.set_page_config(page_title="Certify AI", layout="wide")
    st.title("Certify AI")
    try:
        graph = get_graph()
    except Exception as error:
        st.error(f"Could not connect to Neo4j: {error}")
        st.stop()
    if notice := st.session_state.pop("notice", None):
        st.success(notice)
    try:
        sidebar(graph)
        requirements = graph.requirements()
        if not requirements:
            st.info("The graph is empty. Load a project from the sidebar.")
            return
        gaps, ask, report, suggest, draw = st.tabs(
            ["Gaps", "Ask", "Reports", "Suggested tests", "Graph"]
        )
        with gaps:
            gaps_tab(graph)
        with ask:
            ask_tab(graph)
        with report:
            report_tab(graph, requirements)
        with suggest:
            suggestions_tab(graph)
        with draw:
            graph_tab(graph)
    except Exception as error:
        # Streamlit uses exceptions for control flow, but those don't derive from Exception.
        st.error(str(error))


main()
