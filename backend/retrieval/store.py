import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from backend.embeddings.gemini import EMBEDDING_DIMENSIONS


@dataclass(frozen=True)
class Passage:
    document_id: str
    filename: str
    page: int
    text: str


@dataclass(frozen=True)
class Document:
    document_id: str
    filename: str
    chunks: int
    indexed: bool


class DocumentLimitReached(Exception):
    pass


class VectorStore(Protocol):
    def add(
        self, owner_id: str, passages: list[Passage], vectors: list[list[float]] | None,
        *, max_documents: int | None = None,
    ) -> None: ...

    def list_documents(self, owner_id: str) -> list[Document]: ...

    def delete_document(self, owner_id: str, document_id: str) -> bool: ...

    def search(self, owner_id: str, vector: list[float], limit: int) -> list[Passage]: ...

    def search_keywords(self, owner_id: str, question: str, limit: int) -> list[Passage]: ...

    def pending_texts(self, owner_id: str, document_id: str) -> list[str] | None: ...

    def index_document(self, owner_id: str, document_id: str, vectors: list[list[float]]) -> bool: ...


def keyword_query(question: str) -> str:
    common_words = {
        "a", "an", "and", "are", "as", "at", "be", "by", "can", "could", "did", "do", "does",
        "for", "from", "had", "has", "have", "how", "i", "in", "is", "it", "me", "may", "my",
        "of", "on", "or", "our", "please", "should", "that", "the", "their", "this", "to", "was",
        "were", "what", "when", "where", "which", "who", "why", "will", "with", "would", "you", "your",
    }
    terms = dict.fromkeys(re.findall(r"[^\W_]+", question.casefold()))
    keywords = [term for term in terms if term not in common_words][:24]
    return " OR ".join(f'"{term}"' for term in keywords)


class SQLiteStore:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(f"""
                CREATE VIRTUAL TABLE IF NOT EXISTS owned_passages USING vec0(
                    embedding float[{EMBEDDING_DIMENSIONS}] distance_metric=cosine,
                    owner_id text,
                    +document_id text, +filename text, +page integer, +body text
                )
            """)
            initialized = db.execute(
                "SELECT 1 FROM sqlite_master WHERE name = 'keyword_passages' AND type = 'table'"
            ).fetchone()
            if not initialized:
                db.execute("""
                    CREATE VIRTUAL TABLE keyword_passages USING fts5(
                        body, owner_id UNINDEXED, document_id UNINDEXED, filename UNINDEXED,
                        page UNINDEXED, indexed UNINDEXED, tokenize='porter unicode61'
                    )
                """)
                db.execute("""
                    INSERT INTO keyword_passages (rowid, body, owner_id, document_id, filename, page, indexed)
                    SELECT rowid, body, owner_id, document_id, filename, page, 1 FROM owned_passages
                """)

    def _connect(self) -> sqlite3.Connection:
        import sqlite_vec

        db = sqlite3.connect(self.path)
        try:
            db.enable_load_extension(True)
            sqlite_vec.load(db)
            db.enable_load_extension(False)
        except BaseException:
            db.close()
            raise
        return db

    def add(
        self, owner_id: str, passages: list[Passage], vectors: list[list[float]] | None,
        *, max_documents: int | None = None,
    ) -> None:
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if max_documents is not None:
                count, = db.execute(
                    "SELECT count(DISTINCT document_id) FROM keyword_passages WHERE owner_id = ?",
                    (owner_id,),
                ).fetchone()
                if count >= max_documents:
                    raise DocumentLimitReached
            row_ids = []
            for passage in passages:
                result = db.execute(
                    """
                    INSERT INTO keyword_passages (body, owner_id, document_id, filename, page, indexed)
                    VALUES (?, ?, ?, ?, ?, 0)
                    """,
                    (passage.text, owner_id, passage.document_id, passage.filename, passage.page),
                )
                if result.lastrowid is None:
                    raise sqlite3.DatabaseError("SQLite could not assign a passage ID.")
                row_ids.append(result.lastrowid)
            if vectors is not None:
                self._write_vectors(db, row_ids, vectors)

    def list_documents(self, owner_id: str) -> list[Document]:
        with closing(self._connect()) as db:
            rows = db.execute(
                """
                SELECT document_id, filename, count(*), min(indexed)
                FROM keyword_passages WHERE owner_id = ? GROUP BY document_id, filename
                ORDER BY filename, document_id
                """,
                (owner_id,),
            ).fetchall()
        return [Document(document_id, filename, count, bool(indexed)) for document_id, filename, count, indexed in rows]

    def delete_document(self, owner_id: str, document_id: str) -> bool:
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute(
                "SELECT rowid, indexed FROM keyword_passages WHERE owner_id = ? AND document_id = ?",
                (owner_id, document_id),
            ).fetchall()
            db.executemany("DELETE FROM owned_passages WHERE rowid = ?", ((row_id,) for row_id, indexed in rows if indexed))
            db.executemany("DELETE FROM keyword_passages WHERE rowid = ?", ((row_id,) for row_id, _ in rows))
            return bool(rows)

    @staticmethod
    def _write_vectors(db: sqlite3.Connection, row_ids: list[int], vectors: list[list[float]]) -> None:
        from sqlite_vec import serialize_float32

        for row_id, vector in zip(row_ids, vectors, strict=True):
            db.execute(
                """
                INSERT INTO owned_passages (rowid, embedding, owner_id, document_id, filename, page, body)
                SELECT rowid, ?, owner_id, document_id, filename, page, body FROM keyword_passages WHERE rowid = ?
                """,
                (serialize_float32(vector), row_id),
            )
            db.execute("UPDATE keyword_passages SET indexed = 1 WHERE rowid = ?", (row_id,))

    def search(self, owner_id: str, vector: list[float], limit: int) -> list[Passage]:
        from sqlite_vec import serialize_float32

        with closing(self._connect()) as db:
            rows = db.execute(
                """
                SELECT document_id, filename, page, body FROM owned_passages
                WHERE embedding MATCH ? AND k = ? AND owner_id = ? ORDER BY distance
                """,
                (serialize_float32(vector), limit, owner_id),
            ).fetchall()
        return [Passage(*row) for row in rows]

    def search_keywords(self, owner_id: str, question: str, limit: int) -> list[Passage]:
        query = keyword_query(question)
        if not query:
            return []
        with closing(self._connect()) as db:
            rows = db.execute(
                """
                SELECT document_id, filename, page, body FROM keyword_passages
                WHERE keyword_passages MATCH ? AND owner_id = ?
                ORDER BY rank, rowid LIMIT ?
                """,
                (query, owner_id, limit),
            ).fetchall()
        return [Passage(*row) for row in rows]

    def pending_texts(self, owner_id: str, document_id: str) -> list[str] | None:
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT body, indexed FROM keyword_passages WHERE owner_id = ? AND document_id = ? ORDER BY rowid",
                (owner_id, document_id),
            ).fetchall()
        return [body for body, indexed in rows if not indexed] if rows else None

    def index_document(self, owner_id: str, document_id: str, vectors: list[list[float]]) -> bool:
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute(
                """
                SELECT rowid, indexed FROM keyword_passages
                WHERE owner_id = ? AND document_id = ? ORDER BY rowid
                """,
                (owner_id, document_id),
            ).fetchall()
            pending = [row_id for row_id, indexed in rows if not indexed]
            if pending:
                self._write_vectors(db, pending, vectors)
            return bool(rows)
