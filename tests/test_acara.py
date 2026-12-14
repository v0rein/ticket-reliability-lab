from collections.abc import Callable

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
