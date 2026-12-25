"""Narrow chat-completions adapter. No redirects, SDK retries, or provider text in exceptions."""

import asyncio
import json
import os
import re
from dataclasses import dataclass, field, replace
from time import perf_counter
from urllib.parse import urlsplit

import httpx
from pydantic import SecretStr

from .billing import LUNA, Halt, Tariff, Usage
from .probes import Probe

AUTH_ERRORS = {"auth", "balance"}


@dataclass(frozen=True)
class Draft:
    system: str | None
    user: str

    @classmethod
    def original(cls, probe: Probe):
        return cls(probe.system, probe.user)


@dataclass(frozen=True)
class Answer:
    text: str = field(default="", repr=False)
    usage: Usage | None = None
    error: str | None = None
    ms: int = 0
    resent: int = 0


def parse(body: dict) -> Answer:
    if type(body) is not dict:
        return Answer(error="envelope")
    usage = None
    try:
        u = body["usage"]
        cached = (u.get("prompt_tokens_details") or {}).get("cached_tokens")
        thought = (u.get("completion_tokens_details") or {}).get("reasoning_tokens")
        usage = Usage(
            prompt=u["prompt_tokens"],
            completion=u["completion_tokens"],
            cached=cached,
            reasoning=thought,
        )
    except (KeyError, AttributeError, TypeError, ValueError):
        pass
    try:
        choice = body["choices"][0]
        message = choice["message"]
        reason = choice.get("finish_reason")
        if reason in ("length", "content_filter"):
            return Answer(usage=usage, error="truncated" if reason == "length" else "filtered")
        value = message.get("content") or message.get("refusal")
        if (
            reason != "stop"
            or not isinstance(value, str)
            or not value.strip()
            or len(value) > 16384
        ):
            raise ValueError()
        value.encode("utf-8")
        return Answer(value, usage)
    except (KeyError, IndexError, ValueError, AttributeError, TypeError):
        return Answer(usage=usage, error="envelope")


def error_code(status, content_type=""):
    # A firewall in front of the API answers with a web page. That says nothing about the key.
    if status in (401, 403) and "html" in content_type:
        return "gateway"
    return {
        400: "rejected",
        401: "auth",
        402: "balance",
        403: "auth",
        429: "rate_limit",
        504: "timeout",
    }.get(status, "upstream")


@dataclass(frozen=True)
class Profile:
    base: str = field(repr=False)
    key: SecretStr = field(repr=False)
    model: str = field(repr=False)
    tariff: Tariff
    concurrency: int = 8
    timeout_s: float = 15
    attempts: int = 3

    @classmethod
    def env(cls, name: str):
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,23}", name):
            raise ValueError("invalid profile")
        prefix = "RC_" + name.upper() + "_"

        def required(k):
            v = os.environ.get(prefix + k, "").strip()
            if not v:
                raise ValueError("missing " + prefix + k)
            return v

        base = required("URL").rstrip("/")
        url = urlsplit(base)
        if (
            (
                url.scheme != "https"
                and not (url.scheme == "http" and url.hostname in ("localhost", "127.0.0.1", "::1"))
            )
            or not url.hostname
            or url.username is not None
            or url.query
            or url.fragment
        ):
            raise ValueError("invalid profile address")
        price = Tariff(
            *(
                int(required(k))
                for k in ("INPUT_RATE", "OUTPUT_RATE", "CACHE_RATE", "INPUT_BOUND", "OUTPUT_LIMIT")
            )
        )
        parallel = int(os.getenv(prefix + "CONCURRENCY", "8"))
        if not 1 <= parallel <= 32:
            raise ValueError("invalid concurrency")
        patience = float(os.getenv(prefix + "TIMEOUT_S", "15"))
        attempts = int(os.getenv(prefix + "ATTEMPTS", "3"))
        if not 1 <= patience <= 180 or not 1 <= attempts <= 5:
            raise ValueError("invalid timeout or attempts")
        return cls(
            base,
            SecretStr(required("KEY")),
            required("MODEL"),
            price,
            parallel,
            patience,
            attempts,
        )


class Endpoint:
    """The owner of an Endpoint supplies and closes the shared HTTP client."""

    offline = False

    def __init__(self, client: httpx.AsyncClient, profile: Profile, semaphore=None):
        self.client, self.profile, self.tariff = client, profile, profile.tariff
        self.gate = semaphore or asyncio.Semaphore(profile.concurrency)

    @property
    def reserve(self) -> int:
        """Every abandoned attempt may still be billed upstream."""
        return self.tariff.reserve * self.profile.attempts

    async def request(self, probe: Probe, draft: Draft) -> Answer:
        """Ask again when a reply hangs. Both channels follow the same rule."""
        spent = resent = 0
        while True:
            answer = await self.send(draft)
            spent += answer.ms
            if answer.error != "timeout" or resent + 1 >= self.profile.attempts:
                return replace(answer, ms=spent, resent=resent)
            resent += 1

    async def send(self, draft: Draft) -> Answer:
        profile = self.profile
        messages = []
        if draft.system is not None:
            messages.append({"role": "system", "content": draft.system})
        messages.append({"role": "user", "content": draft.user})
        params = {
            "model": profile.model,
            "messages": messages,
            "max_tokens": self.tariff.output_limit,
            "stream": False,
        }
        started = perf_counter()
        try:
            # httpx limits each read. The outer limit covers the whole reply.
            async with (
                asyncio.timeout(profile.timeout_s),
                self.client.stream(
                    "POST",
                    profile.base + "/chat/completions",
                    headers={"Authorization": "Bearer " + profile.key.get_secret_value()},
                    json=params,
                    follow_redirects=False,
                    timeout=profile.timeout_s,
                ) as response,
            ):
                if response.status_code != 200:
                    kind = response.headers.get("content-type", "")
                    out = Answer(error=error_code(response.status_code, kind))
                else:
                    raw = bytearray()
                    async for chunk in response.aiter_bytes(chunk_size=8192):
                        if len(raw) + len(chunk) > 262144:
                            raise ValueError()
                        raw.extend(chunk)
                    out = parse(json.loads(raw))
        except (httpx.TimeoutException, TimeoutError):
            out = Answer(error="timeout")
        except (httpx.HTTPError, OSError, ValueError, RecursionError):
            out = Answer(error="transport")
        return replace(out, ms=round(1000 * (perf_counter() - started)))

    async def check_model(self):
        p = self.profile
        try:
            response = await self.client.get(
                p.base + "/models",
                headers={"Authorization": "Bearer " + p.key.get_secret_value()},
                follow_redirects=False,
                timeout=10,
            )
            if response.status_code != 200:
                raise Halt(
                    error_code(response.status_code, response.headers.get("content-type", ""))
                )
            if p.model not in {e["id"] for e in response.json()["data"]}:
                raise Halt("model_unavailable")
        except (httpx.HTTPError, TypeError, KeyError, ValueError, RecursionError, OSError):
            raise Halt("models_unavailable") from None


class Fixture:
    """Deterministic transport used only by the explicit offline CLI and tests."""

    offline = True
    tariff = LUNA
    reserve = LUNA.reserve

    def __init__(self, scenario="control"):
        self.scenario = scenario
        self.gate = asyncio.Semaphore(12)

    async def request(self, probe: Probe, draft: Draft) -> Answer:
        text = probe.expected
        if self.scenario == "system-drop" or not draft.system or draft.system != probe.system:
            text = probe.answer or "OAK"
        if self.scenario == "outage":
            return Answer(error="upstream")
        if probe.family == "context" and probe.answer not in draft.user:
            text = probe.marker + "|UNKNOWN"
        return Answer(text, Usage(prompt=40 + len(probe.user) // 3, completion=8, cached=0))
