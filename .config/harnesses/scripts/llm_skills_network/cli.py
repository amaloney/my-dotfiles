"""llm-skills-network CLI: single entry point for skill graph + vector maintenance.

Subcommands:
  build --skill-vectors [--rebuild] [--if-stale]
  build --graph [--check | --dependents <skill> | --connectivity <concept> | [--output] <path>]
  build --concept-map (<concept> [--output <path>] | --all [--output <dir>])
  edges --suggest [<skill>] [-k N] [--threshold F]
  edges --compute-drift [--drop F] [--floor F]
  edges --snapshot
  edges --feedback <a> <b> accept|reject
  edges --apply <a> <b>
  prime <ask> [-k N]
  brief <node> [<node> ...]

Stdlib-only paths (graph check, concept map, feedback, apply, prime, brief) run under any python3;
chromadb/sentence-transformers are imported lazily only where needed.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import sys
import time
from pathlib import Path
from types import ModuleType

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from llm_skills_network import brief, concept_map, graph
from llm_skills_network.common import SKILLS_DIR, VECTORS_DIR, load_ranks, rank_of, skill_files

DEBOUNCE_SECONDS = 600


def load_suggest_edges() -> ModuleType:
    """Import suggest_edges on demand; it pulls in chromadb, which stdlib-only subcommands must not need.

    Returns:
        The suggest_edges module.
    """
    import suggest_edges

    return suggest_edges


def build_vectors(rebuild: bool) -> int:
    """Build the skill vector index, importing its heavy deps only here.

    Args:
        rebuild: Delete the index first.

    Returns:
        The builder's exit code.
    """
    import build_skill_vectors

    return build_skill_vectors.build(rebuild=rebuild)


def build_vectors_if_stale() -> int:
    """Rebuild vectors from a hook without ever failing it: debounced, single-flight, skipped when deps are missing.

    Returns:
        Always 0.
    """
    stamp = VECTORS_DIR / ".last_build"
    now = time.time()
    if stamp.exists():
        try:
            if now - float(stamp.read_text(encoding="utf-8").strip()) < DEBOUNCE_SECONDS:
                return 0
        except ValueError:
            pass
        newest = max((skill_path.stat().st_mtime for skill_path in skill_files()), default=0)
        if newest <= stamp.stat().st_mtime:
            return 0
    try:
        import chromadb  # noqa: F401
        import sentence_transformers  # noqa: F401
    except ImportError:
        print("chromadb/sentence_transformers missing — skill vectors skipped", file=sys.stderr)
        return 0
    VECTORS_DIR.mkdir(parents=True, exist_ok=True)
    # Sessions in several repos share one index; a second rebuild would race the first on the same chroma files.
    with (VECTORS_DIR / ".build.lock").open("w", encoding="utf-8") as lock_file:
        try:
            fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("skill vector build already running elsewhere — skipped")
            return 0
        try:
            exit_code = build_vectors(rebuild=True)
        except Exception as error:  # noqa: BLE001 - a hook must never fail on a vector rebuild
            print(f"skill vector rebuild failed: {error!r}", file=sys.stderr)
            return 0
        if exit_code == 0:
            stamp.write_text(str(int(now)), encoding="utf-8")
            print("skill vectors rebuilt")
        else:
            print("skill vector rebuild failed", file=sys.stderr)
    return 0


def apply_edge(source: str, target: str) -> int:
    """Materialize an accepted edge into the source SKILL.md, rank-aware.

    Args:
        source: Skill whose SKILL.md gains the edge.
        target: Skill the edge points at.

    Returns:
        0 when applied and the graph check still passes, 1 otherwise.
    """
    feedback_file = VECTORS_DIR / "edge_feedback.json"
    feedback = json.loads(feedback_file.read_text(encoding="utf-8")) if feedback_file.exists() else {}
    pair = "|".join(sorted((source, target)))
    if feedback.get(pair) != "accept":
        print(f"error: no recorded accept for {pair}; run: edges --feedback {source} {target} accept", file=sys.stderr)
        return 1
    source_md = SKILLS_DIR / source / "SKILL.md"
    if not source_md.exists():
        print(f"error: unknown skill '{source}'", file=sys.stderr)
        return 1
    if not (SKILLS_DIR / target / "SKILL.md").exists():
        print(f"error: unknown skill '{target}'", file=sys.stderr)
        return 1

    ranks = load_ranks()
    source_rank, target_rank = rank_of(source, ranks), rank_of(target, ranks)
    if source_rank is None or target_rank is None:
        print(
            f"error: rank unknown ({source}={source_rank}, {target}={target_rank}); add edge manually", file=sys.stderr
        )
        return 1

    text = source_md.read_text(encoding="utf-8")
    if target_rank > source_rank:
        addition = f"\nHandoff: also `next: {target}`.\n"
        kind = f"handoff next: {target} (rank {source_rank} -> {target_rank})"
    else:
        addition = f"\nSee [[{target}]].\n"
        kind = f"reference [[{target}]] (rank {source_rank} -> {target_rank}; backward/equal ranks cannot hand off)"

    source_md.write_text(text.rstrip("\n") + "\n" + addition, encoding="utf-8")
    if graph.check() != 0:
        source_md.write_text(text, encoding="utf-8")
        print(f"error: graph check failed after edit; reverted {source_md}", file=sys.stderr)
        return 1
    print(f"applied: {source} -> {kind}")
    return 0


def main(argv: list[str] | None = None) -> int:
    """Dispatch a subcommand.

    Args:
        argv: Arguments without the program name; None reads sys.argv.

    Returns:
        The subcommand's exit code.
    """
    parser = argparse.ArgumentParser(
        prog="llm-skills-network",
        description="Single CLI for the skill network: graph structure, vectors, edges.",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_build = sub.add_parser("build", help="build graph artifacts or skill vectors")
    p_build.add_argument("--skill-vectors", action="store_true", help="(re)build the vector index")
    p_build.add_argument("--rebuild", action="store_true", help="delete and rebuild the index")
    p_build.add_argument(
        "--if-stale",
        action="store_true",
        help="rebuild only if a SKILL.md changed; debounced; never fails",
    )
    p_build.add_argument("--graph", action="store_true", help="graph operations (skill-graph.sh port)")
    p_build.add_argument("--check", action="store_true", help="structural gate; exit 1 on problems")
    p_build.add_argument("--dependents", metavar="SKILL", help="who points at SKILL")
    p_build.add_argument(
        "--connectivity",
        metavar="CONCEPT",
        help="reachability, strong connectivity, cut vertices within CONCEPT/; exit 1 on gaps",
    )
    p_build.add_argument(
        "--concept-map",
        nargs="?",
        const="",
        metavar="CONCEPT",
        help="offline HTML map of CONCEPT (default ~/.cache/llm-skills-network/maps/)",
    )
    p_build.add_argument("--all", action="store_true", help="with --concept-map: every concept, plus index.html")
    p_build.add_argument(
        "--output", metavar="PATH", help="render output path (png/svg; html for --concept-map; folder with --all)"
    )
    p_build.add_argument("output_pos", nargs="?", help=argparse.SUPPRESS)

    p_edges = sub.add_parser("edges", help="edge suggestions, drift, snapshots, feedback")
    group = p_edges.add_mutually_exclusive_group(required=True)
    group.add_argument("--suggest", nargs="?", const="", metavar="SKILL", help="missing-edge candidates")
    group.add_argument("--compute-drift", action="store_true", help="score changes on existing edges")
    group.add_argument("--snapshot", action="store_true", help="record current pairwise scores")
    group.add_argument("--feedback", nargs=3, metavar=("A", "B", "DECISION"), help="accept|reject a pair")
    group.add_argument("--apply", nargs=2, metavar=("A", "B"), help="materialize an accepted edge")
    p_edges.add_argument("-k", type=int, default=10, help="max suggestions (default: 10)")
    p_edges.add_argument("--threshold", type=float, default=0.5, help="min similarity (default: 0.5)")
    p_edges.add_argument("--drop", type=float, default=0.10, help="drift drop threshold")
    p_edges.add_argument("--floor", type=float, default=0.35, help="weak edge floor")

    p_prime = sub.add_parser("prime", help="top concepts for an ask, with their nodes")
    p_prime.add_argument("ask", help="the request, quoted")
    p_prime.add_argument("-k", type=int, default=3, help="max concepts (default: 3)")

    p_brief = sub.add_parser("brief", help="read list, axioms, node rules, links for chosen nodes")
    p_brief.add_argument("nodes", nargs="+", metavar="NODE", help="concept/node or a bare concept")

    args = parser.parse_args(argv)

    if args.cmd == "prime":
        return brief.prime(args.ask, args.k)
    if args.cmd == "brief":
        return brief.brief(args.nodes)

    if args.cmd == "build":
        if args.skill_vectors:
            if args.if_stale:
                return build_vectors_if_stale()
            return build_vectors(rebuild=args.rebuild)
        if args.graph:
            if args.check:
                return graph.check()
            if args.dependents:
                return graph.dependents(args.dependents)
            if args.connectivity:
                return graph.connectivity(args.connectivity)
            output_arg = args.output or args.output_pos
            output = Path(output_arg) if output_arg else SKILLS_DIR.parent / "skill-graph.png"
            return graph.render(output)
        if args.concept_map is not None:
            output = Path(args.output) if args.output else None
            if args.all:
                return concept_map.render_all(output)
            if not args.concept_map:
                parser.error("build --concept-map: pass CONCEPT or --all")
            return concept_map.render(args.concept_map, output)
        parser.error("build: pass --skill-vectors, --graph, or --concept-map")

    if args.cmd == "edges":
        if args.feedback:
            source, target, decision = args.feedback
            if decision not in ("accept", "reject"):
                parser.error("edges --feedback: DECISION must be accept or reject")
            load_suggest_edges().cmd_feedback(source, target, decision)
            return 0
        if args.apply:
            return apply_edge(args.apply[0], args.apply[1])
        se = load_suggest_edges()
        vectors = se.load_vectors()
        if args.snapshot:
            se.cmd_snapshot(vectors)
            return 0
        if args.suggest is not None:
            skill = args.suggest or None
            se.cmd_suggest(vectors, se.load_edges(), skill, args.k, args.threshold)
            return 0
        if args.compute_drift:
            se.cmd_drift(vectors, se.load_edges(), args.drop, args.floor)
            return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
