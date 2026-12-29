#!/usr/bin/env python3
"""Render reports/*.md to PDF: pandoc -> HTML -> headless Chrome. Slides: one landscape page per slide."""

import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

root = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "reports")
chrome = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chrome")
CSS_DOC = """
@page {
    size: A4;
    margin: 16mm 14mm;
}
body {
    font-family: Helvetica, Arial, sans-serif;
    font-size: 10pt;
    line-height: 1.4;
    color: #111;
}
h1 {
    font-size: 20pt;
}
h2 {
    font-size: 14pt;
    border-bottom: 1px solid #ccc;
    padding-bottom: 2px;
    margin-top: 18pt;
}
h3 {
    font-size: 11.5pt;
}
table {
    border-collapse: collapse;
    width: 100%;
    font-size: 8.5pt;
    margin: 8pt 0;
}
th, td {
    border: 1px solid #bbb;
    padding: 3px 5px;
    vertical-align: top;
}
th {
    background: #eee;
}
tr {
    page-break-inside: avoid;
}
code {
    font-size: 9pt;
    background: #f3f3f3;
    padding: 0 2px;
}
"""
CSS_SLIDES = """
@page {
    size: A4 landscape;
    margin: 8mm 10mm;
}
body {
    font-family: Helvetica, Arial, sans-serif;
    font-size: 11.5pt;
    line-height: 1.3;
    color: #111;
}
.slide {
    page-break-after: always;
    height: 190mm;
    overflow: hidden;
}
.slide:last-child {
    page-break-after: auto;
}
h1 {
    font-size: 19pt;
    margin: 0 0 5pt 0;
}
p {
    margin: 3pt 0;
}
ul, ol {
    margin: 2pt 0 2pt 14pt;
    padding: 0;
}
li {
    margin: 0;
}
table {
    border-collapse: collapse;
    width: 100%;
    font-size: 9.6pt;
    margin: 6pt 0;
}
th, td {
    border: 1px solid #bbb;
    padding: 2px 4px;
    vertical-align: top;
}
th {
    background: #eee;
}
"""


def strip_front(t):
    return re.sub(r"\A---\n.*?\n---\n", "", t, flags=re.S)


def pandoc_html(md):
    return subprocess.run(
        ["pandoc", "-f", "gfm", "-t", "html"], input=md, text=True, capture_output=True, check=True
    ).stdout


def to_pdf(html, pdf):
    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False) as f:
        f.write(html)
        p = f.name
    subprocess.run(
        [
            chrome,
            "--headless=new",
            "--no-sandbox",
            "--disable-gpu",
            "--no-pdf-header-footer",
            f"--print-to-pdf={pdf}",
            f"file://{p}",
        ],
        check=True,
        capture_output=True,
    )


for md in sorted(root.glob("*.md")):
    text = strip_front(md.read_text())
    if md.stem == "slides":
        parts = [s.strip() for s in text.split("<!-- slide -->") if s.strip()]
        body = "".join(f'<div class="slide">{pandoc_html(s)}</div>' for s in parts)
        css = CSS_SLIDES
    else:
        body = pandoc_html(text)
        css = CSS_DOC
    html = f"<!doctype html><html><head><meta charset='utf-8'><style>{css}</style></head><body>{body}</body></html>"
    to_pdf(html, str(md.with_suffix(".pdf")))
    print("wrote", md.with_suffix(".pdf"))
