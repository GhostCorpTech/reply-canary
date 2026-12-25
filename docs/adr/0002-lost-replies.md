# 0002. A lost reply is a tie, a hung one is asked again

## Problem

A provider loses calls: timeouts, 5xx, truncated answers. If a lost reply counted as a wrong answer, an outage would look like drift. If any lost reply ended the check, a 2% loss rate would end nine checks out of ten.

## Decision

- **Hung.** No full reply in 15 seconds: drop the request and send it again, three attempts at most. Both channels follow the same rule. Every abandoned attempt stays on the bill at its upper bound.
- **Lost.** The pair leaves the statistics. A missing pair multiplies the evidence by one, the same as a tie, so it cannot create an alarm.
- **Too many lost.** A batch needs 8 usable pairs out of 12 and at least one from each probe family. Below that the verdict is `inconclusive`, even if the evidence is over the line.

## Consequences

If a fault makes B slower and nothing else, the detector does not report it. Latency is shown but is not a signal. If a fault makes B fail often, the outcome is `inconclusive` with the failures listed per channel, not `changed`.

The [replay tests](../../tests/test_simulation.py) check that the vectorized rules and the shipped detector treat lost pairs the same way.
