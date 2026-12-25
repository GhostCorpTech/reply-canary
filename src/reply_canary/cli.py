"""The offline path never constructs a provider client."""

import argparse
import asyncio
import json
import secrets
import sys
from pathlib import Path

import httpx
import yaml

from . import __version__
from .billing import Halt, money
from .probes import load_suite
from .runner import baseline, check, compare, read_reference
from .transport import Endpoint, Fixture, Profile


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        prog="reply-canary", description="Test for changes in LLM endpoint behavior."
    )
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("compare", "baseline", "check"):
        cmd = commands.add_parser(name)
        if name != "check":
            cmd.add_argument("a", metavar="A")
        if name != "baseline":
            cmd.add_argument("b", metavar="B")
            cmd.add_argument("--batches", type=int, choices=range(1, 6), default=5)
            cmd.add_argument("--profile", choices=["all", "behavior"], default="all")
        if name == "baseline":
            cmd.add_argument("--out", type=Path, required=True)
        if name == "check":
            cmd.add_argument("--baseline", type=Path, required=True)
            cmd.add_argument("--max-age", type=int, help="Maximum age of the reference in seconds")
        cmd.add_argument("--suite", type=Path)
        cmd.add_argument("--fixture", choices=["control", "system-drop", "outage"])
        cmd.add_argument("--json", action="store_true")
        cmd.add_argument("--budget-usd", help="Required for paid traffic")
        cmd.add_argument(
            "--dry-run", action="store_true", help="Estimate the reserve without calling the API"
        )
        cmd.add_argument(
            "--models-only",
            action="store_true",
            help="Verify configured model aliases via GET /models",
        )
    args = parser.parse_args(argv)
    if args.fixture and (args.models_only or args.budget_usd):
        parser.error("Use --fixture on its own without network options")
    if args.dry_run and args.models_only:
        parser.error("Select one preflight mode")
    if args.command == "baseline" and args.fixture and args.fixture != "control":
        parser.error("Use the control fixture for a reference")
    if getattr(args, "max_age", None) is not None and args.max_age < 0:
        parser.error("Maximum age must be non-negative")
    if not (args.fixture or args.dry_run or args.models_only or args.budget_usd):
        parser.error("Use --fixture control for offline mode or set --budget-usd explicitly")
    return args


def emit(data, as_json):
    if as_json:
        print(json.dumps(data, ensure_ascii=True, allow_nan=False))
        return
    if "signals" not in data:
        print(json.dumps(data, indent=2))
        return
    print(f"ReplyCanary / {data['evidence_source']} / {data['comparison']} / {data['mode']}")
    print(f"{data['verdict'] or data['status']} ({data['reason']})")
    c = data["calls"]
    print(f"{data['pairs']} pairs   A {c['A']}   B {c['B']}   reference {c['from_reference']}")
    if data["mode"] != "baseline":
        print(f"Evidence {data['stop']['e']:.3g} / {data['stop']['threshold']}")
        print("Signal       pairs   B>A   B<A    contribution")
        for key, d in data["signals"].items():
            print(f"{key:12}{d['observed']:5} {d['up']:5} {d['down']:5} {d['contribution']:15.3g}")
    if data["evidence_source"] == "offline":
        print("Synthetic fixture. No network calls. Cost figures simulate metering.")
    else:
        print("Third-party OpenAI-compatible endpoint. Model labels and usage are self-reported.")
    print("Cost USD", data["cost"]["total_usd"] or "unknown", "| diagnostic", data["diagnostic_id"])
    for warning in data["warnings"]:
        print(warning, file=sys.stderr)


async def execute(args):
    suite = load_suite(args.suite.read_bytes() if args.suite else None)
    batches = getattr(args, "batches", 5)
    options = {"suite": suite, "batches": batches, "profile": getattr(args, "profile", "all")}
    if args.command == "check":
        ref = read_reference(args.baseline)
        age = ref.validate_for(suite, bool(args.fixture))
        print(
            f"Historical reference, {int(age)} seconds old. Repeated checks share observations.",
            file=sys.stderr,
        )
    if args.command == "baseline" and args.out.exists():
        raise ValueError("use a new reference path")
    budget = money(args.budget_usd) if args.budget_usd else 10**9
    aliases = [name for name in (getattr(args, "a", None), getattr(args, "b", None)) if name]
    async with httpx.AsyncClient(trust_env=False) as client:
        if args.fixture:
            endpoints = [
                Fixture("control" if arm == "A" else args.fixture)
                for arm in ("A", "B")
                if hasattr(args, arm.lower())
            ]
        else:
            profiles = [Profile.env(name) for name in aliases]
            gates = {}
            for p in profiles:
                gates.setdefault(
                    p.model,
                    asyncio.Semaphore(min(x.concurrency for x in profiles if x.model == p.model)),
                )
            endpoints = [Endpoint(client, p, gates[p.model]) for p in profiles]
        if args.dry_run or args.models_only:
            if args.models_only:
                for ep in endpoints:
                    await ep.check_model()
            needed = sum(ep.reserve for ep in endpoints) * 12
            emit(
                {
                    "mode": "preflight",
                    "generation_calls": 0,
                    "models_verified": args.models_only,
                    "reserve_per_batch_nano_usd": needed,
                    "upper_nano_usd": needed * batches,
                    "max_calls": 12 * batches * len(endpoints),
                    "full_plan_fits": budget >= needed * batches if args.budget_usd else None,
                },
                args.json,
            )
            return 0
        options["budget_nano"] = budget
        if args.command == "baseline":
            result = await baseline(*endpoints, out=args.out, **options)
        elif args.command == "check":
            result = await check(
                *endpoints, reference=args.baseline, max_age=args.max_age, **options
            )
        else:
            result = await compare(*endpoints, **options)
    emit(result, args.json)
    if result["status"] == "failed":
        return 4
    return {"changed": 1, "inconclusive": 3}.get(result["verdict"], 0)


def proxy():
    try:
        from .lab.gateway import main as serve
    except ModuleNotFoundError:
        raise SystemExit('Install the server extra: pip install "reply-canary[server]"') from None
    serve()


def main(argv=None):
    args = parse_args(argv)
    try:
        code = asyncio.run(execute(args))
    except (ValueError, OSError, yaml.YAMLError, RecursionError):
        emit(
            {
                "status": "failed",
                "reason": "invalid_configuration_or_reference",
                "diagnostic_id": secrets.token_hex(8),
            },
            args.json,
        )
        code = 2
    except Halt as e:
        emit(
            {"status": "failed", "reason": str(e), "diagnostic_id": secrets.token_hex(8)}, args.json
        )
        code = 4
    except KeyboardInterrupt:
        code = 130
    raise SystemExit(code)


if __name__ == "__main__":
    main()
