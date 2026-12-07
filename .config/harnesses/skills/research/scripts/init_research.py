"""Scaffold a research repo from this skill's template.

Usage: python3 init_research.py --topic "<topic>" [--location DIR] [--name NAME] [--no-git]

Creates <location>/<name> (name defaults to the topic slug) with the direnv +
conda environment, Makefile, scripts, and research folder structure. Existing
files are never overwritten, so re-running only adds what is missing.
"""

import argparse
import re
import shutil
import subprocess
from datetime import date
from pathlib import Path

DEFAULT_LOCATION = "~/Development/proserv/research"

TEMPLATE_FILES = [".envrc", ".condarc", "environment.yaml", "Makefile"]
TEMPLATE_DIRS = ["scripts", "references"]
EXCLUDED_TEMPLATE_FILES = {"scripts/init_research.py"}

GITIGNORE = """\
# Build outputs
build/

# Shared paper drop folder; topic papers/ folders hold only symlinks to it
papers/

# Research artifacts (local only)
research/topics/**/papers/
research/topics/**/snapshots/
research/graph.json
research/graph.html

# PDFs are copyright-encumbered; rendered reports are the exception
*.pdf
!reports/*.pdf

# Conda project-local environment
.conda/

# Python
__pycache__/
*.pyc

# macOS
.DS_Store
"""

CHANGELOG = """\
# Changelog

All notable changes to this project are documented here, following [Keep a Changelog](https://keepachangelog.com/).

## [Unreleased]

### Added

- Project scaffold: research folder structure, graph and snapshot scripts, schema reference.
"""

BIB = """\
% BibTeX entries for this project. Keys are used as source ids in notes.
"""

INDEX = """\
---
type: index
id: research
title: Research index
hierarchy: {{ parent: null, children: [topics-index] }}
---

# Research index

## Questions

## Topics

- [[topics-index]]
"""

TOPICS_INDEX = """\
---
type: index
id: topics-index
title: Topics
hierarchy: {{ parent: research, children: [{topic}] }}
---

# Topics

- [[{topic}]]
"""

REQUIREMENTS_INDEX = """\
---
type: index
id: requirements-index
title: Requirements
hierarchy: {{ parent: research, children: [] }}
---

# Requirements

Binary MUSTs with a pass/fail test and evidence sources. Format: `references/schema.md`.
"""

CONSTRAINTS_INDEX = """\
---
type: index
id: constraints-index
title: Constraints
hierarchy: {{ parent: research, children: [] }}
---

# Constraints

Probabilistic factors with data points and a Low/Medium/High band only when the evidence supports one.
Format: `references/schema.md`.
"""

TOPIC = """\
---
type: topic
id: {topic}
title: {title}
hierarchy: {{ parent: topics-index, children: [] }}
relationships: {{ related: [], depends_on: [], informs: [] }}
status: active
added: {today}
papers: []
sources: []
---

# {title}

## Questions

## Findings

## Sources

Papers live once in `papers/` at the repo root (gitignored) and appear in this topic's `papers/` as symlinks;
snapshots live in `snapshots/`.
"""


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.strip().lower()).strip("-")
    if not slug:
        raise SystemExit(f"topic {text!r} has no usable characters for a folder name")
    return slug


def copy_template(template_root: Path, repo: Path) -> list[str]:
    copied = []
    for relative in TEMPLATE_FILES:
        source = template_root / relative
        target = repo / relative
        if not source.exists() or target.exists():
            continue
        shutil.copy2(source, target)
        copied.append(relative)
    for relative_dir in TEMPLATE_DIRS:
        for source in sorted((template_root / relative_dir).rglob("*")):
            if not source.is_file():
                continue
            relative = source.relative_to(template_root).as_posix()
            if relative in EXCLUDED_TEMPLATE_FILES:
                continue
            target = repo / relative
            if target.exists():
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            copied.append(relative)
    return copied


def write_new(path: Path, content: str) -> bool:
    if path.exists():
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return True


def init_git(repo: Path) -> bool:
    if (repo / ".git").exists():
        return False
    git = shutil.which("git")
    if git is None:
        raise SystemExit("git not found on PATH; rerun with --no-git or install git")
    subprocess.run(  # noqa: S603 fixed argv
        [git, "init", "-b", "main"], cwd=repo, check=True, capture_output=True
    )
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="Scaffold a research repo from the research skill template.")
    parser.add_argument("--topic", required=True, help="research topic; becomes the repo and topic folder name")
    parser.add_argument("--location", default=DEFAULT_LOCATION, help=f"parent folder (default: {DEFAULT_LOCATION})")
    parser.add_argument("--name", help="repo folder name (default: slug of the topic)")
    parser.add_argument("--no-git", action="store_true", help="skip git init")
    args = parser.parse_args()

    topic = slugify(args.topic)
    title = args.topic.strip()
    location = Path(args.location).expanduser()
    repo = location / (args.name or topic)

    if repo.exists() and any(repo.iterdir()) and not (repo / ".git").exists() and not (repo / "research").exists():
        raise SystemExit(f"{repo} exists, is not empty, and is not a research repo; refusing to scaffold into it")
    repo.mkdir(parents=True, exist_ok=True)

    template_root = Path(__file__).resolve().parent.parent
    copied = copy_template(template_root, repo)

    today = date.today().isoformat()
    written = []
    generated = {
        ".gitignore": GITIGNORE,
        "CHANGELOG.md": CHANGELOG,
        "references.bib": BIB,
        "research/index.md": INDEX,
        "research/topics/index.md": TOPICS_INDEX.format(topic=topic),
        "research/requirements/index.md": REQUIREMENTS_INDEX,
        "research/constraints/index.md": CONSTRAINTS_INDEX,
        f"research/topics/{topic}/index.md": TOPIC.format(topic=topic, title=title, today=today),
        "reports/.gitkeep": "",
    }
    for relative, content in generated.items():
        if write_new(repo / relative, content):
            written.append(relative)

    topics_index = repo / "research/topics/index.md"
    if f"[[{topic}]]" not in topics_index.read_text(encoding="utf-8"):
        text = topics_index.read_text(encoding="utf-8").rstrip("\n")
        topics_index.write_text(text + f"\n- [[{topic}]]\n", encoding="utf-8")

    for relative in (f"research/topics/{topic}/papers", f"research/topics/{topic}/snapshots", "papers"):
        (repo / relative).mkdir(parents=True, exist_ok=True)

    created_git = False if args.no_git else init_git(repo)

    print(f"repo: {repo}")
    print(f"copied: {len(copied)} template files, wrote: {len(written)} new files")
    if created_git:
        print("git: initialized on main (nothing committed)")
    print(f"topic note: research/topics/{topic}/index.md")
    print("next:")
    print(f"  cd {repo}")
    print("  direnv allow    # builds .conda/dev on first run")
    print("  make graph")
    print(f"papers: drop PDFs in papers/, then link: python3 scripts/link_paper.py <file>.pdf --topic {topic}")


if __name__ == "__main__":
    main()
