"""Render the impact subgraph into a standalone, dependency-free HTML map.

The template at ``viz/template.html`` carries a single ``__GRAPH_DATA__``
placeholder; we inject the graph JSON so the result is one self-contained file
that opens in any browser with no server, no CDN, and no build step -- ideal as
a merge-request artifact and for the demo recording.
"""
from __future__ import annotations

import json
from pathlib import Path

TEMPLATE_PATH = Path(__file__).resolve().parent.parent / "viz" / "template.html"
_PLACEHOLDER = "__GRAPH_DATA__"


def render_html(graph: dict, template_path: "str | Path | None" = None) -> str:
    path = Path(template_path) if template_path else TEMPLATE_PATH
    if not path.exists():
        raise FileNotFoundError(f"Visualizer template not found: {path}")
    template = path.read_text(encoding="utf-8")
    # Escape `</` so a string in the data can never close the <script> block early.
    data = json.dumps(graph, ensure_ascii=False).replace("</", "<\\/")
    return template.replace(_PLACEHOLDER, data)


def write_html(graph: dict, out_path: "str | Path", template_path: "str | Path | None" = None) -> None:
    Path(out_path).write_text(render_html(graph, template_path), encoding="utf-8")
