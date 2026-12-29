"""Tests for concept_map: extracting a concept's nodes, rules and examples, and rendering its HTML map."""

# ruff: noqa: S101  # pytest asserts are the test idiom
from __future__ import annotations

import base64
import json
import re
import shutil
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from llm_skills_network import concept_map
from llm_skills_network.cli import main
from llm_skills_network.common import SKILLS_DIR
from llm_skills_network.concept_map import dot_run, mmdc_render

PLACEHOLDER = "/*__CONCEPT_DATA__*/null"

CONCEPT_SKILL = """---
name: alpha
description: The alpha concept
keywords: ["widget", "gizmo"]
---

# Alpha

Handoff: `next: done`. See [[alpha/one]] and outside [[beta]].

| # | Axiom | Source | Hard cutoff (never) |
| --- | --- | --- | --- |
| AL1 | **Widgets only**: no gadgets </script> anywhere | U | `make gadget` |
| AL2 | Gizmos first | E | Skipping gizmos |

| Rule | In | Out | Source |
| ---- | -- | --- | ------ |
| AL1 | widget in | gadget out | U |
| AL1 | second in | second out | E |
| ZZ9 | orphan in | orphan out | U |
"""

NODE_ONE = """---
name: alpha/one
description: First alpha node
---

# One

Handoff: `next: done`. Back to [[alpha]]. Every alpha axiom (AL1) binds; A1 is not a rule here.

| #   | Rule |
| --- | ---- |
| ON1 | Assemble widgets, honoring AL2 |

```text
AL1 inside a fence is ignored, and so is ON1
```

Details: [the recipe](references/recipe.md).
"""

RECIPE = "# Recipe\n\nSee AL2 for the order.\n"

MERMAID_SOURCE = "graph LR\n  widget --> gadget"
MERMAID_RECIPE = f"# Recipe\n\n```mermaid \n{MERMAID_SOURCE}\n```\n\n```text\nnot a diagram\n```\n"


@dataclass
class FakeRenderer:
    """Records each call and returns a recognizable SVG per theme and source."""

    calls: list[tuple[list[str], str]] = field(default_factory=list)

    def __call__(self, sources: list[str], theme: str) -> dict[str, str]:
        """Stand in for `mmdc_render`.

        Args:
            sources: Mermaid sources to draw.
            theme: mmdc theme name.

        Returns:
            Source to fake SVG text.
        """
        self.calls.append((list(sources), theme))
        return {source: f"<svg>{theme}:{source}</svg>" for source in sources}


@pytest.fixture(autouse=True)
def fake_renderer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FakeRenderer:
    """Keep every test, including CLI and real-tree smoke tests, off mmdc, dot, and the user's cache."""
    renderer = FakeRenderer()
    monkeypatch.setattr(concept_map, "mmdc_render", renderer)
    monkeypatch.setattr(concept_map, "dot_run", lambda _sources: [])
    monkeypatch.setattr(concept_map, "MERMAID_CACHE_DIR", tmp_path / "mermaid-cache")
    return renderer


@pytest.fixture
def skills_dir(tmp_path: Path) -> Path:
    """One concept, one node with a reference and a script, and an external skill."""
    root = tmp_path / "skills"
    skill_texts = {
        "alpha": CONCEPT_SKILL,
        "alpha/one": NODE_ONE,
        "beta": "---\nname: beta\ndescription: The beta concept\n---\n",
    }
    for name, text in skill_texts.items():
        (root / name).mkdir(parents=True)
        (root / name / "SKILL.md").write_text(text, encoding="utf-8")
    (root / "alpha/one/references").mkdir()
    (root / "alpha/one/references/recipe.md").write_text(RECIPE, encoding="utf-8")
    (root / "alpha/one/scripts").mkdir()
    (root / "alpha/one/scripts/run.sh").write_text("echo AL1\n", encoding="utf-8")
    return root


@pytest.fixture
def template(tmp_path: Path) -> Path:
    """Stand-in for the real template: only the placeholder line matters."""
    template_path = tmp_path / "template.html"
    template_path.write_text(f"<html><script>\nconst data =\n{PLACEHOLDER}\n;</script></html>\n", encoding="utf-8")
    return template_path


def edges_by_kind(data: dict) -> defaultdict[str, set[tuple[str, str]]]:
    """Group edges so each assertion names only the kind it checks.

    Args:
        data: Output of `concept_map.extract`.

    Returns:
        Edge kind to (source, target) pairs; unknown kinds read as empty.
    """
    grouped: defaultdict[str, set[tuple[str, str]]] = defaultdict(set)
    for edge in data["edges"]:
        grouped[edge["kind"]].add((edge["source"], edge["target"]))
    return grouped


def test_kinds_and_ids(skills_dir: Path) -> None:
    """Every node kind appears with its id scheme and parent."""
    data = concept_map.extract("alpha", skills_dir)
    edges = edges_by_kind(data)
    assert data["concept"] == "alpha"
    nodes = {node["id"]: node for node in data["nodes"]}
    expected_kinds = {
        "alpha": "concept",
        "alpha/one": "node",
        "rule:AL1": "rule",
        "rule:AL2": "rule",
        "rule:ON1": "rule",
        "example:AL1:0": "example",
        "example:AL1:1": "example",
        "example:ZZ9:0": "example",
        "ref:alpha/one/references/recipe.md": "reference",
        "file:alpha/one/scripts/run.sh": "file",
        "ext:beta": "external",
    }
    assert {node_id: node["kind"] for node_id, node in nodes.items()} == expected_kinds

    concept = nodes["alpha"]
    assert concept["parent"] is None
    assert concept["keywords"] == ["widget", "gizmo"]
    assert concept["body"].startswith("# Alpha")
    assert concept["href"] == (skills_dir / "alpha/SKILL.md").resolve().as_uri()
    assert nodes["alpha/one"]["parent"] == "alpha"
    assert nodes["alpha/one"]["description"] == "First alpha node"

    axiom = nodes["rule:AL1"]
    assert axiom["parent"] == "alpha"
    assert axiom["short"] == "Widgets only"
    assert axiom["source"] == "U"
    assert axiom["cutoff"] == "`make gadget`"
    assert nodes["rule:ON1"]["parent"] == "alpha/one"
    assert nodes["rule:ON1"]["source"] is None

    reference = nodes["ref:alpha/one/references/recipe.md"]
    assert reference["parent"] == "alpha/one"
    assert reference["body"] == RECIPE
    assert reference["href"].startswith("file://")
    script = nodes["file:alpha/one/scripts/run.sh"]
    assert script["parent"] == "alpha/one"
    assert "body" not in script
    assert "href" in script
    assert nodes["ext:beta"]["description"] == "The beta concept"
    assert "href" in nodes["ext:beta"]

    assert edges["routes"] == {("alpha", "alpha/one")}
    assert edges["links"] == {("alpha/one", "alpha")}
    assert edges["defines"] == {("alpha", "rule:AL1"), ("alpha", "rule:AL2"), ("alpha/one", "rule:ON1")}
    assert edges["references"] == {
        ("alpha/one", "ref:alpha/one/references/recipe.md"),
        ("alpha/one", "file:alpha/one/scripts/run.sh"),
    }
    assert edges["external"] == {("alpha", "ext:beta")}


def test_cites(skills_dir: Path) -> None:
    """Only IDs defined in the concept count, outside fenced code, never from the definer."""
    data = concept_map.extract("alpha", skills_dir)
    edges = edges_by_kind(data)
    cites = edges["cites"]
    assert ("alpha/one", "rule:AL1") in cites
    assert ("rule:ON1", "rule:AL2") in cites
    assert ("ref:alpha/one/references/recipe.md", "rule:AL2") in cites
    # ON1 only appears in alpha/one's own table and a fence
    assert ("alpha/one", "rule:ON1") not in cites
    # the concept's example table repeats its own AL1
    assert not any(source == "alpha" for source, _target in cites)
    assert not any(target == "rule:A1" for _source, target in cites)
    assert len([edge for edge in data["edges"] if edge["kind"] == "cites"]) == len(cites)


def test_examples_attach_to_rules(skills_dir: Path) -> None:
    """A known ID's example hangs off its rule; an unknown ID's hangs off the skill."""
    data = concept_map.extract("alpha", skills_dir)
    edges = edges_by_kind(data)
    nodes = {node["id"]: node for node in data["nodes"]}
    example = nodes["example:AL1:0"]
    assert example["parent"] == "rule:AL1"
    assert example["rule"] == "AL1"
    assert example["cells"] == [["In", "widget in"], ["Out", "gadget out"], ["Source", "U"]]
    assert nodes["example:ZZ9:0"]["parent"] == "alpha"
    illustrates = edges["illustrates"]
    assert illustrates == {("example:AL1:0", "rule:AL1"), ("example:AL1:1", "rule:AL1")}


def test_render_escapes_script_close(skills_dir: Path, template: Path, tmp_path: Path) -> None:
    """A body holding `</script>` must not end the page's script early."""
    output = tmp_path / "out" / "alpha.html"
    assert concept_map.render("alpha", output, skills_dir, template) == 0
    page = output.read_text(encoding="utf-8")
    assert PLACEHOLDER not in page
    assert page.count('"concept": "alpha"') == 1
    assert page.count("</script>") == 1
    payload = page.split("const data =\n", 1)[1].split("\n;</script>", 1)[0]
    assert json.loads(payload)["concept"] == "alpha"


def test_render_unknown_concept_exits_one(skills_dir: Path, template: Path, tmp_path: Path) -> None:
    """A typo must fail loudly rather than write an empty map."""
    assert concept_map.render("nope", tmp_path / "nope.html", skills_dir, template) == 1


def test_render_all_writes_index(skills_dir: Path, template: Path, tmp_path: Path) -> None:
    """Only concepts with nodes get maps; the index links each."""
    output_dir = tmp_path / "maps"
    assert concept_map.render_all(output_dir, skills_dir, template) == 0
    assert (output_dir / "alpha.html").is_file()
    assert not (output_dir / "beta.html").exists()
    index = (output_dir / "index.html").read_text(encoding="utf-8")
    assert 'href="alpha.html"' in index
    assert "The alpha concept" in index
    assert "1 nodes, 3 rules" in index


def test_smoke_real_tree_conda() -> None:
    """Guards the extractor against the real table layouts."""
    data = concept_map.extract("conda", SKILLS_DIR)
    edges = edges_by_kind(data)
    rule_ids = {node["id"] for node in data["nodes"] if node["kind"] == "rule"}
    expected = {f"rule:CO{number}" for number in range(1, 8)}
    expected |= {f"rule:PK{number}" for number in range(1, 7)}
    expected |= {"rule:EN1", "rule:EN2"}
    assert expected <= rule_ids
    assert ("conda/packaging", "rule:CO1") in edges["cites"]


def test_smoke_real_tree_writing_renders(template: Path, tmp_path: Path) -> None:
    """The largest concept renders end to end."""
    assert concept_map.render("writing", tmp_path / "writing.html", SKILLS_DIR, template) == 0


def test_cli_concept_map(skills_dir: Path, template: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The CLI forwards concept and output."""
    monkeypatch.setattr(concept_map, "TEMPLATE_PATH", template)
    output = tmp_path / "cli.html"
    assert main(["build", "--concept-map", "conda", "--output", str(output)]) == 0
    assert output.is_file()


def page_diagrams(page: Path) -> dict:
    """Pull the inlined diagrams back out of a written page.

    Args:
        page: Output of `concept_map.render`.

    Returns:
        The page data's `diagrams` mapping.
    """
    payload = page.read_text(encoding="utf-8").split("const data =\n", 1)[1].split("\n;</script>", 1)[0]
    return json.loads(payload)["diagrams"]


def decoded(uri: str) -> str:
    """Read back an SVG data URI so assertions compare SVG text.

    Args:
        uri: `data:image/svg+xml;base64,...` URI.

    Returns:
        The SVG text.
    """
    prefix = "data:image/svg+xml;base64,"
    assert uri.startswith(prefix)
    return base64.b64decode(uri.removeprefix(prefix)).decode()


def test_mermaid_sources_match_template_split() -> None:
    """Only mermaid openers count; the body is the inner lines, unterminated fences run to the end."""
    text = "```mermaid\na\nb\n```\n```python\nx\n```\n```mermaid\nlast"
    assert concept_map.mermaid_sources(text) == ["a\nb", "last"]
    assert concept_map.mermaid_sources("```mermaidx\na\n```") == []


def test_render_embeds_diagrams(skills_dir: Path, template: Path, tmp_path: Path, fake_renderer: FakeRenderer) -> None:
    """Each theme is one batched renderer call; the page carries both data URIs per source."""
    (skills_dir / "alpha/one/references/recipe.md").write_text(MERMAID_RECIPE, encoding="utf-8")
    output = tmp_path / "alpha.html"
    assert concept_map.render("alpha", output, skills_dir, template, fake_renderer) == 0
    assert fake_renderer.calls == [([MERMAID_SOURCE], "default"), ([MERMAID_SOURCE], "dark")]
    diagrams = page_diagrams(output)
    assert set(diagrams) == {MERMAID_SOURCE}
    assert decoded(diagrams[MERMAID_SOURCE]["light"]) == f"<svg>default:{MERMAID_SOURCE}</svg>"
    assert decoded(diagrams[MERMAID_SOURCE]["dark"]) == f"<svg>dark:{MERMAID_SOURCE}</svg>"


def test_cache_hit_skips_renderer(
    skills_dir: Path, template: Path, tmp_path: Path, fake_renderer: FakeRenderer
) -> None:
    """A second build reads cached SVGs instead of drawing again."""
    (skills_dir / "alpha/one/references/recipe.md").write_text(MERMAID_RECIPE, encoding="utf-8")
    assert concept_map.render("alpha", tmp_path / "first.html", skills_dir, template, fake_renderer) == 0
    cached = sorted((tmp_path / "mermaid-cache").glob("*.svg"))
    assert len(cached) == 2
    fake_renderer.calls.clear()
    assert concept_map.render("alpha", tmp_path / "second.html", skills_dir, template, fake_renderer) == 0
    assert fake_renderer.calls == []
    assert page_diagrams(tmp_path / "second.html") == page_diagrams(tmp_path / "first.html") != {}


def test_partial_render_omits_diagram(tmp_path: Path) -> None:
    """A source drawn in only one theme is left out, so the page falls back to its code block."""

    def light_only(sources: list[str], theme: str) -> dict[str, str]:
        """Draw only the light theme.

        Args:
            sources: Mermaid sources to draw.
            theme: mmdc theme name.

        Returns:
            Source to SVG text for `default`, nothing for `dark`.
        """
        return {source: "<svg/>" for source in sources} if theme == "default" else {}

    data = {"nodes": [{"body": f"```mermaid\n{MERMAID_SOURCE}\n```"}]}
    assert concept_map.diagram_uris(data, light_only, tmp_path / "cache") == {}


def test_missing_mmdc_warns(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """No mmdc on PATH names the cause and draws nothing."""
    monkeypatch.setattr(concept_map.shutil, "which", lambda _name: None)
    assert mmdc_render([MERMAID_SOURCE], "default") == {}
    assert "mmdc not found" in capsys.readouterr().err


def mmdc_environment(
    monkeypatch: pytest.MonkeyPatch, on_path: dict[str, str], app_paths: tuple[Path, ...]
) -> dict[str, str]:
    """Run `mmdc_render` against a fake machine and return the environment it hands to mmdc.

    Args:
        monkeypatch: Fixture that fakes PATH lookups and the subprocess call.
        on_path: Executable name to path for everything `shutil.which` should find besides mmdc.
        app_paths: Browser app bundle executables the fake machine has.

    Returns:
        The `env` passed to `subprocess.run`.
    """
    found = {"mmdc": "/opt/bin/mmdc", **on_path}
    monkeypatch.setattr(concept_map.shutil, "which", found.get)
    monkeypatch.setattr(concept_map, "BROWSER_APP_PATHS", app_paths)
    captured: dict[str, dict[str, str]] = {}

    def fake_run(command: list[str], env: dict[str, str], **_kwargs: object) -> None:
        """Record the environment, then fail so mmdc_render returns without reading SVGs.

        Args:
            command: mmdc argv.
            env: Environment mmdc would run with; recorded.
            **_kwargs: Other subprocess.run keyword arguments, ignored.

        Raises:
            CalledProcessError: Always, to stop the render.
        """
        captured["env"] = env
        raise concept_map.subprocess.CalledProcessError(1, command, stderr="stop after capture")

    monkeypatch.setattr(concept_map.subprocess, "run", fake_run)
    mmdc_render([MERMAID_SOURCE], "default")
    return captured["env"]


def test_mmdc_without_system_browser_uses_puppeteer_bundle(monkeypatch: pytest.MonkeyPatch) -> None:
    """macOS without Chrome: no forced Linux path, so puppeteer falls back to its own downloaded browser."""
    monkeypatch.delenv("PUPPETEER_EXECUTABLE_PATH", raising=False)
    environment = mmdc_environment(monkeypatch, {}, (Path("/nonexistent/Chrome"),))
    assert "PUPPETEER_EXECUTABLE_PATH" not in environment


def test_mmdc_uses_macos_chrome_app(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """macOS with Chrome.app: its bundle executable drives mmdc."""
    monkeypatch.delenv("PUPPETEER_EXECUTABLE_PATH", raising=False)
    chrome = tmp_path / "Google Chrome"
    chrome.write_text("")
    environment = mmdc_environment(monkeypatch, {}, (chrome,))
    assert environment["PUPPETEER_EXECUTABLE_PATH"] == str(chrome)


def test_mmdc_uses_chromium_on_path(monkeypatch: pytest.MonkeyPatch) -> None:
    """Linux: chromium on PATH drives mmdc, wherever the distro installs it."""
    monkeypatch.delenv("PUPPETEER_EXECUTABLE_PATH", raising=False)
    environment = mmdc_environment(monkeypatch, {"chromium": "/usr/local/bin/chromium"}, ())
    assert environment["PUPPETEER_EXECUTABLE_PATH"] == "/usr/local/bin/chromium"


def test_mmdc_keeps_user_browser(monkeypatch: pytest.MonkeyPatch) -> None:
    """An explicit PUPPETEER_EXECUTABLE_PATH always wins over detection."""
    monkeypatch.setenv("PUPPETEER_EXECUTABLE_PATH", "/custom/browser")
    environment = mmdc_environment(monkeypatch, {"chromium": "/usr/bin/chromium"}, ())
    assert environment["PUPPETEER_EXECUTABLE_PATH"] == "/custom/browser"


DOT_NODE_RE = re.compile(r"^\s*(n\d+) \[width=([\d.]+),")
DOT_EDGE_RE = re.compile(r'^\s*n\d+ -> n\d+ \[comment="(\d+)"\]')


def fake_dot(sources: list[str]) -> list[dict]:
    """Stand in for `dot_run`: every node on one row, every edge the same short spline.

    Args:
        sources: DOT texts from `concept_map.dot_source`.

    Returns:
        Minimal `dot -Tjson` graphs echoing each source's nodes and edges.
    """
    graphs = []
    for source in sources:
        node_matches = [match for line in source.splitlines() if (match := DOT_NODE_RE.match(line))]
        edge_matches = [match for line in source.splitlines() if (match := DOT_EDGE_RE.match(line))]
        objects = [
            {"name": match[1], "pos": f"{100 * index},50", "width": match[2]}
            for index, match in enumerate(node_matches)
        ]
        edges = [{"comment": match[1], "pos": "e,9,10 1,2 3,4 5,6 7,8"} for match in edge_matches]
        graphs.append({"objects": objects, "edges": edges})
    return graphs


def test_layout_depths_add_kinds(skills_dir: Path) -> None:
    """Each depth adds its kinds; edges appear only once both ends are shown."""
    data = concept_map.extract("alpha", skills_dir)
    layouts = concept_map.graph_layouts(data, fake_dot)
    assert set(layouts) == {"1", "2", "3"}
    for depth, layout in layouts.items():
        expected = {node["id"] for node in data["nodes"] if concept_map.KIND_DEPTH[node["kind"]] <= int(depth)}
        assert set(layout["nodes"]) == expected
        for edge_key in layout["edges"]:
            source, target, _kind = edge_key.split("\t")
            assert {source, target} <= expected
    assert set(layouts["1"]["nodes"]) == {"alpha", "alpha/one", "ext:beta"}
    assert "example:AL1:0" in layouts["3"]["nodes"]
    assert "example:AL1:0" not in layouts["2"]["nodes"]


def test_layout_edge_keys(skills_dir: Path) -> None:
    """Keys are source, target, kind joined by tabs, so parallel edges of different kinds stay apart."""
    layouts = concept_map.graph_layouts(concept_map.extract("alpha", skills_dir), fake_dot)
    assert "alpha\talpha/one\troutes" in layouts["1"]["edges"]
    assert "alpha\trule:AL1\tdefines" in layouts["2"]["edges"]
    assert "example:AL1:0\trule:AL1\tillustrates" in layouts["3"]["edges"]


def test_layout_flips_y_and_offsets_to_circle() -> None:
    """Node x is the circle center at the box's left end; every y is negated; the arrow end point comes last."""
    nodes = [{"id": "a:b/c", "kind": "rule"}, {"id": "d", "kind": "concept"}]
    edges = [{"source": "a:b/c", "target": "d", "kind": "cites"}]
    dot_json = {
        "objects": [
            {"name": "n0", "pos": "100,40", "width": "1"},
            {"name": "n1", "pos": "300,80", "width": "2"},
        ],
        "edges": [{"comment": "0", "pos": "s,1,1 e,250,-80 110,40 150,50 200,70 240,80"}],
    }
    layout = concept_map.layout_from_dot(dot_json, nodes, edges)
    assert layout["nodes"] == {"a:b/c": [100 - 36 + 9, -40], "d": [300 - 72 + 22, -80]}
    assert layout["edges"] == {"a:b/c\td\tcites": [[110, -40], [150, -50], [200, -70], [240, -80], [250, 80]]}


def test_dot_source_sizes_boxes_for_labels() -> None:
    """Box width covers circle, gap, and label text, so dot spaces nodes as the page draws them."""
    node = {"id": "rule:AL1", "kind": "rule", "short": "x" * 50}
    label = concept_map.layout_label(node)
    assert label == "AL1  " + "x" * 33 + "…"
    width_inches = (2 * 9 + 6 + len(label) * 7.5) / 72
    assert f"n0 [width={width_inches:.4f}, height={20 / 72:.4f}];" in concept_map.dot_source([node], [])


def test_render_omits_layouts_without_dot(skills_dir: Path, template: Path, tmp_path: Path) -> None:
    """No layouts key means the page hides its Layered button; a working runner fills it."""
    output = tmp_path / "alpha.html"

    def page_data() -> dict:
        """Read the inlined map data back from the page.

        Returns:
            The data object the template receives.
        """
        page = output.read_text(encoding="utf-8")
        return json.loads(page.split("const data =\n", 1)[1].split("\n;</script>", 1)[0])

    assert concept_map.render("alpha", output, skills_dir, template, layout_runner=lambda _sources: []) == 0
    assert "layouts" not in page_data()
    assert concept_map.render("alpha", output, skills_dir, template, layout_runner=fake_dot) == 0
    assert set(page_data()["layouts"]) == {"1", "2", "3"}


def test_missing_dot_warns(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """No dot on PATH names the cause once and lays out nothing."""
    monkeypatch.setattr(concept_map.shutil, "which", lambda _name: None)
    assert dot_run(["digraph { a }", "digraph { b }"]) == []
    assert capsys.readouterr().err.count("dot not found") == 1


@pytest.mark.skipif(shutil.which("dot") is None, reason="Graphviz dot not installed")
def test_real_dot_lays_out_every_node(skills_dir: Path) -> None:
    """Real dot output parses into a position for every node and a route for every edge."""
    data = concept_map.extract("alpha", skills_dir)
    layouts = concept_map.graph_layouts(data, dot_run)
    deepest = layouts["3"]
    assert set(deepest["nodes"]) == {node["id"] for node in data["nodes"]}
    assert len(deepest["edges"]) == len(data["edges"])
    assert all(len(points) >= 4 for points in deepest["edges"].values())
    assert all(node_y <= 0 for _node_x, node_y in deepest["nodes"].values())
