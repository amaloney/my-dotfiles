#!/usr/bin/env python3
"""Skill edge suggestions, drift detection, and human feedback.

Deprecated entry point — use the unified CLI:
    llm-skills-network edges --suggest [skill] [-k 10] [--threshold 0.5]
    llm-skills-network edges --compute-drift [--drop 0.10] [--floor 0.35]
    llm-skills-network edges --snapshot
    llm-skills-network edges --feedback <skill-a> <skill-b> accept|reject

This module still hosts the implementation (imported by the CLI). Module
import is stdlib-only; chromadb and code_index are imported lazily inside load_vectors().

Vectors come from the `harness-skills` database on the shared code-index Chroma server.
State (both gitignored, under ~/.config/harnesses/vectors/):
    edge_scores.json    timestamped snapshots of pairwise scores (drift history)
    edge_feedback.json  human accept/reject decisions per skill pair
"""

from __future__ import annotations

import json
import sys
from collections.abc import Mapping
from datetime import UTC, datetime
from itertools import combinations
from pathlib import Path
from typing import Any

from llm_skills_network.common import LINK_RE, NEXT_RE, SKILLS_DATABASE, SKILLS_DIR, VECTORS_DIR, skill_files

SCORES_FILE = VECTORS_DIR / "edge_scores.json"
FEEDBACK_FILE = VECTORS_DIR / "edge_feedback.json"
MAX_SNAPSHOTS = 10
REBUILD_HINT = "run: llm-skills-network build --skill-vectors --rebuild"

SkillPair = tuple[str, str]
Vector = list[float]


def edit_distance(first: str, second: str) -> int:
    """Levenshtein distance between two strings.

    Args:
        first: One string.
        second: The other string.

    Returns:
        Minimum number of single-character insertions, deletions, and substitutions.
    """
    longer, shorter = (first, second) if len(first) >= len(second) else (second, first)
    if not shorter:
        return len(longer)
    previous_row = list(range(len(shorter) + 1))
    for longer_char in longer:
        current_row = [previous_row[0] + 1]
        for column, shorter_char in enumerate(shorter):
            current_row.append(
                min(
                    previous_row[column + 1] + 1,
                    current_row[column] + 1,
                    previous_row[column] + (longer_char != shorter_char),
                )
            )
        previous_row = current_row
    return previous_row[-1]


def suggest_similar(name: str, known: set[str], max_suggestions: int = 3) -> list[str]:
    """Find similar skill names using edit distance.

    Args:
        name: Unknown skill name.
        known: Existing skill names.
        max_suggestions: Most names to return.

    Returns:
        Closest names, within half the name's length (at least 3 edits).
    """
    scored = sorted((edit_distance(name, candidate), candidate) for candidate in known)
    threshold = max(3, len(name) // 2)
    return [candidate for distance, candidate in scored[:max_suggestions] if distance <= threshold]


def validate_skill(name: str, known: set[str]) -> None:
    """Exit with an error if the skill doesn't exist, suggesting alternatives.

    Args:
        name: Skill name to check.
        known: Existing skill names.
    """
    if name in known:
        return
    similar = suggest_similar(name, known)
    message = f"error: unknown skill '{name}'"
    if similar:
        message += f"\n  did you mean: {', '.join(similar)}?"
    else:
        message += "\n  run with no args to see all skills, or check spelling"
    sys.exit(message)


def load_edges() -> set[SkillPair]:
    """Collect the edges SKILL.md files declare.

    Returns:
        Unordered pairs stored as (first, second) with first < second.
    """
    edges: set[SkillPair] = set()
    for skill_path in skill_files():
        source = str(skill_path.parent.relative_to(SKILLS_DIR))
        text = skill_path.read_text()
        targets = set(LINK_RE.findall(text)) | set(NEXT_RE.findall(text))
        for target in targets:
            if target != "done" and target != source:
                pair: SkillPair = tuple(sorted((source, target)))  # type: ignore[assignment]
                edges.add(pair)
    return edges


def load_vectors() -> dict[str, Vector]:
    """Load one vector per skill from the shared skills database.

    Returns:
        Skill name mapped to the mean of its chunk embeddings, L2-normalized.
    """
    import chromadb.errors  # noqa: PLC0415 - lazy so module import stays stdlib-only (see module docstring)
    from code_index.embedding import (  # noqa: PLC0415 - lazy so module import stays stdlib-only
        check_collection_model,
        chroma_client,
        load_settings,
    )

    settings = load_settings()
    with chroma_client(SKILLS_DATABASE, settings) as client:
        try:
            collection = client.get_collection("skills")
        except (ValueError, chromadb.errors.NotFoundError):
            sys.exit(f"error: collection 'skills' not found\n  {REBUILD_HINT}")
        check_collection_model(collection, settings)
        # include= guarantees these fields, so read the payload untyped instead of narrowing each Optional
        data: Mapping[str, Any] = collection.get(include=["embeddings", "metadatas"])
    if not data["ids"]:
        sys.exit(f"error: collection is empty\n  {REBUILD_HINT}")

    chunks: dict[str, list[Vector]] = {}
    for metadata, embedding in zip(data["metadatas"], data["embeddings"], strict=True):
        name = str(Path(str(metadata.get("path", ""))).parent.relative_to(SKILLS_DIR))
        chunks.setdefault(name, []).append(list(embedding))

    vectors: dict[str, Vector] = {}
    for name, embeddings in chunks.items():
        mean = [sum(dimension) / len(embeddings) for dimension in zip(*embeddings, strict=True)]
        norm = sum(component * component for component in mean) ** 0.5
        vectors[name] = [component / norm for component in mean] if norm else mean
    return vectors


def pairwise_scores(vectors: dict[str, Vector]) -> dict[str, float]:
    """Score every unordered skill pair.

    Args:
        vectors: Normalized vector per skill.

    Returns:
        `first|second` mapped to cosine similarity (a dot product, since vectors are normalized).
    """
    scores: dict[str, float] = {}
    for first, second in combinations(sorted(vectors), 2):
        scores[f"{first}|{second}"] = sum(
            first_component * second_component
            for first_component, second_component in zip(vectors[first], vectors[second], strict=True)
        )
    return scores


def load_json(path: Path, default: dict[str, Any]) -> dict[str, Any]:
    """Load a JSON state file.

    Args:
        path: State file.
        default: Value when the file does not exist yet.

    Returns:
        The parsed file, or default.
    """
    if path.exists():
        return json.loads(path.read_text())
    return default


def cmd_snapshot(vectors: dict[str, Vector]) -> None:
    """Record current pairwise scores for drift detection.

    Args:
        vectors: Normalized vector per skill.
    """
    scores = pairwise_scores(vectors)
    history = load_json(SCORES_FILE, {"snapshots": []})
    history["snapshots"].append({"ts": datetime.now(UTC).isoformat(), "scores": scores})
    history["snapshots"] = history["snapshots"][-MAX_SNAPSHOTS:]
    SCORES_FILE.parent.mkdir(parents=True, exist_ok=True)
    SCORES_FILE.write_text(json.dumps(history, indent=1))
    print(f"snapshot: {len(scores)} pairs recorded ({len(history['snapshots'])} kept)")


def cmd_suggest(
    vectors: dict[str, Vector],
    edges: set[SkillPair],
    skill: str | None,
    k: int,
    threshold: float,
) -> None:
    """Suggest missing edges based on embedding similarity.

    Args:
        vectors: Normalized vector per skill.
        edges: Existing edges.
        skill: Only pairs involving this skill; all pairs when None.
        k: Most suggestions to print.
        threshold: Lowest similarity worth suggesting.
    """
    if skill:
        validate_skill(skill, set(vectors.keys()))

    scores = pairwise_scores(vectors)
    feedback = load_json(FEEDBACK_FILE, {})
    rejected = {tuple(key.split("|")) for key, decision in feedback.items() if decision == "reject"}

    candidates: list[tuple[float, str, str]] = []
    for pair, score in scores.items():
        first, second = pair.split("|")
        if skill and skill not in (first, second):
            continue
        if (first, second) in edges or (first, second) in rejected:
            continue
        if score >= threshold:
            candidates.append((score, first, second))

    candidates.sort(reverse=True)
    if not candidates:
        print("no suggestions above threshold")
        return

    print(f"# missing-edge candidates (threshold {threshold})")
    for score, first, second in candidates[:k]:
        line = f"llm-skills-network edges --feedback {first} {second} accept  # {score:.3f}"
        if feedback.get(f"{first}|{second}") == "accept":
            line += f"  →  accepted: llm-skills-network edges --apply {first} {second}"
        print(line)


def cmd_drift(
    vectors: dict[str, Vector],
    edges: set[SkillPair],
    drop: float,
    floor: float,
) -> None:
    """Detect score drift on existing edges between the last two snapshots.

    Args:
        vectors: Unused; kept so the CLI passes the same arguments to every command.
        edges: Existing edges.
        drop: Score decrease that counts as drift.
        floor: Score below which an edge counts as weak.
    """
    history = load_json(SCORES_FILE, {"snapshots": []})
    if len(history["snapshots"]) < 2:
        sys.exit("error: need 2 snapshots to measure drift\n  rebuild the index after editing skills")
    previous = history["snapshots"][-2]["scores"]
    current = history["snapshots"][-1]["scores"]

    flagged: list[tuple[str, str, float, str]] = []
    print(f"edge drift (drop >= {drop} or score < {floor})")
    print(f"  {history['snapshots'][-2]['ts']} -> {history['snapshots'][-1]['ts']}\n")

    for first, second in sorted(edges):
        pair = f"{first}|{second}"
        if pair not in previous or pair not in current:
            continue
        delta = current[pair] - previous[pair]
        if delta <= -drop:
            print(f"  DRIFT {previous[pair]:.3f} -> {current[pair]:.3f}  ({delta:+.3f})  {first} -> {second}")
            flagged.append((first, second, current[pair], "drift"))
        elif current[pair] < floor:
            print(f"  WEAK  {current[pair]:.3f}  (below floor)  {first} -> {second}")
            flagged.append((first, second, current[pair], "weak"))

    if not flagged:
        print("  no drift on existing edges")
    else:
        print("\n# consider removing weak/drifted edges:")
        for first, second, score, reason in flagged:
            print(f"llm-skills-network edges --feedback {first} {second} reject  # {score:.3f} ({reason})")


def cmd_feedback(first: str, second: str, decision: str) -> None:
    """Record a human accept/reject decision for a skill pair.

    Args:
        first: One skill.
        second: The other skill.
        decision: `accept` or `reject`.
    """
    known = {str(skill_path.parent.relative_to(SKILLS_DIR)) for skill_path in skill_files()}
    validate_skill(first, known)
    validate_skill(second, known)
    if first == second:
        sys.exit(f"error: cannot create self-edge: {first}")
    pair = "|".join(sorted((first, second)))
    feedback = load_json(FEEDBACK_FILE, {})
    feedback[pair] = decision
    FEEDBACK_FILE.parent.mkdir(parents=True, exist_ok=True)
    FEEDBACK_FILE.write_text(json.dumps(feedback, indent=1, sort_keys=True))
    print(f"recorded: {pair} -> {decision}")


def main() -> None:
    """Deprecated shim: delegate to the unified CLI."""
    from llm_skills_network.cli import (
        main as cli_main,  # noqa: PLC0415 - cli imports this module; lazy breaks the cycle
    )

    print("deprecated: use llm-skills-network edges ...", file=sys.stderr)
    argv = sys.argv[1:]
    if not argv:
        print(__doc__, file=sys.stderr)
        sys.exit(2)
    mapping = {
        "suggest": ["edges", "--suggest"],
        "drift": ["edges", "--compute-drift"],
        "snapshot": ["edges", "--snapshot"],
        "feedback": ["edges", "--feedback"],
    }
    head = argv[0]
    if head not in mapping:
        sys.exit(f"error: unknown subcommand '{head}'\n{__doc__}")
    sys.exit(cli_main(mapping[head] + argv[1:]))


if __name__ == "__main__":
    main()
