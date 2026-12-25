"""A run lives under its streaming POST. Only the API worker holds provider credentials."""

import asyncio
import json
import os
import re
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

import httpx
from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse

from ..billing import Halt, money
from ..detector import BATCH
from ..probes import unique_object
from ..runner import Run, local_step
from ..transport import Endpoint, Fixture, Profile
from .access import Refused, Store
from .proxy import Proxy, Scenario


@dataclass
class Settings:
    database: Path
    runs: int
    budget: int
    per_run: int
    origin: str
    mode: str
    deadline: int = 180
    detector: str | None = None

    @classmethod
    def from_env(cls):
        mode = os.getenv("DEMO_MODE", "disabled")
        if mode not in ("offline", "live", "disabled"):
            raise ValueError("invalid mode")
        if mode == "live":
            host = os.environ["DEMO_ORIGIN"]
            if not re.fullmatch(r"https://[a-z0-9.-]+(:[0-9]{1,5})?", host):
                raise ValueError("configure a secure demo origin")
            return cls(
                Path(os.environ["DEMO_DATABASE"]),
                int(os.environ["DEMO_DAILY_RUNS"]),
                money(os.environ["DEMO_DAILY_BUDGET_USD"]),
                money(os.environ["DEMO_RUN_BUDGET_USD"]),
                host,
                mode,
                int(os.getenv("DEMO_DEADLINE_S", "180")),
                os.environ["DETECTOR_URL"],
            )
        return cls(
            Path(os.getenv("DEMO_DATABASE", "private/demo.sqlite")),
            20,
            10**9,
            10**9,
            os.getenv("DEMO_ORIGIN", "http://127.0.0.1:5173"),
            mode,
            detector=os.getenv("DETECTOR_URL"),
        )


def event(seq, run, kind, data):
    msg = json.dumps(
        {"seq": seq, "v": 1, "run": run, **data},
        ensure_ascii=True,
        allow_nan=False,
        separators=(",", ":"),
    )
    return f"id: {seq}\nevent: {kind}\ndata: {msg}\n\n"


OUTAGES = {"timeout", "transport", "upstream", "rate_limit", "gateway", "envelope", "no_usage"}


def refundable(result) -> bool:
    """Return the attempt when the service failed, never when the visitor's own prompt did.

    A hidden prompt that asks for an essay truncates or filters every B reply. Refunding that
    would hand out unlimited paid runs.
    """
    if result["status"] == "failed":
        return True
    errors = result["provider_errors"]
    outage = any(errors["A"].values()) or OUTAGES & errors["B"].keys()
    return result["verdict"] == "inconclusive" and bool(outage)


class Operator:
    def __init__(self, config, store, control, other, judge):
        self.config, self.store = config, store
        self.control, self.other, self.judge = control, other, judge
        self.active = {}

    async def work(self, ticket, scenario, queue):
        run_id = ticket.id
        fault = Proxy(scenario, self.other)
        reason = "technical"
        refund = True

        async def send(kind, payload):
            queue.put_nowait((kind, payload))

        base = self.control
        try:

            async def observe(kind, body):
                if kind == "pair_completed":
                    slot = body["slot"]
                    a, b = run.slots[slot]
                    body["control_system"] = a.system
                    body["requests"] = {"A": a.user, "B": b.user}
                    body["expected"] = a.expected
                    # Untrusted text is a bounded excerpt. Do not copy prompts into storage.
                    for data in body["arms"].values():
                        text = data["text"]
                        if scenario.prompt and scenario.prompt in text:
                            text = text.replace(scenario.prompt, "[private instruction]")
                        data["text"] = text
                await send(kind, body)
                if self.config.mode == "offline" and kind == "batch_scored":
                    await asyncio.sleep(0.15)

            run = Run(
                base,
                base,
                budget_nano=self.config.per_run,
                observe=observe,
                judge=self.judge,
                route=fault.route,
                recorder=ticket,
                deadline=self.config.deadline,
            )
            run.uniform_reserve = max(ep.tariff.reserve for ep in (base, self.other))
            result = await run.execute()
            reason = result["reason"]
            refund = refundable(result)
            ticket.end(reason, refund)
            if result["status"] == "failed":
                await send("failed", {"reason": reason, "id": run_id, "refund": refund})
            else:
                await send("decision", {**result, "refund": refund})
                await send("revealed", fault.reveal(ticket.sent_b, run.pairs))
        except asyncio.CancelledError:
            reason, refund = "cancelled", False
            raise
        except Exception:
            reason, refund = "technical", True
            await send("failed", {"reason": reason, "id": run_id, "refund": True})
        finally:
            ticket.end(reason, refund)

    async def stream(self, request, kid, ticket, scenario):
        queue = asyncio.Queue()  # A run emits about seventy events. A slow reader cannot stall it.
        run_id = ticket.id
        seq = 0
        task = None

        def encode(kind, payload):
            nonlocal seq
            seq += 1
            return event(seq, run_id, kind, payload)

        try:
            yield encode(
                "started",
                {"mode": self.config.mode, "max_pairs": 60, "deadline_s": self.config.deadline},
            )
            if await request.is_disconnected() or ticket.abort:
                return
            task = asyncio.create_task(self.work(ticket, scenario, queue))
            self.active[run_id] = (kid, ticket, task)
            while not task.done() or not queue.empty():
                if await request.is_disconnected():
                    return
                try:
                    kind, payload = await asyncio.wait_for(queue.get(), 0.35)
                    yield encode(kind, payload)
                except TimeoutError:
                    yield ": heartbeat\n\n"
            if task.cancelled():
                yield encode("cancelled", {"id": run_id})
            elif task.exception():
                yield encode("failed", {"reason": "technical", "id": run_id})
            yield encode("done", {})
        finally:
            ticket.abort = True
            try:
                if task:
                    task.cancel()
                    with suppress(asyncio.CancelledError, Exception):
                        await asyncio.shield(task)
            finally:
                ticket.end("cancelled", False)
                self.active.pop(run_id, None)


def create_app(config=None, provided=None, judge=None):
    @asynccontextmanager
    async def lifespan(app):
        cfg = config or Settings.from_env()
        store = Store(cfg.database, cfg.runs, cfg.budget)
        store.recover()
        async with httpx.AsyncClient(trust_env=False, follow_redirects=False) as client:
            if provided:
                endpoints = provided
            elif cfg.mode == "live":
                control, second = Profile.env("CONTROL"), Profile.env("SWAP")
                if control.model == second.model:
                    raise RuntimeError("the swap needs a different model")
                endpoints = (Endpoint(client, control), Endpoint(client, second))
            else:
                endpoints = (Fixture(), Fixture("system-drop"))

            async def remote(prefix):
                try:
                    reply = await client.post(
                        cfg.detector.rstrip("/") + "/step", json=prefix.model_dump(), timeout=3
                    )
                    reply.raise_for_status()
                    return reply.json()
                except (httpx.HTTPError, ValueError, OSError):
                    raise Halt("detector_unavailable") from None

            if cfg.mode == "live" and not cfg.detector and not judge:
                raise RuntimeError("detector address required")
            operator = Operator(
                cfg, store, *endpoints, judge or (remote if cfg.detector else local_step)
            )
            app.state.operator = operator
            try:
                yield
            finally:
                for _, ticket, task in list(operator.active.values()):
                    ticket.abort = True
                    task.cancel()
                if operator.active:
                    await asyncio.gather(
                        *(t for _, _, t in list(operator.active.values())), return_exceptions=True
                    )

    app = FastAPI(
        lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None, redirect_slashes=False
    )

    @app.exception_handler(Refused)
    async def invalid(request, exc):
        return JSONResponse(
            {"error": exc.reason}, status_code=exc.status, headers={"Cache-Control": "no-store"}
        )

    @app.exception_handler(Exception)
    async def failing(request, exc):
        return JSONResponse(
            {"error": "technical"}, status_code=503, headers={"Cache-Control": "no-store"}
        )

    def verify(request: Request):
        operator = request.app.state.operator
        if request.method != "GET" and request.headers.get("origin") != operator.config.origin:
            raise Refused("origin", 403)
        if operator.config.mode == "disabled":
            raise Refused("disabled", 503)
        host = request.client.host if request.client else "local"
        key = request.headers.get("authorization", "")
        return operator.store.verify(key[7:] if key.startswith("Bearer ") else "", host)

    @app.get("/api/health")
    async def health():
        return {"ready": True, "mode": app.state.operator.config.mode}

    @app.get("/api/access")
    async def access(request: Request, owner: Annotated[str, Depends(verify)]):
        op = request.app.state.operator
        models = None
        if op.config.mode == "live":
            models = {"control": op.control.profile.model, "swap": op.other.profile.model}
        return JSONResponse(
            {
                "mode": op.config.mode,
                "deadline_s": op.config.deadline,
                "models": models,
                **op.store.access(owner),
            },
            headers={"Cache-Control": "no-store"},
        )

    @app.delete("/api/runs/{run_id}")
    async def stop(run_id: str, request: Request, owner: Annotated[str, Depends(verify)]):
        item = request.app.state.operator.active.get(run_id)
        if item and item[0] == owner:
            item[1].abort = True
            item[2].cancel()
        return {"accepted": True}

    @app.post("/api/runs")
    async def begin(request: Request, owner: Annotated[str, Depends(verify)]):
        op = request.app.state.operator
        if (
            request.headers.get("content-type", "").split(";")[0].strip().lower()
            != "application/json"
        ):
            raise Refused("json_required", 415)
        nonce = request.headers.get("idempotency-key", "")
        if not re.fullmatch("[a-zA-Z0-9_-]{16,80}", nonce):
            raise Refused("invalid_ticket", 400)
        buf = bytearray()
        async for fragment in request.stream():
            if len(buf) + len(fragment) > 4096:
                raise Refused("too_large", 413)
            buf.extend(fragment)
        try:
            spec = Scenario.model_validate(json.loads(buf, object_pairs_hook=unique_object))
        except (ValueError, UnicodeError, RecursionError):
            raise Refused("bad_configuration", 422) from None
        high = max(op.control.tariff.reserve, op.other.tariff.reserve)
        if op.config.per_run < 2 * BATCH * high:
            raise Refused("run_budget", 429)
        ticket = op.store.admit(owner, nonce, 2 * BATCH * high)
        return StreamingResponse(
            op.stream(request, owner, ticket, spec),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no", "X-Run-ID": ticket.id},
        )

    return app


app = create_app()
