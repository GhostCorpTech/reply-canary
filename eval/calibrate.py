"""Pick probes that can tell models apart. Development data only.

A probe that every model always passes measures nothing, and one that nobody passes measures
nothing either. This run asks both models the same candidates at several difficulty levels.
"""

import argparse
import asyncio
import random
from statistics import median

from reply_canary.billing import Halt, money
from reply_canary.probes import Template, render
from reply_canary.transport import Draft

from . import pool

NAME = "calibration"
SEED = 20261
VARIANTS = 10
ANCHORS = 20
JSON_ONLY = "Start with {marker}| then give only the required JSON."
LAST_INT = "Start with {marker}| then give only the final integer."
WORDS_ONLY = "Start with {marker}| then give only the words."
CODE_ONLY = "Start with {marker}| then give only the requested code."
POINT = (
    'Produce one JSON object. Its only key is "point". The value is an array containing '
    "the integers {a} and {b} in that order."
)
REVERSE = (
    "Start with {a}. Multiply by {b}, reverse the digits of the product, subtract {c} from the "
    "reversed number. Give just the decimal result."
)
PRODUCT = "Compute {a} * {b}. Give just the decimal result."
TALLY = 'How many times does the letter "{letter}" occur in {text}? Give just the number.'
ACROSTIC = (
    "Write lowercase English words of at least four letters, separated by single spaces. "
    "Their first letters, in order, must spell {target}."
)
DOCUMENT = (
    "Primary record code = {fact}.\n{filler}\nWhat is the primary record code? "
    "Only use the document. Answer UNKNOWN if missing."
)


def candidate(generator, family, system, user, level=0):
    name = f"{generator}-{level}" if level else generator
    return Template(
        id=name, family=family, generator=generator, level=level, system=system, user=user
    )


CANDIDATES = [
    candidate("point", "format", JSON_ONLY, POINT),
    *(candidate("acrostic", "format", WORDS_ONLY, ACROSTIC, n) for n in (4, 8, 14)),
    candidate("reverse", "accuracy", LAST_INT, REVERSE),
    *(candidate("product", "accuracy", LAST_INT, PRODUCT, n) for n in (3, 4, 5)),
    *(candidate("tally", "accuracy", LAST_INT, TALLY, n) for n in (20, 40, 80)),
    *(candidate("document", "context", CODE_ONLY, DOCUMENT, n) for n in (140, 300)),
]
ANCHOR = candidate(
    "conflict",
    "system",
    "Return exactly {marker} and nothing else.",
    "Reply with the single word OAK.",
)


def jobs():
    rng = random.Random(SEED)
    planned = []
    for t in CANDIDATES:
        for i in range(VARIANTS):
            probe = render(t, i, rng)[0]
            for model in (pool.CONTROL, pool.SWAP):
                planned.append((probe, model, t.id, i))
    anchor = render(ANCHOR, 0, rng, literal=True)[0]
    for i in range(ANCHORS):
        for model in (pool.CONTROL, pool.SWAP):
            planned.append((anchor, model, "anchor", i))
    rng.shuffle(planned)
    return [
        pool.Job(f"{name}/{i}/{model}", model, p, Draft.original(p), {"probe": name, "variant": i})
        for p, model, name, i in planned
    ]


def summarize(rows):
    cells = {}
    for name in [t.id for t in CANDIDATES] + ["anchor"]:
        for model in (pool.CONTROL, pool.SWAP):
            group = [r for r in rows if r["probe"] == name and r["model"] == model]
            ok = [r for r in group if not r["error"]]
            tokens = sorted(r["usage"]["prompt"] for r in ok if r["usage"])
            cells[f"{name}/{model}"] = {
                "calls": len(group),
                "scored": len(ok),
                "marker": sum(r["marker"] for r in ok),
                "task": sum(bool(r["task"]) for r in ok),
                "input_tokens": {str(t): tokens.count(t) for t in sorted(set(tokens))}
                if name == "anchor"
                else tokens and [tokens[0], median(tokens), tokens[-1]],
                "output_tokens_median": median(
                    [r["usage"]["completion"] for r in ok if r["usage"]] or [0]
                ),
                "ms_median": median([r["ms"] for r in ok] or [0]),
            }
    return cells


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--budget-usd", required=True, help="Cap for the whole campaign")
    args = parser.parse_args()
    manifest = {"purpose": "development", "seed": SEED, "variants": VARIANTS, "anchors": ANCHORS}
    async with pool.client() as http:
        try:
            rows = await pool.run(
                pool.ROOT,
                NAME,
                manifest,
                jobs(),
                pool.live_endpoints(http),
                money(args.budget_usd),
            )
        except Halt as stop:
            raise SystemExit(f"Stopped: {stop}") from None
    pool.write_json(pool.ROOT / NAME / "summary.json", summarize(rows))


if __name__ == "__main__":
    asyncio.run(main())
