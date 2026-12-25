# Architecture

```mermaid
flowchart LR
  V["Visitor"] -->|"POST, events back"| W["web<br/>nginx + React"]
  W --> L["lab<br/>access, budget, fault, scoring"]
  L -->|"fixed probes"| X["LLM endpoint"]
  L -->|"scored pairs only"| D["detector<br/>no network, no state"]
  D -->|"continue or verdict"| L
  L --> S[("SQLite<br/>keys, spending")]
```

The CLI and the library use the same runner, probes and detector without any of the containers.

## One check

1. The plan has sixty slots: five batches with three tasks from each of four families. A seed fixes tasks, order and variants. The hidden fault has its own independent seed.
2. Both channels get the same task at the same time, in random order. The two requests differ in one reference number so that an exact-match cache cannot answer for both.
3. Each reply becomes a few facts: was the system marker kept, was the task solved, how many input tokens were billed. Code decides, no second model is involved.
4. After a batch the detector gets all pairs so far and returns `continue`, `changed`, `no_difference_detected` or `inconclusive`.
5. In the demo the fault is revealed only after the verdict has been sent.

## Modules

| Path | Role |
|---|---|
| `probes.py`, `suite.yaml` | Task templates, generators, scorers |
| `detector.py` | The decision, a pure function of scored pairs |
| `runner.py` | Batches, lost replies, reports, saved references |
| `transport.py` | A narrow chat-completions client, resending, error codes |
| `billing.py` | Prices, reserves, unknown costs |
| `lab/proxy.py` | The faults, as a function of one plain request |
| `lab/gateway.py` | The same faults behind an OpenAI-compatible HTTP address |
| `lab/access.py` | Keys, quotas and the money ledger |
| `lab/api.py`, `judge_api.py` | Demo API and the detector's private endpoint |
| `eval/` | Collection, replay, simulation, report. Never imported at run time |

## Properties the tests hold

- Two hidden scenarios over identical replies give identical detector input and output.
- Each fault really reaches the provider, and an idle proxy raises no alarm.
- Without the control of repeated looks, the false alarm rate leaves its bound.
- Two runs racing for the last reserve: exactly one wins.
- After the tab closes no further call is sent, and sent ones stay on the bill.
- Starting the stack, health checks, opening the page and entering a key never call a provider.

## Decisions

- [One e-process checked after every batch](adr/0001-sequential-test.md)
- [A lost reply is a tie, a hung one is asked again](adr/0002-lost-replies.md)
- [The detector runs apart from the fault](adr/0003-blind-detector.md)
- [Probes chosen by what they can tell apart](adr/0004-probes.md)
- [Reserve money before sending, tie a run to its tab](adr/0005-demo-spending.md)
