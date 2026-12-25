"""Private, stateless, bounded interface to the same detector installed with the CLI."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .detector import Prefix, step

app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)


@app.post("/step")
async def score_prefix(request: Request):
    try:
        body = bytearray()
        async for part in request.stream():
            if len(body) + len(part) > 32768:
                return JSONResponse({"error": "too_large"}, 413)
            body.extend(part)
        prefix = Prefix.model_validate_json(body)
        return step(prefix)
    except (ValueError, TypeError):
        return JSONResponse({"error": "invalid_observations"}, 422)
