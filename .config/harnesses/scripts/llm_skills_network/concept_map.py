"""Extract one concept's skills, rules, examples, and files as JSON, and inline it into an offline HTML map.

Stdlib-only like brief.py: the page is regenerated from a hook-free CLI call and must not need the vector stack.
"""

from __future__ import annotations

import base64
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from llm_skills_network.brief import (
    FRONTMATTER_RE,
    axiom_name,
    display_path,
    example_rows,
    first_words,
    frontmatter_fields,
    keyword_list,
    rule_rows,
)
from llm_skills_network.common import SKILLS_DIR, skill_edges, skill_files, skill_name
from llm_skills_network.graph import concept_adjacency

TEMPLATE_PATH = Path(__file__).resolve().parent / "templates" / "concept_map.html"
DEFAULT_OUTPUT_DIR = Path.home() / ".cache" / "llm-skills-network" / "maps"
PLACEHOLDER = "/*__CONCEPT_DATA__*/null"
FENCE_RE = re.compile(r"^```.*?^```[^\n]*$", re.DOTALL | re.MULTILINE)
# Same shape as brief.RULE_ID_RE, bounded so `CO1` does not match inside `CO10` or `xCO1`
CITED_ID_RE = re.compile(r"(?<!\w)[A-Z]{1,2}\d+(?!\w)")
MARKDOWN_LINK_RE = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
# Link targets that leave the skill tree
NON_FILE_LINK_PREFIXES = ("http://", "https://", "mailto:", "#")
SKIPPED_PATH_PARTS = frozenset(["__pycache__"])
MERMAID_CACHE_DIR = Path.home() / ".cache" / "llm-skills-network" / "mermaid"
# Same opener as the template's mdBlock, so every fence the page draws has a pre-rendered SVG
MERMAID_OPEN_RE = re.compile(r"^```mermaid\s*$")
# Page theme key to mmdc theme name
MERMAID_THEMES = {"light": "default", "dark": "dark"}
# SVG <text> instead of <foreignObject> HTML, which <img> data URIs do not render
MERMAID_CONFIG = {"htmlLabels": False, "flowchart": {"htmlLabels": False}}
PUPPETEER_CONFIG = {"args": ["--no-sandbox"]}
# Browsers mmdc may drive, in preference order; none found -> puppeteer's own downloaded browser
BROWSER_NAMES = ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable")
# macOS installs browsers as app bundles, never on PATH
BROWSER_APP_PATHS = (
    Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
    Path("/Applications/Chromium.app/Contents/MacOS/Chromium"),
)
# Sources and an mmdc theme name in, source to SVG text out; sources it could not draw are left out
Renderer = Callable[[list[str], str], dict[str, str]]
# DOT sources in, parsed `dot -Tjson` graphs out in the same order; empty when dot could not lay them out
LayoutRunner = Callable[[list[str]], list[dict]]
# Depth slider level at which each kind first shows on the page
KIND_DEPTH = {"concept": 1, "node": 1, "external": 1, "rule": 2, "reference": 2, "file": 2, "example": 3}
# Circle radius in px per kind; must match the template's node marks
KIND_RADIUS = {"concept": 22, "node": 15, "external": 11, "rule": 9, "reference": 9, "file": 8, "example": 7}
LABEL_CHAR_WIDTH = 7.5
POINTS_PER_INCH = 72


def cited_ids(text: str, defined_ids: set[str]) -> list[str]:
    """Find rule IDs a text cites; only concept-defined IDs count, so incidental tokens like `A1` do not.

    Args:
        text: Markdown to scan.
        defined_ids: Rule IDs defined somewhere in the concept.

    Returns:
        Cited IDs in first-mention order, deduplicated, ignoring fenced code.
    """
    found = CITED_ID_RE.findall(FENCE_RE.sub("", text))
    return [rule_id for rule_id in dict.fromkeys(found) if rule_id in defined_ids]


def linked_files(text: str, skill_dir: Path, skills_dir: Path) -> list[Path]:
    """Resolve relative markdown links to existing files inside the skill tree.

    Args:
        text: SKILL.md text.
        skill_dir: Folder the links are relative to.
        skills_dir: Root of the harness skill tree.

    Returns:
        Linked file paths in first-link order, deduplicated.
    """
    files: list[Path] = []
    for target in MARKDOWN_LINK_RE.findall(FENCE_RE.sub("", text)):
        if target.startswith(NON_FILE_LINK_PREFIXES):
            continue
        linked = (skill_dir / target.split("#")[0]).resolve()
        if linked.is_file() and linked.is_relative_to(skills_dir.resolve()) and linked not in files:
            files.append(linked)
    return files


def owning_skill(path: Path, members: set[str], skills_dir: Path) -> str | None:
    """Find the innermost concept skill whose folder holds a file, so nested nodes own their own files.

    Args:
        path: A file under the concept folder.
        members: Skill names in the concept.
        skills_dir: Root of the harness skill tree.

    Returns:
        The owning skill name, or None when no member folder holds it.
    """
    for folder in path.parents:
        if not folder.is_relative_to(skills_dir):
            return None
        name = str(folder.relative_to(skills_dir))
        if name in members:
            return name
    return None


def extract(concept: str, skills_dir: Path = SKILLS_DIR) -> dict:
    """Collect everything in a concept as nodes and edges for the map template.

    Args:
        concept: Top-level skill name.
        skills_dir: Root of the harness skill tree.

    Returns:
        The map document: concept, generated timestamp, nodes, edges.

    Raises:
        KeyError: The concept has no SKILL.md.
    """
    resolved_root = skills_dir.resolve()
    members = set(concept_adjacency(concept, skills_dir))
    if concept not in members:
        raise KeyError(concept)
    ordered_members = [concept] + sorted(members - {concept})
    texts = {member: (skills_dir / member / "SKILL.md").read_text(encoding="utf-8") for member in ordered_members}

    nodes: dict[str, dict] = {}
    # dict keys keep insertion order and deduplicate
    edges: dict[tuple[str, str, str], None] = {}

    for member in ordered_members:
        fields = frontmatter_fields(texts[member])
        skill_path = skills_dir / member / "SKILL.md"
        node: dict[str, object] = {
            "id": member,
            "kind": "concept" if member == concept else "node",
            "label": member.split("/")[-1] if member != concept else member,
            "parent": None if member == concept else concept,
            "path": display_path(skill_path),
            "href": skill_path.resolve().as_uri(),
            "description": fields.get("description", ""),
            "body": FRONTMATTER_RE.sub("", texts[member], count=1),
        }
        if member == concept:
            node["keywords"] = keyword_list(fields.get("keywords", ""))
        nodes[member] = node

    definers: dict[str, str] = {}
    for member in ordered_members:
        for row in rule_rows(texts[member]):
            rule_node_id = f"rule:{row.rule_id}"
            if rule_node_id in nodes:
                continue
            definers[row.rule_id] = member
            nodes[rule_node_id] = {
                "id": rule_node_id,
                "kind": "rule",
                "label": row.rule_id,
                "parent": member,
                "text": row.text,
                "short": axiom_name(row.text) if member == concept else first_words(row.text),
                "source": row.source,
                "cutoff": row.hard_cutoff,
            }
            edges[(member, rule_node_id, "defines")] = None

    for member in ordered_members:
        examples_per_rule: dict[str, int] = {}
        for example in example_rows(texts[member]):
            ordinal = examples_per_rule.get(example.rule_id, 0)
            examples_per_rule[example.rule_id] = ordinal + 1
            example_id = f"example:{example.rule_id}:{ordinal}"
            rule_node_id = f"rule:{example.rule_id}"
            known = example.rule_id in definers
            nodes[example_id] = {
                "id": example_id,
                "kind": "example",
                "label": f"{example.rule_id} example {ordinal + 1}",
                "parent": rule_node_id if known else member,
                "rule": example.rule_id,
                "cells": [list(cell) for cell in example.cells],
            }
            if known:
                edges[(example_id, rule_node_id, "illustrates")] = None

    for member in ordered_members:
        links, _nexts = skill_edges(texts[member])
        for link in sorted(links - {member}):
            if link in members:
                edges[(member, link, "routes" if member == concept else "links")] = None
                continue
            external_id = f"ext:{link}"
            external_path = skills_dir / link / "SKILL.md"
            if not external_path.is_file():
                external_path = skills_dir / f"{link}.md"
            if external_id not in nodes:
                external_text = external_path.read_text(encoding="utf-8") if external_path.is_file() else ""
                nodes[external_id] = {
                    "id": external_id,
                    "kind": "external",
                    "label": link,
                    "parent": None,
                    "path": display_path(external_path),
                    "href": external_path.resolve().as_uri(),
                    "description": frontmatter_fields(external_text).get("description", ""),
                }
            edges[(member, external_id, "external")] = None

    for member in ordered_members:
        for linked in linked_files(texts[member], skills_dir / member, skills_dir):
            reference_id = f"ref:{linked.relative_to(resolved_root)}"
            if reference_id not in nodes:
                nodes[reference_id] = {
                    "id": reference_id,
                    "kind": "reference",
                    "label": linked.name,
                    "parent": member,
                    "path": display_path(linked),
                    "href": linked.resolve().as_uri(),
                    "body": linked.read_text(encoding="utf-8", errors="replace"),
                }
            edges[(member, reference_id, "references")] = None

    referenced = {node_id.removeprefix("ref:") for node_id in nodes if node_id.startswith("ref:")}
    for path in sorted((resolved_root / concept).rglob("*")):
        relative = path.relative_to(resolved_root)
        skipped = any(part.startswith(".") or part in SKIPPED_PATH_PARTS for part in relative.parts)
        if skipped or not path.is_file() or path.name == "SKILL.md" or str(relative) in referenced:
            continue
        owner = owning_skill(path, members, resolved_root)
        if owner is None:
            continue
        file_id = f"file:{relative}"
        nodes[file_id] = {
            "id": file_id,
            "kind": "file",
            "label": path.name,
            "parent": owner,
            "path": display_path(path),
            "href": path.as_uri(),
        }
        edges[(owner, file_id, "references")] = None

    defined_ids = set(definers)
    citing_texts = [(member, texts[member]) for member in ordered_members]
    citing_texts += [(node["id"], node["text"]) for node in nodes.values() if node["kind"] == "rule"]
    citing_texts += [(node["id"], node["body"]) for node in nodes.values() if node["kind"] == "reference"]
    for source_id, text in citing_texts:
        for rule_id in cited_ids(text, defined_ids):
            if source_id in (definers[rule_id], f"rule:{rule_id}"):
                continue
            edges[(source_id, f"rule:{rule_id}", "cites")] = None

    return {
        "concept": concept,
        "generated": datetime.now().isoformat(timespec="seconds"),
        "nodes": list(nodes.values()),
        "edges": [{"source": source, "target": target, "kind": kind} for source, target, kind in edges],
    }


def mermaid_sources(text: str) -> list[str]:
    """Find mermaid fence bodies exactly as the template's mdBlock splits them, so keys match at page time.

    Args:
        text: Markdown to scan.

    Returns:
        Fence bodies, inner lines joined with newlines, in document order.
    """
    lines = text.split("\n")
    sources: list[str] = []
    index = 0
    while index < len(lines):
        if not lines[index].startswith("```"):
            index += 1
            continue
        is_mermaid = MERMAID_OPEN_RE.match(lines[index]) is not None
        index += 1
        block_start = index
        while index < len(lines) and not lines[index].startswith("```"):
            index += 1
        if is_mermaid:
            sources.append("\n".join(lines[block_start:index]))
        index += 1
    return sources


def system_browser() -> str | None:
    """Find an installed Chromium-family browser for puppeteer.

    Returns:
        Its executable path, or None so puppeteer uses the browser it downloaded with mermaid-cli.
    """
    for name in BROWSER_NAMES:
        if found := shutil.which(name):
            return found
    return next((str(app_path) for app_path in BROWSER_APP_PATHS if app_path.is_file()), None)


def mmdc_render(sources: list[str], theme: str) -> dict[str, str]:
    """Draw diagrams with mermaid-cli; failures warn on stderr so the page degrades to code blocks.

    Args:
        sources: Mermaid sources to draw in one mmdc run.
        theme: mmdc theme name.

    Returns:
        Source to SVG text; empty when mmdc is missing or fails.
    """
    mmdc = shutil.which("mmdc")
    if mmdc is None:
        print("warning: mmdc not found on PATH; mermaid diagrams stay code blocks", file=sys.stderr)
        return {}
    with tempfile.TemporaryDirectory() as work_dir:
        work = Path(work_dir)
        # Markdown input renders every block in one browser launch, numbered out-1.svg, out-2.svg, ...
        (work / "in.md").write_text("".join(f"```mermaid\n{source}\n```\n\n" for source in sources), encoding="utf-8")
        (work / "mermaid.json").write_text(json.dumps(MERMAID_CONFIG), encoding="utf-8")
        (work / "puppeteer.json").write_text(json.dumps(PUPPETEER_CONFIG), encoding="utf-8")
        command = [
            mmdc,
            *("-i", str(work / "in.md"), "-o", str(work / "out.md")),
            *("-c", str(work / "mermaid.json"), "-p", str(work / "puppeteer.json")),
            *("-t", theme, "-b", "transparent"),
        ]
        environment = dict(os.environ)
        # A hard-coded Linux path broke macOS, where puppeteer could not launch it and every diagram fell back
        if "PUPPETEER_EXECUTABLE_PATH" not in environment and (browser := system_browser()):
            environment["PUPPETEER_EXECUTABLE_PATH"] = browser
        try:
            subprocess.run(command, check=True, capture_output=True, text=True, env=environment)  # noqa: S603  # argv list from which(), no shell
        except subprocess.CalledProcessError as error:
            cause = (error.stderr or error.stdout or f"exit {error.returncode}").strip().splitlines()[-1:]
            print(f"warning: mmdc failed for theme {theme}: {' '.join(cause)}", file=sys.stderr)
            return {}
        except OSError as error:
            print(f"warning: mmdc could not run: {error}", file=sys.stderr)
            return {}
        svg_paths = [work / f"out-{number}.svg" for number in range(1, len(sources) + 1)]
        missing = [svg_path.name for svg_path in svg_paths if not svg_path.is_file()]
        if missing:
            print(f"warning: mmdc wrote no {', '.join(missing)} for theme {theme}", file=sys.stderr)
            return {}
        return {
            source: svg_path.read_text(encoding="utf-8") for source, svg_path in zip(sources, svg_paths, strict=True)
        }


def diagram_uris(data: dict, renderer: Renderer, cache_dir: Path) -> dict[str, dict[str, str]]:
    """Pre-render every mermaid fence in node text and bodies so the offline page can show images.

    Args:
        data: Output of `extract`.
        renderer: Draws uncached sources for one mmdc theme; one call per theme.
        cache_dir: SVG cache keyed by sha256 of theme plus source.

    Returns:
        Source to {"light", "dark"} SVG data URIs, only for sources drawn in both themes.
    """
    texts = [node.get(field) or "" for node in data["nodes"] for field in ("text", "body")]
    sources = list(dict.fromkeys(source for text in texts for source in mermaid_sources(text)))
    if not sources:
        return {}
    svgs_by_theme: dict[str, dict[str, str]] = {}
    for page_theme, mmdc_theme in MERMAID_THEMES.items():
        cache_paths = {
            source: cache_dir / f"{hashlib.sha256((mmdc_theme + source).encode()).hexdigest()}.svg"
            for source in sources
        }
        uncached = [source for source in sources if not cache_paths[source].is_file()]
        if uncached:
            cache_dir.mkdir(parents=True, exist_ok=True)
            for source, svg in renderer(uncached, mmdc_theme).items():
                cache_paths[source].write_text(svg, encoding="utf-8")
        svgs_by_theme[page_theme] = {
            source: cache_path.read_text(encoding="utf-8")
            for source, cache_path in cache_paths.items()
            if cache_path.is_file()
        }
    # A diagram missing either theme would show a broken image in that theme, so keep only complete pairs
    return {
        source: {
            page_theme: "data:image/svg+xml;base64," + base64.b64encode(svgs[source].encode()).decode("ascii")
            for page_theme, svgs in svgs_by_theme.items()
        }
        for source in sources
        if all(source in svgs for svgs in svgs_by_theme.values())
    }


def layout_label(node: dict) -> str:
    """Mirror the template's labelFor so dot reserves room for the text the page draws.

    Args:
        node: One node from `extract`.

    Returns:
        The label text the page shows beside the node.
    """
    if node["kind"] == "rule":
        short = node.get("short") or ""
        truncated = short if len(short) <= 34 else short[:33] + "…"
        return node["id"].removeprefix("rule:") + (f"  {truncated}" if short else "")
    if node["kind"] == "example":
        return node["label"]
    text = node.get("label") or node["id"]
    return text if len(text) <= 40 else text[:39] + "…"


def dot_source(nodes: list[dict], edges: list[dict]) -> str:
    """Write one depth's graph as DOT; nodes are named by index so ids never need DOT quoting.

    Args:
        nodes: Nodes shown at this depth.
        edges: Edges with both ends in `nodes`.

    Returns:
        DOT text whose edges carry their list index in `comment`, since dot may reorder them.
    """
    node_names = {node["id"]: f"n{index}" for index, node in enumerate(nodes)}
    lines = [
        "digraph {",
        "  graph [rankdir=LR, nodesep=0.25, ranksep=0.6];",
        '  node [shape=box, fixedsize=true, label=""];',
    ]
    for node in nodes:
        radius = KIND_RADIUS[node["kind"]]
        width = 2 * radius + 6 + len(layout_label(node)) * LABEL_CHAR_WIDTH
        height = max(2 * radius, 20)
        lines.append(
            f"  {node_names[node['id']]} [width={width / POINTS_PER_INCH:.4f}, height={height / POINTS_PER_INCH:.4f}];"
        )
    for index, edge in enumerate(edges):
        lines.append(f'  {node_names[edge["source"]]} -> {node_names[edge["target"]]} [comment="{index}"];')
    lines.append("}")
    return "\n".join(lines) + "\n"


def layout_from_dot(dot_json: dict, nodes: list[dict], edges: list[dict]) -> dict:
    """Turn dot's positions into page coordinates: circle centers and edge spline points, y flipped for SVG.

    Args:
        dot_json: `dot -Tjson` output for `dot_source(nodes, edges)`.
        nodes: Nodes in the order given to `dot_source`.
        edges: Edges in the order given to `dot_source`.

    Returns:
        {"nodes": {id: [x, y]}, "edges": {"source\\ttarget\\tkind": [[x, y], ...]}}.
    """
    positions: dict[str, list[float]] = {}
    for dot_node in dot_json.get("objects", []):
        node = nodes[int(dot_node["name"].removeprefix("n"))]
        center_x, center_y = (float(value) for value in dot_node["pos"].split(","))
        box_left = center_x - float(dot_node["width"]) * POINTS_PER_INCH / 2
        # The page draws the circle at the box's left end with the label trailing right
        positions[node["id"]] = [round(box_left + KIND_RADIUS[node["kind"]], 2), round(-center_y, 2)]
    routes: dict[str, list[list[float]]] = {}
    for dot_edge in dot_json.get("edges", []):
        edge = edges[int(dot_edge["comment"])]
        spline_points: list[list[float]] = []
        end_point: list[float] | None = None
        # pos is "[s,x,y] [e,x,y] p0 p1 p2 p3 ..."; the arrow start point is not drawn
        for token in dot_edge.get("pos", "").split():
            if token.startswith("s,"):
                continue
            point_x, point_y = (float(value) for value in token.removeprefix("e,").split(","))
            point = [round(point_x, 2), round(-point_y, 2)]
            if token.startswith("e,"):
                end_point = point
            else:
                spline_points.append(point)
        if end_point is not None:
            spline_points.append(end_point)
        routes[f"{edge['source']}\t{edge['target']}\t{edge['kind']}"] = spline_points
    return {"nodes": positions, "edges": routes}


def dot_run(sources: list[str]) -> list[dict]:
    """Lay out graphs with Graphviz dot; failures warn once on stderr so the page hides its layered view.

    Args:
        sources: DOT texts to lay out.

    Returns:
        Parsed `dot -Tjson` output per source; empty when dot is missing or any run fails.
    """
    dot = shutil.which("dot")
    if dot is None:
        print("warning: dot not found on PATH; concept map has no layered layout", file=sys.stderr)
        return []
    graphs: list[dict] = []
    for source in sources:
        try:
            completed = subprocess.run(  # noqa: S603  # argv list from which(), no shell
                [dot, "-Tjson"], input=source, check=True, capture_output=True, text=True
            )
            graphs.append(json.loads(completed.stdout))
        except subprocess.CalledProcessError as error:
            cause = (error.stderr or f"exit {error.returncode}").strip().splitlines()[-1:]
            print(f"warning: dot failed: {' '.join(cause)}", file=sys.stderr)
            return []
        except (OSError, json.JSONDecodeError) as error:
            print(f"warning: dot could not run: {error}", file=sys.stderr)
            return []
    return graphs


def graph_layouts(data: dict, runner: LayoutRunner) -> dict[str, dict]:
    """Pre-compute a layered layout per depth level so the page can switch to it without a layout engine.

    Args:
        data: Output of `extract`.
        runner: Lays out all depth graphs in one call.

    Returns:
        Depth ("1", "2", "3") to layout; empty when the runner returned nothing usable.
    """
    depth_graphs: list[tuple[str, list[dict], list[dict]]] = []
    for depth in (1, 2, 3):
        nodes = [node for node in data["nodes"] if KIND_DEPTH[node["kind"]] <= depth]
        included = {node["id"] for node in nodes}
        edges = [edge for edge in data["edges"] if edge["source"] in included and edge["target"] in included]
        depth_graphs.append((str(depth), nodes, edges))
    dot_graphs = runner([dot_source(nodes, edges) for _depth, nodes, edges in depth_graphs])
    if len(dot_graphs) != len(depth_graphs):
        return {}
    return {
        depth: layout_from_dot(dot_graph, nodes, edges)
        for (depth, nodes, edges), dot_graph in zip(depth_graphs, dot_graphs, strict=True)
    }


def page_html(data: dict, template: Path) -> str:
    """Inline map data into the template's placeholder line.

    Args:
        data: Output of `extract`.
        template: HTML file holding PLACEHOLDER on its own line.

    Returns:
        The page.

    Raises:
        ValueError: The template lacks exactly one placeholder line.
    """
    lines = template.read_text(encoding="utf-8").split("\n")
    placeholder_lines = [index for index, line in enumerate(lines) if line.strip() == PLACEHOLDER]
    if len(placeholder_lines) != 1:
        raise ValueError(f"{template}: expected one `{PLACEHOLDER}` line, found {len(placeholder_lines)}")
    # `</` inside a string would close the inline <script>; `<\/` is the same string to JSON
    lines[placeholder_lines[0]] = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    return "\n".join(lines)


def render(
    concept: str,
    output: Path | None = None,
    skills_dir: Path = SKILLS_DIR,
    template: Path | None = None,
    renderer: Renderer | None = None,
    layout_runner: LayoutRunner | None = None,
) -> int:
    """Write one concept's map page and print where it went.

    Args:
        concept: Top-level skill name.
        output: Page path; defaults to DEFAULT_OUTPUT_DIR/<concept>.html.
        skills_dir: Root of the harness skill tree.
        template: Page template; defaults to TEMPLATE_PATH, read at call time so tests can swap it.
        renderer: Mermaid drawer; defaults to `mmdc_render`, resolved at call time so tests never launch mmdc.
        layout_runner: Graphviz runner; defaults to `dot_run`, resolved at call time so tests never launch dot.

    Returns:
        0 on success, 1 for an unknown concept.
    """
    if "/" in concept or not (skills_dir / concept / "SKILL.md").is_file():
        print(f"error: unknown concept '{concept}'", file=sys.stderr)
        return 1
    output = output or DEFAULT_OUTPUT_DIR / f"{concept}.html"
    output.parent.mkdir(parents=True, exist_ok=True)
    data = extract(concept, skills_dir)
    data["diagrams"] = diagram_uris(data, renderer or mmdc_render, MERMAID_CACHE_DIR)
    layouts = graph_layouts(data, layout_runner or dot_run)
    if layouts:
        data["layouts"] = layouts
    output.write_text(page_html(data, template or TEMPLATE_PATH), encoding="utf-8")
    print(output)
    return 0


def render_all(
    output_dir: Path | None = None,
    skills_dir: Path = SKILLS_DIR,
    template: Path | None = None,
    renderer: Renderer | None = None,
    layout_runner: LayoutRunner | None = None,
) -> int:
    """Write a map for every concept that has nodes, plus an index page linking them.

    Args:
        output_dir: Folder for the pages; defaults to DEFAULT_OUTPUT_DIR.
        skills_dir: Root of the harness skill tree.
        template: Page template; defaults to TEMPLATE_PATH.
        renderer: Mermaid drawer; defaults to `mmdc_render`.
        layout_runner: Graphviz runner; defaults to `dot_run`.

    Returns:
        0 on success.
    """
    output_dir = output_dir or DEFAULT_OUTPUT_DIR
    names = [skill_name(path, skills_dir) for path in skill_files(skills_dir)]
    concepts = [name for name in names if "/" not in name and any(other.startswith(f"{name}/") for other in names)]
    index_items: list[str] = []
    for concept in concepts:
        data = extract(concept, skills_dir)
        data["diagrams"] = diagram_uris(data, renderer or mmdc_render, MERMAID_CACHE_DIR)
        layouts = graph_layouts(data, layout_runner or dot_run)
        if layouts:
            data["layouts"] = layouts
        output = output_dir / f"{concept}.html"
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(page_html(data, template or TEMPLATE_PATH), encoding="utf-8")
        print(output)
        kind_counts = {kind: sum(node["kind"] == kind for node in data["nodes"]) for kind in ("node", "rule")}
        description = next(node["description"] for node in data["nodes"] if node["kind"] == "concept")
        index_items.append(
            f'<li><a href="{html.escape(concept)}.html">{html.escape(concept)}</a>'
            f" ({kind_counts['node']} nodes, {kind_counts['rule']} rules): {html.escape(description)}</li>"
        )
    index = output_dir / "index.html"
    output_dir.mkdir(parents=True, exist_ok=True)
    index.write_text(
        '<!doctype html>\n<html><head><meta charset="utf-8"><title>Concept maps</title></head><body>\n'
        "<h1>Concept maps</h1>\n<ul>\n" + "\n".join(index_items) + "\n</ul>\n</body></html>\n",
        encoding="utf-8",
    )
    print(index)
    return 0
