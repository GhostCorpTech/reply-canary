# 0001. One e-process checked after every batch

## Problem

A check looks at six signals and stops early when the answer is clear. Each look and each signal is another chance to be fooled by noise. An ordinary p < 0.05 after every batch raises a false alarm in about one check out of six in our [simulation](../EVALUATION.md#choosing-the-rule-on-synthetic-data).

## Options

| Option | For | Against |
|---|---|---|
| p-value after every batch | Familiar, very sensitive | No control of false alarms |
| One permutation test at the end | Strong, few assumptions | Always spends the full budget |
| SPRT | Efficient | Needs one fixed alternative and one direction; we expect several |
| Mixture of e-processes | Valid at any stopping time, handles dependent signals by averaging | Weaker than the permutation test on small partial faults |

## Decision

Every pair gives each signal a sign: B better, B worse, or a tie. For a bet b the running product of `1 + b·sign` has expected value at most 1 when A and B are exchangeable. We average the bets +0.9 and −0.9 inside a signal, because a change can go either way, and then take a weighted average of the six signals. The system marker has weight 3 and the others have 1. An average of such processes keeps the property even when signals are dependent. By Ville's inequality the chance that it ever reaches 100 is at most 1%.

The rule reports `changed` at 100 and never declares success early: `no difference detected` needs the whole plan.

The bet and the weights were chosen on synthetic data and the two development panels, before the holdout was collected.

## What this rests on

The guarantee needs exchangeable pairs. Requests are sent at the same time, the order is random and the probe variants are swapped at random. A cache or a route that sticks to one channel for a whole run breaks the assumption. The simulation contains exactly that case, and the rule then fires in about half of the unmodified runs. That is why a live control channel is the default and a saved reference is a weaker mode.
