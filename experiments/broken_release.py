from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import request_response

from ticket_lab.main import app


async def broken_release(request: Request) -> JSONResponse:
    return JSONResponse(status_code=503, content={"detail": "controlled_broken_release"})


next(
    route for route in app.routes if route.path == "/pesanan" and "POST" in route.methods
).app = request_response(broken_release)
