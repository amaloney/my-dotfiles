"""Link a shared paper PDF into one or more topic papers folders.

Usage: python3 link_paper.py <bibkey>.pdf --topic <topic> [--topic <topic> ...] [--papers papers] [--adopt]

Papers live once in the repo-root papers folder; each topic's papers/ entry is a
relative symlink to the shared copy, so a paper cited by several topics is
stored once. With --adopt, a real PDF already sitting in a topic folder is moved
into the shared folder (or dropped when it duplicates it) before linking.
"""

import argparse
import hashlib
import os
import shutil
from pathlib import Path

DEFAULT_PAPERS = "papers"


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def adopt(shared_pdf: Path, topic_pdf: Path) -> None:
    if shared_pdf.exists():
        if digest(shared_pdf) != digest(topic_pdf):
            raise SystemExit(f"{topic_pdf} differs from {shared_pdf}; compare the two and resolve by hand")
        topic_pdf.unlink()
    else:
        shared_pdf.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(topic_pdf), str(shared_pdf))


def link(shared_pdf: Path, topic_papers: Path) -> Path:
    target = topic_papers / shared_pdf.name
    if target.is_symlink():
        target.unlink()
    elif target.exists():
        raise SystemExit(f"{target} exists and is a real file; rerun with --adopt to move it to the shared folder")
    topic_papers.mkdir(parents=True, exist_ok=True)
    relative = os.path.relpath(shared_pdf.resolve(), topic_papers.resolve())
    target.symlink_to(relative)
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description="Link a shared paper PDF into topic papers folders.")
    parser.add_argument("paper", help="file name in the shared papers folder, for example author-year-topic.pdf")
    parser.add_argument("--topic", action="append", required=True, help="topic folder name; repeat for more topics")
    parser.add_argument("--papers", default=DEFAULT_PAPERS, help=f"shared papers folder (default: {DEFAULT_PAPERS})")
    parser.add_argument(
        "--adopt", action="store_true", help="move a real PDF out of a topic folder into the shared folder first"
    )
    args = parser.parse_args()

    if Path(args.paper).name != args.paper:
        raise SystemExit("pass a bare file name, not a path; the shared folder is chosen with --papers")

    shared_pdf = Path(args.papers) / args.paper
    if not shared_pdf.is_file() and not args.adopt:
        raise SystemExit(f"{shared_pdf} not found; drop the PDF there first")

    for topic in args.topic:
        topic_dir = Path("research") / "topics" / topic
        if not topic_dir.is_dir():
            raise SystemExit(f"{topic_dir} not found; create the topic note before linking papers")
        topic_pdf = topic_dir / "papers" / shared_pdf.name
        if args.adopt and topic_pdf.is_file() and not topic_pdf.is_symlink():
            adopt(shared_pdf, topic_pdf)
        if not shared_pdf.is_file():
            raise SystemExit(f"{shared_pdf} not found; drop the PDF there first or adopt a topic copy with --adopt")
        target = link(shared_pdf, topic_dir / "papers")
        print(f"{target} -> {os.readlink(target)}")


if __name__ == "__main__":
    main()
