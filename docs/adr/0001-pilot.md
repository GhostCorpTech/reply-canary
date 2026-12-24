# 0001. Stop after repeated provider failures

Accepted for development. [Pilot receipts](../../eval/evidence/pilot.json) and [diagnostics](../../eval/evidence/pilot-summary.json) come from a third-party OpenAI-compatible endpoint. It reported the profile names and may have changed the messages. We cannot assign the behavior to a developer or an underlying model.

## Choice

Separate a failed measurement from a scorable wrong answer. Exclude an unusable pair from the signs and end a live comparison as inconclusive at the first incomplete batch. Keep both error and slot in the operational denominator. A technical stop releases the run quota. Dispatched calls retain a spending entry.

We considered scoring truncation as an instruction failure. That would make a low generation cap a source of apparent behavioral drift. Dropping every unfinished run from a sensitivity estimate would favor slow, failure-prone profiles. We retain all attempts and report coverage.

## Evidence and consequences

- The development collection stopped after the guard on provider failures. See the receipt counts under `profiles.G.errors`. The two sides of the comparison have different failure patterns.
- Development included a timeout calibration, then a request to disable thinking on G. The presence of that request in a payload is observable. Its execution inside the endpoint is unknown. The pilot mixes settings. Never pool its slots into a confirmatory comparison.
- A lost dispatch stays in the ledger at its reserve. When usage lacks cache detail the no-discount upper estimate is safe under the configured rate bound. The accounting record still marks the final price unknown.
- The system token delta is large in the drop scenario. A behavior-only test and a simultaneous control must accompany any future claim of sensitivity. Run time needs an end-to-end measurement before offering a one-minute service.
- Keep token dead zone at zero for the exploratory profile. Study a symmetric per-family zone on a larger development control before freezing. Control differences in accuracy and marker obedience mean a single failed probe cannot establish drift.

The next version of the protocol needs a new development window with a single frozen profile, reliable completion of the four task families, repeated anchor measurements and separate timeout rates. A change to that profile requires a new plan before new paid traffic.
