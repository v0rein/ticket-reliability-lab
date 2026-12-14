from collections.abc import Callable

import psycopg
from fastapi.testclient import TestClient


def test_daftar_acara_kosong(client: TestClient) -> None:
    response = client.get("/acara")

    assert response.status_code == 200
    assert response.json() == []


def test_seed_dapat_diulang_tanpa_menggandakan_acara(
    client: TestClient, db_command: Callable[[str], None]
) -> None:
    db_command("seed")
    db_command("init")
    db_command("seed")

    response = client.get("/acara")

    assert response.status_code == 200
    assert response.json() == [
        {"id": 1, "nama": "DevSecOps Local", "kapasitas_tiket": 100}
    ]


def test_init_meningkatkan_skema_lama_tanpa_mengubah_acara(
    database_url: str, db_command: Callable[[str], None]
) -> None:
    with psycopg.connect(database_url) as connection:
        connection.execute(
            "CREATE TABLE acara (id BIGINT PRIMARY KEY, nama TEXT NOT NULL, "
            "kapasitas_tiket INTEGER NOT NULL CHECK (kapasitas_tiket > 0))"
        )
        connection.execute(
            "INSERT INTO acara (id, nama, kapasitas_tiket) VALUES (42, 'Acara Lama', 1)"
        )
    db_command("init")
    db_command("init")
    from ticket_lab.main import app

    with TestClient(app) as client:
        assert client.get("/readyz").status_code == 200
        assert client.get("/acara").json() == [
            {"id": 42, "nama": "Acara Lama", "kapasitas_tiket": 1}
        ]
        first = client.post(
            "/pesanan", json={"acara_id": 42}, headers={"Idempotency-Key": "skema-lama"}
        )
        assert first.status_code == 201
        db_command("init")
        db_command("seed")
        replay = client.post(
            "/pesanan", json={"acara_id": 42}, headers={"Idempotency-Key": "skema-lama"}
        )
        assert replay.status_code == 200
        assert replay.json() == first.json()
        exhausted = client.post(
            "/pesanan", json={"acara_id": 42}, headers={"Idempotency-Key": "habis"}
        )
        assert exhausted.status_code == 409
        assert exhausted.json() == {"detail": "kapasitas_habis"}
