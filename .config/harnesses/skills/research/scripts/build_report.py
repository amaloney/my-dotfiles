"""Usage: python build_report.py [research_dir] [-o out] [--bib references.bib]

Writes a Markdown status report: requirements and constraints with evidence
strength and source counts, topics, bibliography and PDF coverage, and link
health. Standard library only."""

import argparse
import re
import sys
from datetime import date
from pathlib import Path

LINK = re.compile(r"\[\[([^\]|#]+)(?:[|#][^\]]*)?\]\]")
FM = re.compile(r"\A---\n(.*?)\n---\n", re.S)


def field(fm, key):
    m = re.search(rf"^{key}:\s*(.+?)\s*$", fm, re.M)
    return m.group(1).strip("\"'") if m else ""


def load(research):
    notes = {}
    for md in sorted(research.rglob("*.md")):
        if "_meta" in md.parts or "snapshots" in md.parts:
            continue
        text = md.read_text(encoding="utf-8")
        m = FM.match(text)
        fm = m.group(1) if m else ""
        nid = field(fm, "id") or (md.parent.name if md.stem == "index" else md.stem)
        notes[nid] = dict(
            path=md,
            text=text,
            fm=fm,
            type=field(fm, "type"),
            title=field(fm, "title"),
            sources=len(re.findall(r"^\s+- \{ url:", fm, re.M)),
            papers=len(re.findall(r"^\s+- \{ file:", fm, re.M)),
        )
    return notes


def strength(text):
    m = re.search(r"Evidence strength:\s*(\w+)", text)
    return m.group(1) if m else "-"


def table(rows, head):
    out = ["| " + " | ".join(head) + " |", "| " + " | ".join("---" for _ in head) + " |"]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("research", nargs="?", default="research")
    ap.add_argument("-o", "--out", default="build/report.md")
    ap.add_argument("--bib", default="references.bib")
    a = ap.parse_args()
    root = Path(a.research)
    if not root.is_dir():
        sys.exit(f"not a directory: {root}")
    notes = load(root)
    reqs = [n for k, n in notes.items() if n["type"] == "requirement" and k != "requirements-index"]
    cons = [n for k, n in notes.items() if n["type"] == "constraint" and k != "constraints-index"]
    topics = [(k, n) for k, n in notes.items() if n["type"] == "topic"]

    broken = sorted({(k, t) for k, n in notes.items() for t in LINK.findall(n["text"]) if t not in notes})
    thin = [k for k, n in notes.items() if n in reqs and n["sources"] + n["papers"] < 2]

    bib = Path(a.bib)
    keys = re.findall(r"@\w+\{([^,]+),", bib.read_text(encoding="utf-8")) if bib.exists() else []
    cited = {m for n in notes.values() for m in re.findall(r'relevance: "([^"]+)"', n["fm"])}
    cited |= {m for n in notes.values() for m in re.findall(r"papers/([^/\s]+?)\.pdf", n["fm"])}
    uncited = [k for k in keys if k not in cited]
    missing_keys = sorted(cited - set(keys))

    pdfs = 0
    pdf_missing = []
    for k, n in topics:
        for f in re.findall(r"file:\s*(\S+?\.pdf)", n["fm"]):
            if (n["path"].parent / f).exists():
                pdfs += 1
            else:
                pdf_missing.append(f)

    L = [f"# Research status report ({date.today().isoformat()})", ""]
    L += [f"Notes: {len(notes)}. Requirements: {len(reqs)}. Constraints: {len(cons)}. Topics: {len(topics)}.", ""]
    L += [
        "## Requirements",
        "",
        table(
            [
                (f"[[{k}]]", n["title"], strength(n["text"]), n["sources"], n["papers"])
                for k, n in notes.items()
                if n in reqs
            ],
            ["Id", "Title", "Evidence", "Sources", "Papers"],
        ),
        "",
    ]
    L += [
        "## Constraints",
        "",
        table(
            [(f"[[{k}]]", n["title"], n["sources"], n["papers"]) for k, n in notes.items() if n in cons],
            ["Id", "Title", "Sources", "Papers"],
        ),
        "",
    ]
    L += [
        "## Topics",
        "",
        table(
            [(f"[[{k}]]", n["title"], n["sources"], n["papers"]) for k, n in topics],
            ["Id", "Title", "Sources", "Papers"],
        ),
        "",
    ]
    L += ["## Health checks", ""]
    L += [f"- Broken wiki-links: {len(broken)}" + ("".join(f"\n  - {s} -> {t}" for s, t in broken))]
    L += [f"- Requirements with fewer than 2 sources and papers combined: {', '.join(thin) or 'none'}"]
    L += [
        f"- BibTeX entries: {len(keys)}; not cited by any note: {len(uncited)}"
        + ("".join(f"\n  - {k}" for k in uncited))
    ]
    L += [f"- Source keys used in notes but missing from {bib.name}: {', '.join(missing_keys) or 'none'}"]
    L += [
        f"- Paper PDFs present: {pdfs}; listed but missing: {len(pdf_missing)}"
        + ("".join(f"\n  - {f}" for f in pdf_missing))
    ]
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"{len(reqs)} requirements, {len(cons)} constraints, {len(broken)} broken links -> {out}")


if __name__ == "__main__":
    main()
