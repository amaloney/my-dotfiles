# ruff: noqa: S101  # pytest asserts are the test idiom
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

import pytest
from llm_skills_network import concept_map
from llm_skills_network.cli import main
from llm_skills_network.common import SKILLS_DIR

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
