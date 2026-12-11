from pgvector.sqlalchemy import VECTOR
from sqlalchemy import (
    Column,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
    func,
    literal_column,
    select,
    text,
)
from sqlalchemy.engine import Connection, make_url
from sqlalchemy.sql.elements import ColumnClause

from backend.embeddings.gemini import EMBEDDING_DIMENSIONS
from backend.retrieval.store import (
    Document,
    DocumentLimitReached,
    Passage,
    keyword_query,
)

metadata = MetaData()
migrations = Table(
    "rag_schema_migrations", metadata,
    Column("version", Integer, primary_key=True, autoincrement=False),
)
passages = Table(
    "rag_passages",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("owner_id", String(36)),
    Column("document_id", String(36), nullable=False),
    Column("filename", Text, nullable=False),
    Column("page", Integer, nullable=False),
    Column("body", Text, nullable=False),
    Column("embedding", VECTOR(EMBEDDING_DIMENSIONS)),
)


class PostgresStore:
    def __init__(self, database_url: str):
        url = make_url(database_url)
        if url.drivername in {"postgres", "postgresql"}:
            url = url.set(drivername="postgresql+psycopg")
        if url.host and url.host.endswith(".neon.tech") and "sslmode" not in url.query:
            url = url.update_query_dict({"sslmode": "require"})
        self.engine = create_engine(
            url, pool_pre_ping=True, pool_size=3, max_overflow=2, pool_timeout=5,
            connect_args={"connect_timeout": 5}, hide_parameters=True,
        )
        try:
            with self.engine.begin() as connection:
                connection.execute(text("SELECT pg_advisory_xact_lock(27412038)"))
                connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
                metadata.create_all(connection)
                if connection.scalar(select(migrations.c.version).where(migrations.c.version == 1)) is None:
                    self._migrate_existing_passages(connection)
        except BaseException:
            self.engine.dispose()
            raise

    @staticmethod
    def _migrate_existing_passages(connection: Connection) -> None:
        connection.execute(text("ALTER TABLE rag_passages ADD COLUMN IF NOT EXISTS owner_id varchar(36)"))
        connection.execute(text("ALTER TABLE rag_passages ALTER COLUMN embedding DROP NOT NULL"))
        connection.execute(text("""
            CREATE INDEX IF NOT EXISTS rag_passages_owner_document_idx
            ON rag_passages (owner_id, document_id)
        """))
        connection.execute(text("""
            CREATE INDEX IF NOT EXISTS rag_passages_keywords_idx
            ON rag_passages USING gin (to_tsvector('english', body))
        """))
        connection.execute(migrations.insert().values(version=1))

    @staticmethod
    def _lock_owner(connection: Connection, owner_id: str) -> None:
        connection.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:owner, 0))"), {"owner": owner_id})

    def add(
        self, owner_id: str, items: list[Passage], vectors: list[list[float]] | None,
        *, max_documents: int | None = None,
    ) -> None:
        embeddings = vectors if vectors is not None else [None] * len(items)
        rows = [
            {
                "owner_id": owner_id,
                "document_id": item.document_id,
                "filename": item.filename,
                "page": item.page,
                "body": item.text,
                "embedding": vector,
            }
            for item, vector in zip(items, embeddings, strict=True)
        ]
        if rows:
            with self.engine.begin() as connection:
                self._lock_owner(connection, owner_id)
                if max_documents is not None:
                    count = connection.execute(
                        select(func.count(passages.c.document_id.distinct())).where(passages.c.owner_id == owner_id)
                    ).scalar_one()
                    if count >= max_documents:
                        raise DocumentLimitReached
                connection.execute(passages.insert(), rows)

    def list_documents(self, owner_id: str) -> list[Document]:
        statement = (
            select(
                passages.c.document_id, passages.c.filename, func.count(),
                func.bool_and(passages.c.embedding.is_not(None)),
            )
            .where(passages.c.owner_id == owner_id)
            .group_by(passages.c.document_id, passages.c.filename)
            .order_by(passages.c.filename, passages.c.document_id)
        )
        with self.engine.connect() as connection:
            return [Document(*row) for row in connection.execute(statement)]

    def delete_document(self, owner_id: str, document_id: str) -> bool:
        statement = passages.delete().where(passages.c.owner_id == owner_id, passages.c.document_id == document_id)
        with self.engine.begin() as connection:
            self._lock_owner(connection, owner_id)
            return connection.execute(statement).rowcount > 0

    def search(self, owner_id: str, vector: list[float], limit: int) -> list[Passage]:
        statement = (
            select(passages.c.document_id, passages.c.filename, passages.c.page, passages.c.body)
            .where(passages.c.owner_id == owner_id, passages.c.embedding.is_not(None))
            .order_by(passages.c.embedding.cosine_distance(vector), passages.c.id)
            .limit(limit)
        )
        with self.engine.connect() as connection:
            return [Passage(*row) for row in connection.execute(statement)]

    def search_keywords(self, owner_id: str, question: str, limit: int) -> list[Passage]:
        keywords = keyword_query(question)
        if not keywords:
            return []
        language: ColumnClause[str] = literal_column("'english'")
        document = func.to_tsvector(language, passages.c.body)
        query = func.websearch_to_tsquery(language, keywords)
        statement = (
            select(passages.c.document_id, passages.c.filename, passages.c.page, passages.c.body)
            .where(passages.c.owner_id == owner_id, document.bool_op("@@")(query))
            .order_by(func.ts_rank(document, query).desc(), passages.c.id)
            .limit(limit)
        )
        with self.engine.connect() as connection:
            return [Passage(*row) for row in connection.execute(statement)]

    def pending_texts(self, owner_id: str, document_id: str) -> list[str] | None:
        statement = (
            select(passages.c.body, passages.c.embedding.is_not(None))
            .where(passages.c.owner_id == owner_id, passages.c.document_id == document_id)
            .order_by(passages.c.id)
        )
        with self.engine.connect() as connection:
            rows = connection.execute(statement).all()
        return [body for body, indexed in rows if not indexed] if rows else None

    def index_document(self, owner_id: str, document_id: str, vectors: list[list[float]]) -> bool:
        statement = (
            select(passages.c.id, passages.c.embedding.is_not(None))
            .where(
                passages.c.owner_id == owner_id,
                passages.c.document_id == document_id,
            )
            .order_by(passages.c.id)
        )
        with self.engine.begin() as connection:
            self._lock_owner(connection, owner_id)
            rows = connection.execute(statement).all()
            pending = [row_id for row_id, indexed in rows if not indexed]
            if pending:
                for row_id, vector in zip(pending, vectors, strict=True):
                    connection.execute(passages.update().where(passages.c.id == row_id).values(embedding=vector))
            return bool(rows)

    def close(self) -> None:
        self.engine.dispose()
