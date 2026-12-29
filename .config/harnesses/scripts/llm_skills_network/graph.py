"""Skill graph: structural check, reverse dependents lookup, concept connectivity, dot emission.

Python port of skill-graph.sh; stdlib-only so the pre-commit gate runs under
any python3. Verdict strings match the bash original.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from llm_skills_network.common import (
    AGENTS_MD,
    CONTRACT_MD,
    SKILLS_DIR,
    load_ranks,
    mentioned_in,
    rank_of,
    skill_edges,
    skill_exists,
    skill_files,
    skill_name,
)

OK_MESSAGE = "skill graph: connected (no dangling links, no orphans, handoffs acyclic, all skills terminate)"


def check(skills_dir: Path = SKILLS_DIR, agents_md: Path = AGENTS_MD, contract: Path = CONTRACT_MD) -> int:
    """Check the skill graph for dangling links, orphans, missing ranks, and backward handoffs.

    Args:
        skills_dir: Directory holding the SKILL.md files.
        agents_md: Routing table file; a skill it mentions is not an orphan.
        contract: File holding the rank table.

    Returns:
        int: 1 when any check fails, 0 otherwise.
    """
    fail = 0
    files = skill_files(skills_dir)
    names = [skill_name(skill_file, skills_dir) for skill_file in files]
    agents_text = agents_md.read_text(encoding="utf-8") if agents_md.exists() else ""

    inbound_links: set[str] = set()
    next_edges: list[tuple[str, str]] = []
    parsed = {}
    for path in files:
        source_skill = skill_name(path, skills_dir)
        text = path.read_text(encoding="utf-8")
        links, nexts = skill_edges(text)
        parsed[source_skill] = (links, nexts)
        for link in links:
            if not skill_exists(link, skills_dir):
                print(f"DANGLING: {source_skill} -> [[{link}]]")
                fail = 1
            if link != source_skill:
                inbound_links.add(link)
        for target_skill in nexts:
            next_edges.append((source_skill, target_skill))

    for name in names:
        if name in inbound_links or mentioned_in(name, agents_text):
            continue
        if any(target_skill == name for _, target_skill in next_edges):
            continue
        print(f"ORPHAN: {name}")
        fail = 1

    ranks = load_ranks(contract)
    for source_skill, (_links, nexts) in parsed.items():
        if not nexts:
            print(f"NO-HANDOFF: {source_skill} declares no next: verdict")
            fail = 1
            continue
        for target_skill in nexts:
            if target_skill == "done":
                continue
            source_rank = rank_of(source_skill, ranks)
            if source_rank is None:
                print(f"UNRANKED: {source_skill} (missing from rank table)")
                fail = 1
                continue
            target_rank = rank_of(target_skill, ranks)
            if target_rank is None:
                print(f"UNRANKED: {target_skill} (target of {source_skill}, missing from rank table)")
                fail = 1
                continue
            if target_rank <= source_rank:
                print(f"RANK-VIOLATION: {source_skill} (rank {source_rank}) -> {target_skill} (rank {target_rank})")
                fail = 1

    if fail == 0:
        print(OK_MESSAGE)
    return fail


def dependents(target: str, skills_dir: Path = SKILLS_DIR, agents_md: Path = AGENTS_MD) -> int:
    """Print every skill, and the routing table, that links to or hands off to a target.

    Args:
        target: Skill name to look up.
        skills_dir: Directory holding the SKILL.md files.
        agents_md: Routing table file.

    Returns:
        int: Always 0; the result is printed.
    """
    found = False
    for path in skill_files(skills_dir):
        source_skill = skill_name(path, skills_dir)
        if source_skill == target:
            continue
        links, nexts = skill_edges(path.read_text(encoding="utf-8"))
        if target in links:
            print(f"LINK  {source_skill} -> [[{target}]]")
            found = True
        if target in nexts:
            print(f"NEXT  {source_skill} -> next: {target}")
            found = True
    if agents_md.exists():
        text = agents_md.read_text(encoding="utf-8")
        if mentioned_in(target, text):
            print(f"ROUTE AGENTS.md routing table mentions {target}")
            found = True
    if not found:
        print(f"no dependents: {target}")
    return 0


def concept_adjacency(concept: str, skills_dir: Path = SKILLS_DIR) -> dict[str, set[str]]:
    """Build the adjacency of a concept's member skills, keeping only edges between members.

    Args:
        concept: Router skill name; members are the router and skills in its folder.
        skills_dir: Directory holding the SKILL.md files.

    Returns:
        dict[str, set[str]]: Member name mapped to the members it links to or hands off to.
    """
    members = {
        name
        for name in (skill_name(path, skills_dir) for path in skill_files(skills_dir))
        if name == concept or name.startswith(f"{concept}/")
    }
    adjacency: dict[str, set[str]] = {member: set() for member in members}
    for member in members:
        links, nexts = skill_edges((skills_dir / member / "SKILL.md").read_text(encoding="utf-8"))
        # edges leaving the concept say nothing about its internal connectivity
        adjacency[member] = {target for target in links | nexts if target in members and target != member}
    return adjacency


def reachable(start: str, adjacency: dict[str, set[str]], excluded: str | None = None) -> set[str]:
    """Return every node reachable from a start node by following edges.

    Args:
        start: Node to begin from.
        adjacency: Directed edges keyed by node.
        excluded: Node to treat as removed, or None.

    Returns:
        set[str]: Reachable nodes, including the start node.
    """
    seen = {start}
    frontier = [start]
    while frontier:
        node = frontier.pop()
        for neighbor in adjacency[node]:
            if neighbor not in seen and neighbor != excluded:
                seen.add(neighbor)
                frontier.append(neighbor)
    return seen


def component_count(adjacency: dict[str, set[str]], excluded: str | None = None) -> int:
    """Count connected components after optionally removing one node.

    Args:
        adjacency: Undirected edges keyed by node.
        excluded: Node to remove before counting, or None.

    Returns:
        int: Number of connected components.
    """
    unvisited = set(adjacency) - {excluded}
    count = 0
    while unvisited:
        unvisited -= reachable(next(iter(unvisited)), adjacency, excluded)
        count += 1
    return count


def cut_vertices(adjacency: dict[str, set[str]]) -> set[str]:
    """Find the nodes whose removal splits the graph into more components.

    Args:
        adjacency: Directed edges keyed by node.

    Returns:
        set[str]: Cut vertices of the undirected version of the graph.
    """
    undirected: dict[str, set[str]] = {node: set(targets) for node, targets in adjacency.items()}
    for node, targets in adjacency.items():
        for target in targets:
            undirected[target].add(node)
    baseline = component_count(undirected)
    # brute-force removal beats Tarjan here: concept subgraphs are tens of nodes
    return {node for node in undirected if component_count(undirected, excluded=node) > baseline}


def fragile_returns(
    concept: str, adjacency: dict[str, set[str]], reversed_adjacency: dict[str, set[str]]
) -> list[tuple[str, str]]:
    """Find nodes whose path to or from the concept runs through one other node.

    Args:
        concept: The router node every path starts and ends at.
        adjacency: Directed edges inside the concept.
        reversed_adjacency: The same edges reversed.

    Returns:
        (removed node, stranded node) pairs, sorted.
    """
    stranded_pairs: list[tuple[str, str]] = []
    for removed in sorted(set(adjacency) - {concept}):
        remaining = set(adjacency) - {removed}
        both_ways = reachable(concept, adjacency, removed) & reachable(concept, reversed_adjacency, removed)
        stranded_pairs.extend((removed, node) for node in sorted(remaining - both_ways))
    return stranded_pairs


def connectivity(concept: str, skills_dir: Path = SKILLS_DIR) -> int:
    """Check that a concept is strongly connected, has no cut vertices, and survives losing any one node.

    Args:
        concept: Router skill name to check.
        skills_dir: Directory holding the SKILL.md files.

    Returns:
        int: 0 when the concept passes every check; 1 when a check fails or the concept is unknown.
    """
    adjacency = concept_adjacency(concept, skills_dir)
    if concept not in adjacency:
        print(f"error: unknown concept '{concept}'", file=sys.stderr)
        return 1
    reversed_adjacency: dict[str, set[str]] = {node: set() for node in adjacency}
    for node, targets in adjacency.items():
        for target in targets:
            reversed_adjacency[target].add(node)

    unreachable = sorted(set(adjacency) - reachable(concept, adjacency))
    not_returning = sorted(set(adjacency) - reachable(concept, reversed_adjacency))
    articulation = sorted(cut_vertices(adjacency))
    for node in unreachable:
        print(f"UNREACHABLE: {concept} -/-> {node}")
    for node in not_returning:
        print(f"NO-RETURN: {node} -/-> {concept}")
    for node in articulation:
        print(f"CUT-VERTEX: {node}")
    fragile = fragile_returns(concept, adjacency, reversed_adjacency)
    for removed, stranded in fragile:
        print(f"FRAGILE: without {removed}, {stranded} is cut off from {concept}")
    if unreachable or not_returning or articulation or fragile:
        return 1
    print(
        f"concept {concept}: strongly connected, no cut vertices, survives losing any one node ({len(adjacency)} nodes)"
    )
    return 0


def emit_dot(skills_dir: Path = SKILLS_DIR) -> str:
    """Emit the skill graph as Graphviz DOT source.

    Args:
        skills_dir: Directory holding the SKILL.md files.

    Returns:
        str: DOT source text ending in a newline.
    """
    lines = [
        "digraph skills {",
        "  rankdir=LR;",
        '  node [shape=box, style=rounded, fontname="Helvetica"];',
        '  edge [color="#666666"];',
    ]
    for path in skill_files(skills_dir):
        name = skill_name(path, skills_dir)
        node_id = name.replace("/", "_")
        label = name.split("/")[-1]
        if "/" in name:
            lines.append(f'  "{node_id}" [label="{label}"];')
        else:
            lines.append(f'  "{node_id}" [label="{name}", style="rounded,bold"];')
        links, _ = skill_edges(path.read_text(encoding="utf-8"))
        for link in sorted(links):
            lines.append(f'  "{node_id}" -> "{link.replace("/", "_")}";')
    lines.append("}")
    return "\n".join(lines) + "\n"


def render(output: Path, skills_dir: Path = SKILLS_DIR) -> int:
    """Render the skill graph to an image with Graphviz, also writing the DOT source beside it.

    Args:
        output: Image path; its suffix selects the format, defaulting to png.
        skills_dir: Directory holding the SKILL.md files.

    Returns:
        int: 0 on success; 1 when the dot binary is missing.
    """
    dot = shutil.which("dot")
    if dot is None:
        print("graphviz required: brew install graphviz", file=sys.stderr)
        return 1
    dot_file = output.with_suffix(".dot")
    dot_file.write_text(emit_dot(skills_dir), encoding="utf-8")
    image_format = output.suffix.lstrip(".") or "png"
    subprocess.run(  # noqa: S603  # argv list from which(), no shell
        [dot, f"-T{image_format}", str(dot_file), "-o", str(output)], check=True
    )
    print(f"Generated: {output}")
    print(f"DOT source: {dot_file}")
    return 0
