import os

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict


def test_siap_dengan_database_dan_skema_meski_acara_kosong(client: TestClient) -> None:
    response = client.get("/readyz")

    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


def test_tidak_siap_jika_skema_belum_tersedia(database_url: str) -> None:
    from ticket_lab.main import app

    with TestClient(app) as client:
        response = client.get("/readyz")

    assert response.status_code == 503
    assert response.json() == {"status": "not_ready"}


def test_tidak_siap_jika_skema_pesanan_belum_tersedia(
    client: TestClient, database_url: str
) -> None:
    with psycopg.connect(database_url) as connection:
        connection.execute("DROP TABLE pesanan")

    response = client.get("/readyz")

    assert response.status_code == 503
    assert response.json() == {"status": "not_ready"}


def test_database_menolak_koneksi_lalu_layanan_pulih(
    client: TestClient, database_url: str
) -> None:
    database_name = conninfo_to_dict(database_url)["dbname"]
    admin_url = os.environ["TEST_DATABASE_URL"]
    with psycopg.connect(admin_url, autocommit=True) as connection:
        connection.execute(
            sql.SQL("ALTER DATABASE {} ALLOW_CONNECTIONS false").format(
                sql.Identifier(database_name)
            )
        )
        try:
            readiness = client.get("/readyz")
            acara = client.get("/acara")
        finally:
            connection.execute(
                sql.SQL("ALTER DATABASE {} ALLOW_CONNECTIONS true").format(
                    sql.Identifier(database_name)
                )
            )

    assert readiness.status_code == 503
    assert readiness.json() == {"status": "not_ready"}
    assert acara.status_code == 503
    assert acara.json() == {"status": "not_ready"}
    assert client.get("/readyz").status_code == 200
    assert client.get("/acara").json() == []


def test_koneksi_tidak_valid_tidak_membocorkan_detail(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(
        "DATABASE_URL", "postgresql://private_user:private_password@127.0.0.1:1/private_db"
    )

    response = client.get("/readyz")

    assert response.status_code == 503
    assert response.json() == {"status": "not_ready"}
