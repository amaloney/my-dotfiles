"""Point an orchestrator at a concept (prime), then brief a subagent on chosen nodes (brief).

Stdlib-only like graph.py: both run before any model or vector index loads, so they must stay cheap.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path

from llm_skills_network.common import SKILLS_DIR, mentioned_in, skill_edges, skill_files, skill_name
from llm_skills_network.graph import concept_adjacency

FRONTMATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.DOTALL)
RULE_ID_RE = re.compile(r"[A-Z]{1,2}\d+")
BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
CELL_SPLIT_RE = re.compile(r"(?<!\\)\|")
TABLE_SEPARATOR_RE = re.compile(r"^\|[\s:|-]+\|$")
WORD_RE = re.compile(r"[\w+#.-]+")
MIN_WORD_LENGTH = 3
# Three-letter-plus function words that appear in most descriptions and asks
STOP_WORDS = frozenset(
    [
        "all",
        "and",
        "any",
        "are",
        "but",
        "can",
        "for",
        "from",
        "has",
        "have",
        "how",
        "into",
        "its",
        "not",
        "now",
        "one",
        "only",
        "per",
        "that",
        "the",
        "their",
        "them",
        "then",
        "there",
        "these",
        "this",
        "those",
        "use",
        "using",
        "via",
        "was",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "will",
        "with",
        "without",
        "you",
        "your",
    ]
)
# Concepts scoring under this share of the best score are chance overlap, not a second area to look at
MIN_SHARE_OF_TOP_SCORE = 0.5
SHORT_FORM_WORDS = 12


@dataclass
class RuleRow:
    """One row of a skill rule table: rule id, rule text, optional hard cutoff and source."""

    rule_id: str
    text: str
    hard_cutoff: str | None
    source: str | None = None


@dataclass
class ExampleRow:
    """One row of a skill example table: the rule id and its (column header, cell) pairs."""

    rule_id: str
    cells: list[tuple[str, str]]


def display_path(path: Path) -> str:
    """Print a skill path a subagent can open from any working directory.

    Args:
        path: An absolute skill file path.

    Returns:
        The path with the home directory as `~`, which also keeps the user's name out of briefs; absolute otherwise.
    """
    home = Path.home()
    if path.is_relative_to(home):
        return f"~/{path.relative_to(home)}"
    return str(path)


def frontmatter_fields(text: str) -> dict[str, str]:
    """Flatten top-level frontmatter keys to single-line strings.

    Real skills fold `description` and flow-style `keywords` lists across indented lines, so continuation lines join
    their key; a YAML library would be the only non-stdlib dependency.

    Args:
        text: A SKILL.md file.

    Returns:
        Key to space-joined value.
    """
    match = FRONTMATTER_RE.match(text)
    if not match:
        return {}
    fields: dict[str, list[str]] = {}
    current_key = None
    for line in match.group(1).splitlines():
        key_match = re.match(r"^([\w-]+):\s*(.*)$", line)
        if key_match:
            current_key = key_match.group(1)
            fields[current_key] = [key_match.group(2)]
        elif current_key is not None:
            fields[current_key].append(line.strip())
    return {key: " ".join(part for part in parts if part) for key, parts in fields.items()}


def keyword_list(raw: str) -> list[str]:
    """Split a flow (`[a, "b"]`) or block (`- a`) keyword value.

    Args:
        raw: The flattened `keywords` value.

    Returns:
        Lowercased keywords.
    """
    items = re.split(r",|\s-\s", raw.strip().strip("[]").lstrip("- "))
    return [item.strip().strip("'\"").lower() for item in items if item.strip().strip("'\"")]


def content_words(text: str) -> set[str]:
    """Words that carry meaning; short words and stop words match everything.

    Args:
        text: Any text.

    Returns:
        Lowercased words of at least MIN_WORD_LENGTH characters, minus STOP_WORDS.
    """
    words = (word.strip(".-") for word in WORD_RE.findall(text.lower()))
    return {word for word in words if len(word) >= MIN_WORD_LENGTH and word not in STOP_WORDS}


def relevance(ask: str, fields: dict[str, str]) -> int:
    """Score a concept against an ask.

    A keyword found whole in the ask earns its words twice: authors chose those phrases as routing triggers, while
    description words only overlap by chance.

    Args:
        ask: The user's request.
        fields: The concept's frontmatter.

    Returns:
        Keyword word overlap, doubled for whole-keyword matches, plus description word overlap.
    """
    lowered_ask = ask.lower()
    ask_words = content_words(ask)
    score = 0
    for keyword in keyword_list(fields.get("keywords", "")):
        overlap = len(content_words(keyword) & ask_words)
        if overlap and mentioned_in(keyword, lowered_ask):
            overlap *= 2
        score += overlap
    return score + len(content_words(fields.get("description", "")) & ask_words)


def prime(ask: str, k: int = 3, skills_dir: Path = SKILLS_DIR) -> int:
    """Print the top concepts for an ask with their nodes, so the orchestrator picks nodes without reading files.

    Args:
        ask: The user's request.
        k: Maximum concepts to print.
        skills_dir: Root of the harness skill tree.

    Returns:
        0 when a concept matched, 1 otherwise.
    """
    scored: list[tuple[int, str, dict[str, str]]] = []
    for path in skill_files(skills_dir):
        name = skill_name(path, skills_dir)
        if "/" in name:
            continue
        fields = frontmatter_fields(path.read_text(encoding="utf-8"))
        score = relevance(ask, fields)
        if score > 0:
            scored.append((score, name, fields))
    if not scored:
        print("no match")
        return 1
    scored.sort(key=lambda entry: (-entry[0], entry[1]))
    floor = scored[0][0] * MIN_SHARE_OF_TOP_SCORE
    for _score, concept, fields in [entry for entry in scored[:k] if entry[0] >= floor]:
        print(f"{concept}: {fields.get('description', '')}")
        for node in sorted(set(concept_adjacency(concept, skills_dir)) - {concept}):
            node_text = (skills_dir / node / "SKILL.md").read_text(encoding="utf-8")
            print(f"  {node}: {frontmatter_fields(node_text).get('description', '')}")
    return 0


def table_rows(text: str) -> list[tuple[list[str], list[str]]]:
    """Split every markdown table into data rows paired with their header, so rule and example readers share one parser.

    Args:
        text: A SKILL.md file.

    Returns:
        (header cells, row cells) per data row, in document order.
    """
    rows: list[tuple[list[str], list[str]]] = []
    header: list[str] | None = None
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line.startswith("|"):
            header = None
            continue
        # split on unescaped pipes so `a \| b` inside a cell stays whole
        cells = [cell.strip() for cell in CELL_SPLIT_RE.split(line.strip("|"))]
        if header is None:
            header = cells
        elif not TABLE_SEPARATOR_RE.match(line):
            rows.append((header, cells))
    return rows


def column_value(header: list[str], cells: list[str], title_prefix: str) -> str | None:
    """Read a cell by its column title, since rule tables add optional columns in any order.

    Args:
        header: The table's header cells.
        cells: One row's cells.
        title_prefix: Start of the column title.

    Returns:
        The cell, or None when the table lacks the column or the row is short.
    """
    column = next((index for index, title in enumerate(header) if title.startswith(title_prefix)), None)
    return cells[column] if column is not None and column < len(cells) else None


def rule_rows(text: str) -> list[RuleRow]:  # style:allow  public parser shared by brief, concept_map, and tests
    """Collect rows from tables headed `#`; tables headed `Rule` are examples and skipped.

    Args:
        text: A SKILL.md file.

    Returns:
        Rule rows in document order.
    """
    return [
        RuleRow(cells[0], cells[1], column_value(header, cells, "Hard cutoff"), column_value(header, cells, "Source"))
        for header, cells in table_rows(text)
        if header[0] == "#" and len(cells) >= 2 and RULE_ID_RE.fullmatch(cells[0])
    ]


def example_rows(text: str) -> list[ExampleRow]:
    """Collect rows from tables headed `Rule`, whose first cell names the rule they illustrate.

    Args:
        text: A SKILL.md file.

    Returns:
        Example rows in document order.
    """
    return [
        ExampleRow(cells[0], list(zip(header[1:], cells[1:], strict=False)))
        for header, cells in table_rows(text)
        if header[0] == "Rule" and RULE_ID_RE.fullmatch(cells[0])
    ]


def first_words(text: str) -> str:
    """Truncate to SHORT_FORM_WORDS words, marking a cut with `...`.

    Args:
        text: Cell text.

    Returns:
        The leading words.
    """
    words = text.replace("**", "").split()
    suffix = " ..." if len(words) > SHORT_FORM_WORDS else ""
    return " ".join(words[:SHORT_FORM_WORDS]) + suffix


def axiom_line(row: RuleRow) -> str:
    """Render an axiom by its bold name, since that name is what nodes cite.

    Args:
        row: A rule row from a concept's SKILL.md.

    Returns:
        The indented brief line.
    """
    never = f"  | never: {row.hard_cutoff}" if row.hard_cutoff else ""
    return f"  {row.rule_id}  {axiom_name(row.text)}{never}"


def axiom_name(text: str) -> str:
    """Name an axiom by its bold lead, since that name is what nodes cite; unnamed axioms fall back to leading words.

    Args:
        text: The axiom cell.

    Returns:
        The short form.
    """
    bold = BOLD_RE.search(text)
    return bold.group(1).rstrip(":").strip() if bold else first_words(text)


def brief(nodes: list[str], skills_dir: Path = SKILLS_DIR) -> int:
    """Print what a subagent must read and obey for the given nodes, deduplicated across nodes.

    Args:
        nodes: Skill names, `concept/node` or a bare concept.
        skills_dir: Root of the harness skill tree.

    Returns:
        0 on success, 1 when a node does not exist.
    """
    for node in nodes:
        if not (skills_dir / node / "SKILL.md").is_file():
            print(f"error: unknown skill '{node}'", file=sys.stderr)
            return 1
    unique_nodes = list(dict.fromkeys(nodes))
    # depth runs through the node itself so a bare concept stays its own concept; a nested node briefed directly
    # is read in full, so it is dropped here to keep its rules from printing twice
    concepts = list(
        dict.fromkeys(
            ancestor
            for node in unique_nodes
            for ancestor in ("/".join(node.split("/")[:depth]) for depth in range(1, node.count("/") + 2))
            if (skills_dir / ancestor / "SKILL.md").is_file() and not ("/" in ancestor and ancestor in unique_nodes)
        )
    )
    node_texts = {node: (skills_dir / node / "SKILL.md").read_text(encoding="utf-8") for node in unique_nodes}

    for node in unique_nodes:
        if "/" in node:
            print(f"read:    {display_path(skills_dir / node / 'SKILL.md')}")
    for concept in concepts:
        print(f"concept: {display_path(skills_dir / concept / 'SKILL.md')}")

    axiom_lines = [
        axiom_line(row)
        for concept in concepts
        for row in rule_rows((skills_dir / concept / "SKILL.md").read_text(encoding="utf-8"))
    ]
    if axiom_lines:
        print("axioms:")
        print("\n".join(axiom_lines))

    rule_lines = [
        f"  {row.rule_id}  {first_words(row.text)}"
        for node in unique_nodes
        if "/" in node
        for row in rule_rows(node_texts[node])
    ]
    if rule_lines:
        print("node rules (check the result against these):")
        print("\n".join(rule_lines))

    already_listed = set(unique_nodes) | set(concepts)
    links = sorted({link for text in node_texts.values() for link in skill_edges(text)[0]} - already_listed)
    if links:
        print(f"links:   {' '.join(links)}")
    return 0
