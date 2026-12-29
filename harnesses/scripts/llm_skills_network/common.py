"""Stdlib-only shared constants and parsers for llm-skills-network.

Everything here must run under the system python3 (3.9+): heavy deps
(chromadb, the code-index service clients) are imported lazily by callers.
LLM_SKILLS_HOME overrides the harness root (used by tests).
"""

from __future__ import annotations

import os
import re
from pathlib import Path

HARNESS_DIR = (
    Path(os.environ["LLM_SKILLS_HOME"]) if os.environ.get("LLM_SKILLS_HOME") else Path.home() / ".config" / "harnesses"
)
SKILLS_DIR = HARNESS_DIR / "skills"
# Local state only (edge scores, feedback, build stamp and lock); the vectors live on the shared Chroma server
VECTORS_DIR = HARNESS_DIR / "vectors"
SKILLS_DATABASE = "harness-skills"
AGENTS_MD = HARNESS_DIR / "AGENTS.md"
CONTRACT_MD = HARNESS_DIR / "handoff-contract.md"
# Claude's skill sync writes vendor-provided skills here; not part of the harness graph
SKILLS_SYNCED_DIRNAME = "synced"

LINK_RE = re.compile(r"\[\[([a-z][a-z0-9/_-]*)\]\]")
NEXT_RE = re.compile(r"next: `?(?:\[\[)?([a-z0-9/_-]+)")
INLINE_CODE_RE = re.compile(r"(?<!`)`(?!`)[^`\n]+`(?!`)")

RANK_ROW_RE = re.compile(r"^\|\s*(\d+)\s*\|[^|]*\|([^|]*)\|")
RANK_NAME_RE = re.compile(r"`([^`]+)`")


def skill_files(skills_dir: Path = SKILLS_DIR) -> list[Path]:
    """Harness SKILL.md files, excluding Claude's skill-sync output.

    Args:
        skills_dir: Root of the harness skill tree.

    Returns:
        Sorted SKILL.md paths outside `skills_dir / SKILLS_SYNCED_DIRNAME`.
    """
    return sorted(
        path
        for path in skills_dir.glob("**/SKILL.md")
        if path.relative_to(skills_dir).parts[0] != SKILLS_SYNCED_DIRNAME
    )


def skill_name(skill_path: Path, skills_dir: Path = SKILLS_DIR) -> str:
    """Name a skill by its folder path, so nested nodes read `parent/name`.

    Args:
        skill_path: A SKILL.md file.
        skills_dir: Root of the harness skill tree.

    Returns:
        The folder path relative to `skills_dir`.
    """
    return str(skill_path.parent.relative_to(skills_dir))


def skill_exists(name: str, skills_dir: Path = SKILLS_DIR) -> bool:
    """Tell whether a link target resolves to a skill folder or a top-level .md file.

    Args:
        name: Link target from `[[name]]`.
        skills_dir: Root of the harness skill tree.

    Returns:
        True when the target exists.
    """
    return (skills_dir / name).is_dir() or (skills_dir / f"{name}.md").is_file()


def skill_edges(text: str) -> tuple[set[str], set[str]]:
    """Read the edges a SKILL.md body declares.

    An inline code span quotes link syntax (`[[name]]`) rather than linking, so it is skipped. Fenced templates still
    link: a plan template's `[[git-commit]]` step is a real dependency.

    Args:
        text: The SKILL.md body.

    Returns:
        (reference links, next: verdicts).
    """
    links = set(LINK_RE.findall(INLINE_CODE_RE.sub("", text)))
    nexts = set(NEXT_RE.findall(text))
    return links, nexts


def mentioned_in(name: str, text: str) -> bool:
    """Match grep -wF semantics: name appears unwrapped by word characters.

    Args:
        name: Skill name to look for.
        text: Text to search.

    Returns:
        True when the name appears as a whole word.
    """
    return re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", text) is not None


def load_ranks(contract: Path = CONTRACT_MD) -> list[tuple[str, int]]:
    """Parse the handoff-contract Termination rank table.

    Args:
        contract: Path to the handoff contract.

    Returns:
        (pattern, rank) pairs; patterns ending in '*' are prefix wildcards
        (e.g. `windows/*` ranks every windows/ skill).
    """
    ranks: list[tuple[str, int]] = []
    if not contract.exists():
        return ranks
    for line in contract.read_text(encoding="utf-8").splitlines():
        row = RANK_ROW_RE.match(line.strip())
        if not row:
            continue
        rank = int(row.group(1))
        for name in RANK_NAME_RE.findall(row.group(2)):
            ranks.append((name, rank))
    return ranks


def rank_of(name: str, ranks: list[tuple[str, int]]) -> int | None:
    """Look up a skill's rank, preferring an exact pattern over a wildcard.

    Args:
        name: Skill name.
        ranks: Pairs from `load_ranks`.

    Returns:
        The rank, or None when no pattern matches.
    """
    for pattern, rank in ranks:
        if pattern == name:
            return rank
    for pattern, rank in ranks:
        if pattern.endswith("*") and name.startswith(pattern[:-1]):
            return rank
    return None
