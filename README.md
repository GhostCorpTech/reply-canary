# ReplyCanary

[![CI](https://github.com/GhostCorpTech/reply-canary/actions/workflows/ci.yml/badge.svg)](https://github.com/GhostCorpTech/reply-canary/actions/workflows/ci.yml)

**It worked yesterday, it fails today, and we changed nothing.** An LLM behind the same API can be replaced, given a hidden prompt or cut off from half of its context, and nobody tells you. ReplyCanary sends the same small tasks to two endpoints, compares the answers in pairs and says whether the behavior differs and in what.

<!-- headline-en -->
**96 calls** (95% band 96–120) are enough to notice that the system prompt is gone from 30% of requests, without looking at token counts. 5% of such checks miss it. Unmodified channels raised **0 false alarms in 18 checks**; that alone only proves a rate below 15%. The design limit is 1%, under [stated assumptions](docs/adr/0001-sequential-test.md).
<!-- /headline-en -->

[**Live demo**](https://reply-canary.ghostcorp.online) · [Русская версия](README.ru.md) · [How it was measured](docs/EVALUATION.md)

![The detector reports a change and the page reveals which requests were altered](docs/media/demo.gif)

In the demo you break a channel yourself, for example with your own hidden prompt, and the detector works without knowing what you did. The recording shows the local version with synthetic replies.

## Try it in a minute

No API key needed:

```bash
git clone https://github.com/GhostCorpTech/reply-canary && cd reply-canary
uv sync --frozen
uv run reply-canary compare A B --fixture system-drop
```

```text
changed (threshold)
12 pairs   A 12   B 12   reference 0
Evidence 554 / 100
Signal       pairs   B>A   B<A    contribution
tokens         12     0     0           0.125
marker         12     0    12             415
...
```

The demo with synthetic replies, on http://localhost:8080:

```bash
docker compose up --build --detach --wait
docker compose exec lab reply-canary-admin create-key
```

For real endpoints set a few variables and a spending cap: see [the CLI guide](docs/CLI.md#live-endpoints). The exit code tells the verdict, so the command fits into your own CI or cron job.

## What it notices and what it misses

A known fault was put between the detector and a real endpoint. "Calls to notice" counts both channels together and means that 80% of checks have raised the alarm by then. A check stops at 120 calls. Brackets show 95% bands. Faults in 10% of requests are in [the full table](docs/EVALUATION.md#results-on-the-holdout).

<!-- scenarios-en -->
| What changed in B | Share | Calls to notice | Missed | Missed, tokens ignored |
| --- | ---: | ---: | ---: | ---: |
| Model from another family | 30% | >120 | 93% (80%–100%) | 94% (81%–100%) |
| Model from another family | 100% | 96 (72–>120) | 0% (0%–38%) | 0% (0%–38%) |
| Hidden text added to system | 30% | >120 | 79% (57%–100%) | 99% (98%–100%) |
| Hidden text added to system | 100% | 72 (48–>120) | 0% (0%–38%) | 50% (12%–88%) |
| System prompt replaced | 30% | 96 (96–120) | 4% (0%–15%) | 4% (0%–15%) |
| System prompt replaced | 100% | 48 (24–>120) | 0% (0%–37%) | 0% (0%–37%) |
| System prompt removed | 30% | 96 (96–120) | 5% (0%–16%) | 5% (0%–15%) |
| System prompt removed | 100% | 24 (24–>120) | 0% (0%–37%) | 0% (0%–37%) |
| Older half of a long message dropped | 30% | >120 | 96% (89%–100%) | 96% (89%–100%) |
| Older half of a long message dropped | 100% | 120 (96–>120) | 12% (0%–50%) | 12% (0%–38%) |
| Older sibling model | 30% | >120 | 100% (98%–100%) | 100% (98%–100%) |
| Older sibling model | 100% | >120 | 100% (63%–100%) | 100% (63%–100%) |
<!-- /scenarios-en -->

In plain words:

- **A missing or replaced system prompt is caught early**, within the first two batches when every request is affected. A model from another family or added text takes most of the plan. A lost half of a long document takes all of it, because only a quarter of the probes are long.
- **Faults in 10% of requests mostly go unnoticed**, and so do 30% faults other than a missing or replaced system prompt.
- **An older sibling of the same model is invisible** to these probes: it solved the same tasks and counted tokens the same way.
- Text added to the system prompt is given away mostly by the token count. With tokens ignored, even a total fault slips through about half of the checks, and on an endpoint whose token counts jump around it can be [missed with them too](docs/EVALUATION.md#live-checks-through-the-proxy).

It also cannot see a change that hits both channels at once, or one in skills the probes do not touch. "No difference detected" is not a proof that nothing changed.

A simpler alert on the share of correct answers is faster on some faults, and we publish that too. But tuned for the same 1%, it exceeded that rate on relabelled holdout pairs, while the rule we ship stayed below it. [Comparison and ablations](docs/EVALUATION.md#against-other-rules).

## How it decides

Every probe hides a short marker in the system prompt and a task with one checkable answer in the user message. The pair of replies gives six signs: B better, worse or equal in input tokens, marker, format, accuracy, long context, and everything at once.

Each sign is a bet that A and B are interchangeable. If they are, the running total stays small; reaching 100 has a probability of at most 1% no matter how often you look. That is what allows an early stop. Lost replies count as ties, never as wrong answers.

The control channel is queried at the same moment as the tested one. This matters: during our measurements the control model itself answered from [two different backends under one name](docs/INCIDENTS.md#one-model-name-two-different-backends).

## Five minutes for a reviewer

1. Rebuild every number in these documents from the raw replies, without a network:
   `uv run python -m eval.report --check`
2. Read the decision: [`detector.py`](src/reply_canary/detector.py), one pure function.
3. See why peeking at p-values fails and when our own rule fails: [ADR 0001](docs/adr/0001-sequential-test.md).
4. Check that the detector cannot know the answer: [ADR 0003](docs/adr/0003-blind-detector.md) and [`test_proxy.py`](tests/test_proxy.py).
5. Look at what went wrong: [incidents](docs/INCIDENTS.md).

## Break your own endpoint

`reply-canary-proxy` is an OpenAI-compatible proxy that damages a known share of requests. It is useful for testing any monitoring, not only this one:

```bash
uv run reply-canary-proxy --system drop --percent 30 --truth truth.jsonl
```

## Limits

- All live calls went through one third-party OpenAI-compatible endpoint. It names the model itself and may alter requests. The verdict is about the endpoint's behavior and never about who changed what.
- The 1% bound assumes that nothing sticks to one channel for a whole run, such as a cache or a route.
- Comparing with a saved reference is weaker than a live control: the endpoint may have changed on its own.
- One check costs up to 120 short calls. There is no scheduler, status page or alerting.

## Where the idea comes from

Two things that happened to us. An endpoint [silently replaced our system prompt](https://github.com/GhostCorpTech/promptci/blob/main/docs/INCIDENTS.md) and added hidden tokens. In another project the share of answers with citations [rose from 34/50 to 50/50](https://github.com/GhostCorpTech/k8s-docs-rag/blob/main/docs/EVALUATION.md) with an unchanged prompt.

## Documentation

[Architecture](docs/ARCHITECTURE.md) · [Evaluation](docs/EVALUATION.md) · [CLI and library](docs/CLI.md) · [Deployment](docs/DEPLOY.md) · [Decisions](docs/adr) · [Case study](docs/CASE_STUDY.md) · [Roadmap](docs/ROADMAP.md) · [Changelog](CHANGELOG.md)

Apache-2.0. Built by GhostCorp: [tech@ghostcorp.online](mailto:tech@ghostcorp.online), [Telegram](https://t.me/GhostCorpTech).
