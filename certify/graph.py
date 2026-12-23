"""The Neo4j compliance graph: writing projects and querying gaps.

(Requirement)-[:DERIVES_FROM]->(Regulation)
(Test)-[:VERIFIES]->(Requirement)
(CodeCommit)-[:IMPLEMENTS]->(Requirement)
(Requirement)-[:MITIGATES]->(Risk)
"""

from neo4j import READ_ACCESS, GraphDatabase

from .config import ConfigError, Settings
from .documents import Project

LABELS = ("Regulation", "Requirement", "Test", "Risk", "CodeCommit")

SCHEMA = """Node labels and properties:
Regulation {id, text}
Requirement {id, text}
Test {id, name, status}  status is PASS, FAIL or PENDING
Risk {id, description}
CodeCommit {id, message, author}
Relationships:
(Requirement)-[:DERIVES_FROM]->(Regulation)
(Test)-[:VERIFIES]->(Requirement)
(CodeCommit)-[:IMPLEMENTS]->(Requirement)
(Requirement)-[:MITIGATES]->(Risk)"""

LOAD_STEPS = [
    ("regulations", "MERGE (n:Regulation {id: row.id}) SET n.text = row.text"),
    (
        "requirements",
        """MERGE (n:Requirement {id: row.id}) SET n.text = row.text
        WITH n, row MATCH (reg:Regulation {id: row.regulation})
        MERGE (n)-[:DERIVES_FROM]->(reg)""",
    ),
    (
        "tests",
        """MERGE (n:Test {id: row.id}) SET n.name = row.name, n.status = row.status
        WITH n, row MATCH (req:Requirement {id: row.requirement})
        MERGE (n)-[:VERIFIES]->(req)""",
    ),
    (
        "risks",
        """MERGE (n:Risk {id: row.id}) SET n.description = row.description
        WITH n, row MATCH (req:Requirement {id: row.requirement})
        MERGE (req)-[:MITIGATES]->(n)""",
    ),
    (
        "commits",
        """MERGE (n:CodeCommit {id: row.id}) SET n.message = row.message, n.author = row.author
        WITH n, row UNWIND row.requirements AS req_id
        MATCH (req:Requirement {id: req_id})
        MERGE (n)-[:IMPLEMENTS]->(req)""",
    ),
]


class ComplianceGraph:
    def __init__(self, driver):
        self.driver = driver

    @classmethod
    def connect(cls, settings: Settings) -> "ComplianceGraph":
        if not settings.neo4j_password:
            raise ConfigError("NEO4J_PASSWORD is not set")
        driver = GraphDatabase.driver(
            settings.neo4j_uri, auth=(settings.neo4j_user, settings.neo4j_password)
        )
        driver.verify_connectivity()
        return cls(driver)

    def close(self) -> None:
        self.driver.close()

    def run(self, query: str, **params) -> list[dict]:
        with self.driver.session() as session:
            return session.run(query, params).data()

    def run_read_only(self, query: str, limit: int = 100) -> list[dict]:
        """Run an untrusted query. Neo4j itself rejects writes in a READ session."""
        with self.driver.session(default_access_mode=READ_ACCESS) as session:
            with session.begin_transaction(timeout=15) as transaction:
                return [record.data() for record in transaction.run(query).fetch(limit)]

    def replace_project(self, project: Project) -> None:
        """Swap the stored project for a new one, all or nothing."""
        for label in LABELS:
            self.run(f"CREATE CONSTRAINT IF NOT EXISTS FOR (n:{label}) REQUIRE n.id IS UNIQUE")

        def load(transaction):
            for label in LABELS:
                transaction.run(f"MATCH (n:{label}) DETACH DELETE n").consume()
            for name, query in LOAD_STEPS:
                rows = getattr(project, name)
                if rows:
                    transaction.run(f"UNWIND $rows AS row {query}", rows=rows).consume()

        with self.driver.session() as session:
            session.execute_write(load)

    def requirements(self) -> list[dict]:
        return self.run("MATCH (r:Requirement) RETURN r.id AS id, r.text AS text ORDER BY id")

    def tests(self) -> list[dict]:
        return self.run(
            "MATCH (t:Test) RETURN t.id AS id, t.name AS name, t.status AS status ORDER BY id"
        )

    def unverified_requirements(self) -> list[dict]:
        return self.run(
            """MATCH (r:Requirement) WHERE NOT (r)<-[:VERIFIES]-(:Test)
            RETURN r.id AS id, r.text AS text ORDER BY id"""
        )

    def unimplemented_requirements(self) -> list[dict]:
        return self.run(
            """MATCH (r:Requirement) WHERE NOT (r)<-[:IMPLEMENTS]-(:CodeCommit)
            RETURN r.id AS id, r.text AS text ORDER BY id"""
        )

    def failed_tests(self) -> list[dict]:
        return self.run(
            """MATCH (t:Test {status: 'FAIL'})-[:VERIFIES]->(r:Requirement)
            RETURN t.id AS test_id, r.id AS req_id ORDER BY test_id, req_id"""
        )

    def requirement_links(self) -> list[dict]:
        """One row per requirement, saying which kinds of evidence it has."""
        return self.run(
            """MATCH (r:Requirement)
            RETURN r.id AS id, r.text AS text,
                   EXISTS { (r)<-[:VERIFIES]-(:Test) } AS has_test,
                   EXISTS { (r)<-[:IMPLEMENTS]-(:CodeCommit) } AS has_code,
                   EXISTS { (r)-[:MITIGATES]->(:Risk) } AS has_risk
            ORDER BY id"""
        )

    def evidence(self, req_id: str) -> dict | None:
        rows = self.run(
            """MATCH (r:Requirement {id: $req_id})
            RETURN r {.id, .text} AS requirement,
                   [(r)-[:DERIVES_FROM]->(n:Regulation) | n {.id, .text}] AS regulations,
                   [(r)<-[:VERIFIES]-(n:Test) | n {.id, .name, .status}] AS tests,
                   [(r)<-[:IMPLEMENTS]-(n:CodeCommit) | n {.id, .message, .author}] AS commits,
                   [(r)-[:MITIGATES]->(n:Risk) | n {.id, .description}] AS risks""",
            req_id=req_id,
        )
        return rows[0] if rows else None

    def add_test(self, test_id: str, name: str, req_id: str) -> None:
        """Add a pending test. Fails rather than overwriting an existing test."""
        rows = self.run(
            """MATCH (r:Requirement {id: $req_id})
            WHERE NOT EXISTS { (:Test {id: $test_id}) }
            CREATE (t:Test {id: $test_id, name: $name, status: 'PENDING'})-[:VERIFIES]->(r)
            RETURN t.id AS id""",
            req_id=req_id,
            test_id=test_id,
            name=name,
        )
        if not rows:
            raise ValueError(f"Requirement {req_id} does not exist, or test {test_id} already does")

    def elements(self) -> tuple[list[dict], list[dict]]:
        """Return every node and edge, for drawing."""
        nodes = self.run(
            """MATCH (n) WHERE any(label IN labels(n) WHERE label IN $labels)
            RETURN elementId(n) AS key, labels(n)[0] AS label, properties(n) AS properties""",
            labels=list(LABELS),
        )
        edges = self.run(
            """MATCH (a)-[r]->(b)
            WHERE any(x IN labels(a) WHERE x IN $labels) AND any(x IN labels(b) WHERE x IN $labels)
            RETURN elementId(a) AS source, elementId(b) AS target, type(r) AS label""",
            labels=list(LABELS),
        )
        return nodes, edges
