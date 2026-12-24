# 0002. A single paired stopping rule across all looks

Accepted for the development build. The operating point stays provisional pending independent endpoint checks.

## Decision and assumptions

Score the sign of B minus A for input tokens, marker compliance, three applicable task families and their conjunction with the marker. Ineligible observations are ties for wealth and absent for coverage. For every applicable sign x, update four accounts by multiplying each by `1 + b*x` with predeclared b in {−0.95, −0.5, 0.5, 0.95}. Average the four within each component. Use the arithmetic mean across components. Inspect that single mean after each closed batch of twelve pairs. A value at least 100 triggers a change. The behavior profile assigns the token account a constant one. A fully observed negative verdict requires the complete plan.

Under conditional exchangeability of each pair given all past pairs and the assigned probe, each sign has conditional expectation zero. Each factor is nonnegative with conditional expectation one. The fixed mixture inherits this property despite the joint signal reusing the underlying observations. Ville's inequality bounds the probability of *any* threshold crossing over this entire run by 0.01 under that null. A positive contribution measures evidence on a betting scale. It cannot be interpreted as a posterior probability, a model identity or a cause.

A shared time trend, persistent arm-specific cache effects, asymmetric failures, distinct hidden input, nonrandom ordering and historical reuse threaten conditional symmetry. For example, choose a fair sign once and reuse it for every slot. The marginal null looks fair. After one look the token component alone can carry the test across its threshold. This is a negative control for the assumption. The historical comparison has additional stationarity requirements.

## Alternatives and evidence

[Seeded simulation](../../eval/evidence/simulation.json) exercises symmetric A/A, a marker-loss toy alternative and the persistent-sign stress test. See [measurements](../MEASUREMENTS.md) for all rows, including misses. One-sided SPRT requires a fixed alternative and direction. The single-strength two-sided likelihood mixture tests one such magnitude. Mixing two strengths retains a path for weak changes while allowing an early stop under directional marker loss. The simple joint-gap rule uses the 99th percentile of the maximum across all five looks on separate controls. It can win on specific tasks. The deliberately unsafe maximum tests what happens if one skips multiplicity control.

The independent live evaluation additionally compares a fixed maximum statistic after the last batch, permuting both arms of the entire pair together. The sign-flip p-value includes the observed path and counts ties against rejection. Token-only wins must be separated from behavioral detection.

## Revisit

The holdout protocol must bind the suite, pricing and inference settings, policy digest, independent time blocks and primary endpoint before the first holdout receipt. A change to bets, dead zone, missingness or family mix requires an updated policy. See [Ramdas et al.](https://arxiv.org/abs/2210.01948) for the martingale reasoning.
