import os
import subprocess
import sys
from collections.abc import Callable, Iterator
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import make_conninfo


@pytest.fixture
def database_url(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    admin_url = os.environ["TEST_DATABASE_URL"]
    database_name = f"ticket_lab_test_{uuid4().hex}"
    with psycopg.connect(admin_url, autocommit=True, connect_timeout=2) as connection:
        connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database_name)))
    database_url = make_conninfo(admin_url, dbname=database_name)
    monkeypatch.setenv("DATABASE_URL", database_url)
    try:
        yield database_url
    finally:
        with psycopg.connect(admin_url, autocommit=True, connect_timeout=2) as connection:
            connection.execute(
                sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(database_name))
            )


@pytest.fixture
def db_command(database_url: str) -> Callable[[str], None]:
    def run(command: str) -> None:
        subprocess.run([sys.executable, "-m", "ticket_lab.db", command], check=True)

    return run


@pytest.fixture
def client(db_command: Callable[[str], None]) -> Iterator[TestClient]:
    db_command("init")
    from ticket_lab.main import app

    with TestClient(app) as client:
        yield client
