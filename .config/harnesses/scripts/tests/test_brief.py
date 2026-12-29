"""Tests for llm_skills_network.brief: rule and example table parsing, axiom short forms, and the brief CLI."""

# ruff: noqa: S101  # pytest asserts are the test idiom
from __future__ import annotations

from pathlib import Path

import pytest
from llm_skills_network import brief
from llm_skills_network.cli import main

CONCEPT_SKILL = """---
name: alpha
description: The alpha concept - widgets built from gizmos
keywords: ["widget factory", "gizmo"]
---

# Alpha

Handoff: `next: done`. See [[alpha/one]].

<!-- prettier-ignore-start -->
| # | Axiom | Source | Hard cutoff (never) |
| --- | --- | --- | --- |
| AL1 | **Widgets only**: no gadgets anywhere | U | `make gadget` in prod |
| AL2 | **Gizmos first:** before anything else | U | Skipping gizmos |
| AL3 | Plain axiom with no bold lead and quite a lot of words to cut down here | E | Long text |
<!-- prettier-ignore-end -->

| Rule | In | Out | Source |
| ---- | -- | --- | ------ |
| AL9 | example in | example out | U |
"""

NODE_ONE = """---
name: alpha/one
description: First alpha node - assembles widgets
---

# One

Handoff: `next: done`. Back to [[alpha]], sibling [[alpha/two]], outside [[beta]].

| #   | Rule |
| --- | ---- |
| ON1 | **Assemble** widgets with exactly one, two, three, four, five, six, seven, eight gizmos |
| ON2 | Short rule |

| Rule | In | Out |
| ---- | -- | --- |
| ON3 | example | example |
"""

NODE_TWO = """---
name: alpha/two
description: Second alpha node - paints widgets
---

# Two

Handoff: `next: done`. See [[alpha]] and [[gamma]].

| #   | Rule |
| --- | ---- |
| TW1 | Paint before shipping |
"""

BETA_SKILL = """---
name: beta
description:
  The beta concept - all about the widget word in its description only
keywords:
  [
    "beta",
    "betamax",
  ]
---

# Beta

| # | Axiom | Source |
| --- | --- | --- |
| BE1 | **Beta axiom** text | U |
"""


NODE_DEEP = """---
name: alpha/one/deep
description: Deep alpha node - polishes assembled widgets
---

# Deep

| #   | Rule |
| --- | ---- |
| DE1 | Polish after assembly |
"""

NODE_LEAF = """---
name: alpha/gap/leaf
description: Leaf under a directory without its own SKILL.md
---

# Leaf

| #   | Rule |
| --- | ---- |
| LE1 | Leaf rule |
"""


@pytest.fixture
def skills_dir(tmp_path: Path) -> Path:
    """Two concepts, alpha nodes at three depths, and a leaf whose parent directory has no SKILL.md."""
    skill_texts = {
        "alpha": CONCEPT_SKILL,
        "alpha/one": NODE_ONE,
        "alpha/two": NODE_TWO,
        "alpha/one/deep": NODE_DEEP,
        "alpha/gap/leaf": NODE_LEAF,
        "beta": BETA_SKILL,
        "gamma": "---\nname: gamma\ndescription: gamma\n---\n",
    }
    for name, text in skill_texts.items():
        (tmp_path / name).mkdir(parents=True)
        (tmp_path / name / "SKILL.md").write_text(text, encoding="utf-8")
    return tmp_path


def test_rule_table_skips_example_tables() -> None:
    """Example tables share the row-id shape but are not rules."""
    rows = brief.rule_rows(NODE_ONE)
    assert [row.rule_id for row in rows] == ["ON1", "ON2"]


def test_axiom_short_forms() -> None:
    """The bold lead is the axiom's name; without one, the cell is truncated."""
    axiom_lines = [brief.axiom_line(row) for row in brief.rule_rows(CONCEPT_SKILL)]
    assert axiom_lines[0] == "  AL1  Widgets only  | never: `make gadget` in prod"
    assert axiom_lines[1] == "  AL2  Gizmos first  | never: Skipping gizmos"
    assert axiom_lines[2] == "  AL3  Plain axiom with no bold lead and quite a lot of words ...  | never: Long text"


def test_axiom_without_cutoff_column_has_no_never() -> None:
    """A concept without a Hard cutoff column has nothing to append."""
    axiom_lines = [brief.axiom_line(row) for row in brief.rule_rows(BETA_SKILL)]
    assert axiom_lines == ["  BE1  Beta axiom"]


def test_node_rule_first_twelve_words_without_bold() -> None:
    """Node rules are a checklist, so they keep their wording but not emphasis."""
    rule_lines = [f"  {row.rule_id}  {brief.first_words(row.text)}" for row in brief.rule_rows(NODE_ONE)]
    assert rule_lines[0].startswith(
        "  ON1  Assemble widgets with exactly one, two, three, four, five, six, seven, eight"
    )
    assert "**" not in rule_lines[0]
    assert "gizmos" not in rule_lines[0]
    assert rule_lines[1] == "  ON2  Short rule"


def test_two_nodes_of_one_concept(skills_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Shared concept context appears once however many of its nodes are briefed."""
    assert brief.brief(["alpha/one", "alpha/two"], skills_dir) == 0
    output = capsys.readouterr().out
    assert f"read:    {skills_dir}/alpha/one/SKILL.md" in output
    assert f"read:    {skills_dir}/alpha/two/SKILL.md" in output
    assert output.count(f"concept: {skills_dir}/alpha/SKILL.md") == 1
    assert output.count("AL1") == 1
    assert "ON1" in output and "TW1" in output
    assert "AL9" not in output and "ON3" not in output
    links_line = next(line for line in output.splitlines() if line.startswith("links:"))
    assert links_line.split()[1:] == ["beta", "gamma"]


def test_display_path_resolves_from_any_working_directory(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """A subagent in another repo must open the path as printed; `~` keeps the user's name out of briefs."""
    monkeypatch.setenv("HOME", str(tmp_path))
    assert brief.display_path(tmp_path / "skills" / "conda" / "SKILL.md") == "~/skills/conda/SKILL.md"
    assert brief.display_path(Path("/opt/skills/x/SKILL.md")) == "/opt/skills/x/SKILL.md"


def test_top_level_node_prints_axioms_only(skills_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A concept has axioms, not node rules."""
    assert brief.brief(["alpha"], skills_dir) == 0
    output = capsys.readouterr().out
    assert "AL1" in output
    assert "node rules" not in output
    assert "ON1" not in output


def test_deep_node_briefs_every_ancestor_as_concept(skills_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A third-level node inherits its parent node's rules as axioms, not only the top concept's."""
    assert brief.brief(["alpha/one/deep"], skills_dir) == 0
    output = capsys.readouterr().out
    concept_lines = [line for line in output.splitlines() if line.startswith("concept:")]
    assert concept_lines == [f"concept: {skills_dir}/alpha/SKILL.md", f"concept: {skills_dir}/alpha/one/SKILL.md"]
    axioms = output.split("axioms:")[1].split("node rules")[0]
    assert "AL1" in axioms and "ON1" in axioms
    assert "DE1" in output.split("node rules")[1]


def test_ancestor_briefed_as_node_stays_out_of_axioms(skills_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A node the subagent reads in full lists its rules once, as node rules."""
    assert brief.brief(["alpha/one", "alpha/one/deep"], skills_dir) == 0
    output = capsys.readouterr().out
    assert f"concept: {skills_dir}/alpha/one/SKILL.md" not in output
    assert output.count(f"concept: {skills_dir}/alpha/SKILL.md") == 1
    assert output.count("ON1") == 1
    assert "ON1" in output.split("node rules")[1]


def test_ancestor_without_skill_file_is_skipped(skills_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Directories that only group nodes carry no axioms to print."""
    assert brief.brief(["alpha/gap/leaf"], skills_dir) == 0
    output = capsys.readouterr().out
    concept_lines = [line for line in output.splitlines() if line.startswith("concept:")]
    assert concept_lines == [f"concept: {skills_dir}/alpha/SKILL.md"]


def test_unknown_node_exits_one(skills_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A typo must fail loudly rather than produce an empty brief."""
    assert brief.brief(["alpha/missing"], skills_dir) == 1
    assert "error: unknown skill 'alpha/missing'" in capsys.readouterr().err


def test_prime_keyword_phrase_beats_description_word(skills_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Authored keywords are a stronger routing signal than description prose."""
    assert brief.prime("build a widget factory", 1, skills_dir) == 0
    output = capsys.readouterr().out
    assert output.splitlines()[0] == "alpha: The alpha concept - widgets built from gizmos"
    assert "beta" not in output


def test_prime_lists_top_level_with_nodes_under_concept(skills_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Nodes appear only under their concept, never as candidates."""
    assert brief.prime("widget factory assembles", 3, skills_dir) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[:5] == [
        "alpha: The alpha concept - widgets built from gizmos",
        "  alpha/gap/leaf: Leaf under a directory without its own SKILL.md",
        "  alpha/one: First alpha node - assembles widgets",
        "  alpha/one/deep: Deep alpha node - polishes assembled widgets",
        "  alpha/two: Second alpha node - paints widgets",
    ]
    assert not any(line.startswith("alpha/") for line in lines)


def test_prime_reads_multiline_frontmatter(skills_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Real skills fold descriptions and keyword lists across lines."""
    assert brief.prime("betamax", 3, skills_dir) == 0
    assert capsys.readouterr().out.splitlines()[0].startswith("beta: The beta concept")


def test_prime_no_match_exits_one(skills_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """An orchestrator needs a distinct signal when no concept fits."""
    assert brief.prime("zz unrelated quux", 3, skills_dir) == 1
    assert capsys.readouterr().out.strip() == "no match"


def test_prime_ignores_stop_words(skills_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """'the', 'and', 'all' sit in nearly every description, so matching them primes the wrong area."""
    assert brief.prime("all the things and stuff", 3, skills_dir) == 1
    assert capsys.readouterr().out.strip() == "no match"


def test_prime_drops_concepts_far_below_the_top(skills_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A one-word description overlap next to a strong keyword match is noise the orchestrator pays tokens for."""
    assert brief.prime("widget factory gizmo", 3, skills_dir) == 0
    output = capsys.readouterr().out
    assert output.startswith("alpha:")
    assert "beta" not in output


def test_cli_brief_unknown_exits_one(capsys: pytest.CaptureFixture[str]) -> None:
    """The CLI must propagate the exit code."""
    assert main(["brief", "no-such-skill/at-all"]) == 1


def test_smoke_real_tree_conda_packaging(capsys: pytest.CaptureFixture[str]) -> None:
    """Guards the parser against the real table layouts."""
    assert main(["brief", "conda/packaging"]) == 0
    output = capsys.readouterr().out
    for rule_number in range(1, 8):
        assert f"  CO{rule_number}  " in output
    for rule_number in range(1, 7):
        assert f"  PK{rule_number}  " in output


def test_smoke_real_tree_writing_prose(capsys: pytest.CaptureFixture[str]) -> None:
    """Guards the parser against the real table layouts."""
    assert main(["brief", "writing/prose"]) == 0
    output = capsys.readouterr().out
    for rule_number in range(1, 10):
        assert f"  W{rule_number}  " in output
