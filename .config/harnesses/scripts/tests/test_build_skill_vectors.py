"""Tests that build_skill_vectors builds skill vectors in a staging collection of the shared skills database."""

import contextlib
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import build_skill_vectors
import chromadb.errors
import pytest
import suggest_edges
from code_index.embedding import STAGING_SUFFIX, EmbeddingSettings, collection_metadata
from llm_skills_network import common

SETTINGS = EmbeddingSettings("org/model", "0123abcd", "query: ", "passage: ", 0, 0, 8192)


class SkillCollection:
    """Collection double that records added documents and renames through modify()."""

    def __init__(self, client: "SkillClient", name: str, metadata: dict) -> None:
        """Belong to a client.

        Args:
            client: Owning client double.
            name: Collection name.
            metadata: Collection metadata.
        """
        self.client = client
        self.name = name
        self.metadata = metadata
        self.documents: list[str] = []

    def add(self, ids: list[str], documents: list[str], metadatas: list[dict]) -> None:
        """Record documents; Chroma would embed them with the collection's embedder.

        Args:
            ids: Chunk IDs.
            documents: Chunk texts.
            metadatas: Per-chunk metadata.
        """
        self.documents.extend(documents)
        self.client.events.append(f"add {self.name}")

    def modify(self, name: str) -> None:
        """Rename.

        Args:
            name: New name.
        """
        self.client.events.append(f"rename {self.name} -> {name}")
        self.client.names[self.client.names.index(self.name)] = name
        self.name = name


class SkillClient:
    """Chroma client double tracking collection names and the operations on them."""

    def __init__(self, existing: list[str]) -> None:
        """Start with collections from an earlier build.

        Args:
            existing: Names already in the database.
        """
        self.names = list(existing)
        self.events: list[str] = []
        self.created: list[SkillCollection] = []

    def create_collection(self, name: str, metadata: dict, embedding_function: object) -> SkillCollection:
        """Create a collection.

        Args:
            name: Collection name.
            metadata: Collection metadata.
            embedding_function: Embedder for the collection's documents.

        Returns:
            The new collection.
        """
        self.names.append(name)
        self.events.append(f"create {name}")
        self.created.append(SkillCollection(self, name, metadata))
        return self.created[-1]

    def delete_collection(self, name: str) -> None:
        """Delete a collection.

        Args:
            name: Collection name.

        Raises:
            NotFoundError: No such collection.
        """
        if name not in self.names:
            raise chromadb.errors.NotFoundError(name)
        self.names.remove(name)
        self.events.append(f"delete {name}")


def test_skill_vectors_are_built_aside_in_the_shared_skills_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Skills share the code-index services; readers keep the old collection until the new one is complete."""
    skill_dir = tmp_path / "demo"
    skill_dir.mkdir()
    (skill_dir / "SKILL.md").write_text("---\nname: demo\ndescription: A demo skill\n---\nBody text\n")
    client = SkillClient(["skills"])
    used_databases: list[str] = []

    @contextlib.contextmanager
    def fake_chroma_client(database: str, settings: object) -> Iterator[SkillClient]:
        """Hand out the client double, recording the database asked for.

        Args:
            database: Database the build writes to.
            settings: Ignored.

        Yields:
            The client double.
        """
        used_databases.append(database)
        yield client

    monkeypatch.setattr(common, "SKILLS_DIR", tmp_path)
    monkeypatch.setattr(build_skill_vectors, "chroma_client", fake_chroma_client)
    monkeypatch.setattr(build_skill_vectors, "embedding_function", lambda: SimpleNamespace(settings=SETTINGS))
    monkeypatch.setattr(suggest_edges, "load_vectors", dict)
    monkeypatch.setattr(suggest_edges, "cmd_snapshot", lambda vectors: None)

    assert build_skill_vectors.build(rebuild=True) == 0

    staged = f"skills{STAGING_SUFFIX}"
    assert used_databases == [common.SKILLS_DATABASE]
    assert common.SKILLS_DATABASE == "harness-skills"
    assert client.events == [f"create {staged}", f"add {staged}", "delete skills", f"rename {staged} -> skills"]
    (collection,) = client.created
    assert collection.metadata == collection_metadata(SETTINGS)
    assert any("Skill: demo" in document for document in collection.documents)
