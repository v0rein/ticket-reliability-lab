import psycopg
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from ticket_lab.db import connect

app = FastAPI(title="Ticket Reliability Lab")


class Acara(BaseModel):
    id: int
    nama: str
    kapasitas_tiket: int = Field(gt=0)


@app.exception_handler(psycopg.Error)
def database_unavailable(request: Request, error: psycopg.Error) -> JSONResponse:
    return JSONResponse(status_code=503, content={"status": "not_ready"})


@app.get("/acara", response_model=list[Acara])
def daftar_acara() -> list[Acara]:
    with connect() as connection:
        rows = connection.execute(
            "SELECT id, nama, kapasitas_tiket FROM acara ORDER BY id"
        ).fetchall()
    return [Acara(id=row[0], nama=row[1], kapasitas_tiket=row[2]) for row in rows]


@app.get("/readyz")
def readiness() -> dict[str, str]:
    with connect() as connection:
        connection.execute("SELECT id, nama, kapasitas_tiket FROM acara LIMIT 0")
    return {"status": "ready"}
