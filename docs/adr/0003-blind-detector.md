# 0003. The detector runs apart from the fault

## Problem

The demo knows what the visitor changed. If that knowledge can reach the decision, the demo proves nothing.

## Options

Call the detector as a function in the lab process, or run the same function behind a private HTTP endpoint in its own container.

## Decision

A separate container on an internal network, with no volume, no environment and no route out. It accepts a strict schema: slot, family, marker, task, token count. An extra field such as a model name or a fault share is rejected with 422.

The detector keeps no state. Each request carries all pairs so far, at most 60, and the answer is recomputed from the start. A lost response can be asked for again without a second paid call.

## Evidence

[A test](../../tests/test_proxy.py) runs two different hidden scenarios over identical replies and requires identical requests to the detector and identical decisions.
