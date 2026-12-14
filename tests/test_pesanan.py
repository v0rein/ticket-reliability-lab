import os
import re
import subprocess
import sys
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from queue import Queue
from threading import Barrier, Thread
from time import monotonic
from typing import Any
from uuid import UUID, uuid4

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict


@pytest.fixture(autouse=True)
def acara_tersedia(client: TestClient, database_url: str) -> None:
    with psycopg.connect(database_url) as connection:
        connection.execute(
            "INSERT INTO acara (id, nama, kapasitas_tiket) VALUES "
            "(1, 'Acara Pertama', 2), (2, 'Acara Kedua', 2)"
        )


def pesan(client: httpx.Client, key: str, acara_id: int = 1) -> httpx.Response:
    return client.post(
        "/pesanan", json={"acara_id": acara_id}, headers={"Idempotency-Key": key}
    )


def habiskan_sisa(client: httpx.Client, acara_id: int, jumlah: int) -> None:
    for _ in range(jumlah):
        assert pesan(client, uuid4().hex, acara_id).status_code == 201
    response = pesan(client, uuid4().hex, acara_id)
    assert response.status_code == 409
    assert response.json() == {"detail": "kapasitas_habis"}


def test_buat_dan_baca_pesanan(client: TestClient) -> None:
    response = pesan(client, "pesanan-pertama")

    assert response.status_code == 201
    body = response.json()
    order_id = str(UUID(body["id"]))
    assert body == {"id": order_id, "acara_id": 1}
    assert client.get(f"/pesanan/{body['id']}").json() == body
    assert client.get(f"/pesanan/{body['id']}").status_code == 200
    assert client.get(f"/pesanan/{uuid4()}").status_code == 404
    assert client.get("/pesanan/bukan-uuid").status_code == 422


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"acara_id": 0},
        {"acara_id": -1},
        {"acara_id": True},
        {"acara_id": "1"},
        {"acara_id": 1.5},
        {"acara_id": 2**63},
        {"acara_id": None},
        {"acara_id": 1, "jumlah": 2},
    ],
)
def test_input_tidak_sah_tidak_mengurangi_kapasitas(
    client: TestClient, body: dict[str, Any]
) -> None:
    response = client.post("/pesanan", json=body, headers={"Idempotency-Key": "invalid"})

    assert response.status_code == 422
    habiskan_sisa(client, 1, 2)


@pytest.mark.parametrize("key", [None, "", "ada spasi", "ada/slash", "x" * 129])
def test_kunci_tidak_sah_tidak_mengurangi_kapasitas(
    client: TestClient, key: str | None
) -> None:
    headers = {} if key is None else {"Idempotency-Key": key}
    response = client.post("/pesanan", json={"acara_id": 1}, headers=headers)

    assert response.status_code == 422
    habiskan_sisa(client, 1, 2)


def test_acara_tidak_ada_tidak_mengikat_kunci(client: TestClient) -> None:
    missing = pesan(client, "boleh-dipakai-lagi", 999)

    assert missing.status_code == 404
    assert missing.json() == {"detail": "acara_tidak_ditemukan"}
    assert pesan(client, "boleh-dipakai-lagi", 1).status_code == 201
    habiskan_sisa(client, 1, 1)


def test_replay_tetap_berhasil_saat_kapasitas_habis(client: TestClient) -> None:
    first = pesan(client, "tetap-sama")
    assert first.status_code == 201
    habiskan_sisa(client, 1, 1)

    replay = pesan(client, "tetap-sama")

    assert replay.status_code == 200
    assert replay.json() == first.json()
    assert client.get(f"/pesanan/{first.json()['id']}").json() == first.json()


def test_kapasitas_habis_tidak_mengikat_kunci(client: TestClient) -> None:
    habiskan_sisa(client, 1, 2)

    full = pesan(client, "belum-terikat", 1)

    assert full.status_code == 409
    assert full.json() == {"detail": "kapasitas_habis"}
    created = pesan(client, "belum-terikat", 2)
    assert created.status_code == 201
    assert pesan(client, "belum-terikat", 2).json() == created.json()
    habiskan_sisa(client, 2, 1)


def test_kunci_case_sensitive_dan_panjang_maksimal_diterima(client: TestClient) -> None:
    upper = pesan(client, "A" * 128)
    lower = pesan(client, "a" * 128)

    assert upper.status_code == 201
    assert lower.status_code == 201
    assert upper.json()["id"] != lower.json()["id"]
    assert pesan(client, "A" * 128).json() == upper.json()
    assert pesan(client, "a" * 128).json() == lower.json()
    habiskan_sisa(client, 1, 0)


def test_isi_berbeda_ditolak_tanpa_mengubah_pesanan_atau_kapasitas(
    client: TestClient,
) -> None:
    first = pesan(client, "satu-kunci", 1)
    conflict = pesan(client, "satu-kunci", 2)

    assert first.status_code == 201
    assert conflict.status_code == 409
    assert conflict.json() == {"detail": "kunci_idempotensi_berbeda"}
    assert client.get(f"/pesanan/{first.json()['id']}").json() == first.json()
    assert pesan(client, "satu-kunci", 1).json() == first.json()
    habiskan_sisa(client, 1, 1)
    habiskan_sisa(client, 2, 2)


def serentak(
    client: TestClient, requests: list[tuple[str, int]]
) -> list[httpx.Response]:
    barrier = Barrier(len(requests))

    def send(request: tuple[str, int]) -> httpx.Response:
        barrier.wait(timeout=10)
        return pesan(client, *request)

    with ThreadPoolExecutor(max_workers=len(requests)) as executor:
        return list(executor.map(send, requests))


def test_request_serentak_tidak_melampaui_kapasitas(client: TestClient) -> None:
    responses = serentak(client, [(f"berbeda-{n}", 1) for n in range(8)])
    successes = [response for response in responses if response.status_code == 201]
    rejected = [response for response in responses if response.status_code == 409]

    assert len(successes) == 2
    assert len({response.json()["id"] for response in successes}) == 2
    assert len(rejected) == 6
    assert all(response.json() == {"detail": "kapasitas_habis"} for response in rejected)
    for response in successes:
        assert client.get(f"/pesanan/{response.json()['id']}").json() == response.json()
    habiskan_sisa(client, 1, 0)


def test_request_serentak_kunci_sama_hanya_membeli_satu_tiket(
    client: TestClient,
) -> None:
    responses = serentak(client, [("serentak-sama", 1)] * 8)
    created = [response for response in responses if response.status_code == 201]

    assert len(created) == 1
    assert all(response.status_code in (200, 201) for response in responses)
    assert all(response.json() == created[0].json() for response in responses)
    habiskan_sisa(client, 1, 1)


def test_request_serentak_kunci_sama_isi_berbeda_tidak_mengubah_acara_lain(
    client: TestClient,
) -> None:
    requests = [("serentak-beda-isi", 1), ("serentak-beda-isi", 2)] * 4
    responses = serentak(client, requests)
    created = [response for response in responses if response.status_code == 201]

    assert len(created) == 1
    winner = created[0].json()
    for (_, acara_id), response in zip(requests, responses, strict=True):
        if acara_id == winner["acara_id"]:
            assert response.status_code in (200, 201)
            assert response.json() == winner
        else:
            assert response.status_code == 409
            assert response.json() == {"detail": "kunci_idempotensi_berbeda"}
    habiskan_sisa(client, winner["acara_id"], 1)
    habiskan_sisa(client, 3 - winner["acara_id"], 2)


def test_commit_gagal_tidak_menyisakan_pesanan_kunci_atau_pengurangan_kapasitas(
    client: TestClient, database_url: str
) -> None:
    with psycopg.connect(database_url) as connection:
        connection.execute(
            """
            CREATE FUNCTION reject_pesanan_commit() RETURNS trigger
            LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'injected commit failure'; END $$
            """
        )
        connection.execute(
            """
            CREATE CONSTRAINT TRIGGER reject_pesanan_commit
            AFTER INSERT ON pesanan DEFERRABLE INITIALLY DEFERRED
            FOR EACH ROW EXECUTE FUNCTION reject_pesanan_commit()
            """
        )

    failed = pesan(client, "commit-gagal")

    assert failed.status_code == 503
    assert failed.json() == {"status": "not_ready"}
    with psycopg.connect(database_url) as connection:
        connection.execute("DROP TRIGGER reject_pesanan_commit ON pesanan")
    retried = pesan(client, "commit-gagal")
    assert retried.status_code == 201
    assert pesan(client, "commit-gagal").json() == retried.json()
    habiskan_sisa(client, 1, 1)


def test_database_tidak_tersedia_tidak_mengonfirmasi_pesanan(
    client: TestClient, database_url: str
) -> None:
    database_name = conninfo_to_dict(database_url)["dbname"]
    with psycopg.connect(os.environ["TEST_DATABASE_URL"], autocommit=True) as connection:
        connection.execute(
            sql.SQL("ALTER DATABASE {} ALLOW_CONNECTIONS false").format(
                sql.Identifier(database_name)
            )
        )
        try:
            failed = pesan(client, "database-putus")
            unavailable_read = client.get(f"/pesanan/{uuid4()}")
        finally:
            connection.execute(
                sql.SQL("ALTER DATABASE {} ALLOW_CONNECTIONS true").format(
                    sql.Identifier(database_name)
                )
            )

    assert failed.status_code == 503
    assert failed.json() == {"status": "not_ready"}
    assert unavailable_read.status_code == 503
    retried = pesan(client, "database-putus")
    assert retried.status_code == 201
    habiskan_sisa(client, 1, 1)


@contextmanager
def running_api() -> Iterator[str]:
    process = subprocess.Popen(
        [
            sys.executable, "-m", "uvicorn", "ticket_lab.main:app",
            "--host", "127.0.0.1", "--port", "0", "--no-access-log",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    assert process.stderr is not None
    lines: Queue[str | None] = Queue()

    def read_logs() -> None:
        assert process.stderr is not None
        for line in process.stderr:
            lines.put(line)
        lines.put(None)

    reader = Thread(target=read_logs, daemon=True)
    reader.start()
    try:
        deadline = monotonic() + 10
        while True:
            line = lines.get(timeout=max(0, deadline - monotonic()))
            if line is None:
                raise RuntimeError("API exited before opening its HTTP listener")
            match = re.search(r"Uvicorn running on (http://127\.0\.0\.1:\d+)", line)
            if match:
                break
        yield match.group(1)
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
        reader.join(timeout=5)
        process.stderr.close()


def test_idempotensi_bertahan_setelah_proses_api_restart() -> None:
    with running_api() as url, httpx.Client(base_url=url) as client:
        first = pesan(client, "lintas-proses")
        assert first.status_code == 201
        original = first.json()

    with running_api() as url, httpx.Client(base_url=url) as client:
        replay = pesan(client, "lintas-proses")
        assert replay.status_code == 200
        assert replay.json() == original
        assert client.get(f"/pesanan/{original['id']}").json() == original
        habiskan_sisa(client, 1, 1)


def test_retry_setelah_respons_http_hilang_setelah_commit() -> None:
    committed: Queue[tuple[int, dict[str, Any]]] = Queue()
    with running_api() as url:
        class DropResponse(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                body = self.rfile.read(int(self.headers["Content-Length"]))
                response = httpx.post(
                    url + "/pesanan", content=body,
                    headers={
                        "Content-Type": "application/json",
                        "Idempotency-Key": self.headers["Idempotency-Key"],
                    },
                    timeout=5,
                )
                committed.put((response.status_code, response.json()))
                self.close_connection = True

        with HTTPServer(("127.0.0.1", 0), DropResponse) as proxy:
            proxy.timeout = 5
            worker = Thread(target=proxy.handle_request, daemon=True)
            worker.start()
            try:
                with pytest.raises(httpx.RemoteProtocolError):
                    httpx.post(
                        f"http://127.0.0.1:{proxy.server_port}/pesanan",
                        json={"acara_id": 1},
                        headers={"Idempotency-Key": "respons-hilang"},
                        timeout=5,
                    )
            finally:
                worker.join(timeout=6)
            assert not worker.is_alive()
        upstream_status, original = committed.get(timeout=1)
        assert upstream_status == 201
        with httpx.Client(base_url=url) as client:
            replay = pesan(client, "respons-hilang")
            assert replay.status_code == 200
            assert replay.json() == original
            assert client.get(f"/pesanan/{original['id']}").json() == original
            habiskan_sisa(client, 1, 1)
