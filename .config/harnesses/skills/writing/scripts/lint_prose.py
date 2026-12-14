"""Scan prose for candidate LLM tells and structural excess.

Usage: python3 lint_prose.py PATH [--json] [--strict] [--max-dash-density N]

Findings are candidates for a human or calling agent to judge, not verdicts.
Pattern ids refer to ../prose/references/patterns.md and ../structure/SKILL.md. Exit status is 0 unless --strict is
given and a high-tier pattern fires.
"""

import argparse
import json
import re
import statistics
import sys
from pathlib import Path
from typing import TypedDict

TIER_ONE = {"P01", "P02", "P03", "P05", "P06", "P07", "P09", "P10", "P11", "P13", "P20", "P21", "P22", "P23"}

WATCH_WORDS = [
    "delve",
    "intricate",
    "underscore",
    "underscores",
    "pivotal",
    "robust",
    "leverage",
    "leverages",
    "seamless",
    "tapestry",
    "testament",
    "showcase",
    "showcases",
    "meticulous",
    "multifaceted",
    "holistic",
    "crucial",
    "realm",
    "nuanced",
    "paramount",
    "embark",
]

PHRASES = {
    "P01": [
        r"\b(?:it|this|that)(?:'s| is| was)?\s+not\s+(?:just|only|merely|simply|about)\b[^.!?]{0,120}[.!?]\s*"
        r"(?:it|this|that)(?:'s| is)\b",
        r"\b(?:isn't|is not|wasn't|was not)\s+(?:just|only|merely|about)\b",
        r"\bnot\s+just\s+[^,.]{1,60},\s*(?:but|it's|it is)\b",
        r"\bnot\s+only\b[^.!?]{1,100}\bbut\s+also\b",
    ],
    "P02": [
        r"(?m)^\s*(?:here's|here is|let's|let us)\b",
        r"\b(?:it's|it is) worth noting\b",
        r"\b(?:it's|it is) important to note\b",
        r"\b(?:in today's|in this day and age)\b",
    ],
    "P03": [
        r"\bin conclusion\b",
        r"\bin summary\b",
        r"\bto sum up\b",
        r"\bthe key takeaway\b",
        r"\bthat (?:said|being said),",
    ],
    "P05": [
        r"\b(?:highlighting|underscoring|emphasizing|showcasing|reflecting|symbolizing|illustrating)\b",
        r"\b(?:pivotal|crucial)\s+(?:moment|role|step)\b",
        r"\ba testament to\b",
        r"\bmarking a\s+\w+\s+(?:moment|milestone|shift)\b",
    ],
    "P06": [
        r"\bexperts (?:agree|say|believe|note)\b",
        r"\bstudies (?:show|suggest|indicate)\b",
        r"\bresearch (?:shows|suggests|indicates)\b",
        r"\bindustry reports?\b",
        r"\bsources say\b",
    ],
    "P13": [
        r"\bgreat question\b",
        r"\bexcellent question\b",
        r"\byou(?:'re| are) absolutely right\b",
        r"\bi hope this helps\b",
        r"\bhappy to help\b",
        r"\blet me know if you\b",
    ],
    "P14": [
        r"\b(?:could|may|might|would)\s+(?:potentially|possibly|conceivably)\b",
        r"\bpotentially possibly\b",
        r"\bmay or may not\b",
        r"\bit (?:could|may|might) be argued\b",
    ],
    "P16": [
        r"\blet that sink in\b",
        r"\bfull stop\b",
        r"\bthat's it\.\s*that's\b",
    ],
    "P17": [
        r"\bthis (?:section|article|document|guide|report) (?:will|explores|covers|walks)\b",
        r"\b(?:the )?(?:table|figure|chart) (?:below|above) (?:shows|compares|summarizes)\b",
        r"\bin this section\b",
        r"\bsection \d+\b",
        r"\bhow to use this (?:guide|report|document)\b",
        r"\bread (?:it|this|these) in (?:this|that|the following) order\b",
    ],
    "P20": [
        r"(?m)(?:^|[.!?]\s+)(?:Before|After|When|While|If|Once|During|Unless|Until)\b[^.!?\n]{3,80},\s+"
        r"(?:learn|read|check|review|use|set|make|keep|write|run|call|send|ask|confirm|ensure|avoid|start|stop|"
        r"choose|pick|add|remove|update|apply|prepare|bring|book|schedule|verify|test|open|close|save|copy|move|"
        r"delete)\b",
    ],
    "P22": [
        r"\bthis (?:guide|report|document|article|note) (?:is|was) (?:for|written for|aimed at)\b",
        r"\bwe assume (?:that )?you\b",
        r"\byou (?:already )?know (?:what|that|how|the)\b",
        r"\bthe (?:goal|purpose|aim|point) of this (?:guide|report|document)\b",
        r"\b(?:sections?|chapters?) \d+(?: to \d+)? (?:hold|contain|cover|explain)\b",
    ],
}

NOMINALIZATION = re.compile(r"\b\w{4,}(?:tion|ment|ance|ence|ity|ness)s?\s+of\s+(?:the\s+)?\w+", re.I)

BRITISH_SPELLINGS = {
    "analyse": "analyze",
    "analysed": "analyzed",
    "analysing": "analyzing",
    "artefact": "artifact",
    "artefacts": "artifacts",
    "behaviour": "behavior",
    "behavioural": "behavioral",
    "behaviours": "behaviors",
    "cancelled": "canceled",
    "catalogue": "catalog",
    "catalogues": "catalogs",
    "categorise": "categorize",
    "centre": "center",
    "centred": "centered",
    "centres": "centers",
    "characterise": "characterize",
    "colour": "color",
    "colours": "colors",
    "defence": "defense",
    "emphasise": "emphasize",
    "emphasised": "emphasized",
    "favour": "favor",
    "favourite": "favorite",
    "fulfil": "fulfill",
    "grey": "gray",
    "honour": "honor",
    "judgement": "judgment",
    "labelled": "labeled",
    "labour": "labor",
    "licence": "license",
    "maximise": "maximize",
    "minimise": "minimize",
    "modelling": "modeling",
    "neighbour": "neighbor",
    "nominalisation": "nominalization",
    "nominalisations": "nominalizations",
    "offence": "offense",
    "optimise": "optimize",
    "organisation": "organization",
    "organisations": "organizations",
    "organise": "organize",
    "organised": "organized",
    "practise": "practice",
    "prioritise": "prioritize",
    "programme": "program",
    "programmes": "programs",
    "realise": "realize",
    "recognise": "recognize",
    "recognised": "recognized",
    "recognising": "recognizing",
    "rumour": "rumor",
    "sceptical": "skeptical",
    "specialise": "specialize",
    "standardise": "standardize",
    "summarise": "summarize",
    "summarised": "summarized",
    "towards": "toward",
    "travelled": "traveled",
    "utilise": "utilize",
    "whilst": "while",
}
TRIAD = re.compile(r"\b\w+, \w+, and \w+\b")
FIRST_SINGULAR = re.compile(r"(?<![\w'])(?:I|I'm|I've|I'd|I'll|my|mine)(?![\w'])")
SUBORDINATORS = re.compile(
    r"\b(?:because|although|though|while|whereas|unless|until|since|after|before|when|if|which|that|who|whose|where)\b",
    re.I,
)
COORDINATORS = re.compile(r"\b(?:and|but|or|so|yet|nor)\b", re.I)
MARKDOWN_HEADING = re.compile(r"^#{1,6}\s+\S")
NUMBERED_HEADING = re.compile(r"^(\d+(?:\.\d+)*)\.?\s+(.+)$")
BULLET = re.compile(r"^\s*[-*+]\s+\S")
INLINE_HEADER_BULLET = re.compile(r"^\s*[-*+]\s+\*\*[^*]+\*\*")
BOLD = re.compile(r"\*\*[^*\n]+\*\*")
TITLE_AUDIENCE = re.compile(
    r"(?i)\b(?:a|an|the)\s+[\w-]*(?:\s+[\w-]+){0,4}\s+(?:guide|handbook|playbook|primer)\b"
    r"|\b(?:guide|handbook|playbook|primer)\s+(?:for|to)\b"
    r"|\bfor\s+(?:busy|new|junior|senior|technical|non-?technical|jargon[- ]averse|inexperienced|unexperienced)\b"
    r"|\bfor\s+(?:sales\s+engineers?|engineers?|managers?|executives?|beginners?|readers?|developers?|customers?|"
    r"operators?|administrators?|admins?|teams?)\b"
    r"|\byou\b|\byour\b"
)
TABLE_RULE = re.compile(r"^\s*\|?[\s:|-]*-{3,}[\s:|-]*\|?\s*$")

ABBREVIATIONS = ("e.g.", "i.e.", "et al.", "vs.", "etc.", "Dr.", "Mr.", "Ms.", "Fig.", "No.")


class Finding(TypedDict, total=False):
    id: str
    line: int
    excerpt: str
    word: str


class Metrics(TypedDict):
    words: int
    sentences: int
    mean_sentence_words: float
    sentence_length_sd: float
    headings: int
    headings_per_1000_words: float
    bullets: int
    bold_spans: int
    em_dashes: int
    em_dashes_per_1000_words: float
    first_person_singular: int
    watch_word_total: int
    watch_words: dict[str, int]
    nominalization_phrases: int
    triads: int
    similar_length_runs: int
    compound_complex_sentences: int


class Result(TypedDict):
    file: str
    metrics: Metrics
    findings: list[Finding]


def is_heading(line: str) -> bool:
    """Treat short numbered lines as headings too, since plain-text reports number sections without ``#``.

    Args:
        line: One line of the document.

    Returns:
        True when the line is a markdown heading or a short numbered title without trailing punctuation.
    """
    stripped = line.strip()
    if not stripped:
        return False
    if MARKDOWN_HEADING.match(stripped):
        return True
    match = NUMBERED_HEADING.match(stripped)
    if not match:
        return False
    title = match.group(2)
    word_count = len(re.findall(r"\b[\w'-]+\b", title))
    return word_count <= 8 and not re.search(r"[.,;]$", title)


def sentences(text: str) -> list[str]:
    """Split on terminal punctuation, masking common abbreviations so "e.g." does not end a sentence.

    Args:
        text: Prose to split.

    Returns:
        Non-empty, stripped sentences in document order.
    """
    protected = text
    for index, abbreviation in enumerate(ABBREVIATIONS):
        protected = protected.replace(abbreviation, f"\x00{index}\x00")
    parts = re.split(r"(?<=[.!?])\s+", protected)
    restored = []
    for part in parts:
        for index, abbreviation in enumerate(ABBREVIATIONS):
            part = part.replace(f"\x00{index}\x00", abbreviation)
        if part.strip():
            restored.append(part.strip())
    return restored


def excerpt(text: str, start: int, end: int, width: int = 100) -> str:
    """Return a whitespace-collapsed snippet around a match so findings fit on one report line.

    Args:
        text: Full document text.
        start: Match start offset.
        end: Match end offset.
        width: Maximum snippet length in characters.

    Returns:
        The single-line snippet, truncated to ``width``.
    """
    snippet = text[max(0, start - 20) : min(len(text), end + 40)].replace("\n", " ")
    return re.sub(r"\s+", " ", snippet).strip()[:width]


def without_code(text: str) -> str:
    """Drop fenced and inline code so identifiers like ``my_var`` or ``colour`` do not count as prose.

    Args:
        text: Markdown document text.

    Returns:
        The text with fenced blocks and inline code spans removed.
    """
    fenced = re.sub(r"(?s)^```.*?^```", "", text, flags=re.M)
    return re.sub(r"`[^`\n]*`", "", fenced)


def title_span(text: str) -> tuple[str, int, int, int]:
    """Locate the title so it can be checked for audience framing and excluded from sentence metrics.

    Skips YAML front matter. A short unpunctuated first line is assumed to wrap onto the next line.

    Args:
        text: Full document text.

    Returns:
        The title text, its 1-based line number, and its start and end character offsets.
    """
    lines = text.split("\n")
    offsets: list[int] = []
    running = 0
    for line in lines:
        offsets.append(running)
        running += len(line) + 1
    index = 0
    if lines and lines[0].strip() == "---":
        for offset in range(1, len(lines)):
            if lines[offset].strip() == "---":
                index = offset + 1
                break
    while index < len(lines) and not lines[index].strip():
        index += 1
    if index >= len(lines):
        return "", index + 1, len(text), len(text)
    start = offsets[index]
    if lines[index].lstrip().startswith("#"):
        return lines[index].lstrip("#").strip(), index + 1, start, start + len(lines[index])
    first_line = index + 1
    first = lines[index].strip()
    # A first line ending in sentence punctuation is prose (a one-line message), not a title.
    if first.endswith((".", "?", "!")):
        return "", first_line, start, start
    collected = [first]
    end = offsets[index] + len(lines[index])
    index += 1
    wraps = len(first) < 45 and not first.endswith((".", ":", "?", "!"))
    if wraps and index < len(lines) and lines[index].strip():
        collected.append(lines[index].strip())
        end = offsets[index] + len(lines[index])
    return " ".join(collected), first_line, start, end


def title_findings(title: str, line: int) -> list[Finding]:
    """Flag titles that name the audience or the document genre instead of the subject.

    Args:
        title: Title text from ``title_span``.
        line: 1-based line number of the title.

    Returns:
        A single P23 finding, or an empty list.
    """
    if title and TITLE_AUDIENCE.search(title):
        return [{"id": "P23", "line": line, "excerpt": title[:100]}]
    return []


def spelling_findings(text: str) -> list[Finding]:
    """Flag British spellings because the house style is American English.

    Args:
        text: Document text with code already removed.

    Returns:
        One SPELL finding per occurrence, each suggesting the American form.
    """
    findings: list[Finding] = []
    for british, american in BRITISH_SPELLINGS.items():
        for match in re.finditer(rf"\b{british}\b", text, re.I):
            findings.append(
                {
                    "id": "SPELL",
                    "line": text.count("\n", 0, match.start()) + 1,
                    "excerpt": f"{match.group(0)} -> {american}",
                }
            )
    return findings


def phrase_findings(text: str, per_pattern_cap: int = 10) -> list[Finding]:
    """Match stock phrases per pattern id, capping hits so one noisy pattern cannot bury the rest.

    Args:
        text: Full document text.
        per_pattern_cap: Maximum line-level findings kept per pattern id; the remainder collapse into one summary.

    Returns:
        Findings ordered by pattern id, then line.
    """
    findings: list[Finding] = []
    for pattern_id, patterns in PHRASES.items():
        hits: list[Finding] = []
        for pattern in patterns:
            for match in re.finditer(pattern, text, re.I):
                hits.append(
                    {
                        "id": pattern_id,
                        "line": text.count("\n", 0, match.start()) + 1,
                        "excerpt": excerpt(text, match.start(), match.end()),
                    }
                )
        hits.sort(key=lambda hit: hit["line"])
        if len(hits) > per_pattern_cap:
            extra = len(hits) - per_pattern_cap
            hits = hits[:per_pattern_cap]
            hits.append({"id": pattern_id, "line": 0, "excerpt": f"{extra} more {pattern_id} hits"})
        findings.extend(hits)
    return findings


def watch_word_findings(text: str) -> tuple[dict[str, int], list[Finding]]:
    """Count watch words; a single use is normal, so only repeats (or the strongest tells) are flagged.

    Args:
        text: Full document text.

    Returns:
        Per-word counts for metrics, and P07 findings for flagged words sorted by count.
    """
    counts: dict[str, int] = {}
    for word in WATCH_WORDS:
        found = re.findall(rf"\b{word}\b", text, re.I)
        if found:
            counts[word] = len(found)
    flagged = {word: count for word, count in counts.items() if count >= 2}
    tier_one = {"delve", "tapestry", "testament"}
    flagged.update({word: counts[word] for word in tier_one & counts.keys()})
    findings: list[Finding] = [
        {"id": "P07", "line": 0, "excerpt": f"{word} x{count}", "word": word}
        for word, count in sorted(flagged.items(), key=lambda item: -item[1])
    ]
    return counts, findings


def structure_findings(text: str) -> tuple[list[Finding], int]:
    """Flag thin sections (over-headed documents) and bold inline-header bullets.

    Args:
        text: Full document text.

    Returns:
        P11 and P10 findings, and the total heading count for metrics.
    """
    findings: list[Finding] = []
    lines = text.split("\n")
    headings = [(number, line) for number, line in enumerate(lines, 1) if is_heading(line)]
    content_under: list[int] = []
    for number, _ in headings:
        content = 0
        in_fence = False
        for line in lines[number:]:
            if line.lstrip().startswith("```"):
                in_fence = not in_fence
                content += 1
                continue
            if not in_fence and is_heading(line):
                break
            if line.strip():
                content += 1
        content_under.append(content)
    thin = [
        number
        for (number, line), count in zip(headings, content_under, strict=True)
        if count < 4 and not line.lstrip().startswith("# ")
    ]
    for number in thin[:3]:
        findings.append({"id": "P11", "line": number, "excerpt": lines[number - 1].strip()[:80]})
    if len(thin) > 3:
        findings.append({"id": "P11", "line": 0, "excerpt": f"{len(thin)} sections with fewer than four content lines"})
    for number, line in enumerate(lines, 1):
        if INLINE_HEADER_BULLET.match(line):
            findings.append({"id": "P10", "line": number, "excerpt": line.strip()[:80]})
    return findings, len(headings)


def em_dash_metrics(text: str) -> tuple[int, float]:
    """Count em dashes, ignoring markdown table rules whose ``---`` would otherwise inflate the count.

    Args:
        text: Full document text.

    Returns:
        The em dash count and the density per 1000 words.
    """
    prose = "\n".join(line for line in text.split("\n") if not TABLE_RULE.match(line))
    count = len(re.findall(r"—|\s---\s", prose))
    words = max(len(re.findall(r"\b[\w'-]+\b", text)), 1)
    return count, round(count / words * 1000, 2)


def monotony(sentence_list: list[str]) -> int:
    """Count sliding windows of four sentences whose lengths sit within 20% (or two words) of each other.

    Args:
        sentence_list: Sentences in document order.

    Returns:
        The number of similar-length windows; overlapping windows each count.
    """
    lengths = [len(re.findall(r"\b[\w'-]+\b", sentence)) for sentence in sentence_list]
    runs = 0
    for start in range(len(lengths) - 3):
        window = lengths[start : start + 4]
        mean = statistics.fmean(window)
        if mean and max(window) - min(window) <= max(2, mean * 0.2):
            runs += 1
    return runs


def compound_complex(sentence: str) -> bool:
    """Judge whether a sentence stacks enough clauses to be hard to parse.

    Table rows and column-aligned text are skipped because the sentence splitter merges them into long pseudo-sentences.

    Args:
        sentence: One sentence.

    Returns:
        True when the sentence is very long or stacks subordinate and coordinate clauses.
    """
    if "|" in sentence or len(re.findall(r" {3,}", sentence)) >= 2:
        return False
    words = len(re.findall(r"\b[\w'-]+\b", sentence))
    subordinate_count = len(SUBORDINATORS.findall(sentence))
    coordinate_count = len(COORDINATORS.findall(sentence))
    stacked_coordination = words >= 25 and subordinate_count >= 1 and coordinate_count >= 2
    stacked_subordination = words >= 30 and subordinate_count >= 2
    return words >= 45 or stacked_coordination or stacked_subordination


def shape_findings(sentence_list: list[str]) -> list[Finding]:
    """Report compound-complex sentences, capped at ten to keep the report readable.

    Args:
        sentence_list: Sentences in document order.

    Returns:
        Up to ten P21 findings.
    """
    findings: list[Finding] = []
    for sentence in sentence_list:
        if compound_complex(sentence):
            words = len(re.findall(r"\b[\w'-]+\b", sentence))
            findings.append({"id": "P21", "line": 0, "excerpt": f"{words} words: {sentence[:90]}"})
    return findings[:10]


def lint(path: Path, max_dash_density: float) -> Result:
    """Run every check on one file; the title is excluded from sentence metrics so it does not skew lengths.

    Args:
        path: Prose file to scan.
        max_dash_density: Em dashes per 1000 words above which P09 fires.

    Returns:
        The file path, document metrics, and findings sorted with line-level findings first.
    """
    text = path.read_text(encoding="utf-8", errors="replace")
    title, title_line, title_start, title_end = title_span(text)
    body = text[:title_start] + "\n" + text[title_end:]
    sentence_list = sentences(body)
    words = len(re.findall(r"\b[\w'-]+\b", text))
    dash_count, dash_density = em_dash_metrics(text)
    watch_counts, watch_findings = watch_word_findings(text)
    findings: list[Finding] = phrase_findings(text)
    structure, heading_count = structure_findings(text)
    findings.extend(structure)
    findings.extend(watch_findings)
    if dash_density > max_dash_density:
        findings.append({"id": "P09", "line": 0, "excerpt": f"{dash_count} em dashes, {dash_density}/1000 words"})
    nominalizations = len(NOMINALIZATION.findall(text))
    if nominalizations >= 3:
        findings.append({"id": "P08", "line": 0, "excerpt": f"{nominalizations} nominalization phrases"})
    triad_count = len(TRIAD.findall(text))
    if triad_count >= 4:
        findings.append({"id": "P04", "line": 0, "excerpt": f"{triad_count} three-item sequences"})
    singular = len(FIRST_SINGULAR.findall(without_code(text)))
    findings.extend(spelling_findings(without_code(text)))
    findings.extend(title_findings(title, title_line))
    if singular:
        findings.append({"id": "VOICE", "line": 0, "excerpt": f"{singular} first-person singular uses"})
    monotone_runs = monotony(sentence_list)
    if monotone_runs >= 2:
        findings.append({"id": "P12", "line": 0, "excerpt": f"{monotone_runs} runs of four similar-length sentences"})
    findings.extend(shape_findings(sentence_list))
    compound_complex_count = len([sentence for sentence in sentence_list if compound_complex(sentence)])
    bullet_count = len([line for line in text.split("\n") if BULLET.match(line)])
    bold_count = len(BOLD.findall(text))
    if bold_count >= 8:
        findings.append({"id": "P10", "line": 0, "excerpt": f"{bold_count} bold spans"})

    lengths = [len(re.findall(r"\b[\w'-]+\b", sentence)) for sentence in sentence_list if sentence]
    metrics = Metrics(
        words=words,
        sentences=len(sentence_list),
        mean_sentence_words=round(statistics.fmean(lengths), 1) if lengths else 0,
        sentence_length_sd=round(statistics.pstdev(lengths), 1) if len(lengths) > 1 else 0,
        headings=heading_count,
        headings_per_1000_words=round(heading_count / max(words, 1) * 1000, 2),
        bullets=bullet_count,
        bold_spans=bold_count,
        em_dashes=dash_count,
        em_dashes_per_1000_words=dash_density,
        first_person_singular=singular,
        watch_word_total=sum(watch_counts.values()),
        watch_words=dict(sorted(watch_counts.items(), key=lambda item: -item[1])),
        nominalization_phrases=nominalizations,
        triads=triad_count,
        similar_length_runs=monotone_runs,
        compound_complex_sentences=compound_complex_count,
    )
    findings.sort(key=lambda finding: (finding["line"] == 0, finding["line"], finding["id"]))
    return Result(file=str(path), metrics=metrics, findings=findings)


def main() -> None:
    """Command-line entry point; exits 1 under ``--strict`` when an act-now finding fires."""
    parser = argparse.ArgumentParser(description="Scan prose for candidate LLM tells.")
    parser.add_argument("path", type=Path)
    parser.add_argument("--json", action="store_true")
    parser.add_argument(
        "--strict", action="store_true", help="exit 1 when a high-tier pattern or a British spelling fires"
    )
    parser.add_argument("--max-dash-density", type=float, default=2.0, help="em dashes per 1000 words")
    arguments = parser.parse_args()

    result = lint(arguments.path, arguments.max_dash_density)
    counts: dict[str, int] = {}
    for finding in result["findings"]:
        pattern_id = finding["id"]
        counts[pattern_id] = counts.get(pattern_id, 0) + 1

    if arguments.json:
        payload = dict(result)
        payload["counts_by_pattern"] = counts
        print(json.dumps(payload, indent=2))
    else:
        print(f"{arguments.path}: {result['metrics']['words']} words, {len(result['findings'])} findings")
        for pattern_id, count in sorted(counts.items()):
            tier = "house" if pattern_id == "SPELL" else "act" if pattern_id in TIER_ONE else "judge"
            print(f"  {pattern_id:6} {count:3}  {tier}")
        for finding in result["findings"][:40]:
            location = f"line {finding['line']}" if finding["line"] else "document"
            print(f"  {finding['id']:6} {location:10} {finding['excerpt']}")

    act_now = [finding for finding in result["findings"] if finding["id"] in TIER_ONE or finding["id"] == "SPELL"]
    if arguments.strict and act_now:
        sys.exit(1)


if __name__ == "__main__":
    main()
