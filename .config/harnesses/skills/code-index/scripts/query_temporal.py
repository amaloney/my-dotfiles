#!/usr/bin/env python3
"""Query bi-temporal code knowledge graph.

Supports semantic search (ChromaDB) and temporal/relational queries (SQLite).
"""

import argparse
import contextlib
import json
import sqlite3
from collections.abc import Mapping
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from chroma_server import chroma_client, embedding_function
from chromadb.api import ClientAPI
from chromadb.api.models.Collection import Collection
from chromadb.api.types import Where


class CodeGraphQuery:
    """Query interface for bi-temporal code graph."""

    def __init__(self, db_dir: Path) -> None:
        """Point at an index directory; connections open lazily on first query.

        Args:
            db_dir: Directory holding code_graph.db, stats.json, and chroma_db.
        """
        self.db_dir = db_dir
        self.db_path = db_dir / "code_graph.db"
        self.conn: sqlite3.Connection | None = None
        self.chroma_client: ClientAPI | None = None
        self.collections: dict[str, Collection] | None = None
        self.server_lifetime = contextlib.ExitStack()

    def get_conn(self) -> sqlite3.Connection:
        """Open the SQLite graph once, with rows addressable by column name.

        Returns:
            The shared connection.
        """
        if self.conn is None:
            self.conn = sqlite3.connect(self.db_path)
            self.conn.row_factory = sqlite3.Row
        return self.conn

    def get_collections(self, collection_name: str | None = None) -> dict[str, Collection]:
        """Start the Chroma server once and keep it for the object's lifetime.

        Args:
            collection_name: Restrict to this collection; all when None.

        Returns:
            Collections by name.

        Raises:
            ValueError: collection_name does not exist; the message lists the available names.
        """
        if self.collections is None:
            # The server lives until close(), so repeated searches reuse one process
            self.chroma_client = self.server_lifetime.enter_context(chroma_client(self.db_dir / "chroma_db"))
            shared_embedding = embedding_function()
            self.collections = {
                listed.name: self.chroma_client.get_collection(
                    listed.name,
                    # chromadb types EmbeddingFunction as invariant, so its own Documents-only function is rejected
                    embedding_function=shared_embedding,  # pyrefly: ignore[bad-argument-type]
                )
                for listed in self.chroma_client.list_collections()
            }
        if collection_name is None:
            return self.collections
        if collection_name not in self.collections:
            available = ", ".join(sorted(self.collections))
            raise ValueError(f"Unknown collection {collection_name!r}; available: {available}")
        return {collection_name: self.collections[collection_name]}

    def close(self) -> None:
        """Close the SQLite connection and stop the Chroma server if either was started."""
        if self.conn:
            self.conn.close()
        self.server_lifetime.close()

    def search(
        self,
        query: str,
        n_results: int = 5,
        entity_type: str | None = None,
        collection_name: str | None = None,
    ) -> list[dict]:
        """Semantic search across collections, merged by embedding distance.

        Args:
            query: Natural-language description or source text.
            n_results: Maximum results.
            entity_type: Restrict to `class`, `method`, `function`, `section`, or `file`.
            collection_name: Restrict to one collection; all when None.

        Returns:
            Result dicts ordered nearest first, each with its collection and embedding distance.
        """
        where: Where | None = {"type": entity_type} if entity_type else None
        entities = []
        for name, collection in self.get_collections(collection_name).items():
            # include= guarantees these fields, so read the payload untyped instead of narrowing each Optional
            results: Mapping[str, Any] = collection.query(
                query_texts=[query], n_results=n_results, where=where, include=["metadatas", "documents", "distances"]
            )
            for result_index in range(len(results["documents"][0])):
                meta = results["metadatas"][0][result_index]
                distance = results["distances"][0][result_index] if results.get("distances") else None
                entities.append(
                    {
                        "collection": name,
                        "name": meta.get("name"),
                        "type": meta.get("type"),
                        "qualified_name": meta.get("qualified_name"),
                        "file": meta.get("file"),
                        "line": meta.get("line"),
                        "signature": meta.get("signature"),
                        "valid_from": meta.get("valid_from"),
                        "distance": distance,
                    }
                )
        # Distances share one embedding model, so they compare across collections
        entities.sort(key=lambda entity: float("inf") if entity["distance"] is None else entity["distance"])
        return entities[:n_results]

    def similar(self, entity_name: str, n_results: int = 5) -> list[dict]:
        """Find entities similar to a given one.

        Args:
            entity_name: Exact entity name.
            n_results: Maximum neighbours.

        Returns:
            Search results with the entity itself dropped; empty when the name is unknown.
        """
        for collection in self.get_collections().values():
            results = collection.get(where={"name": entity_name}, include=["documents"])
            if results["documents"]:
                # The nearest hit is the entity itself
                return self.search(results["documents"][0], n_results + 1)[1:]
        return []

    def entities_at_time(self, timestamp: str) -> list[dict]:
        """Get entities that existed at a specific time.

        Args:
            timestamp: ISO timestamp.

        Returns:
            Entity rows valid at that instant, ordered by qualified name.
        """
        conn = self.get_conn()
        cursor = conn.execute(
            """
            SELECT * FROM entities
            WHERE valid_from <= ?
              AND (valid_until IS NULL OR valid_until > ?)
            ORDER BY qualified_name
        """,
            (timestamp, timestamp),
        )
        return [dict(row) for row in cursor.fetchall()]

    def changes_since(self, timestamp: str) -> dict:
        """Get entities added/removed since a timestamp.

        Args:
            timestamp: ISO timestamp.

        Returns:
            `added` and `removed` lists of entity rows, newest first.
        """
        conn = self.get_conn()

        added = conn.execute(
            """
            SELECT qualified_name, entity_type, file_path, valid_from
            FROM entities
            WHERE valid_from > ?
            ORDER BY valid_from DESC
        """,
            (timestamp,),
        ).fetchall()

        removed = conn.execute(
            """
            SELECT qualified_name, entity_type, file_path, valid_until
            FROM entities
            WHERE valid_until IS NOT NULL AND valid_until > ?
            ORDER BY valid_until DESC
        """,
            (timestamp,),
        ).fetchall()

        return {
            "added": [dict(row) for row in added],
            "removed": [dict(row) for row in removed],
        }

    def entity_history(self, name: str) -> list[dict]:
        """Get history of an entity by name.

        Args:
            name: Exact name or a substring of the qualified name.

        Returns:
            Entity rows with their commit message, newest first.
        """
        conn = self.get_conn()
        cursor = conn.execute(
            """
            SELECT e.*, c.message as commit_message
            FROM entities e
            LEFT JOIN commits c ON e.commit_sha_from = c.sha
            WHERE e.name = ? OR e.qualified_name LIKE ?
            ORDER BY e.valid_from DESC
        """,
            (name, f"%{name}%"),
        )
        return [dict(row) for row in cursor.fetchall()]

    def callers_of(self, name: str) -> list[dict]:
        """Find all entities that call a given function/method.

        Args:
            name: Substring matched against call targets.

        Returns:
            Caller rows with the calling line, ordered by file and line.
        """
        conn = self.get_conn()
        cursor = conn.execute(
            """
            SELECT e.name, e.entity_type, e.qualified_name, e.file_path, r.line_number
            FROM relations r
            JOIN entities e ON r.source_id = e.id
            WHERE r.rel_type = 'calls'
              AND r.target_name LIKE ?
              AND r.valid_until IS NULL
            ORDER BY e.file_path, r.line_number
        """,
            (f"%{name}%",),
        )
        return [dict(row) for row in cursor.fetchall()]

    def calls_from(self, name: str) -> list[dict]:
        """Find all functions/methods called by a given entity.

        Args:
            name: Exact name or a substring of the caller's qualified name.

        Returns:
            Distinct call targets with their line, in line order.
        """
        conn = self.get_conn()
        cursor = conn.execute(
            """
            SELECT DISTINCT r.target_name, r.line_number, e.entity_type as source_type
            FROM relations r
            JOIN entities e ON r.source_id = e.id
            WHERE r.rel_type = 'calls'
              AND (e.name = ? OR e.qualified_name LIKE ?)
              AND r.valid_until IS NULL
            ORDER BY r.line_number
        """,
            (name, f"%{name}%"),
        )
        return [dict(row) for row in cursor.fetchall()]

    def inheritance_tree(self, class_name: str) -> dict:
        """Get the direct parents and children of a class.

        Args:
            class_name: Exact name or a substring of the qualified name.

        Returns:
            `class`, `inherits_from` base names, and `inherited_by` subclasses.
        """
        conn = self.get_conn()

        parents = conn.execute(
            """
            SELECT r.target_name
            FROM relations r
            JOIN entities e ON r.source_id = e.id
            WHERE r.rel_type = 'inherits'
              AND (e.name = ? OR e.qualified_name LIKE ?)
              AND r.valid_until IS NULL
        """,
            (class_name, f"%{class_name}%"),
        ).fetchall()

        children = conn.execute(
            """
            SELECT e.name, e.qualified_name
            FROM relations r
            JOIN entities e ON r.source_id = e.id
            WHERE r.rel_type = 'inherits'
              AND r.target_name LIKE ?
              AND r.valid_until IS NULL
        """,
            (f"%{class_name}%",),
        ).fetchall()

        return {
            "class": class_name,
            "inherits_from": [row[0] for row in parents],
            "inherited_by": [{"name": row[0], "qualified_name": row[1]} for row in children],
        }

    def dependencies_of(self, name: str) -> dict:
        """Get all dependencies of an entity (calls, imports, uses_type).

        Args:
            name: Exact name or a substring of the qualified name.

        Returns:
            Relation type mapped to `{name, count}` targets, most frequent first.
        """
        conn = self.get_conn()
        cursor = conn.execute(
            """
            SELECT r.rel_type, r.target_name, COUNT(*) as count
            FROM relations r
            JOIN entities e ON r.source_id = e.id
            WHERE (e.name = ? OR e.qualified_name LIKE ?)
              AND r.valid_until IS NULL
            GROUP BY r.rel_type, r.target_name
            ORDER BY r.rel_type, count DESC
        """,
            (name, f"%{name}%"),
        )

        deps = {"calls": [], "imports": [], "uses_type": [], "inherits": [], "raises": []}
        for row in cursor.fetchall():
            rel_type = row[0]
            if rel_type in deps:
                deps[rel_type].append({"name": row[1], "count": row[2]})
        return deps

    def impact_of_change(self, name: str) -> dict:
        """Count callers, subclasses, and type users that would break if an entity changed.

        Args:
            name: Substring matched against relation targets.

        Returns:
            Caller count, the first ten callers, inheritors, type users, and their total.
        """
        conn = self.get_conn()

        callers = self.callers_of(name)

        inheritors = conn.execute(
            """
            SELECT e.name, e.qualified_name, e.file_path
            FROM relations r
            JOIN entities e ON r.source_id = e.id
            WHERE r.rel_type = 'inherits'
              AND r.target_name LIKE ?
              AND r.valid_until IS NULL
        """,
            (f"%{name}%",),
        ).fetchall()

        type_users = conn.execute(
            """
            SELECT e.name, e.qualified_name, e.file_path
            FROM relations r
            JOIN entities e ON r.source_id = e.id
            WHERE (r.rel_type = 'uses_type' OR r.rel_type = 'returns')
              AND r.target_name LIKE ?
              AND r.valid_until IS NULL
        """,
            (f"%{name}%",),
        ).fetchall()

        return {
            "entity": name,
            "direct_callers": len(callers),
            "callers": callers[:10],
            "inheritors": [dict(row) for row in inheritors],
            "type_users": [dict(row) for row in type_users],
            "total_impact": len(callers) + len(inheritors) + len(type_users),
        }

    def record_fix_attempt(
        self,
        package: str,
        error_type: str,
        fix_action: str,
        error_message: str = "",
        fix_details: str = "",
        file_path: str | None = None,
        commit_sha: str | None = None,
    ) -> int:
        """Record a fix attempt as pending so update_fix_outcome can resolve it later.

        Args:
            package: Package the fix targets.
            error_type: Category of the error being fixed.
            fix_action: Kind of fix applied.
            error_message: Original error text.
            fix_details: Free-form description of the change.
            file_path: File the fix touched.
            commit_sha: Commit the fix was made against.

        Returns:
            Row ID of the new attempt.

        Raises:
            RuntimeError: SQLite reported no row ID for the insert.
        """
        conn = self.get_conn()
        cursor = conn.execute(
            """
            INSERT INTO fix_attempts
            (package, error_type, error_message, fix_action, fix_details, file_path,
             attempted_at, commit_sha, outcome)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending')
        """,
            (
                package,
                error_type,
                error_message,
                fix_action,
                fix_details,
                file_path,
                datetime.now().isoformat(),
                commit_sha,
            ),
        )
        conn.commit()
        if cursor.lastrowid is None:
            raise RuntimeError("fix_attempts insert returned no row ID")
        return cursor.lastrowid

    def update_fix_outcome(self, fix_id: int, outcome: str, notes: str = "") -> None:
        """Resolve a pending fix attempt and stamp its completion time.

        Args:
            fix_id: Row ID from record_fix_attempt.
            outcome: Result, such as `success`.
            notes: Free-form notes.
        """
        conn = self.get_conn()
        conn.execute(
            """
            UPDATE fix_attempts
            SET outcome = ?, notes = ?, completed_at = ?
            WHERE id = ?
        """,
            (outcome, notes, datetime.now().isoformat(), fix_id),
        )
        conn.commit()

    def successful_fixes_for(self, error_type: str) -> list[dict]:
        """Get successful fixes for an error type.

        Args:
            error_type: Error category to look up.

        Returns:
            Fix actions with success counts and affected packages, most frequent first.
        """
        conn = self.get_conn()
        cursor = conn.execute(
            """
            SELECT fix_action, COUNT(*) as count,
                   GROUP_CONCAT(DISTINCT package) as packages
            FROM fix_attempts
            WHERE error_type = ? AND outcome = 'success'
            GROUP BY fix_action
            ORDER BY count DESC
        """,
            (error_type,),
        )
        return [dict(row) for row in cursor.fetchall()]

    def fix_history_for_package(self, package: str) -> list[dict]:
        """Get fix attempt history for a package.

        Args:
            package: Package name.

        Returns:
            Fix attempt rows, newest first.
        """
        conn = self.get_conn()
        cursor = conn.execute(
            """
            SELECT * FROM fix_attempts
            WHERE package = ?
            ORDER BY attempted_at DESC
        """,
            (package,),
        )
        return [dict(row) for row in cursor.fetchall()]

    def fix_success_rates(self) -> list[dict]:
        """Get success rates by error type and action.

        Returns:
            Rows of the fix_success_rates view.
        """
        conn = self.get_conn()
        cursor = conn.execute("SELECT * FROM fix_success_rates")
        return [dict(row) for row in cursor.fetchall()]

    def stats(self) -> dict:
        """Get index statistics.

        Returns:
            Contents of stats.json, or an empty dict before the first build.
        """
        stats_path = self.db_dir / "stats.json"
        if stats_path.exists():
            return json.loads(stats_path.read_text())
        return {}

    def list_classes(self) -> list[dict]:
        """List all current classes.

        Returns:
            Class rows ordered by file and line.
        """
        conn = self.get_conn()
        cursor = conn.execute("""
            SELECT name, qualified_name, file_path, line_start, signature
            FROM current_entities
            WHERE entity_type = 'class'
            ORDER BY file_path, line_start
        """)
        return [dict(row) for row in cursor.fetchall()]

    def list_methods(self, class_name: str | None = None) -> list[dict]:
        """List methods, optionally filtered by class.

        Args:
            class_name: Only methods whose qualified name contains `.class_name.`; all when None.

        Returns:
            Method rows in source order.
        """
        conn = self.get_conn()
        if class_name:
            cursor = conn.execute(
                """
                SELECT e.name, e.qualified_name, e.signature, e.file_path, e.line_start
                FROM current_entities e
                WHERE e.entity_type = 'method'
                  AND e.qualified_name LIKE ?
                ORDER BY e.line_start
            """,
                (f"%.{class_name}.%",),
            )
        else:
            cursor = conn.execute("""
                SELECT name, qualified_name, signature, file_path, line_start
                FROM current_entities
                WHERE entity_type = 'method'
                ORDER BY file_path, line_start
            """)
        return [dict(row) for row in cursor.fetchall()]

    def list_functions(self) -> list[dict]:
        """List all current functions.

        Returns:
            Function rows ordered by file and line.
        """
        conn = self.get_conn()
        cursor = conn.execute("""
            SELECT name, qualified_name, signature, file_path, line_start
            FROM current_entities
            WHERE entity_type = 'function'
            ORDER BY file_path, line_start
        """)
        return [dict(row) for row in cursor.fetchall()]

    def find_duplicates(self) -> list[dict]:
        """Find entities with the same name in different files (potential code clones).

        Returns:
            Pairs of functions/methods that share a name but live in different files. These are candidates for
            consolidation or indicate copy-paste duplication.
        """
        conn = self.get_conn()
        cursor = conn.execute(r"""
            SELECT e1.name, e1.entity_type as type1, e2.entity_type as type2,
                   e1.file_path as file1, e1.line_start as line1, e1.signature as sig1,
                   e2.file_path as file2, e2.line_start as line2, e2.signature as sig2
            FROM current_entities e1
            JOIN current_entities e2 ON e1.name = e2.name AND e1.file_path < e2.file_path
            WHERE e1.entity_type IN ('function', 'method')
              AND e2.entity_type IN ('function', 'method')
              AND e1.name NOT LIKE '\_%' ESCAPE '\'
            ORDER BY e1.name, e1.file_path
        """)
        return [dict(row) for row in cursor.fetchall()]

    def show(self, name: str) -> dict | None:
        """Return the newest matching entity with up to 20 outgoing and 20 incoming calls.

        Args:
            name: Exact name or a substring of the qualified name.

        Returns:
            Entity row plus `calls` and `called_by`, or None when nothing matches.
        """
        conn = self.get_conn()
        cursor = conn.execute(
            """
            SELECT * FROM entities
            WHERE name = ? OR qualified_name LIKE ?
            ORDER BY valid_from DESC
            LIMIT 1
        """,
            (name, f"%{name}%"),
        )
        row = cursor.fetchone()
        if row:
            entity = dict(row)
            entity["calls"] = self.calls_from(name)[:20]
            entity["called_by"] = self.callers_of(name)[:20]
            return entity
        return None


def main() -> None:
    """Parse the subcommand, run its query against this directory's index, and print the result."""
    parser = argparse.ArgumentParser(prog="query_temporal", description="Query bi-temporal code knowledge graph")
    subparsers = parser.add_subparsers(dest="command", required=True)

    search_parser = subparsers.add_parser("search", help="Semantic search for code")
    search_parser.add_argument("query", help="Search query")
    search_parser.add_argument("-n", "--results", type=int, default=5)
    search_parser.add_argument("-t", "--type", choices=["class", "method", "function", "section", "file"])
    search_parser.add_argument("-c", "--collection", help="Search one collection instead of all")

    similar_parser = subparsers.add_parser("similar", help="Find similar entities")
    similar_parser.add_argument("name", help="Entity name")
    similar_parser.add_argument("-n", "--results", type=int, default=5)

    callers_parser = subparsers.add_parser("callers", help="Find callers of a function/method")
    callers_parser.add_argument("name", help="Function/method name")

    calls_parser = subparsers.add_parser("calls", help="Find what a function/method calls")
    calls_parser.add_argument("name", help="Function/method name")

    inheritance_parser = subparsers.add_parser("inheritance", help="Show inheritance tree")
    inheritance_parser.add_argument("class_name", help="Class name")

    deps_parser = subparsers.add_parser("deps", help="Show dependencies of an entity")
    deps_parser.add_argument("name", help="Entity name")

    impact_parser = subparsers.add_parser("impact", help="Analyze change impact")
    impact_parser.add_argument("name", help="Entity name")

    changes_parser = subparsers.add_parser("changes", help="Show changes since a date")
    changes_parser.add_argument("since", help="ISO timestamp or days ago (e.g., '7d')")

    history_parser = subparsers.add_parser("history", help="Show entity history")
    history_parser.add_argument("name", help="Entity name")

    subparsers.add_parser("list-classes", help="List all classes")
    list_methods_parser = subparsers.add_parser("list-methods", help="List methods")
    list_methods_parser.add_argument("class_name", nargs="?", help="Filter by class")
    subparsers.add_parser("list-functions", help="List all functions")

    subparsers.add_parser("duplicates", help="Find functions/methods with same name in different files")

    show_parser = subparsers.add_parser("show", help="Show entity details")
    show_parser.add_argument("name", help="Entity name")

    subparsers.add_parser("stats", help="Show index statistics")

    subparsers.add_parser("fix-rates", help="Show fix success rates")
    fix_history_parser = subparsers.add_parser("fix-history", help="Show fix history for package")
    fix_history_parser.add_argument("package", help="Package name")

    args = parser.parse_args()

    script_dir = Path(__file__).parent
    query = CodeGraphQuery(script_dir)

    try:
        if args.command == "search":
            try:
                results = query.search(args.query, args.results, args.type, args.collection)
            except ValueError as error:
                parser.error(str(error))
            for result in results:
                dist = f" (dist: {result['distance']:.3f})" if result.get("distance") is not None else ""
                print(f"[{result['collection']}] {result['type']} {result['qualified_name']}{dist}")
                if result["signature"]:
                    print(f"         {result['signature']}")

        elif args.command == "similar":
            results = query.similar(args.name, args.results)
            for result in results:
                print(f"[{result['collection']}] {result['type']} {result['qualified_name']}")

        elif args.command == "callers":
            results = query.callers_of(args.name)
            print(f"Callers of '{args.name}':")
            for result in results:
                print(f"  {result['qualified_name']}:{result['line_number']}")

        elif args.command == "calls":
            results = query.calls_from(args.name)
            print(f"Called by '{args.name}':")
            for result in results:
                print(f"  {result['target_name']} (line {result['line_number']})")

        elif args.command == "inheritance":
            tree = query.inheritance_tree(args.class_name)
            print(f"Inheritance tree for '{tree['class']}':")
            if tree["inherits_from"]:
                print(f"  Inherits from: {', '.join(tree['inherits_from'])}")
            if tree["inherited_by"]:
                print("  Inherited by:")
                for child in tree["inherited_by"]:
                    print(f"    - {child['qualified_name']}")

        elif args.command == "deps":
            deps = query.dependencies_of(args.name)
            print(f"Dependencies of '{args.name}':")
            for rel_type, items in deps.items():
                if items:
                    print(f"  {rel_type}:")
                    for item in items[:10]:
                        print(f"    - {item['name']} ({item['count']}x)")

        elif args.command == "impact":
            impact = query.impact_of_change(args.name)
            print(f"Impact analysis for '{args.name}':")
            print(f"  Total impact: {impact['total_impact']} entities")
            print(f"  Direct callers: {impact['direct_callers']}")
            if impact["inheritors"]:
                print(f"  Inheritors: {len(impact['inheritors'])}")
            if impact["type_users"]:
                print(f"  Type users: {len(impact['type_users'])}")

        elif args.command == "changes":
            since = args.since
            if since.endswith("d"):
                days = int(since[:-1])
                since = (datetime.now() - timedelta(days=days)).isoformat()

            changes = query.changes_since(since)
            print(f"Changes since {since}:")
            if changes["added"]:
                print(f"  Added ({len(changes['added'])}):")
                for added_entity in changes["added"][:10]:
                    print(f"    + {added_entity['qualified_name']}")
            if changes["removed"]:
                print(f"  Removed ({len(changes['removed'])}):")
                for removed_entity in changes["removed"][:10]:
                    print(f"    - {removed_entity['qualified_name']}")

        elif args.command == "history":
            history = query.entity_history(args.name)
            print(f"History for '{args.name}':")
            for version in history:
                status = "removed" if version.get("valid_until") else "current"
                print(f"  {version['valid_from'][:10]} [{status}] {version['qualified_name']}")

        elif args.command == "list-classes":
            classes = query.list_classes()
            current_file = None
            for class_row in classes:
                if class_row["file_path"] != current_file:
                    current_file = class_row["file_path"]
                    print(f"\n{current_file}:")
                print(f"  {class_row['name']} (line {class_row['line_start']})")

        elif args.command == "list-methods":
            methods = query.list_methods(getattr(args, "class_name", None))
            for method in methods:
                print(f"{method['qualified_name']}")

        elif args.command == "list-functions":
            functions = query.list_functions()
            for function in functions:
                print(f"{function['qualified_name']}")

        elif args.command == "duplicates":
            duplicates = query.find_duplicates()
            if not duplicates:
                print("No duplicate function/method names found across files.")
            else:
                print(f"Found {len(duplicates)} potential duplicates:\n")
                for duplicate in duplicates:
                    print(f"{duplicate['name']} ({duplicate['type1']}/{duplicate['type2']})")
                    print(f"  1. {duplicate['file1']}:{duplicate['line1']}")
                    print(f"     {duplicate['sig1'] or '(no signature)'}")
                    print(f"  2. {duplicate['file2']}:{duplicate['line2']}")
                    print(f"     {duplicate['sig2'] or '(no signature)'}")
                    print()

        elif args.command == "show":
            entity = query.show(args.name)
            if entity:
                print(json.dumps(entity, indent=2, default=str))
            else:
                print(f"Entity '{args.name}' not found")

        elif args.command == "stats":
            stats = query.stats()
            print(json.dumps(stats, indent=2))

        elif args.command == "fix-rates":
            rates = query.fix_success_rates()
            print("Fix success rates:")
            for rate in rates:
                print(
                    f"  {rate['error_type']} + {rate['fix_action']}: "
                    f"{rate['success_rate']}% ({rate['successes']}/{rate['total']})"
                )

        elif args.command == "fix-history":
            history = query.fix_history_for_package(args.package)
            print(f"Fix history for '{args.package}':")
            for attempt in history:
                print(
                    f"  {attempt['attempted_at'][:10]} {attempt['error_type']} -> "
                    f"{attempt['fix_action']}: {attempt['outcome']}"
                )

    finally:
        query.close()


if __name__ == "__main__":
    main()
