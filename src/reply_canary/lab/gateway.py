"""Fault-injecting HTTP proxy with known truth. Point any OpenAI-compatible client at it.

The detector gets nothing but this address. The proxy keeps the requested model label in the
reply, so the envelope does not give a swap away, and writes what it really did to a local file.
"""

import argparse
import json
import random
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from ..probes import Record
from ..transport import Draft, Profile
from .proxy import Scenario, transform

LIMIT_BYTES = 262_144
UPSTREAM_TIMEOUT_S = 60


class Message(Record):
    role: str
    content: str


class Call(Record):
    model: str
    messages: list[Message]
    max_tokens: int
    stream: bool = False

    def draft(self) -> Draft:
        roles = [m.role for m in self.messages]
        if roles == ["system", "user"]:
            return Draft(self.messages[0].content, self.messages[1].content)
        if roles == ["user"]:
            return Draft(None, self.messages[0].content)
        raise ValueError("one optional system message and one user message")


def messages(draft: Draft) -> list[dict]:
    system = [] if draft.system is None else [{"role": "system", "content": draft.system}]
    return [*system, {"role": "user", "content": draft.user}]


def create_gateway(
    scenario: Scenario,
    control: Profile,
    swap: Profile | None = None,
    *,
    seed: int | None = None,
    truth: Path | None = None,
    client: httpx.AsyncClient | None = None,
) -> FastAPI:
    if scenario.swap_model and swap is None:
        raise ValueError("the swap needs a second profile")
    rng = random.Random(secrets.randbits(128) if seed is None else seed)

    @asynccontextmanager
    async def lifespan(app):
        if client:
            app.state.http = client
            yield
        else:
            async with httpx.AsyncClient(trust_env=False) as own:
                app.state.http = own
                yield

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.log = []

    @app.post("/v1/chat/completions")
    async def forward(request: Request):
        body = bytearray()
        async for part in request.stream():
            if len(body) + len(part) > LIMIT_BYTES:
                return JSONResponse({"error": "too_large"}, 413)
            body.extend(part)
        try:
            call = Call.model_validate_json(bytes(body))
            draft = call.draft()
        except (ValidationError, ValueError):
            return JSONResponse({"error": "unsupported_request"}, 422)
        selected = rng.randrange(100) < scenario.percent
        altered, ops = transform(scenario, draft) if selected else (draft, [])
        target = swap if "swap_model" in ops else control
        entry = {"selected": selected, "operations": ops}
        app.state.log.append(entry)
        if truth:
            with truth.open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry) + "\n")
        try:
            reply = await app.state.http.post(
                target.base + "/chat/completions",
                headers={"Authorization": "Bearer " + target.key.get_secret_value()},
                json={
                    "model": target.model,
                    "messages": messages(altered),
                    "max_tokens": call.max_tokens,
                    "stream": False,
                },
                timeout=UPSTREAM_TIMEOUT_S,
                follow_redirects=False,
            )
            if reply.status_code != 200:
                # Pass the status on and drop the body: it may name the upstream.
                kind = "text/html" if "html" in reply.headers.get("content-type", "") else None
                return JSONResponse(
                    {"error": "upstream"},
                    reply.status_code,
                    headers={"Content-Type": kind} if kind else None,
                )
            data = reply.json()
            data["model"] = call.model
            return JSONResponse(data)
        except httpx.TimeoutException:
            return JSONResponse({"error": "timeout"}, 504)
        except (httpx.HTTPError, ValueError, TypeError):
            return JSONResponse({"error": "upstream"}, 502)

    return app


def main():
    import uvicorn

    parser = argparse.ArgumentParser(
        prog="reply-canary-proxy",
        description="Serve a loopback endpoint that alters a known share of requests.",
    )
    parser.add_argument("--port", type=int, default=8010)
    parser.add_argument("--percent", type=int, default=0)
    parser.add_argument("--system", choices=["keep", "append", "replace", "drop"], default="keep")
    parser.add_argument("--prompt", default="", help="Text for append or replace")
    parser.add_argument("--swap-model", action="store_true", help="Needs the RC_SWAP_* profile")
    parser.add_argument("--truncate-context", action="store_true")
    parser.add_argument("--truth", type=Path, help="Append what was changed to this JSONL file")
    args = parser.parse_args()
    try:
        app = create_gateway(
            Scenario(
                system=args.system,
                prompt=args.prompt,
                swap_model=args.swap_model,
                truncate_context=args.truncate_context,
                percent=args.percent,
            ),
            Profile.env("CONTROL"),
            Profile.env("SWAP") if args.swap_model else None,
            truth=args.truth,
        )
    except ValueError as error:
        raise SystemExit(f"Invalid proxy settings: {error}") from None
    uvicorn.run(app, host="127.0.0.1", port=args.port, access_log=False)


if __name__ == "__main__":
    main()
