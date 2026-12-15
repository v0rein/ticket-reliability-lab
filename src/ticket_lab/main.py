from typing import Annotated
from uuid import UUID, uuid4

import psycopg
from fastapi import FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel, ConfigDict, Field

from ticket_lab.db import connect
from ticket_lab.telemetry import REGISTRY, HttpTelemetry, database_error

app = FastAPI(title="Ticket Reliability Lab")
app.add_middleware(HttpTelemetry)


class Acara(BaseModel):
    id: int
    nama: str
    kapasitas_tiket: int = Field(gt=0)


class BuatPesanan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    acara_id: int = Field(strict=True, gt=0, le=9223372036854775807)


class Pesanan(BaseModel):
    id: UUID
    acara_id: int


@app.exception_handler(psycopg.Error)
def database_unavailable(request: Request, error: psycopg.Error) -> JSONResponse:
    database_error()
    return JSONResponse(status_code=503, content={"status": "not_ready"})


@app.get("/acara", response_model=list[Acara])
def daftar_acara() -> list[Acara]:
    with connect() as connection:
        rows = connection.execute(
            "SELECT id, nama, kapasitas_tiket FROM acara ORDER BY id"
        ).fetchall()
    return [Acara(id=row[0], nama=row[1], kapasitas_tiket=row[2]) for row in rows]


@app.post("/pesanan", response_model=Pesanan, status_code=201)
def buat_pesanan(
    body: BuatPesanan,
    response: Response,
    idempotency_key: Annotated[
        str,
        Header(
            alias="Idempotency-Key",
            min_length=1,
            max_length=128,
            pattern=r"^[A-Za-z0-9._:-]+$",
        ),
    ],
) -> Pesanan:
    status_code = 201
    with connect() as connection:
        connection.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
            (idempotency_key,),
        )
        row = connection.execute(
            "SELECT id, acara_id FROM pesanan WHERE kunci_idempotensi = %s",
            (idempotency_key,),
        ).fetchone()
        if row is not None:
            if row[1] != body.acara_id:
                raise HTTPException(status_code=409, detail="kunci_idempotensi_berbeda")
            pesanan = Pesanan(id=row[0], acara_id=row[1])
            status_code = 200
        else:
            updated = connection.execute(
                """
                UPDATE acara
                SET tiket_terjual = tiket_terjual + 1
                WHERE id = %s AND tiket_terjual < kapasitas_tiket
                RETURNING id
                """,
                (body.acara_id,),
            ).fetchone()
            if updated is None:
                acara = connection.execute(
                    "SELECT id FROM acara WHERE id = %s", (body.acara_id,)
                ).fetchone()
                if acara is None:
                    raise HTTPException(status_code=404, detail="acara_tidak_ditemukan")
                raise HTTPException(status_code=409, detail="kapasitas_habis")
            pesanan = Pesanan(id=uuid4(), acara_id=body.acara_id)
            connection.execute(
                """
                INSERT INTO pesanan (id, acara_id, kunci_idempotensi)
                VALUES (%s, %s, %s)
                """,
                (pesanan.id, pesanan.acara_id, idempotency_key),
            )
    response.status_code = status_code
    return pesanan


@app.get("/pesanan/{pesanan_id}", response_model=Pesanan)
def baca_pesanan(pesanan_id: UUID) -> Pesanan:
    with connect() as connection:
        row = connection.execute(
            "SELECT id, acara_id FROM pesanan WHERE id = %s", (pesanan_id,)
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="pesanan_tidak_ditemukan")
    return Pesanan(id=row[0], acara_id=row[1])


@app.get("/metrics", include_in_schema=False)
def metrics() -> Response:
    return Response(generate_latest(REGISTRY), headers={"Content-Type": CONTENT_TYPE_LATEST})


@app.get("/readyz")
def readiness() -> dict[str, str]:
    with connect() as connection:
        connection.execute(
            "SELECT id, nama, kapasitas_tiket, tiket_terjual FROM acara LIMIT 0"
        )
        connection.execute(
            "SELECT id, acara_id, kunci_idempotensi FROM pesanan LIMIT 0"
        )
    return {"status": "ready"}
