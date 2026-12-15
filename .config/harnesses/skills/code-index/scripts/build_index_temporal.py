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
import tomllib
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

from chroma_server import chroma_client, embedding_function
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
# Keeps each chunk within what the embedding model reads before truncating
MAX_CHUNK_LINES = 60
MARKDOWN_HEADING = re.compile(r"#{1,6}\s+(.+)")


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

    def to_searchable_text(self) -> str:
        """Combine the entity's fields into one document, truncating source so embeddings stay focused.

        Returns:
            Newline-separated `label: value` lines; source capped at 500 characters for code, whole chunk for text.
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
            parts.append(f"code: {self.source_code[:500]}")
        return "\n".join(parts)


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
            parent_id=None,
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
        self.generic_visit(node)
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
            parent_id=None,  # Resolved in build_index once every class is known
            decorators=decorators,
            is_async=is_async,
            is_property="property" in decorators,
            source_code=self.get_source(node),
        )
        self.entities.append(entity)

        extractor = RelationExtractor(entity.get_id(), self.file_path)
        extractor.visit(node)
        self.relations.extend(extractor.relations)

        self.generic_visit(node)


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


def get_file_first_commit(file_path: Path, repo_path: Path) -> tuple[str, str]:
    """Get the first commit that introduced a file.

    Args:
        file_path: File inside the repository.
        repo_path: Repository root.

    Returns:
        SHA and commit time of the adding commit; HEAD info when the file is untracked or git fails.
    """
    # Untracked files and missing git both fall back to HEAD below
    with contextlib.suppress(Exception):
        rel_path = file_path.relative_to(repo_path)
        result = subprocess.check_output(  # noqa: S603 argv is fixed apart from a repo-relative path
            [  # noqa: S607 git is resolved from PATH like any developer tool
                "git",
                "log",
                "--follow",
                "--format=%H %cI",
                "--diff-filter=A",
                "--",
                str(rel_path),
            ],
            cwd=repo_path,
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        if result:
            lines = result.strip().split("\n")
            if lines:
                parts = lines[-1].split(" ", 1)
                return parts[0], parts[1] if len(parts) > 1 else ""
    return get_git_info(repo_path)


def extract_from_file(file_path: Path, repo_path: Path) -> tuple[list[CodeEntity], list[CodeRelation]]:
    """Extract entities and relations from a Python file, stamped with the file's first commit.

    Args:
        file_path: The `.py` file.
        repo_path: Repository root; module names and git history are relative to it.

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

        commit_sha, commit_time = get_file_first_commit(file_path, repo_path)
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


def extract_from_rust_file(file_path: Path, repo_path: Path) -> tuple[list[CodeEntity], list[CodeRelation]]:
    """Extract entities and relations from a Rust file (tree-sitter), stamped with git temporal info.

    Args:
        file_path: The `.rs` file.
        repo_path: Repository root; git history and crate-root search are relative to it.

    Returns:
        Entities and their relations; both empty when parsing fails.
    """
    try:
        items = extract_rust(file_path, repo_path)
    except Exception as error:  # Aggregator boundary: one unparseable file must not sink the index
        print(f"  Error processing {file_path}: {error}")
        # Early exit skips the git subprocess in get_file_first_commit
        return [], []

    commit_sha, commit_time = get_file_first_commit(file_path, repo_path)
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


def find_files(folder: Path, suffixes: frozenset[str]) -> list[Path]:
    """List files under folder with one of the suffixes, skipping `.`/`_` paths and Rust build dirs.

    Args:
        folder: Directory to scan recursively.
        suffixes: File suffixes to keep, such as `.py`.

    Returns:
        Matching files in sorted order.
    """
    found = []
    for candidate in sorted(folder.rglob("*")):
        # Relative parts: an absolute check would drop everything when the repo itself sits under a dot-dir
        relative_parts = candidate.relative_to(folder).parts
        if candidate.suffix not in suffixes or not candidate.is_file():
            continue
        if any(part.startswith((".", "_")) for part in relative_parts):
            continue
        if candidate.suffix == ".rs" and EXCLUDE_DIRS_RUST.intersection(relative_parts):
            continue
        found.append(candidate)
    return found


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


def extract_text_chunks(file_path: Path, repo_path: Path) -> list[CodeEntity]:
    """Turn a text file into searchable chunks: heading sections for markdown, the whole file otherwise.

    Args:
        file_path: Text file with one of TEXT_SUFFIXES.
        repo_path: Repository root; qualified names and git history are relative to it.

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
    commit_sha, commit_time = get_file_first_commit(file_path, repo_path)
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


def init_database(db_path: Path) -> sqlite3.Connection:
    """Open the SQLite database and apply schema.sql from the same directory.

    Args:
        db_path: Database file; schema.sql must sit next to it.

    Returns:
        Open connection with the schema applied; exits the process when schema.sql is missing.
    """
    schema_path = db_path.parent / "schema.sql"
    if not schema_path.exists():
        print(f"Schema not found: {schema_path}")
        sys.exit(1)

    conn = sqlite3.connect(db_path)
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
             signature, docstring, parent_id, valid_from, valid_until, commit_sha_from,
             commit_sha_until, indexed_at, decorators, is_async, is_property)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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


def store_in_chromadb(db_dir: Path, entities_by_collection: dict[str, list[CodeEntity]]) -> None:
    """Replace every collection in db_dir/chroma_db with one collection per name.

    Args:
        db_dir: Index directory holding chroma_db.
        entities_by_collection: Collection name mapped to the entities to embed into it.
    """
    with chroma_client(db_dir / "chroma_db") as client:
        # Dropping all, not just the configured names, keeps a renamed or removed collection from lingering
        for stale_collection in client.list_collections():
            client.delete_collection(stale_collection.name)

        for collection_name, entities in entities_by_collection.items():
            collection = client.create_collection(
                name=collection_name,
                metadata={"description": "Bi-temporal code knowledge graph"},
                # chromadb types EmbeddingFunction as invariant, so its own Documents-only function is rejected
                embedding_function=embedding_function(),  # pyrefly: ignore[bad-argument-type]
            )
            add_in_batches(collection, entities)


def add_in_batches(collection: Collection, entities: list[CodeEntity]) -> None:
    """Embed entities into a collection 100 at a time to bound request size.

    Args:
        collection: Freshly created Chroma collection.
        entities: Entities to embed and store.
    """
    batch_size = 100
    for batch_start in range(0, len(entities), batch_size):
        batch = entities[batch_start : batch_start + batch_size]
        collection.add(
            ids=[entity.get_id() for entity in batch],
            documents=[entity.to_searchable_text() for entity in batch],
            metadatas=[
                {
                    "name": entity.name,
                    "type": entity.entity_type,
                    "qualified_name": entity.qualified_name,
                    "file": entity.file_path,
                    "line": entity.line_start,
                    "signature": entity.signature or "",
                    "valid_from": entity.valid_from,
                    "decorators": ",".join(entity.decorators),
                }
                for entity in batch
            ],
        )


def extract_folder_code(folder: Path, repo_path: Path) -> tuple[list[CodeEntity], list[CodeRelation]]:
    """Extract entities and relations from every `.py` and `.rs` file under folder.

    Args:
        folder: Directory to scan.
        repo_path: Repository root for git history and module names.

    Returns:
        Code entities and their unresolved relations.
    """
    py_files = find_files(folder, frozenset({".py"}))
    rs_files = find_files(folder, frozenset({".rs"}))
    if rs_files and not RUST_AVAILABLE:
        print(f"  tree-sitter-rust missing; skipping {len(rs_files)} .rs files ({RUST_INSTALL_HINT})")
        rs_files = []

    folder_entities: list[CodeEntity] = []
    folder_relations: list[CodeRelation] = []
    for source_file in [*py_files, *rs_files]:
        if source_file.suffix == ".rs":
            entities, relations = extract_from_rust_file(source_file, repo_path)
        else:
            entities, relations = extract_from_file(source_file, repo_path)
        folder_entities.extend(entities)
        folder_relations.extend(relations)
        if entities:
            print(f"  {source_file.relative_to(folder)}: {len(entities)} entities, {len(relations)} relations")
    return folder_entities, folder_relations


def build_index(collections: dict[str, Path], db_dir: Path, repo_path: Path) -> None:
    """Rebuild the SQLite code graph and one Chroma collection per folder, then write stats.json.

    Args:
        collections: Collection name mapped to the folder whose code and text it holds.
        db_dir: Directory holding code_graph.db, schema.sql, and chroma_db.
        repo_path: Repository root for git history, module names, and chunk paths.
    """
    start_time = datetime.now()
    db_path = db_dir / "code_graph.db"
    conn = init_database(db_path)

    current_sha, current_time = get_git_info(repo_path)
    print(f"Current commit: {current_sha[:8]} ({current_time})")

    conn.execute("INSERT OR REPLACE INTO commits (sha, timestamp) VALUES (?, ?)", (current_sha, current_time))

    all_entities: list[CodeEntity] = []
    all_relations: list[CodeRelation] = []
    entities_by_collection: dict[str, list[CodeEntity]] = {}
    for collection_name, folder in collections.items():
        print(f"Building collection {collection_name} from {folder}...")
        entities, relations = extract_folder_code(folder, repo_path)
        text_chunks = [
            chunk
            for text_file in find_files(folder, TEXT_SUFFIXES)
            for chunk in extract_text_chunks(text_file, repo_path)
        ]
        print(f"  {len(text_chunks)} text chunks")
        all_entities.extend(entities)
        all_relations.extend(relations)
        entities_by_collection[collection_name] = [*entities, *text_chunks]

    searchable_entities = [entity for entities in entities_by_collection.values() for entity in entities]
    if not searchable_entities:
        print("No entities found!")
        return

    entity_map = {entity.qualified_name: entity.get_id() for entity in all_entities}
    for entity in all_entities:
        if entity.entity_type == "method":
            # A method's qualified name minus its last segment is its class's qualified name
            parts = entity.qualified_name.rsplit(".", 2)
            if len(parts) >= 2:
                parent_qualified = ".".join(parts[:-1])
                entity.parent_id = entity_map.get(parent_qualified)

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

    print("Storing in ChromaDB for semantic search...")
    store_in_chromadb(db_dir, entities_by_collection)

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
        "classes": sum(1 for entity in all_entities if entity.entity_type == "class"),
        "methods": sum(1 for entity in all_entities if entity.entity_type == "method"),
        "functions": sum(1 for entity in all_entities if entity.entity_type == "function"),
        "total_entities": len(all_entities),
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
    print(f"    - Classes: {stats['classes']}")
    print(f"    - Methods: {stats['methods']}")
    print(f"    - Functions: {stats['functions']}")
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
    args = parser.parse_args()

    script_dir = Path(__file__).parent.resolve()
    project_root = script_dir.parent.parent.resolve()
    db_dir = script_dir

    # Single-collection source directory: CLI arg > cargo project root > src/ package > project root
    if args.source_dir:
        source_dir = Path(args.source_dir).resolve()
    elif (project_root / CARGO_MANIFEST).exists():
        # Rust src/ holds modules (and src/bin), not a single package dir — index the whole crate/workspace
        source_dir = project_root
    elif (project_root / "src").exists():
        src_dirs = [
            src_dir
            for src_dir in (project_root / "src").iterdir()
            if src_dir.is_dir() and not src_dir.name.startswith("_")
        ]
        source_dir = src_dirs[0] if src_dirs else project_root / "src"
    else:
        source_dir = project_root

    # Configured collections win unless a CLI source_dir asks for the single-collection layout
    configured = {} if args.source_dir else load_collections(project_root)
    collections = configured or {DEFAULT_COLLECTION: source_dir}
    for collection_name, folder in collections.items():
        if not folder.exists():
            print(f"Source directory for {collection_name} not found: {folder}")
            sys.exit(1)

    build_index(collections, db_dir, project_root)
