"""Find untested requirements that break a pattern most other requirements follow."""

import pandas as pd
from mlxtend.frequent_patterns import apriori, association_rules

TARGET = frozenset({"HAS_TEST"})


def link_table(links: list[dict]) -> pd.DataFrame:
    """One-hot table of the evidence each requirement has, indexed by requirement id."""
    rows = {
        row["id"]: {
            "HAS_TEST": row["has_test"],
            "HAS_CODE": row["has_code"],
            "NO_CODE": not row["has_code"],
            "HAS_RISK": row["has_risk"],
            "NO_RISK": not row["has_risk"],
        }
        for row in links
    }
    return pd.DataFrame.from_dict(rows, orient="index").astype(bool)


def testing_rules(
    table: pd.DataFrame, min_support: float = 0.1, min_confidence: float = 0.6
) -> pd.DataFrame:
    """Return the association rules that predict HAS_TEST, most confident first."""
    if table.empty:
        return pd.DataFrame()
    itemsets = apriori(table, min_support=min_support, use_colnames=True)
    if itemsets.empty:
        return pd.DataFrame()
    rules = association_rules(itemsets, metric="confidence", min_threshold=min_confidence)
    rules = rules[rules["consequents"] == TARGET]
    return rules.sort_values(["confidence", "support"], ascending=False)


def find_exceptions(links: list[dict]) -> list[dict]:
    """Return each untested requirement with the strongest rule it violates."""
    table = link_table(links)
    texts = {row["id"]: row["text"] for row in links}
    exceptions: dict[str, dict] = {}
    for _, rule in testing_rules(table).iterrows():
        condition = sorted(rule["antecedents"])
        violating = table[table[condition].all(axis=1) & ~table["HAS_TEST"]]
        for req_id in violating.index:
            exceptions.setdefault(
                req_id,
                {
                    "id": req_id,
                    "text": texts[req_id],
                    "rule": f"{' and '.join(condition)} -> HAS_TEST",
                    "confidence": round(float(rule["confidence"]), 3),
                },
            )
    return list(exceptions.values())
