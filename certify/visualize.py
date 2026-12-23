"""Draw the graph as a self-contained interactive HTML page."""

from pyvis.network import Network

COLOURS = {
    "Requirement": "#FFC72C",
    "Regulation": "#DA291C",
    "Test": "#00B2A9",
    "CodeCommit": "#005EB8",
    "Risk": "#F58220",
}


def graph_html(nodes: list[dict], edges: list[dict]) -> str:
    network = Network(
        height="750px",
        width="100%",
        bgcolor="#222222",
        font_color="white",
        directed=True,
        cdn_resources="in_line",
    )
    for node in nodes:
        properties = node["properties"]
        details = [f"{key}: {value}" for key, value in properties.items()]
        network.add_node(
            node["key"],
            label=str(properties.get("id", ""))[:12],
            # vis-network shows string titles as plain text, so nothing needs escaping here.
            title="\n".join([node["label"], *details]).replace("</", "<\\/"),
            color=COLOURS.get(node["label"], "#808080"),
        )
    for edge in edges:
        network.add_edge(edge["source"], edge["target"], label=edge["label"])
    return network.generate_html(notebook=False)
