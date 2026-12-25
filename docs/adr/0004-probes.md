# 0004. Probes chosen by what they can tell apart

## Problem

A probe that every model passes measures nothing, and neither does one that nobody passes.

## Evidence

The [calibration run](../EVALUATION.md#choosing-the-probes) asked three models the same candidates at several difficulty levels.

- Producing a small JSON object was solved by everyone, so it cannot separate models.
- Multiplying a number and reversing its digits splits the model families completely.
- Words with given initials separate them well, although the control model also fails some.

## Decision

Four families, three tasks of each per batch: a system marker, words by initials, digit reversal, and a fact at the start of a long document. The three task families also carry a marker that only the system prompt mentions. One system probe per batch is byte-identical in both channels to compare token counts.

## Cost

The words probe adds noise to the joint signal. On measured pass rates it lets a full model swap reach 80% detection one batch earlier and costs about two percentage points on a system prompt removed in 30% of requests.
