import argparse
import os
from typing import Any

import psycopg


def connect() -> psycopg.Connection[tuple[Any, ...]]:
    return psycopg.connect(
        os.environ["DATABASE_URL"],
        connect_timeout=2,
        options="-c statement_timeout=2000",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Siapkan database Acara lokal.")
    parser.add_argument("command", choices=("init", "seed"))
    command = parser.parse_args().command
    with connect() as connection:
        if command == "init":
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS acara (
                    id BIGINT PRIMARY KEY,
                    nama TEXT NOT NULL,
                    kapasitas_tiket INTEGER NOT NULL CHECK (kapasitas_tiket > 0)
                )
                """
            )
        else:
            connection.execute(
                """
                INSERT INTO acara (id, nama, kapasitas_tiket)
                VALUES (1, 'DevSecOps Local', 100)
                ON CONFLICT (id) DO NOTHING
                """
            )


if __name__ == "__main__":
    main()
