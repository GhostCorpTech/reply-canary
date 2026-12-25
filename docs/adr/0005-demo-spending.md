# 0005. Reserve money before sending, tie a run to its tab

## Problem

The demo spends our money on a visitor's click. A closed tab, a crash or two visitors racing for the last cent must not overspend.

## Options

| Option | Problem |
|---|---|
| Start request plus EventSource | EventSource cannot send an Authorization header, and paid work exists before anyone listens |
| Queue with a worker | Work outlives the visitor who asked for it |
| One POST that streams events | A lost connection loses the result |

## Decision

One POST streams server-sent events. When the connection closes, the run stops.

Before a batch, SQLite reserves the worst price of all its calls in one transaction: `spent + held + new ≤ daily cap`. Each call is marked as sent before it leaves. A reply releases the difference between the reserve and the real price. A reply that never came keeps its reserve.

An attempt goes back to the visitor only when the service failed. If the visitor's own prompt truncated or filtered the replies, it stays spent.

## Limits

One API worker owns the database. The cap holds for the configured upper bound on input tokens. An endpoint that bills more than that trips a breaker after the first such reply, so a spending limit on the provider's side is still worth having.
