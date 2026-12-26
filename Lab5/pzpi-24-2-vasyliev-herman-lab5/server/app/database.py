from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

DEFAULT_DB = Path(__file__).resolve().parents[1] / "cell.sqlite3"


def connect(path=DEFAULT_DB):
    engine = create_engine(f"sqlite:///{Path(path).resolve().as_posix()}",
                           connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def enable_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")

    return engine


def sessions(engine):
    def session():
        with Session(engine, expire_on_commit=False) as db:
            yield db

    return session
