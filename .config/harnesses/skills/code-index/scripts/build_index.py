#!/usr/bin/env python3
"""Build a semantic code index for the repository.

Scans source files, extracts classes/methods/functions, and stores
them in a ChromaDB vector database for semantic search.

Configuration is read from index_config.json in the same directory.
"""

import ast
import contextlib
import hashlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path

from build_index_temporal import COMBINED_FACET, FUNCTION_TYPES, load_config, matches_pattern, split_documents
from chroma_server import (
    build_lock,
    chroma_client,
    collection_metadata,
    embedding_function,
    publish_collection,
    repo_database,
    staging_collection,
)
from extract_rust import EXCLUDE_DIRS_RUST, RUST_AVAILABLE, RUST_INSTALL_HINT, extract_rust

SCRIPT_DIR = Path(__file__).parent
DEFAULT_CONFIG = {
    "source_patterns": ["**/*.py", "**/*.rs"],
    "exclude_patterns": [
        "**/test_*.py",
        "**/*_test.py",
        "**/conftest.py",
        "**/__pycache__/**",
    ],
    "exclude_dirs": sorted(EXCLUDE_DIRS_RUST),
    "collection_name": "code_entities",
}


@dataclass
class CodeEntity:
    """Represents a class, method, or function extracted from code."""

    name: str
    entity_type: str
    file_path: str
    line_number: int
    signature: str
    docstring: str | None
    parent_class: str | None
    source_code: str
    decorators: list[str]

    def to_searchable_text(self) -> str:
        """Combine the entity's fields into one document so embeddings see name, docs, and code together.

        Returns:
            Newline-separated `label: value` lines ending with the source code.
        """
        parts = [f"{self.entity_type}: {self.name}", f"signature: {self.signature}"]
        if self.parent_class:
            parts.append(f"class: {self.parent_class}")
        if self.docstring:
            parts.append(f"description: {self.docstring}")
        if self.decorators:
            parts.append(f"decorators: {', '.join(self.decorators)}")
        parts.append(f"code: {self.source_code}")
        return "\n".join(parts)

    def get_id(self) -> str:
        """Derive a stable ID from file, name, and line so re-indexing yields the same IDs.

        Returns:
            Hex digest of `file:name:line`.
        """
        key = f"{self.file_path}:{self.name}:{self.line_number}"
        return hashlib.md5(key.encode(), usedforsecurity=False).hexdigest()

    def search_documents(self) -> dict[str, str]:
        """Choose the entity's documents under the split layout shared with build_index_temporal.

        Returns:
            Facet mapped to the text embedded for it; one entry per Chroma row.
        """
        if self.entity_type in FUNCTION_TYPES:
            return split_documents(self.entity_type, self.name, self.signature, self.docstring, self.source_code)
        return {COMBINED_FACET: self.to_searchable_text()}


class CodeExtractor(ast.NodeVisitor):
    """Extract code entities from Python AST."""

    def __init__(self, file_path: str, source_lines: list[str]) -> None:
        """Start an extractor for one file.

        Args:
            file_path: Path recorded on every extracted entity.
            source_lines: File contents split into lines, used to recover source segments.
        """
        self.file_path = file_path
        self.source_lines = source_lines
        self.entities: list[CodeEntity] = []
        self.current_class: str | None = None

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

    def get_decorators(self, node: ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef) -> list[str]:
        """Collect decorator names, keeping only the final attribute for dotted or called decorators.

        Args:
            node: Class or function definition.

        Returns:
            Decorator names in declaration order.
        """
        decorators = []
        for decorator in node.decorator_list:
            if isinstance(decorator, ast.Name):
                decorators.append(decorator.id)
            elif isinstance(decorator, ast.Attribute):
                decorators.append(decorator.attr)
            elif isinstance(decorator, ast.Call):
                func = decorator.func
                if isinstance(func, ast.Name):
                    decorators.append(func.id)
                elif isinstance(func, ast.Attribute):
                    decorators.append(func.attr)
        return decorators

    def get_signature(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
        """Rebuild a `def` line from positional args, annotations, defaults, and return type.

        Args:
            node: Function definition.

        Returns:
            Signature text such as `def name(arg: int = 1) -> str`.
        """
        args = []
        for arg in node.args.args:
            arg_str = arg.arg
            if arg.annotation:
                with contextlib.suppress(Exception):
                    arg_str += f": {ast.unparse(arg.annotation)}"
            args.append(arg_str)

        # Defaults align with the trailing args, so walk both from the end
        for offset, default in enumerate(reversed(node.args.defaults)):
            arg_index = len(args) - offset - 1
            if arg_index >= 0:
                with contextlib.suppress(Exception):
                    args[arg_index] += f" = {ast.unparse(default)}"

        sig = f"def {node.name}({', '.join(args)})"
        if node.returns:
            with contextlib.suppress(Exception):
                sig += f" -> {ast.unparse(node.returns)}"
        return sig

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        """Record the class, then visit its body with it as the current class so methods are tagged.

        Args:
            node: Class definition.
        """
        bases = []
        for base in node.bases:
            with contextlib.suppress(Exception):
                bases.append(ast.unparse(base))

        signature = f"class {node.name}"
        if bases:
            signature += f"({', '.join(bases)})"

        self.entities.append(
            CodeEntity(
                name=node.name,
                entity_type="class",
                file_path=self.file_path,
                line_number=node.lineno,
                signature=signature,
                docstring=ast.get_docstring(node),
                parent_class=None,
                source_code=self.get_source(node),
                decorators=self.get_decorators(node),
            )
        )

        old_class = self.current_class
        self.current_class = node.name
        self.generic_visit(node)
        self.current_class = old_class

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        """Record the function and keep walking so nested definitions are indexed too.

        Args:
            node: Function definition.
        """
        self.extract_function(node)
        self.generic_visit(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        """Record the coroutine and keep walking so nested definitions are indexed too.

        Args:
            node: Async function definition.
        """
        self.extract_function(node, is_async=True)
        self.generic_visit(node)

    def extract_function(self, node: ast.FunctionDef | ast.AsyncFunctionDef, is_async: bool = False) -> None:
        """Append an entity typed as method inside a class body and function elsewhere.

        Args:
            node: Function definition.
            is_async: Prefix the signature with `async`.
        """
        entity_type = "method" if self.current_class else "function"
        sig = self.get_signature(node)
        if is_async:
            sig = "async " + sig

        self.entities.append(
            CodeEntity(
                name=node.name,
                entity_type=entity_type,
                file_path=self.file_path,
                line_number=node.lineno,
                signature=sig,
                docstring=ast.get_docstring(node),
                parent_class=self.current_class,
                source_code=self.get_source(node),
                decorators=self.get_decorators(node),
            )
        )


def extract_entities_from_rust_file(file_path: Path, project_root: Path) -> list[CodeEntity]:
    """Parse a Rust file via tree-sitter and map items onto CodeEntity.

    Args:
        file_path: The `.rs` file.
        project_root: Repository root; bounds the crate-root search.

    Returns:
        One entity per struct/enum/trait/union, method and free fn; empty when parsing fails.
    """
    entities: list[CodeEntity] = []
    try:
        entities = [
            CodeEntity(
                name=item.name,
                entity_type=item.entity_type,
                file_path=str(file_path),
                line_number=item.line_start,
                signature=item.signature,
                docstring=item.docstring,
                parent_class=item.parent_class,
                source_code=item.source_code,
                decorators=item.decorators,
            )
            for item in extract_rust(file_path, project_root)
        ]
    except Exception as error:  # Aggregator boundary: one unparseable file must not sink the index
        print(f"  Error processing {file_path}: {error}")
    return entities


def extract_entities_from_file(file_path: Path) -> list[CodeEntity]:
    """Parse a Python file and extract all code entities.

    Args:
        file_path: The `.py` file.

    Returns:
        Extracted entities; empty when the file cannot be read or parsed.
    """
    try:
        source = file_path.read_text(encoding="utf-8")
        tree = ast.parse(source)
        extractor = CodeExtractor(str(file_path), source.splitlines())
        extractor.visit(tree)
        return extractor.entities
    except SyntaxError as error:
        print(f"  Syntax error in {file_path}: {error}")
        return []
    except Exception as error:
        print(f"  Error processing {file_path}: {error}")
        return []


def build_index(project_root: Path, stats_path: Path, config: dict) -> None:
    """Rebuild the Chroma collection from scratch and write its stats.

    Args:
        project_root: Directory scanned for source files; its repo names the Chroma database.
        stats_path: Where the entity counts go.
        config: Patterns, excluded dirs, and collection name (see DEFAULT_CONFIG).
    """
    # Checked before the scan so a stopped or mismatched embedding server fails in seconds
    embedder = embedding_function()
    print(f"Scanning {project_root}...")

    all_entities: list[CodeEntity] = []
    source_files = []

    for pattern in config.get("source_patterns", ["**/*.py"]):
        source_files.extend(project_root.glob(pattern))

    # This index has no graph to keep embed_exclude files in, so they are left out like exclude_patterns
    exclude_patterns = [*config.get("exclude_patterns", []), *config.get("embed_exclude", [])]
    # Path.match `**` is not recursive, so build dirs (cargo target/) and hidden dirs (.harness/, .venv/) are
    # excluded by path component
    exclude_dirs = set(config.get("exclude_dirs", EXCLUDE_DIRS_RUST))
    source_files = [
        source_file
        for source_file in source_files
        if source_file.is_file()
        and not matches_pattern(source_file, exclude_patterns, project_root)
        and not exclude_dirs.intersection(source_file.relative_to(project_root).parts[:-1])
        and not any(part.startswith(".") for part in source_file.relative_to(project_root).parts[:-1])
    ]
    if not RUST_AVAILABLE and any(source_file.suffix == ".rs" for source_file in source_files):
        print(f"  tree-sitter-rust missing; skipping .rs files ({RUST_INSTALL_HINT})")
        source_files = [source_file for source_file in source_files if source_file.suffix != ".rs"]

    for src_file in sorted(set(source_files)):
        if src_file.suffix == ".rs":
            entities = extract_entities_from_rust_file(src_file, project_root)
        else:
            entities = extract_entities_from_file(src_file)
        all_entities.extend(entities)
        if entities:
            print(f"  {src_file.relative_to(project_root)}: {len(entities)} entities")

    with chroma_client(repo_database(project_root), embedder.settings) as client:
        collection_name = config.get("collection_name", "code_entities")
        # Built aside and swapped in on success, so concurrent queries keep answering from the previous build
        metadata = collection_metadata(embedder.settings) | {"description": f"Code entities from {project_root.name}"}
        collection = staging_collection(client, collection_name, metadata, embedder)

        if not all_entities:
            publish_collection(client, collection, collection_name)
            print("No entities found!")
            return

        print(f"\nIndexing {len(all_entities)} entities...")

        # Batched by entry, not entity, since one function contributes up to ENTRIES_PER_ENTITY rows
        entries = [
            (entity, facet, document)
            for entity in all_entities
            for facet, document in entity.search_documents().items()
        ]
        batch_size = 100
        for batch_start in range(0, len(entries), batch_size):
            batch = entries[batch_start : batch_start + batch_size]
            collection.add(
                ids=[f"{entity.get_id()}:{facet}" for entity, facet, _ in batch],
                documents=[document for _, _, document in batch],
                metadatas=[
                    {
                        "entity_id": entity.get_id(),
                        "facet": facet,
                        "name": entity.name,
                        "type": entity.entity_type,
                        "file": entity.file_path,
                        "line": entity.line_number,
                        "signature": entity.signature,
                        "parent_class": entity.parent_class or "",
                        "decorators": ",".join(entity.decorators),
                    }
                    for entity, facet, _ in batch
                ],
            )
        publish_collection(client, collection, collection_name)

    stats = {
        "classes": sum(1 for entity in all_entities if entity.entity_type == "class"),
        "methods": sum(1 for entity in all_entities if entity.entity_type == "method"),
        "functions": sum(1 for entity in all_entities if entity.entity_type == "function"),
        "total": len(all_entities),
        "files": len(source_files),
    }

    stats_path.write_text(json.dumps(stats, indent=2))

    print("\nIndex built successfully!")
    print(f"  Classes: {stats['classes']}")
    print(f"  Methods: {stats['methods']}")
    print(f"  Functions: {stats['functions']}")
    print(f"  Total: {stats['total']} entities from {stats['files']} files")


if __name__ == "__main__":
    config = load_config(DEFAULT_CONFIG)
    project_root = SCRIPT_DIR.parent.parent
    if not project_root.exists():
        print(f"Project root not found: {project_root}")
        sys.exit(1)

    with build_lock(SCRIPT_DIR):
        # stats.json in this folder belongs to build_index_temporal.py; query.py reads this file
        build_index(project_root, SCRIPT_DIR / "build_index_stats.json", config)
