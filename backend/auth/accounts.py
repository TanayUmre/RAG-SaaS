from uuid import uuid4

from sqlalchemy import Column, MetaData, String, Table, Text, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.schema import CreateTable

users = Table(
    "rag_users",
    MetaData(),
    Column("id", String(36), primary_key=True),
    Column("username", String(32), unique=True, nullable=False),
    Column("password_hash", Text, nullable=False),
)


class AccountStore:
    def __init__(self, engine: Engine):
        self.engine = engine
        with engine.begin() as connection:
            if engine.dialect.name == "postgresql":
                connection.execute(text("SELECT pg_advisory_xact_lock(27412038)"))
            connection.execute(CreateTable(users, if_not_exists=True))

    def register(self, username: str, password_hash: str) -> str | None:
        user_id = str(uuid4())
        try:
            with self.engine.begin() as connection:
                connection.execute(users.insert().values(id=user_id, username=username, password_hash=password_hash))
        except IntegrityError:
            return None
        return user_id

    def by_username(self, username: str) -> tuple[str, str] | None:
        with self.engine.connect() as connection:
            row = connection.execute(
                select(users.c.id, users.c.password_hash).where(users.c.username == username)
            ).one_or_none()
        return (row.id, row.password_hash) if row else None
