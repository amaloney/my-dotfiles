#!/usr/bin/env python3
"""Build bi-temporal code knowledge graph.

Extracts code entities and relationships with temporal tracking from git history.
Stores in SQLite (temporal/relational queries) + ChromaDB (semantic search).
"""

import argparse
import ast
import contextlib
import hashlib
import json
import re
import sqlite3
import subprocess
import sys
import textwrap
import tomllib
from collections.abc import Sequence
from concurrent.futures import Executor, ProcessPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from itertools import repeat
from pathlib import Path
from typing import NamedTuple

import chromadb.errors
from chroma_server import (
    ModelMismatchError,
    TeiEmbeddingFunction,
    build_lock,
    check_collection_model,
    chroma_client,
    collection_metadata,
    embedding_function,
    publish_collection,
    repo_database,
    staging_collection,
)
from chromadb.api.models.Collection import Collection
from extract_rust import CARGO_MANIFEST, EXCLUDE_DIRS_RUST, RUST_AVAILABLE, RUST_INSTALL_HINT, extract_rust

DEFAULT_COLLECTION = "code_entities"
# Chroma's own rule; checking up front names the bad key instead of failing mid-build
COLLECTION_NAME_PATTERN = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._-]+[a-zA-Z0-9]")
TEXT_SUFFIXES = frozenset(
    {".md", ".lua", ".sh", ".bash", ".yaml", ".yml", ".toml", ".json", ".xml", ".js", ".scm", ".txt"}
)
TEXT_ENTITY_TYPES = frozenset({"section", "file"})
MAX_TEXT_BYTES = 200_000
# Splits only very long sections; the embedding server truncates by tokens (EMBED_MAX_TOKENS), not this
MAX_CHUNK_LINES = 400
MARKDOWN_HEADING = re.compile(r"#{1,6}\s+(.+)")
# Prefixes commit lines in the first-commit log so they cannot be mistaken for name-status lines
COMMIT_LINE_MARKER = "commit\x1f"
# Larger Chroma add() calls amortize HTTP round trips; capped at the server's own limit at runtime
EMBED_BATCH_SIZE = 1000
# Files per pool task: per-file parsing is milliseconds, so batching keeps IPC overhead from dominating
EXTRACTION_CHUNKSIZE = 16
FUNCTION_TYPES = frozenset({"function", "method"})
# Split layout (.harness/research/2026-12-17/embedding-decision.md): a function's docstring and body are embedded
# apart and it ranks by the nearer one; classes and text chunks keep one combined document
DOCSTRING_FACET = "docstring"
# Kept apart from author text so evaluation and queries can tell model-written descriptions from the author's
GENERATED_DOCSTRING_FACET = "docstring:generated"
DOCSTRING_FACETS = frozenset({DOCSTRING_FACET, GENERATED_DOCSTRING_FACET})
BODY_FACET = "body"
COMBINED_FACET = "combined"
# No entity has more entries than this, so fetching this many times N leaves N distinct entities after dedupe
ENTRIES_PER_ENTITY = 2
# Code nesting from outermost to innermost; text chunks sit outside it
LEVELS = ("package", "module", "class", "function", "method")
# Their code is indexed per definition already, so their own entry is the docstring alone
CONTAINER_TYPES = frozenset({"package", "module"})
PACKAGE_INIT = "__init__.py"
CONFIG_PATH = Path(__file__).parent / "index_config.json"
# Tests stay in the SQLite graph so `callers` and `impact` still reach them, but get no vectors or terms
DEFAULT_EMBED_EXCLUDE = ("**/tests/**", "**/test/**", "**/test_*.py", "**/*_test.py", "**/conftest.py")
IDENTIFIER = re.compile(r"\w+")
# Acronym runs stop before a capitalised word (`HTTPResponse` -> `HTTP`, `Response`); digits stand alone
CAMEL_CASE_PART = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+")


class TextChunk(NamedTuple):
    """Contiguous run of lines from a text file, before it becomes a CodeEntity."""

    name: str
    line_start: int
    lines: list[str]


@dataclass
class CodeEntity:
    """Code entity with bi-temporal tracking."""

    name: str
    entity_type: str
    qualified_name: str
    file_path: str
    line_start: int
    line_end: int | None
    signature: str | None
    docstring: str | None
    parent_id: str | None
    decorators: list[str]
    is_async: bool = False
    is_property: bool = False
    source_code: str = ""
    # From the generated_docstrings side table; only set when the author wrote none
    generated_docstring: str | None = None

    # Bi-temporal (populated from git)
    valid_from: str = ""
    valid_until: str | None = None
    commit_sha_from: str = ""
    commit_sha_until: str | None = None
    indexed_at: str = ""

    def get_id(self) -> str:
        """Derive a stable ID from file, qualified name, and line so re-indexing yields the same IDs.

        Returns:
            Hex digest of `file:qualified_name:line`.
        """
        key = f"{self.file_path}:{self.qualified_name}:{self.line_start}"
        return hashlib.md5(key.encode(), usedforsecurity=False).hexdigest()

    def get_source_hash(self) -> str:  # style:allow - one definition so docgen and the build compare the same hash
        """Fingerprint the source a generated docstring describes, so a changed entity is asked for again.

        Returns:
            SHA-256 hex digest of source_code; for a package, of its `__init__.py`.
        """
        return hashlib.sha256(self.source_code.encode()).hexdigest()

    def to_searchable_text(self) -> str:
        """Combine the entity's fields into one document; the embedding server truncates it by tokens.

        Returns:
            Newline-separated `label: value` lines with the whole source, or the whole chunk for text.
        """
        if self.entity_type in TEXT_ENTITY_TYPES:
            # Chunks are already bounded by MAX_CHUNK_LINES, and prose loses meaning when cut mid-section
            return f"path: {self.qualified_name.split('#', 1)[0]}\n{self.entity_type}: {self.name}\n{self.source_code}"
        parts = [f"{self.entity_type}: {self.name}", f"qualified: {self.qualified_name}"]
        if self.signature:
            parts.append(f"signature: {self.signature}")
        if self.docstring:
            parts.append(f"description: {self.docstring}")
        if self.decorators:
            parts.append(f"decorators: {', '.join(self.decorators)}")
        if self.source_code:
            parts.append(f"code: {self.source_code}")
        return "\n".join(parts)

    def search_documents(self) -> dict[str, str]:
        """Choose the entity's documents under the split layout.

        Returns:
            Facet mapped to the text embedded for it; one entry per Chroma row. Packages and modules get only a
            docstring entry, and none when undescribed.
        """
        description = self.docstring or self.generated_docstring
        description_facet = DOCSTRING_FACET if self.docstring else GENERATED_DOCSTRING_FACET
        if self.entity_type in FUNCTION_TYPES:
            return split_documents(
                self.entity_type, self.name, self.signature, description, self.source_code, description_facet
            )
        if self.entity_type in CONTAINER_TYPES:
            return (
                {description_facet: f"{self.entity_type}: {self.qualified_name}\ndescription: {description}"}
                if description
                else {}
            )
        documents = {COMBINED_FACET: self.to_searchable_text()}
        # An author class docstring is already part of the combined text; a generated one is not
        if description and description_facet == GENERATED_DOCSTRING_FACET:
            documents[description_facet] = (
                f"{self.entity_type}: {self.name}\nsignature: {self.signature}\ndescription: {description}"
            )
        return documents


def strip_docstring(code: str) -> str:
    """Remove a definition's docstring so a docstring query cannot match its own text.

    Args:
        code: One function definition, starting at its `def` line.

    Returns:
        The definition without its docstring literal, dedented; unchanged when there is no docstring.
    """
    code_lines = code.splitlines()
    # Dedent fails when a multi-line string sits left of the body; an `if` wrapper parses any indentation
    is_indented = code_lines[0][:1].isspace()
    module = ast.parse("\n".join(["if True:", *code_lines] if is_indented else code_lines))
    outer = module.body[0]
    function = outer.body[0] if isinstance(outer, ast.If) else outer
    if (
        not isinstance(function, ast.FunctionDef | ast.AsyncFunctionDef)
        or ast.get_docstring(function, clean=False) is None
    ):
        return textwrap.dedent(code)
    line_offset = 1 if is_indented else 0
    docstring_node = function.body[0]
    first_index = docstring_node.lineno - 1 - line_offset
    # ast.parse always sets end_lineno; the fallback only satisfies its Optional type
    last_index = (docstring_node.end_lineno or docstring_node.lineno) - 1 - line_offset
    # ast column offsets count UTF-8 bytes, not characters
    before = code_lines[first_index].encode()[: docstring_node.col_offset].decode().rstrip()
    after = code_lines[last_index].encode()[docstring_node.end_col_offset :].decode()
    kept = [
        *code_lines[:first_index],
        *(part for part in (before, after) if part.strip()),
        *code_lines[last_index + 1 :],
    ]
    return textwrap.dedent("\n".join(kept))


def split_documents(
    entity_type: str,
    name: str,
    signature: str | None,
    docstring: str | None,
    source_code: str,
    docstring_facet: str = DOCSTRING_FACET,
) -> dict[str, str]:
    """Build a function's docstring and body documents, the layout eval_embeddings measured as `split`.

    Args:
        entity_type: `function` or `method`.
        name: Bare function name.
        signature: Definition line.
        docstring: Cleaned docstring; None or empty yields no docstring document.
        source_code: Whole definition text.
        docstring_facet: GENERATED_DOCSTRING_FACET when the docstring came from the side table, not the source.

    Returns:
        docstring_facet (when documented) and BODY_FACET mapped to their texts.
    """
    header = f"{entity_type}: {name}\nsignature: {signature}"
    body = source_code
    documents: dict[str, str] = {}
    if docstring:
        documents[docstring_facet] = f"{header}\ndescription: {docstring}"
    if docstring and docstring_facet == DOCSTRING_FACET:
        # The docstring has its own vector; the body vector was measured without it
        with contextlib.suppress(SyntaxError):  # Rust bodies are not Python and keep their doc comments outside
            body = strip_docstring(source_code)
    documents[BODY_FACET] = f"{header}\ncode: {body}"
    return documents


def best_per_entity(rows: list[dict], limit: int) -> list[dict]:
    """Collapse search hits so an entity matched through several facets ranks once, by its nearest entry.

    Args:
        rows: Hits with `entity_id` and `distance` (None sorts last).
        limit: Maximum entities kept.

    Returns:
        One row per entity, nearest first.
    """
    kept: dict[str, dict] = {}
    for row in sorted(rows, key=lambda row: float("inf") if row["distance"] is None else row["distance"]):
        kept.setdefault(row["entity_id"], row)
    return list(kept.values())[:limit]


@dataclass
class CodeRelation:
    """Relationship between code entities."""

    source_id: str
    target_id: str | None
    target_name: str
    rel_type: str  # calls, inherits, imports, uses_type, decorates, returns, raises
    line_number: int | None
    valid_from: str = ""
    valid_until: str | None = None
    commit_sha_from: str = ""


class RelationExtractor(ast.NodeVisitor):
    """Extract relationships from AST."""

    def __init__(self, source_id: str, file_path: str) -> None:
        """Start collecting relations that all originate from one entity.

        Args:
            source_id: ID of the entity the relations start from.
            file_path: File the entity lives in.
        """
        self.source_id = source_id
        self.file_path = file_path
        self.relations: list[CodeRelation] = []
        self.current_function: str | None = None

    def add_relation(self, target_name: str, rel_type: str, line_number: int) -> None:
        """Append an unresolved relation; build_index fills target_id later.

        Args:
            target_name: Dotted name of the target.
            rel_type: Relation kind, such as `calls` or `imports`.
            line_number: Source line of the reference.
        """
        self.relations.append(
            CodeRelation(
                source_id=self.source_id,
                target_id=None,
                target_name=target_name,
                rel_type=rel_type,
                line_number=line_number,
            )
        )

    def visit_Import(self, node: ast.Import) -> None:
        """Record one `imports` relation per imported module.

        Args:
            node: Import statement.
        """
        for alias in node.names:
            self.add_relation(alias.name, "imports", node.lineno)
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        """Record one `imports` relation per name, qualified by its module.

        Args:
            node: From-import statement.
        """
        module = node.module or ""
        for alias in node.names:
            name = f"{module}.{alias.name}" if module else alias.name
            self.add_relation(name, "imports", node.lineno)
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        """Record a `calls` relation when the callee has a resolvable name.

        Args:
            node: Call expression.
        """
        target = self.get_call_name(node.func)
        if target:
            self.add_relation(target, "calls", node.lineno)
        self.generic_visit(node)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        """Record an `inherits` relation per named base class.

        Args:
            node: Class definition.
        """
        for base in node.bases:
            base_name = self.get_name(base)
            if base_name:
                self.add_relation(base_name, "inherits", node.lineno)
        self.generic_visit(node)

    def visit_Raise(self, node: ast.Raise) -> None:
        """Record a `raises` relation for the raised exception.

        Args:
            node: Raise statement.
        """
        if node.exc:
            exc_name = self.get_name(node.exc)
            if exc_name:
                self.add_relation(exc_name, "raises", node.lineno)
        self.generic_visit(node)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        """Record type relations from the signature, then walk the body.

        Args:
            node: Function definition.
        """
        self.extract_return_type(node)
        self.extract_arg_types(node)
        self.generic_visit(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        """Record type relations from the signature, then walk the body.

        Args:
            node: Async function definition.
        """
        self.extract_return_type(node)
        self.extract_arg_types(node)
        self.generic_visit(node)

    def extract_return_type(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        """Record a `returns` relation, skipping builtins that would flood the graph.

        Args:
            node: Function definition.
        """
        if node.returns:
            ret_type = self.get_name(node.returns)
            if ret_type and not ret_type.startswith(("str", "int", "float", "bool", "None")):
                self.add_relation(ret_type, "returns", node.lineno)

    def extract_arg_types(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        """Record a `uses_type` relation per annotated positional arg, skipping builtins and Any.

        Args:
            node: Function definition.
        """
        for arg in node.args.args:
            if arg.annotation:
                type_name = self.get_name(arg.annotation)
                if type_name and not type_name.startswith(("str", "int", "float", "bool", "None", "Any")):
                    self.add_relation(type_name, "uses_type", node.lineno)

    def get_call_name(self, node: ast.expr) -> str | None:
        """Resolve a callee to a dotted name, unwrapping chained calls like `factory()()`.

        Args:
            node: The `func` part of a call.

        Returns:
            Dotted name, or None for callees such as subscripts or lambdas.
        """
        if isinstance(node, ast.Name):
            return node.id
        elif isinstance(node, ast.Attribute):
            value = self.get_name(node.value)
            if value:
                return f"{value}.{node.attr}"
            return node.attr
        elif isinstance(node, ast.Call):
            return self.get_call_name(node.func)
        return None

    def get_name(self, node: ast.expr) -> str | None:
        """Resolve an expression to a dotted name, dropping subscripts so `list[Foo]` maps to `list`.

        Args:
            node: Expression such as a base class, annotation, or raised exception.

        Returns:
            Dotted name, or None when the expression has no name.
        """
        if isinstance(node, ast.Name):
            return node.id
        elif isinstance(node, ast.Attribute):
            value = self.get_name(node.value)
            if value:
                return f"{value}.{node.attr}"
            return node.attr
        elif isinstance(node, ast.Subscript):
            return self.get_name(node.value)
        elif isinstance(node, ast.Call):
            return self.get_call_name(node.func)
        return None


class CodeExtractor(ast.NodeVisitor):
    """Extract code entities with relationship tracking."""

    def __init__(self, file_path: str, source_lines: list[str], module_name: str) -> None:
        """Start an extractor for one module.

        Args:
            file_path: Path recorded on every extracted entity.
            source_lines: File contents split into lines, used to recover source segments.
            module_name: Dotted module name prefixed onto qualified names.
        """
        self.file_path = file_path
        self.source_lines = source_lines
        self.module_name = module_name
        self.entities: list[CodeEntity] = []
        self.relations: list[CodeRelation] = []
        self.current_class: str | None = None
        self.class_stack: list[str] = []
        # IDs of the definitions enclosing the node being visited, module (or package) first
        self.enclosing_ids: list[str] = []

    def visit_enclosed(self, entity: CodeEntity, node: ast.AST) -> None:
        """Visit a definition's body with the definition as the parent of whatever it holds.

        Args:
            entity: Entity just recorded for node.
            node: Its AST node.
        """
        self.enclosing_ids.append(entity.get_id())
        self.generic_visit(node)
        self.enclosing_ids.pop()

    def visit_Module(self, node: ast.Module) -> None:
        """Record the file as a module, or as its package when it is `__init__.py`, then visit its definitions.

        Args:
            node: Parsed file.
        """
        file_path = Path(self.file_path)
        is_package = file_path.name == PACKAGE_INIT
        qualified = (
            self.module_name.removesuffix(f".{PACKAGE_INIT.removesuffix('.py')}") if is_package else self.module_name
        )
        if qualified == PACKAGE_INIT.removesuffix(".py"):
            # An `__init__.py` at the repo root has no dotted prefix to name the package by
            qualified = file_path.parent.name
        entity = CodeEntity(
            name=qualified.rsplit(".", 1)[-1],
            entity_type="package" if is_package else "module",
            qualified_name=qualified,
            file_path=self.file_path,
            line_start=1,
            line_end=max(1, len(self.source_lines)),
            signature=None,
            docstring=ast.get_docstring(node),
            parent_id=None,  # The enclosing package is linked in link_parents once every package is known
            decorators=[],
            source_code="\n".join(self.source_lines),
        )
        self.entities.append(entity)
        self.visit_enclosed(entity, node)

    def get_qualified_name(self, name: str) -> str:
        """Prefix a name with the module and, inside a class body, the class.

        Args:
            name: Bare entity name.

        Returns:
            Dotted qualified name.
        """
        if self.current_class:
            return f"{self.module_name}.{self.current_class}.{name}"
        return f"{self.module_name}.{name}"

    def get_source(self, node: ast.AST) -> str:
        """Recover a node's source text, falling back to line slicing when segment lookup fails.

        Args:
            node: AST node to recover source for.

        Returns:
            The node's source text, or an empty string when no position info exists.
        """
        try:
            return ast.get_source_segment("\n".join(self.source_lines), node) or ""
        except Exception:
            if hasattr(node, "lineno") and hasattr(node, "end_lineno"):
                return "\n".join(self.source_lines[node.lineno - 1 : node.end_lineno])
            return ""

    def get_decorators(self, node: ast.AST) -> list[str]:
        """Collect decorator names, keeping only the final attribute for dotted or called decorators.

        Args:
            node: Any node; nodes without decorators yield an empty list.

        Returns:
            Decorator names in declaration order.
        """
        decorators = []
        for decorator in getattr(node, "decorator_list", []):
            if isinstance(decorator, ast.Name):
                decorators.append(decorator.id)
            elif isinstance(decorator, ast.Attribute):
                decorators.append(decorator.attr)
            elif isinstance(decorator, ast.Call):
                if isinstance(decorator.func, ast.Name):
                    decorators.append(decorator.func.id)
                elif isinstance(decorator.func, ast.Attribute):
                    decorators.append(decorator.func.attr)
        return decorators

    def get_signature(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
        """Rebuild a `def` line from positional args, annotations, and return type; defaults are omitted.

        Args:
            node: Function definition.

        Returns:
            Signature text such as `async def name(arg: int) -> str`.
        """
        args = []
        for arg in node.args.args:
            arg_str = arg.arg
            if arg.annotation:
                with contextlib.suppress(Exception):
                    arg_str += f": {ast.unparse(arg.annotation)}"
            args.append(arg_str)

        prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
        sig = f"{prefix} {node.name}({', '.join(args)})"
        if node.returns:
            with contextlib.suppress(Exception):
                sig += f" -> {ast.unparse(node.returns)}"
        return sig

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        """Record the class and its `inherits` relations, then visit the body as the current class.

        Args:
            node: Class definition.
        """
        qualified = self.get_qualified_name(node.name)
        bases = [ast.unparse(base) for base in node.bases if hasattr(ast, "unparse")]

        entity = CodeEntity(
            name=node.name,
            entity_type="class",
            qualified_name=qualified,
            file_path=self.file_path,
            line_start=node.lineno,
            line_end=node.end_lineno,
            signature=f"class {node.name}({', '.join(bases)})" if bases else f"class {node.name}",
            docstring=ast.get_docstring(node),
            # Empty only when a caller visits a node below the module directly
            parent_id=self.enclosing_ids[-1] if self.enclosing_ids else None,
            decorators=self.get_decorators(node),
            source_code=self.get_source(node),
        )
        self.entities.append(entity)

        extractor = RelationExtractor(entity.get_id(), self.file_path)
        for base in node.bases:
            base_name = extractor.get_name(base)
            if base_name:
                self.relations.append(
                    CodeRelation(
                        source_id=entity.get_id(),
                        target_id=None,
                        target_name=base_name,
                        rel_type="inherits",
                        line_number=node.lineno,
                    )
                )

        old_class = self.current_class
        self.current_class = node.name
        self.visit_enclosed(entity, node)
        self.current_class = old_class

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        """Record the function with its body's relations.

        Args:
            node: Function definition.
        """
        self.extract_function(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        """Record the coroutine with its body's relations.

        Args:
            node: Async function definition.
        """
        self.extract_function(node, is_async=True)

    def extract_function(self, node: ast.FunctionDef | ast.AsyncFunctionDef, is_async: bool = False) -> None:
        """Append the function entity plus every relation found in its body, then index nested definitions.

        Args:
            node: Function definition.
            is_async: Mark the entity as a coroutine.
        """
        qualified = self.get_qualified_name(node.name)
        decorators = self.get_decorators(node)

        entity = CodeEntity(
            name=node.name,
            entity_type="method" if self.current_class else "function",
            qualified_name=qualified,
            file_path=self.file_path,
            line_start=node.lineno,
            line_end=node.end_lineno,
            signature=self.get_signature(node),
            docstring=ast.get_docstring(node),
            # Empty only when a caller visits a node below the module directly
            parent_id=self.enclosing_ids[-1] if self.enclosing_ids else None,
            decorators=decorators,
            is_async=is_async,
            is_property="property" in decorators,
            source_code=self.get_source(node),
        )
        self.entities.append(entity)

        extractor = RelationExtractor(entity.get_id(), self.file_path)
        extractor.visit(node)
        self.relations.extend(extractor.relations)

        self.visit_enclosed(entity, node)


def get_git_info(repo_path: Path) -> tuple[str, str]:
    """Get current commit SHA and timestamp.

    Args:
        repo_path: Repository root.

    Returns:
        HEAD SHA and commit time; `unknown` and the current time outside a git repo.
    """
    try:
        sha = subprocess.check_output(
            ["git", "rev-parse", "HEAD"],  # noqa: S607 git is resolved from PATH like any developer tool
            cwd=repo_path,
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        timestamp = subprocess.check_output(
            ["git", "log", "-1", "--format=%cI"],  # noqa: S607 git is resolved from PATH like any developer tool
            cwd=repo_path,
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        return sha, timestamp
    except Exception:
        now = datetime.now().isoformat()
        return "unknown", now


def load_first_commits(repo_path: Path) -> dict[str, tuple[str, str]]:
    """Map every file to the commit that first added it, following renames, from one oldest-first log pass.

    One `git log` replaces a `git log --follow` per file, which dominated build time on large repos.

    Args:
        repo_path: Directory inside the repository; keys are relative to it.

    Returns:
        repo_path-relative POSIX path mapped to (SHA, ISO commit time); empty outside a git repo or when git fails.
    """
    try:
        log_output = subprocess.check_output(  # noqa: S603 argv is fixed
            [  # noqa: S607 git is resolved from PATH like any developer tool
                "git",
                "-c",
                "core.quotePath=false",  # Keep non-ASCII paths verbatim so they match Path.as_posix()
                "log",
                "--reverse",
                "--topo-order",  # Parents before children even when commit dates are skewed
                # Merges otherwise show no diff, leaving paths that a merge added, removed, or renamed out of sync
                "--diff-merges=first-parent",
                "-M",
                "--relative",
                "--name-status",
                # Deletes too, so a path reused after deletion is not stamped with its dead namesake's birth
                "--diff-filter=ADR",
                f"--format={COMMIT_LINE_MARKER}%H %cI",
            ],
            cwd=repo_path,
            text=True,
            stderr=subprocess.DEVNULL,
        )
    except (OSError, subprocess.CalledProcessError):
        return {}

    first_commits: dict[str, tuple[str, str]] = {}
    current_commit = ("", "")
    for line in log_output.splitlines():
        if line.startswith(COMMIT_LINE_MARKER):
            commit_sha, _, commit_time = line.removeprefix(COMMIT_LINE_MARKER).partition(" ")
            current_commit = (commit_sha, commit_time)
            continue
        status, *paths = line.split("\t")
        if status.startswith("R") and len(paths) == 2:
            old_path, new_path = paths
            # A renamed file inherits its old path's birth; a merge repeating a branch's rename keeps it too
            first_commits[new_path] = first_commits.pop(old_path, first_commits.get(new_path, current_commit))
        elif status == "A" and paths:
            # Parallel branches can each add the path; the first one in topological order wins
            first_commits.setdefault(paths[0], current_commit)
        elif status == "D" and paths:
            first_commits.pop(paths[0], None)
    return first_commits


def get_file_first_commit(
    file_path: Path,
    repo_path: Path,
    first_commits: dict[str, tuple[str, str]],
    fallback_commit: tuple[str, str],
) -> tuple[str, str]:
    """Look up the commit that introduced a file.

    Args:
        file_path: File to look up.
        repo_path: Directory the first_commits keys are relative to.
        first_commits: Output of load_first_commits.
        fallback_commit: Stamp for untracked files, usually HEAD from get_git_info.

    Returns:
        SHA and commit time of the adding commit; fallback_commit when the file is untracked or outside repo_path.
    """
    if not file_path.is_relative_to(repo_path):
        return fallback_commit
    return first_commits.get(file_path.relative_to(repo_path).as_posix(), fallback_commit)


def extract_from_file(
    file_path: Path, repo_path: Path, first_commit: tuple[str, str]
) -> tuple[list[CodeEntity], list[CodeRelation]]:
    """Extract entities and relations from a Python file, stamped with the file's first commit.

    Args:
        file_path: The `.py` file.
        repo_path: Repository root; module names are relative to it.
        first_commit: (SHA, commit time) from get_file_first_commit, resolved by the caller so workers need no git.

    Returns:
        Entities and their relations; both empty when the file cannot be read or parsed.
    """
    try:
        source = file_path.read_text(encoding="utf-8")
        source_lines = source.splitlines()
        tree = ast.parse(source)

        # src-layout strips the src/ prefix; other layouts use the repo-relative path
        try:
            rel_path = file_path.relative_to(repo_path / "src")
        except ValueError:
            rel_path = file_path.relative_to(repo_path)
        module_name = str(rel_path.with_suffix("")).replace("/", ".").replace("\\", ".")

        extractor = CodeExtractor(str(file_path), source_lines, module_name)
        extractor.visit(tree)

        commit_sha, commit_time = first_commit
        indexed_at = datetime.now().isoformat()

        for entity in extractor.entities:
            entity.valid_from = commit_time
            entity.commit_sha_from = commit_sha
            entity.indexed_at = indexed_at

        for relation in extractor.relations:
            relation.valid_from = commit_time
            relation.commit_sha_from = commit_sha

        return extractor.entities, extractor.relations
    except SyntaxError as error:
        print(f"  Syntax error in {file_path}: {error}")
        return [], []
    except Exception as error:
        print(f"  Error processing {file_path}: {error}")
        return [], []


def extract_from_rust_file(
    file_path: Path, repo_path: Path, first_commit: tuple[str, str]
) -> tuple[list[CodeEntity], list[CodeRelation]]:
    """Extract entities and relations from a Rust file (tree-sitter), stamped with git temporal info.

    Args:
        file_path: The `.rs` file.
        repo_path: Repository root; crate-root search is relative to it.
        first_commit: (SHA, commit time) from get_file_first_commit.

    Returns:
        Entities and their relations; both empty when parsing fails.
    """
    try:
        items = extract_rust(file_path, repo_path)
    except Exception as error:  # Aggregator boundary: one unparseable file must not sink the index
        print(f"  Error processing {file_path}: {error}")
        return [], []

    commit_sha, commit_time = first_commit
    indexed_at = datetime.now().isoformat()
    entities: list[CodeEntity] = []
    relations: list[CodeRelation] = []
    for item in items:
        entity = CodeEntity(
            name=item.name,
            entity_type=item.entity_type,
            qualified_name=item.qualified_name,
            file_path=str(file_path),
            line_start=item.line_start,
            line_end=item.line_end,
            signature=item.signature,
            docstring=item.docstring,
            parent_id=None,  # Resolved in build_index
            decorators=item.decorators,
            is_async=item.is_async,
            source_code=item.source_code,
            valid_from=commit_time,
            commit_sha_from=commit_sha,
            indexed_at=indexed_at,
        )
        entities.append(entity)
        relations.extend(
            CodeRelation(
                source_id=entity.get_id(),
                target_id=None,
                target_name=relation.target_name,
                rel_type=relation.rel_type,
                line_number=relation.line_number,
                valid_from=commit_time,
                commit_sha_from=commit_sha,
            )
            for relation in item.relations
        )
    return entities, relations


def load_collections(project_root: Path) -> dict[str, Path]:
    """Read `[tool.code-index.collections]` from the repo's pyproject.toml.

    Args:
        project_root: Repository root holding pyproject.toml; folders resolve against it.

    Returns:
        Collection name mapped to its folder; empty when the file or table is absent.

    Raises:
        ValueError: A collection name that Chroma would reject.
    """
    pyproject = project_root / "pyproject.toml"
    if not pyproject.exists():
        return {}
    table = tomllib.loads(pyproject.read_text()).get("tool", {}).get("code-index", {}).get("collections", {})
    for collection_name in table:
        if not COLLECTION_NAME_PATTERN.fullmatch(collection_name):
            raise ValueError(
                f"Invalid code-index collection name {collection_name!r}: needs 3+ characters from "
                "[a-zA-Z0-9._-], starting and ending alphanumeric"
            )
    return {collection_name: project_root / folder for collection_name, folder in table.items()}


def resolve_collections(project_root: Path, source_dir: str | None) -> dict[str, Path]:
    """Choose the folders to index; build and docgen share it because entity IDs embed the file paths it yields.

    Args:
        project_root: Repository root.
        source_dir: Folder given on the command line, which wins over configuration.

    Returns:
        Collection name mapped to its folder: the CLI folder, else `[tool.code-index.collections]`, else one
        collection from the cargo root, the first `src/` package, or the project root.
    """
    if source_dir:
        return {DEFAULT_COLLECTION: Path(source_dir).resolve()}
    configured = load_collections(project_root)
    if configured:
        return configured
    if (project_root / CARGO_MANIFEST).exists():
        # Rust src/ holds modules (and src/bin), not a single package dir — index the whole crate/workspace
        return {DEFAULT_COLLECTION: project_root}
    if (project_root / "src").exists():
        src_dirs = [
            src_dir
            for src_dir in sorted((project_root / "src").iterdir())
            if src_dir.is_dir() and not src_dir.name.startswith("_")
        ]
        return {DEFAULT_COLLECTION: src_dirs[0] if src_dirs else project_root / "src"}
    return {DEFAULT_COLLECTION: project_root}


def link_parents(entities: list[CodeEntity]) -> None:
    """Fill the parent links a single file cannot know: module to package, package to package, and Rust methods.

    Args:
        entities: Every entity of the build; updated in place.
    """
    packages_by_directory = {
        Path(entity.file_path).parent: entity.get_id() for entity in entities if entity.entity_type == "package"
    }
    ids_by_qualified_name = {entity.qualified_name: entity.get_id() for entity in entities}
    for entity in entities:
        if entity.entity_type == "module":
            entity.parent_id = packages_by_directory.get(Path(entity.file_path).parent)
        elif entity.entity_type == "package":
            entity.parent_id = packages_by_directory.get(Path(entity.file_path).parent.parent)
        elif entity.entity_type == "method" and entity.parent_id is None and "." in entity.qualified_name:
            # A method's qualified name minus its last segment is its class's qualified name
            entity.parent_id = ids_by_qualified_name.get(entity.qualified_name.rsplit(".", 1)[0])


def attach_generated_docstrings(conn: sqlite3.Connection, entities: list[CodeEntity]) -> None:
    """Give undocumented entities the docstring docgen generated for their current source.

    Args:
        conn: Index database holding the generated_docstrings table.
        entities: Entities to fill in place; author docstrings are never replaced.
    """
    generated = {
        entity_id: (source_hash, docstring)
        for entity_id, source_hash, docstring in conn.execute(
            "SELECT entity_id, source_hash, docstring FROM generated_docstrings"
        )
    }
    for entity in entities:
        source_hash, docstring = generated.get(entity.get_id(), (None, None))
        # A docstring written for older source would describe code that no longer exists
        if not entity.docstring and source_hash == entity.get_source_hash():
            entity.generated_docstring = docstring


def load_config(fallback: dict | None = None) -> dict:
    """Load index_config.json, shared by the builders and docgen.

    Args:
        fallback: Returned when the file is absent; None gives an empty config.

    Returns:
        The parsed config file, or fallback.
    """
    if CONFIG_PATH.exists():
        return json.loads(CONFIG_PATH.read_text())
    return fallback or {}


def matches_pattern(path: Path, patterns: Sequence[str], root: Path) -> bool:
    """Check if path matches any of the glob patterns.

    Args:
        path: File to test.
        patterns: Glob patterns, matched against the root-relative path.
        root: Directory the patterns are relative to; a path outside it is matched by its absolute form.

    Returns:
        True when any pattern matches.
    """
    relative_path = (path.relative_to(root) if path.is_relative_to(root) else path).as_posix()
    # Path.match anchors at the right and reads `**` as one segment, so `tests/**` would miss tests/unit/x.py yet
    # catch pkg/tests/x.py; Path.full_match fixes that but needs Python 3.13
    return any(whole_path_glob(pattern).fullmatch(relative_path) for pattern in patterns)


def whole_path_glob(pattern: str) -> re.Pattern[str]:
    """Translate a glob into a regex over a whole `/`-separated path, with `**` spanning any number of folders.

    Args:
        pattern: Glob using `*`, `?`, and `**`; character classes are not supported.

    Returns:
        Regex to fullmatch against a POSIX relative path.
    """
    translations = {"**/": "(?:.*/)?", "/**": "/.*", "**": ".*", "*": "[^/]*", "?": "[^/]"}
    tokens = re.split(r"(\*\*/|/\*\*|\*\*|\*|\?)", pattern)
    return re.compile("".join(translations.get(token, re.escape(token)) for token in tokens))


def find_files(
    folder: Path, suffixes: frozenset[str], exclude_patterns: Sequence[str] = (), pattern_root: Path | None = None
) -> list[Path]:
    """List files under folder with one of the suffixes, skipping `.`/`_` paths and Rust build dirs.

    `__init__.py` is kept, since it holds its package's docstring.

    Args:
        folder: Directory to scan recursively.
        suffixes: File suffixes to keep, such as `.py`.
        exclude_patterns: Globs (`exclude_patterns` in index_config.json) whose matches are skipped.
        pattern_root: Directory exclude_patterns are relative to, the repo root in a build; defaults to folder.

    Returns:
        Matching files in sorted order.
    """
    found = []
    for candidate in sorted(folder.rglob("*")):
        # Relative parts: an absolute check would drop everything when the repo itself sits under a dot-dir
        relative_parts = candidate.relative_to(folder).parts
        if candidate.suffix not in suffixes or not candidate.is_file():
            continue
        if any(part.startswith((".", "_")) and part != PACKAGE_INIT for part in relative_parts):
            continue
        if candidate.suffix == ".rs" and EXCLUDE_DIRS_RUST.intersection(relative_parts):
            continue
        if matches_pattern(candidate, exclude_patterns, pattern_root or folder):
            continue
        found.append(candidate)
    return found


def identifier_terms(text: str) -> str:
    """Spell out each identifier in text with its parts, so BM25 matches `sum` and `compute_sum` alike.

    Args:
        text: Qualified name, signature, docstring, or query.

    Returns:
        Space-separated lowercased terms: each identifier, then its `_`- and camelCase-split parts when they differ
        (`compute_sum` gives `compute_sum compute sum`); `.` and other punctuation separate identifiers.
    """
    terms: list[str] = []
    for identifier in IDENTIFIER.findall(text):
        parts = [
            camel_part.lower()
            for underscore_part in identifier.split("_")
            # A piece with no ASCII letter or digit (such as `é`) is kept whole rather than lost
            for camel_part in (CAMEL_CASE_PART.findall(underscore_part) or [underscore_part])
            if camel_part
        ]
        terms.append(identifier.lower())
        if parts != [identifier.lower()]:
            terms.extend(parts)
    return " ".join(terms)


def split_markdown(lines: list[str], preamble_name: str) -> list[TextChunk]:
    """Split markdown into one chunk per heading section, treating `#` lines inside code fences as text.

    Args:
        lines: File contents split into lines.
        preamble_name: Name for any text before the first heading.

    Returns:
        Chunks in file order; a whitespace-only preamble is dropped.
    """
    chunks: list[TextChunk] = []
    current = TextChunk(preamble_name, 1, [])
    in_fence = False
    for line_number, line in enumerate(lines, start=1):
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
        heading = None if in_fence else MARKDOWN_HEADING.fullmatch(line)
        if heading:
            chunks.append(current)
            current = TextChunk(heading.group(1).strip(), line_number, [])
        current.lines.append(line)
    chunks.append(current)
    return [chunk for chunk in chunks if any(line.strip() for line in chunk.lines)]


def split_long_chunk(chunk: TextChunk, max_lines: int = MAX_CHUNK_LINES) -> list[TextChunk]:
    """Cut a chunk into numbered pieces of at most max_lines, keeping real line numbers.

    Args:
        chunk: Chunk to split.
        max_lines: Largest piece allowed.

    Returns:
        The chunk unchanged when it fits; otherwise pieces named `<name> (part N)`.
    """
    if len(chunk.lines) <= max_lines:
        return [chunk]
    return [
        TextChunk(
            f"{chunk.name} (part {part_number})",
            chunk.line_start + offset,
            chunk.lines[offset : offset + max_lines],
        )
        for part_number, offset in enumerate(range(0, len(chunk.lines), max_lines), start=1)
    ]


def extract_text_chunks(file_path: Path, repo_path: Path, first_commit: tuple[str, str]) -> list[CodeEntity]:
    """Turn a text file into searchable chunks: heading sections for markdown, the whole file otherwise.

    Args:
        file_path: Text file with one of TEXT_SUFFIXES.
        repo_path: Repository root; qualified names are relative to it.
        first_commit: (SHA, commit time) from get_file_first_commit.

    Returns:
        One entity per chunk; empty for oversized, non-UTF-8, or blank files.
    """
    if file_path.stat().st_size > MAX_TEXT_BYTES:
        return []
    try:
        lines = file_path.read_text(encoding="utf-8").splitlines()
    except UnicodeDecodeError:
        return []

    if file_path.suffix == ".md":
        entity_type = "section"
        chunks = split_markdown(lines, file_path.stem)
    else:
        entity_type = "file"
        chunks = [TextChunk(file_path.name, 1, lines)] if any(line.strip() for line in lines) else []
    if not chunks:
        return []

    # A CLI source_dir may sit outside the repo; keep its absolute path rather than crash
    relative_path = (file_path.relative_to(repo_path) if file_path.is_relative_to(repo_path) else file_path).as_posix()
    commit_sha, commit_time = first_commit
    indexed_at = datetime.now().isoformat()
    return [
        CodeEntity(
            name=piece.name,
            entity_type=entity_type,
            qualified_name=f"{relative_path}#{piece.name}",
            file_path=str(file_path),
            line_start=piece.line_start,
            line_end=piece.line_start + len(piece.lines) - 1,
            signature=None,
            docstring=None,
            parent_id=None,
            decorators=[],
            source_code="\n".join(piece.lines),
            valid_from=commit_time,
            commit_sha_from=commit_sha,
            indexed_at=indexed_at,
        )
        for chunk in chunks
        for piece in split_long_chunk(chunk)
    ]


def init_database(db_path: Path, rebuild_entities: bool = False) -> sqlite3.Connection:
    """Open the SQLite database and apply schema.sql from the same directory.

    Args:
        db_path: Database file; schema.sql must sit next to it.
        rebuild_entities: Drop an entities table from before package levels so the schema recreates it; only a
            build, which re-extracts every entity, may ask for this.

    Returns:
        Open connection with the schema applied; exits the process when schema.sql is missing.
    """
    schema_path = db_path.parent / "schema.sql"
    if not schema_path.exists():
        print(f"Schema not found: {schema_path}")
        sys.exit(1)

    conn = sqlite3.connect(db_path)
    if rebuild_entities:
        # CREATE TABLE IF NOT EXISTS keeps an old CHECK that rejects packages, so the old table must go first
        entities_table = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'entities'"
        ).fetchone()
        if entities_table and "generated_docstring" not in entities_table[0]:
            conn.execute("DROP TABLE entities")
    conn.executescript(schema_path.read_text())
    conn.commit()
    return conn


def store_entities(conn: sqlite3.Connection, entities: list[CodeEntity]) -> None:
    """Upsert entities into SQLite, replacing rows with the same ID.

    Args:
        conn: Open index database.
        entities: Entities to store.
    """
    for entity in entities:
        conn.execute(
            """
            INSERT OR REPLACE INTO entities
            (id, name, entity_type, qualified_name, file_path, line_start, line_end,
             signature, docstring, generated_docstring, parent_id, valid_from, valid_until, commit_sha_from,
             commit_sha_until, indexed_at, decorators, is_async, is_property)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
            (
                entity.get_id(),
                entity.name,
                entity.entity_type,
                entity.qualified_name,
                entity.file_path,
                entity.line_start,
                entity.line_end,
                entity.signature,
                entity.docstring,
                entity.generated_docstring,
                entity.parent_id,
                entity.valid_from,
                entity.valid_until,
                entity.commit_sha_from,
                entity.commit_sha_until,
                entity.indexed_at,
                json.dumps(entity.decorators),
                entity.is_async,
                entity.is_property,
            ),
        )
    conn.commit()


def store_relations(conn: sqlite3.Connection, relations: list[CodeRelation]) -> None:
    """Insert relations into SQLite, silently skipping duplicates.

    Args:
        conn: Open index database.
        relations: Relations to store.
    """
    for relation in relations:
        with contextlib.suppress(sqlite3.IntegrityError):  # Duplicate relation
            conn.execute(
                """
                INSERT OR IGNORE INTO relations
                (source_id, target_id, target_name, rel_type, valid_from, valid_until,
                 commit_sha_from, line_number)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
                (
                    relation.source_id,
                    relation.target_id,
                    relation.target_name,
                    relation.rel_type,
                    relation.valid_from,
                    relation.valid_until,
                    relation.commit_sha_from,
                    relation.line_number,
                ),
            )
    conn.commit()


def store_entity_terms(conn: sqlite3.Connection, entities: list[CodeEntity]) -> None:
    """Replace the identifier index that lexical search ranks with BM25.

    Args:
        conn: Open index database holding the entity_terms FTS5 table.
        entities: Entities with Chroma entries; rows from earlier builds are dropped.
    """
    rows = []
    for entity in entities:
        fields = (entity.qualified_name, entity.signature, entity.docstring or entity.generated_docstring)
        rows.append((entity.get_id(), identifier_terms(" ".join(field for field in fields if field))))
    conn.execute("DELETE FROM entity_terms")
    conn.executemany("INSERT INTO entity_terms (entity_id, terms) VALUES (?, ?)", rows)
    conn.commit()


def store_in_chromadb(
    database: str,
    entities_by_collection: dict[str, list[CodeEntity]],
    embedder: TeiEmbeddingFunction,
    resume: bool = False,
) -> None:
    """Replace every collection in the repo's database with one collection per name.

    Each collection is embedded under a staging name and swapped in only when complete, so concurrent queries keep
    answering from the previous build.

    Args:
        database: The repo's Chroma database.
        entities_by_collection: Collection name mapped to the entities to embed into it.
        embedder: Checked TEI embedding function; its settings go into the collection metadata.
        resume: Continue an interrupted build's staging collections when they were embedded with the same model.
    """
    metadata = collection_metadata(embedder.settings) | {"description": "Bi-temporal code knowledge graph"}
    with chroma_client(database, embedder.settings) as client:
        batch_size = min(EMBED_BATCH_SIZE, client.get_max_batch_size())
        staged = {}
        for collection_name, entities in entities_by_collection.items():
            staged[collection_name] = staging_collection(client, collection_name, metadata, embedder, resume=resume)
            live = None
            # Another model's vectors would not compare with this one's, so a mismatched live collection is not reused
            with contextlib.suppress(ValueError, chromadb.errors.NotFoundError, ModelMismatchError):
                published = client.get_collection(
                    name=collection_name,
                    embedding_function=embedder,  # pyrefly: ignore[bad-argument-type]
                )
                check_collection_model(published, embedder.settings)
                live = published
            add_in_batches(staged[collection_name], entities, batch_size, live=live)
        for collection_name, staging in staged.items():
            publish_collection(client, staging, collection_name)
        # Dropping all others, not just stale configured names, keeps a renamed or removed collection from lingering
        for listed in client.list_collections():
            if listed.name not in staged:
                client.delete_collection(listed.name)


def add_in_batches(
    collection: Collection, entities: list[CodeEntity], batch_size: int, live: Collection | None = None
) -> None:
    """Embed each entity's facet documents into a collection batch_size entries at a time to bound request size.

    Args:
        collection: Staging collection, empty or partly filled by an interrupted build.
        entities: Entities to embed and store.
        batch_size: Entries per add() call; must not exceed the server's max batch size.
        live: Published collection from the same model; documents whose hash it holds take its vector unembedded.
    """
    # Batched by entry, not entity, since one function contributes up to ENTRIES_PER_ENTITY rows
    entries = [
        (f"{entity.get_id()}:{facet}", entity, facet, document)
        for entity in entities
        for facet, document in entity.search_documents().items()
    ]
    reused_count = embedded_count = 0
    for batch_start in range(0, len(entries), batch_size):
        batch = entries[batch_start : batch_start + batch_size]
        # Entries an interrupted build already embedded are skipped; embedding is the slow part a resume avoids
        stored_ids = set(collection.get(ids=[entry_id for entry_id, *_ in batch], include=[])["ids"])
        batch = [entry for entry in batch if entry[0] not in stored_ids]
        if not batch:
            continue
        metadatas = [
            {
                "entity_id": entity.get_id(),
                "facet": facet,
                "name": entity.name,
                "type": entity.entity_type,
                "qualified_name": entity.qualified_name,
                "file": entity.file_path,
                "line": entity.line_start,
                "signature": entity.signature or "",
                "valid_from": entity.valid_from,
                "decorators": ",".join(entity.decorators),
                # Chroma metadata cannot hold None
                "parent_id": entity.parent_id or "",
                # Keyed on the embedded text, not the entity, so a moved or renamed-file entry still matches
                "content_hash": hashlib.sha256(document.encode()).hexdigest(),
                **({"level": entity.entity_type} if entity.entity_type in LEVELS else {}),
            }
            for _, entity, facet, document in batch
        ]
        live_vectors: dict[object, list[float]] = {}
        if live is not None:
            found = live.get(
                where={"content_hash": {"$in": sorted({metadata["content_hash"] for metadata in metadatas})}},
                include=["embeddings", "metadatas"],
            )
            # Chroma returns embeddings as a numpy array, whose truth value is ambiguous, so test for None
            found_embeddings = found["embeddings"] if found["embeddings"] is not None else []
            live_vectors = {
                metadata["content_hash"]: [float(component) for component in embedding]
                for metadata, embedding in zip(found["metadatas"] or [], found_embeddings, strict=True)
            }
        # Chroma embeds a whole add() call or none of it, so reused and new entries go in separate calls
        for is_reused in (True, False):
            positions = [
                position
                for position, metadata in enumerate(metadatas)
                if (metadata["content_hash"] in live_vectors) == is_reused
            ]
            if not positions:
                continue
            collection.add(
                ids=[batch[position][0] for position in positions],
                documents=[batch[position][3] for position in positions],
                metadatas=[metadatas[position] for position in positions],
                embeddings=(
                    [live_vectors[metadatas[position]["content_hash"]] for position in positions] if is_reused else None
                ),
            )
            if is_reused:
                reused_count += len(positions)
            else:
                embedded_count += len(positions)
    print(f"  {collection.name}: {reused_count} reused, {embedded_count} embedded")


def extract_folder_code(
    folder: Path,
    repo_path: Path,
    first_commits: dict[str, tuple[str, str]],
    fallback_commit: tuple[str, str],
    executor: Executor,
    exclude_patterns: Sequence[str] = (),
) -> tuple[list[CodeEntity], list[CodeRelation]]:
    """Extract entities and relations from every `.py` and `.rs` file under folder, one file per pool task.

    Args:
        folder: Directory to scan.
        repo_path: Repository root for git history, module names, and exclude_patterns.
        first_commits: Output of load_first_commits for repo_path.
        fallback_commit: Stamp for untracked files.
        executor: Pool running the per-file parsers; a ProcessPoolExecutor sidesteps the GIL for AST work.
        exclude_patterns: Repo-relative globs of files left out of the graph entirely.

    Returns:
        Code entities and their unresolved relations, in file order.
    """
    py_files = find_files(folder, frozenset({".py"}), exclude_patterns, repo_path)
    rs_files = find_files(folder, frozenset({".rs"}), exclude_patterns, repo_path)
    if rs_files and not RUST_AVAILABLE:
        print(f"  tree-sitter-rust missing; skipping {len(rs_files)} .rs files ({RUST_INSTALL_HINT})")
        rs_files = []

    # Stamps are looked up here so workers receive one tuple each, not the whole history map
    py_results = executor.map(
        extract_from_file,
        py_files,
        repeat(repo_path),
        [get_file_first_commit(py_file, repo_path, first_commits, fallback_commit) for py_file in py_files],
        chunksize=EXTRACTION_CHUNKSIZE,
    )
    rs_results = executor.map(
        extract_from_rust_file,
        rs_files,
        repeat(repo_path),
        [get_file_first_commit(rs_file, repo_path, first_commits, fallback_commit) for rs_file in rs_files],
        chunksize=EXTRACTION_CHUNKSIZE,
    )

    folder_entities: list[CodeEntity] = []
    folder_relations: list[CodeRelation] = []
    for source_file, (entities, relations) in zip([*py_files, *rs_files], [*py_results, *rs_results], strict=True):
        folder_entities.extend(entities)
        folder_relations.extend(relations)
        if entities:
            print(f"  {source_file.relative_to(folder)}: {len(entities)} entities, {len(relations)} relations")
    return folder_entities, folder_relations


def build_index(
    collections: dict[str, Path],
    db_dir: Path,
    repo_path: Path,
    resume: bool = False,
    exclude_patterns: Sequence[str] = (),
    embed_exclude: Sequence[str] = DEFAULT_EMBED_EXCLUDE,
) -> None:
    """Rebuild the SQLite code graph and one Chroma collection per folder, then write stats.json.

    Args:
        collections: Collection name mapped to the folder whose code and text it holds.
        db_dir: Directory holding code_graph.db, schema.sql, and stats.json.
        repo_path: Repository root for git history, module names, chunk paths, the Chroma database name, and the
            pattern globs.
        resume: Reuse an interrupted build's staged vectors from the same model instead of re-embedding them.
        exclude_patterns: Repo-relative globs of files left out of the build entirely.
        embed_exclude: Repo-relative globs of files kept in the SQLite graph but given no Chroma entries or terms.
    """
    start_time = datetime.now()
    # Checked before extraction so a stopped or mismatched embedding server fails in seconds, not after the scan
    embedder = embedding_function()
    db_path = db_dir / "code_graph.db"
    conn = init_database(db_path, rebuild_entities=True)

    current_sha, current_time = get_git_info(repo_path)
    print(f"Current commit: {current_sha[:8]} ({current_time})")

    conn.execute("INSERT OR REPLACE INTO commits (sha, timestamp) VALUES (?, ?)", (current_sha, current_time))

    first_commits = load_first_commits(repo_path)
    fallback_commit = (current_sha, current_time)

    all_entities: list[CodeEntity] = []
    all_relations: list[CodeRelation] = []
    entities_by_collection: dict[str, list[CodeEntity]] = {}
    with ProcessPoolExecutor() as executor:
        for collection_name, folder in collections.items():
            print(f"Building collection {collection_name} from {folder}...")
            entities, relations = extract_folder_code(
                folder, repo_path, first_commits, fallback_commit, executor, exclude_patterns
            )
            text_files = find_files(folder, TEXT_SUFFIXES, exclude_patterns, repo_path)
            text_chunks = [
                chunk
                for file_chunks in executor.map(
                    extract_text_chunks,
                    text_files,
                    repeat(repo_path),
                    [
                        get_file_first_commit(text_file, repo_path, first_commits, fallback_commit)
                        for text_file in text_files
                    ],
                    chunksize=EXTRACTION_CHUNKSIZE,
                )
                for chunk in file_chunks
            ]
            print(f"  {len(text_chunks)} text chunks")
            all_entities.extend(entities)
            all_relations.extend(relations)
            entities_by_collection[collection_name] = [
                entity
                for entity in [*entities, *text_chunks]
                if not matches_pattern(Path(entity.file_path), embed_exclude, repo_path)
            ]

    searchable_entities = [entity for entities in entities_by_collection.values() for entity in entities]
    if not all_entities and not searchable_entities:
        print("No entities found!")
        return

    link_parents(all_entities)
    attach_generated_docstrings(conn, all_entities)
    entity_map = {entity.qualified_name: entity.get_id() for entity in all_entities}

    # Relations are recorded by name; link the first indexed entity whose qualified name ends with it
    for relation in all_relations:
        for qualified_name, entity_id in entity_map.items():
            if qualified_name.endswith(f".{relation.target_name}") or qualified_name == relation.target_name:
                relation.target_id = entity_id
                break

    print(f"\nStoring {len(all_entities)} entities in SQLite...")
    store_entities(conn, all_entities)

    print(f"Storing {len(all_relations)} relations in SQLite...")
    store_relations(conn, all_relations)

    # Text chunks have no SQLite row to join a level against, and an undescribed container has no Chroma entry
    termed_entities = [
        entity for entity in searchable_entities if entity.entity_type in LEVELS and entity.search_documents()
    ]
    print(f"Storing identifier terms for {len(termed_entities)} entities in SQLite...")
    store_entity_terms(conn, termed_entities)

    print("Storing in ChromaDB for semantic search...")
    store_in_chromadb(repo_database(repo_path), entities_by_collection, embedder, resume=resume)

    duration = (datetime.now() - start_time).total_seconds()
    conn.execute(
        """
        INSERT INTO index_history (rebuilt_at, commit_sha, entity_count, relation_count, duration_seconds)
        VALUES (?, ?, ?, ?, ?)
    """,
        (datetime.now().isoformat(), current_sha, len(all_entities), len(all_relations), duration),
    )
    conn.commit()

    stats = {
        "packages": sum(1 for entity in all_entities if entity.entity_type == "package"),
        "modules": sum(1 for entity in all_entities if entity.entity_type == "module"),
        "generated_docstrings": sum(1 for entity in all_entities if entity.generated_docstring),
        "classes": sum(1 for entity in all_entities if entity.entity_type == "class"),
        "methods": sum(1 for entity in all_entities if entity.entity_type == "method"),
        "functions": sum(1 for entity in all_entities if entity.entity_type == "function"),
        "total_entities": len(all_entities),
        "unembedded_entities": len(all_entities)
        - sum(1 for entity in searchable_entities if entity.entity_type not in TEXT_ENTITY_TYPES),
        "relations": {
            rel_type: sum(1 for relation in all_relations if relation.rel_type == rel_type)
            for rel_type in ("calls", "inherits", "imports", "uses_type", "returns", "raises")
        },
        "total_relations": len(all_relations),
        "source_files": len({entity.file_path for entity in all_entities}),
        "sections": sum(1 for entity in searchable_entities if entity.entity_type == "section"),
        "files": sum(1 for entity in searchable_entities if entity.entity_type == "file"),
        "collections": {collection_name: len(entities) for collection_name, entities in entities_by_collection.items()},
        "commit": current_sha,
        "built_at": datetime.now().isoformat(),
    }

    (db_dir / "stats.json").write_text(json.dumps(stats, indent=2))

    print(f"\n{'=' * 50}")
    print("Bi-temporal code index built successfully!")
    print(f"{'=' * 50}")
    print(f"  Entities: {stats['total_entities']}")
    print(f"    - Packages: {stats['packages']}")
    print(f"    - Modules: {stats['modules']}")
    print(f"    - Classes: {stats['classes']}")
    print(f"    - Methods: {stats['methods']}")
    print(f"    - Functions: {stats['functions']}")
    print(f"    - With generated docstrings: {stats['generated_docstrings']}")
    print(f"    - Graph only (embed_exclude): {stats['unembedded_entities']}")
    print(f"  Relations: {stats['total_relations']}")
    print(f"    - Calls: {stats['relations']['calls']}")
    print(f"    - Inherits: {stats['relations']['inherits']}")
    print(f"    - Imports: {stats['relations']['imports']}")
    print(f"    - Uses type: {stats['relations']['uses_type']}")
    print(f"  Text chunks: {stats['sections']} sections, {stats['files']} files")
    for collection_name, entity_count in stats["collections"].items():
        print(f"  Collection {collection_name}: {entity_count}")
    print(f"  Duration: {duration:.2f}s")

    conn.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build bi-temporal code index")
    parser.add_argument("source_dir", nargs="?", help="Source directory to index")
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Continue an interrupted build: keep its staging collections if the embedding model is unchanged",
    )
    args = parser.parse_args()

    script_dir = Path(__file__).parent.resolve()
    project_root = script_dir.parent.parent.resolve()
    db_dir = script_dir

    collections = resolve_collections(project_root, args.source_dir)
    for collection_name, folder in collections.items():
        if not folder.exists():
            print(f"Source directory for {collection_name} not found: {folder}")
            sys.exit(1)

    config = load_config()
    with build_lock(db_dir):
        build_index(
            collections,
            db_dir,
            project_root,
            resume=args.resume,
            exclude_patterns=config.get("exclude_patterns", []),
            embed_exclude=config.get("embed_exclude", DEFAULT_EMBED_EXCLUDE),
        )
